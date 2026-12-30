"""Verifica se as leis do Vade Mecum mudaram no repositorio de origem ou na fonte oficial.

Le assets/leis/catalogo.json e consulta, para cada lei com src_path/origem_sha,
o SHA atual do arquivo no GitHub (repositorio definido em tools/upstream_leis.json).
Para leis com fonte oficial configurada (ex.: cf88 no Planalto), tambem compara
a versao da fonte oficial com a versao do texto local.
Gera assets/leis/status.json com o resultado por lei.

Uso:
    python tools/verificar_atualizacoes.py
    python tools/verificar_atualizacoes.py --repo OrnilioNeto/leis --branch main

Variaveis de ambiente opcionais:
    LEIS_UPSTREAM_REPO   sobrescreve o repositorio configurado
    LEIS_UPSTREAM_BRANCH sobrescreve a branch configurada
    GITHUB_TOKEN         token para ampliar o limite de requisicoes da API
"""
import argparse
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CATALOG_PATH = os.path.join(BASE_DIR, 'assets', 'leis', 'catalogo.json')
CONFIG_PATH = os.path.join(BASE_DIR, 'tools', 'upstream_leis.json')
STATUS_PATH = os.path.join(BASE_DIR, 'assets', 'leis', 'status.json')

RE_EMENDA_CONSTITUCIONAL = re.compile(
    r'Emenda\s+Constitucional\s*n[^0-9]{0,12}(\d{1,3})', re.IGNORECASE
)
MESES_PT = {
    'janeiro': 1, 'fevereiro': 2, 'marco': 3, 'março': 3, 'abril': 4, 'maio': 5,
    'junho': 6, 'julho': 7, 'agosto': 8, 'setembro': 9, 'outubro': 10,
    'novembro': 11, 'dezembro': 12,
}


def agora_iso():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def carregar_config():
    cfg = {}
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, 'r', encoding='utf-8') as fp:
            cfg = json.load(fp)
    repo = os.environ.get('LEIS_UPSTREAM_REPO') or cfg.get('repo') or 'ctresb/leis'
    branch = os.environ.get('LEIS_UPSTREAM_BRANCH') or cfg.get('branch') or 'main'
    token = os.environ.get('GITHUB_TOKEN') or os.environ.get('GH_TOKEN') or ''
    return repo, branch, cfg, token


def consultar_sha_remoto(repo, branch, src_path, token):
    """Retorna (sha, html_url, erro)."""
    caminho_url = urllib.parse.quote(src_path, safe='/')
    url = f'https://api.github.com/repos/{repo}/contents/{caminho_url}?ref={urllib.parse.quote(branch)}'
    headers = {
        'Accept': 'application/vnd.github+json',
        'User-Agent': 'Aprova-Verificador-Leis',
        'X-GitHub-Api-Version': '2022-11-28',
    }
    if token:
        headers['Authorization'] = 'Bearer ' + token

    ultimo_erro = None
    for tentativa in range(3):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode('utf-8'))
            return data.get('sha', ''), data.get('html_url', ''), None
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return '', '', 'arquivo nao encontrado no upstream (404)'
            if e.code in (403, 429):
                restante = e.headers.get('X-RateLimit-Remaining')
                if restante == '0':
                    reset = e.headers.get('X-RateLimit-Reset')
                    return '', '', f'limite de requisicoes do GitHub atingido (reset={reset})'
            ultimo_erro = f'HTTP {e.code}'
            if e.code < 500:
                break
        except Exception as e:
            ultimo_erro = str(e)
        if tentativa < 2:
            time.sleep(1.5 * (tentativa + 1))
    return '', '', ultimo_erro or 'erro desconhecido'


def baixar_texto_oficial(url):
    headers = {'User-Agent': 'Mozilla/5.0 (compatible; Aprova-Verificador-Leis/1.0)'}
    ultimo_erro = ''
    for tentativa in range(3):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=45) as resp:
                raw = resp.read()
                charset = resp.headers.get_content_charset()
            if not charset:
                charset = 'cp1252' if 'planalto' in url.lower() else 'utf-8'
            try:
                return raw.decode(charset, 'ignore')
            except LookupError:
                return raw.decode('utf-8', 'ignore')
        except Exception as e:
            ultimo_erro = str(e)
            if tentativa < 2:
                time.sleep(1.5 * (tentativa + 1))
    raise RuntimeError(ultimo_erro or 'erro desconhecido')


