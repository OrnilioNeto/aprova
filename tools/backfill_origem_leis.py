"""Preenche no catalogo os metadados de origem das leis a partir do acervo local.

Uso:
    python tools/backfill_origem_leis.py

Le o mapeamento id -> src_path declarado nos scripts de extracao (LAWS_DEF),
localiza o arquivo correspondente em LEIS_SRC (por padrao a pasta local
leis-br-main) e grava em assets/leis/catalogo.json:
    src_path, origem_sha (git blob SHA), baixado_em, versao_texto

O repositorio remoto usado para verificacao fica em tools/upstream_leis.json.
"""
import argparse
import ast
import hashlib
import json
import os
import re

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEIS_SRC = os.environ.get('LEIS_SRC', r'C:\Users\Ornilio Neto\Documents\projetos\leis-br-main')
CATALOG_PATH = os.path.join(BASE_DIR, 'assets', 'leis', 'catalogo.json')
SCRIPTS = ('extract_concurso_leis.py', 'extract_expanded_leis.py')


def carregar_mapa_origens():
    mapa = {}
    for nome in SCRIPTS:
        caminho = os.path.join(BASE_DIR, 'tools', nome)
        if not os.path.exists(caminho):
            continue
        with open(caminho, 'r', encoding='utf-8') as fp:
            arvore = ast.parse(fp.read(), filename=nome)
        for node in arvore.body:
            if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == 'LAWS_DEF' for t in node.targets
            ):
                for item in ast.literal_eval(node.value):
                    if item.get('id') and item.get('src_path'):
                        mapa[item['id']] = item['src_path']
    return mapa


def resolver_caminho(src_root, rel_path):
    """Resolve o caminho ignorando maiusculas/minusculas (Windows x GitHub)."""
    partes = [p for p in rel_path.replace('\\', '/').split('/') if p]
    atual = src_root
    reais = []
    for parte in partes:
        if not os.path.isdir(atual):
            return None, None
        try:
            entradas = os.listdir(atual)
        except OSError:
            return None, None
        if parte in entradas:
            achado = parte
        else:
            achado = next((e for e in entradas if e.lower() == parte.lower()), None)
        if not achado:
            return None, None
        atual = os.path.join(atual, achado)
        reais.append(achado)
    if not os.path.isfile(atual):
        return None, None
    return atual, '/'.join(reais)


def calcular_blob_sha(dados_bytes):
    cabecalho = b'blob ' + str(len(dados_bytes)).encode('ascii') + b'\x00'
    return hashlib.sha1(cabecalho + dados_bytes).hexdigest()


def ler_metadados(texto):
    meta = {}
    if texto.startswith('---'):
        partes = texto.split('---', 2)
        if len(partes) >= 3:
            for linha in partes[1].splitlines():
                if ':' in linha:
                    chave, valor = linha.split(':', 1)
                    meta[chave.strip()] = valor.strip().strip('"').strip("'")
    if not meta.get('baixado_em'):
        m = re.search(r'obtido em\s+(\d{4}-\d{2}-\d{2})', texto)
        if m:
            meta['baixado_em'] = m.group(1)
    if not meta.get('fonte'):
        m = re.search(r'Fonte:\s*\[[^\]]*\]\((https?://[^)]+)\)', texto)
        if m:
            meta['fonte'] = m.group(1)
    return meta


def main():
    parser = argparse.ArgumentParser(description='Preenche metadados de origem no catalogo a partir do acervo local.')
    parser.add_argument('--forcar', action='store_true', help='Recalcula tambem leis que ja tem origem_sha no catalogo')
    args = parser.parse_args()

    if not os.path.isdir(LEIS_SRC):
        raise SystemExit(f'Pasta de origem nao encontrada: {LEIS_SRC}')
    mapa = carregar_mapa_origens()
    with open(CATALOG_PATH, 'r', encoding='utf-8') as fp:
        catalogo = json.load(fp)

    atualizadas = 0
    for lei in catalogo:
        lei_id = lei.get('id')
        if not args.forcar and lei.get('src_path') and lei.get('origem_sha'):
            print(f'[PRESERVADO] {lei_id}: ja possui metadados de origem (use --forcar para recalcular)')
            continue
        src_path = mapa.get(lei_id)
        if not src_path:
            print(f'[MANUAL] {lei_id}: sem src_path mapeado (lei importada manualmente)')
            continue
        caminho, src_rel = resolver_caminho(LEIS_SRC, src_path)
        if not caminho:
            print(f'[WARN] {lei_id}: arquivo de origem nao encontrado ({src_path})')
            continue
        with open(caminho, 'rb') as fp:
            dados = fp.read()
        texto = dados.decode('utf-8', 'ignore')
        meta = ler_metadados(texto)

        extras = {
            'src_path': src_rel,
            'origem_sha': calcular_blob_sha(dados),
            'baixado_em': meta.get('baixado_em', ''),
            'versao_texto': meta.get('versao_texto', ''),
        }
        if meta.get('fonte') and not lei.get('fonte'):
            lei['fonte'] = meta['fonte']
        if meta.get('urn') and not lei.get('urn'):
            lei['urn'] = meta['urn']

        novo = {}
        inseriu = False
        for chave, valor in lei.items():
            if chave in extras:
                continue
            novo[chave] = valor
            if chave == 'urn':
                for chave_extra in ('src_path', 'origem_sha', 'baixado_em', 'versao_texto'):
                    if extras.get(chave_extra):
                        novo[chave_extra] = extras[chave_extra]
                inseriu = True
        if not inseriu:
            for chave_extra in ('src_path', 'origem_sha', 'baixado_em', 'versao_texto'):
                if extras.get(chave_extra):
                    novo[chave_extra] = extras[chave_extra]
        lei.clear()
        lei.update(novo)
        atualizadas += 1
        print(f'[OK] {lei_id}: {src_rel} | {extras["origem_sha"][:12]} | baixado_em={extras["baixado_em"] or "-"}')

    with open(CATALOG_PATH, 'w', encoding='utf-8', newline='\n') as fp:
        json.dump(catalogo, fp, ensure_ascii=False, indent=2)
        fp.write('\n')

    print(f'\nConcluido: {atualizadas} lei(s) com metadados de origem atualizados em {CATALOG_PATH}')


if __name__ == '__main__':
    main()
