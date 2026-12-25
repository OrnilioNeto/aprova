"""Atualiza uma lei do Vade Mecum a partir de um arquivo de origem local.

Uso:
    python tools/atualizar_lei_do_arquivo.py --id cf88 --src caminho/constituicao.md --baixado-em 2026-12-25

Le o arquivo de origem (ex.: clone/checkout do fork OrnilioNeto/leis), regrava
assets/leis/<id>.md e atualiza no catalogo os metadados de origem e a lista de
artigos, sem tocar nas demais leis.
"""
import argparse
import hashlib
import json
import os
import re
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CATALOG_PATH = os.path.join(BASE_DIR, 'assets', 'leis', 'catalogo.json')
DEST_DIR = os.path.join(BASE_DIR, 'assets', 'leis')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from leis_alteracoes import extrair_ultima_alteracao  # noqa: E402

ARTIGO_REGEX = re.compile(
    r'^\s*\*\*(?:Art\.|Artigo)\s*([0-9]+[A-Za-z\-]*(?:-[A-Za-z0-9]+)?)\s*[ºo]?\s*\.?\s*\*\*',
    re.MULTILINE | re.IGNORECASE,
)


def calcular_blob_sha(dados_bytes):
    cabecalho = b'blob ' + str(len(dados_bytes)).encode('ascii') + b'\x00'
    return hashlib.sha1(cabecalho + dados_bytes).hexdigest()


def extrair_campos(content):
    artigos = []
    for m in ARTIGO_REGEX.finditer(content):
        art_num = m.group(1).strip()
        artigos.append(art_num)

    toc = []
    for line in content.splitlines():
        line_clean = line.strip()
        if not line_clean.startswith('#'):
            continue
        m = re.match(r'^(#{1,4})\s+(.+)$', line_clean)
        if not m:
            continue
        level = len(m.group(1))
        heading = m.group(2).strip().replace('*', '')
        if any(w in heading.upper() for w in ['TÍTULO', 'TITULO', 'CAPÍTULO', 'CAPITULO', 'SEÇÃO', 'SECAO', 'LIVRO', 'PARTE']):
            toc.append({'level': level, 'title': heading})
    return artigos, toc[:40]


def main():
    ap = argparse.ArgumentParser(description='Atualiza uma lei local a partir de um arquivo de origem.')
    ap.add_argument('--id', required=True, help='ID da lei no catalogo (ex.: cf88)')
    ap.add_argument('--src', required=True, help='Arquivo de origem local (markdown)')
    ap.add_argument('--baixado-em', default='', help='Data do snapshot no formato YYYY-MM-DD')
    ap.add_argument('--versao-texto', default='', help='Descricao da versao do texto')
    args = ap.parse_args()

    if not os.path.isfile(args.src):
        raise SystemExit(f'Arquivo de origem nao encontrado: {args.src}')

    with open(args.src, 'rb') as fp:
        raw_bytes = fp.read()
    raw = raw_bytes.decode('utf-8', 'ignore')

    meta = {}
    content = raw
    if raw.startswith('---'):
        partes = raw.split('---', 2)
        if len(partes) >= 3:
            content = partes[2].strip()
            for line in partes[1].splitlines():
                if ':' in line:
                    k, v = line.split(':', 1)
                    meta[k.strip()] = v.strip().strip('"').strip("'")

    content = re.sub(r'<span[^>]*class=["\']lei-anchor["\'][^>]*></span>\s*', '', content)
    artigos, toc = extrair_campos(content)

    dest_path = os.path.join(DEST_DIR, f'{args.id}.md')
    with open(dest_path, 'w', encoding='utf-8', newline='\n') as out_fp:
        out_fp.write(content)
    size_kb = round(os.path.getsize(dest_path) / 1024, 1)

    with open(CATALOG_PATH, 'r', encoding='utf-8') as fp:
        catalogo = json.load(fp)
    entrada = next((x for x in catalogo if x.get('id') == args.id), None)
    if not entrada:
        raise SystemExit(f'Lei {args.id} nao encontrada no catalogo')

    entrada['size_kb'] = size_kb
    if meta.get('fonte') and not entrada.get('fonte'):
        entrada['fonte'] = meta['fonte']
    if meta.get('urn') and not entrada.get('urn'):
        entrada['urn'] = meta['urn']
    entrada['origem_sha'] = calcular_blob_sha(raw_bytes)
    baixado_em = args.baixado_em or meta.get('baixado_em') or entrada.get('baixado_em') or ''
    if baixado_em:
        entrada['baixado_em'] = baixado_em
    versao = args.versao_texto or meta.get('versao_texto') or entrada.get('versao_texto') or ''
    if versao:
        entrada['versao_texto'] = versao
    entrada['total_artigos'] = len(artigos)
    entrada['artigos_amostra'] = artigos[:15]
    entrada['artigos_todos'] = artigos
    entrada['toc'] = toc
    if args.id == 'cf88':
        entrada.pop('ultima_alteracao_em', None)
        entrada.pop('ultima_alteracao_norma', None)
        ultima_data, ultima_norma = '', ''
    else:
        ultima_data, ultima_norma = extrair_ultima_alteracao(content)
        if ultima_data:
            entrada['ultima_alteracao_em'] = ultima_data
            entrada['ultima_alteracao_norma'] = ultima_norma
        else:
            entrada.pop('ultima_alteracao_em', None)
            entrada.pop('ultima_alteracao_norma', None)

    with open(CATALOG_PATH, 'w', encoding='utf-8', newline='\n') as fp:
        json.dump(catalogo, fp, ensure_ascii=False, indent=2)
        fp.write('\n')

    print(
        f'[OK] {args.id}: {len(artigos)} artigos, {size_kb} KB, '
        f'sha={entrada["origem_sha"][:12]}, baixado_em={entrada.get("baixado_em", "")}'
        + (f', ultima_alteracao={ultima_data} ({ultima_norma})' if ultima_data else '')
    )


if __name__ == '__main__':
    main()