def maior_emenda_constitucional(texto):
    nums = [int(m.group(1)) for m in RE_EMENDA_CONSTITUCIONAL.finditer(texto or '')]
    return max(nums) if nums else 0


def extrair_data_emenda_constitucional(texto, numero):
    """Le a data de promulgacao no cabecalho da pagina oficial da EC."""
    limpo = html.unescape(re.sub(r'<[^>]+>', ' ', texto or ''))
    limpo = re.sub(r'\s+', ' ', limpo)
    padrao = (
        r'EMENDA\s+CONSTITUCIONAL\s+N[ºo°º.\s]*' + str(numero) +
        r'\s*,?\s*DE\s+(\d{1,2})\s+DE\s+([A-Za-zÀ-ÿ]+)\s+DE\s+(\d{4})'
    )
    m = re.search(padrao, limpo, re.IGNORECASE)
    if not m:
        return ''
    mes = MESES_PT.get(m.group(2).lower())
    if not mes:
        return ''
    dia, ano = int(m.group(1)), int(m.group(3))
    if not (1 <= dia <= 31 and 1900 <= ano <= 2100):
        return ''
    return f'{ano:04d}-{mes:02d}-{dia:02d}'


def verificar_constituicao(lei, cfg_oficial, verificado_em):
    """Compara a versao oficial da Constituicao (Planalto) com o texto local."""
    info = {
        'tipo': cfg_oficial.get('tipo', ''),
        'fonte': cfg_oficial.get('url', ''),
        'verificado_em': verificado_em,
        'ultima_emenda_oficial': None,
        'ultima_emenda_local': None,
        'ultima_emenda_data': '',
        'ultima_emenda_norma': '',
        'url_ultima_emenda_oficial': '',
        'erro': '',
    }
    url = cfg_oficial.get('url')
    if not url:
        info['erro'] = 'URL da fonte oficial nao configurada'
        return info

    local_rel = lei.get('arquivo') or ''
    local_path = os.path.join(BASE_DIR, local_rel)
    if not local_rel or not os.path.isfile(local_path):
        info['erro'] = f'Arquivo local nao encontrado: {local_rel or lei.get("id")}'
        return info

    with open(local_path, 'r', encoding='utf-8', errors='ignore') as fp:
        texto_local = fp.read()
    local_max = maior_emenda_constitucional(texto_local)
    info['ultima_emenda_local'] = local_max

    try:
        texto_oficial = baixar_texto_oficial(url)
    except Exception as e:
        info['erro'] = str(e)
        return info

    oficial_max = maior_emenda_constitucional(texto_oficial)
    if not oficial_max:
        info['erro'] = 'Nao foi possivel identificar a ultima emenda constitucional na fonte oficial'
        return info
    info['ultima_emenda_oficial'] = oficial_max

    template = cfg_oficial.get('url_emenda_template')
    if template:
        info['url_ultima_emenda_oficial'] = template.replace('{n}', str(oficial_max))
    elif cfg_oficial.get('tipo') == 'constituicao':
        base = url.rsplit('/', 1)[0]
        info['url_ultima_emenda_oficial'] = f'{base}/emendas/emc/emc{oficial_max}.htm'

    url_emenda = info['url_ultima_emenda_oficial']
    if url_emenda:
        try:
            texto_emenda = baixar_texto_oficial(url_emenda)
        except Exception as e:
            info['erro'] = f'Falha ao obter a data oficial da EC {oficial_max}: {e}'
            return info
        data_emenda = extrair_data_emenda_constitucional(texto_emenda, oficial_max)
        if not data_emenda:
            info['erro'] = f'Nao foi possivel identificar a data oficial da EC {oficial_max}'
            return info
        info['ultima_emenda_data'] = data_emenda
        info['ultima_emenda_norma'] = f'Emenda Constitucional nº {oficial_max}/{data_emenda[:4]}'
    return info


RE_NOTA_ALTERACAO = re.compile(
    r'(Inclu[íi]d[oa]|Reda[çc][ãa]o\s+dada|Acresc[íi]d[oa]|Revogad[oa]|Alterad[oa]|Renumerad[oa])'
    r'[^()]{0,150}?\b(Emenda\s+Constitucional|Lei\s+Complementar|Lei|Medida\s+Provis[oó]ria|Decreto-Lei|Decreto|Resolu[cç][aã]o)'
    r'\s+n[ºo°.]*\s*([\d.]+),?\s*de\s+(?:\d{1,2}/\d{1,2}/)?(\d{4})',
    re.IGNORECASE,
)
TIPOS_NORMA = {
    'emenda constitucional': 'Emenda Constitucional',
    'lei complementar': 'Lei Complementar',
    'lei': 'Lei',
    'medida provisória': 'Medida Provisória',
    'medida provisoria': 'Medida Provisória',
    'decreto-lei': 'Decreto-Lei',
    'decreto': 'Decreto',
    'resolução': 'Resolução',
    'resolucao': 'Resolução',
}
PREFIXOS_DATA_NORMA = {
    'Emenda Constitucional': r'EMENDA\s+CONSTITUCIONAL',
    'Lei Complementar': r'LEI\s+COMPLEMENTAR',
    'Lei': r'LEI',
    'Medida Provisória': r'MEDIDA\s+PROVIS[OÓ]RIA',
    'Decreto-Lei': r'DECRETO-LEI',
    'Decreto': r'DECRETO',
    'Resolução': r'RESOLU[CÇ][AÃ]O',
}


def html_para_texto(texto):
    limpo = html.unescape(re.sub(r'<[^>]+>', ' ', texto or ''))
    return re.sub(r'\s+', ' ', limpo)


def extrair_alteracoes_normas(texto):
    """Extrai notas de alteracao: {(tipo, numero, ano): 'Lei nº 14.321/2022'}."""
    achados = {}
    for m in RE_NOTA_ALTERACAO.finditer(texto or ''):
        tipo = TIPOS_NORMA.get(' '.join(m.group(2).lower().split()), m.group(2))
        numero = m.group(3).strip().rstrip('.')
        ano = int(m.group(4))
        achados[(tipo, numero, ano)] = f'{tipo} nº {numero}/{ano}'
    return achados


def achar_link_oficial(html_bruto, numero, ano):
    for m in re.finditer(r'<a\b[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', html_bruto or '', re.I | re.S):
        texto = html.unescape(re.sub(r'<[^>]+>', '', m.group(2)))
        texto = re.sub(r'\s+', ' ', texto)
        if numero in texto.replace(' ', '') and str(ano) in texto:
            return m.group(1)
    return ''


def extrair_data_norma_oficial(texto, tipo, numero):
    limpo = html_para_texto(texto)
    prefixo = PREFIXOS_DATA_NORMA.get(tipo, re.escape(tipo))
    num_rx = re.escape(numero).replace(r'\.', r'\.?')
    padrao = (
        rf'\b{prefixo}\s+N[ºo°º.\s]*{num_rx}\s*,?\s*DE\s+'
        r'(\d{1,2})\s+DE\s+([A-Za-zÀ-ÿ]+)\s+DE\s+(\d{4})'
    )
    m = re.search(padrao, limpo, re.IGNORECASE)
    if not m:
        return ''
    mes = MESES_PT.get(m.group(2).lower())
    if not mes:
        return ''
    dia, ano = int(m.group(1)), int(m.group(3))
    if not (1 <= dia <= 31 and 1900 <= ano <= 2100):
        return ''
    return f'{ano:04d}-{mes:02d}-{dia:02d}'


def verificar_planalto_lei(lei, cfg_oficial, verificado_em):
    """Compara as notas de alteracao do Planalto com o texto local da lei."""
    info = {
        'tipo': cfg_oficial.get('tipo', ''),
        'fonte': cfg_oficial.get('url', ''),
        'verificado_em': verificado_em,
        'ultima_alteracao_data': '',
        'ultima_alteracao_norma': '',
        'ultima_alteracao_url': '',
        'alteracoes_oficiais': [],
        'alteracoes_faltantes': [],
        'erro': '',
    }
    url = cfg_oficial.get('url')
    if not url:
        info['erro'] = 'URL da fonte oficial nao configurada'
        return info

    local_rel = lei.get('arquivo') or ''
    local_path = os.path.join(BASE_DIR, local_rel)
    if not local_rel or not os.path.isfile(local_path):
        info['erro'] = f'Arquivo local nao encontrado: {local_rel or lei.get("id")}'
        return info

    with open(local_path, 'r', encoding='utf-8', errors='ignore') as fp:
        texto_local = fp.read()

    try:
        html_oficial = baixar_texto_oficial(url)
    except Exception as e:
        info['erro'] = str(e)
        return info

    oficiais = extrair_alteracoes_normas(html_para_texto(html_oficial))
    locais = extrair_alteracoes_normas(texto_local)
    info['alteracoes_oficiais'] = sorted(oficiais.values())
    info['alteracoes_faltantes'] = sorted(v for k, v in oficiais.items() if k not in locais)
    if not oficiais:
        return info

    def chave_ordem(item):
        (tipo, numero, ano), _ = item
        try:
            num_val = int(numero.replace('.', ''))
        except ValueError:
            num_val = 0
        return (ano, num_val)

    (tipo, numero, ano), rotulo = max(oficiais.items(), key=chave_ordem)
    info['ultima_alteracao_norma'] = rotulo
    href = achar_link_oficial(html_oficial, numero, ano)
    if not href:
        info['erro'] = f'Link oficial da ultima alteracao nao encontrado ({rotulo})'
        return info
    url_norma = urllib.parse.urljoin(url, href.split('#')[0])
    info['ultima_alteracao_url'] = url_norma
    try:
        html_norma = baixar_texto_oficial(url_norma)
    except Exception as e:
        info['erro'] = f'Falha ao obter a data oficial ({rotulo}): {e}'
        return info
    data_norma = extrair_data_norma_oficial(html_norma, tipo, numero)
    if not data_norma:
        info['erro'] = f'Nao foi possivel identificar a data oficial ({rotulo})'
        return info
    info['ultima_alteracao_data'] = data_norma
    info['ultima_alteracao_norma'] = f'{tipo} nº {numero}/{data_norma[:4]}'
    return info


def verificar_fonte_oficial(lei, cfg_oficial, verificado_em):
    """Despacha a verificacao conforme o tipo de fonte oficial configurada."""
    tipo = cfg_oficial.get('tipo', '')
    if tipo == 'planalto_lei':
        return verificar_planalto_lei(lei, cfg_oficial, verificado_em)
    if tipo == 'constituicao':
        return verificar_constituicao(lei, cfg_oficial, verificado_em)
    return {
        'tipo': tipo,
        'fonte': cfg_oficial.get('url', ''),
        'verificado_em': verificado_em,
        'erro': f'Tipo de fonte oficial nao suportado: {tipo or "(vazio)"}',
    }


def main():
    parser = argparse.ArgumentParser(description='Verifica atualizacoes das leis no repositorio de origem.')
    parser.add_argument('--repo', help='Repositorio upstream no formato dono/nome')
    parser.add_argument('--branch', help='Branch do repositorio upstream')
    parser.add_argument('--output', default=STATUS_PATH, help='Caminho de saida do status.json')
    args = parser.parse_args()

    repo_cfg, branch_cfg, cfg, token = carregar_config()
    repo = args.repo or repo_cfg
    branch = args.branch or branch_cfg
    fontes_oficiais = cfg.get('fontes_oficiais') or {}

    with open(CATALOG_PATH, 'r', encoding='utf-8') as fp:
        catalogo = json.load(fp)

    verificado_em = agora_iso()
    leis_status = {}

    print(f'Verificando {len(catalogo)} leis em {repo} ({branch})...')
    for lei in catalogo:
        lei_id = lei.get('id') or ''
        src_path = lei.get('src_path') or ''
        sha_local = lei.get('origem_sha') or ''
        registro = {
            'status': 'sem_origem',
            'verificado_em': verificado_em,
            'sha_local': sha_local,
            'sha_remoto': '',
            'src_path': src_path,
            'url_upstream': '',
            'detalhe': '',
        }

        if not src_path or not sha_local:
            registro['detalhe'] = 'Lei sem origem mapeada no acervo upstream (importacao manual).'
        else:
            sha_remoto, html_url, erro = consultar_sha_remoto(repo, branch, src_path, token)
            if erro:
                registro['status'] = 'erro'
                registro['detalhe'] = erro
            else:
                registro['sha_remoto'] = sha_remoto
                registro['url_upstream'] = html_url
                if sha_remoto == sha_local:
                    registro['status'] = 'em_dia'
                else:
                    registro['status'] = 'atualizada'
                    registro['detalhe'] = 'O arquivo no upstream tem hash diferente do snapshot local.'

        cfg_oficial = fontes_oficiais.get(lei_id)
        if cfg_oficial:
            info_oficial = verificar_fonte_oficial(lei, cfg_oficial, verificado_em)
            registro['oficial'] = info_oficial
            if info_oficial.get('erro'):
                if registro['status'] == 'em_dia':
                    registro['status'] = 'erro'
                    registro['detalhe'] = 'Falha ao verificar a fonte oficial: ' + info_oficial['erro']
                elif not registro.get('detalhe'):
                    registro['detalhe'] = 'Falha ao verificar a fonte oficial: ' + info_oficial['erro']
            elif cfg_oficial.get('tipo') == 'planalto_lei':
                faltantes = info_oficial.get('alteracoes_faltantes') or []
                if faltantes:
                    registro['status'] = 'atualizada'
                    registro['detalhe'] = (
                        'Planalto registra alteracao ausente no texto local: ' + ', '.join(faltantes) + '.'
                    )
                elif registro['status'] == 'em_dia':
                    registro['detalhe'] = ''
            else:
                of_max = info_oficial['ultima_emenda_oficial']
                lc_max = info_oficial['ultima_emenda_local'] or 0
                if of_max > lc_max:
                    registro['status'] = 'atualizada'
                    registro['detalhe'] = (
                        f'Planalto ja contem a EC {of_max}; texto local vai ate a EC {lc_max}.'
                    )
                elif registro['status'] == 'em_dia':
                    registro['detalhe'] = ''

        leis_status[lei_id] = registro
        status_txt = registro['status']
        if registro.get('oficial') and not registro['oficial'].get('erro'):
            of = registro['oficial']
            if of.get('ultima_emenda_oficial') is not None:
                status_txt += (
                    f" (EC oficial={of['ultima_emenda_oficial']},"
                    f" local={of['ultima_emenda_local']})"
                )
            elif of.get('ultima_alteracao_norma'):
                status_txt += (
                    f" (alteracao oficial={of.get('ultima_alteracao_data', '')} · {of['ultima_alteracao_norma']})"
                )
        detalhe = f" - {registro['detalhe']}" if registro.get('detalhe') else ''
        print(f'[{registro["status"].upper()}] {lei_id}: {status_txt}{detalhe}')

    resumo = {'total': len(catalogo), 'em_dia': 0, 'atualizada': 0, 'sem_origem': 0, 'erro': 0}
    for registro in leis_status.values():
        st = registro.get('status', 'erro')
        resumo[st] = resumo.get(st, 0) + 1

    status = {
        'gerado_em': verificado_em,
        'upstream': {'repo': repo, 'branch': branch},
        'resumo': resumo,
        'leis': leis_status,
    }

    os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
    with open(args.output, 'w', encoding='utf-8', newline='\n') as fp:
        json.dump(status, fp, ensure_ascii=False, indent=2)
        fp.write('\n')

    print(
        f"\nResumo: {resumo['em_dia']} em dia, {resumo['atualizada']} com possivel atualizacao, "
        f"{resumo['sem_origem']} sem origem, {resumo['erro']} erro(s)."
    )
    print(f'Status salvo em {args.output}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
