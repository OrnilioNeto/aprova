"""Verifica se as leis do Vade Mecum mudaram no repositorio de origem.

Le assets/leis/catalogo.json e consulta, para cada lei com src_path/origem_sha,
o SHA atual do arquivo no GitHub (repositorio definido em tools/upstream_leis.json).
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
import json
import os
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
    return repo, branch, token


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


def main():
    parser = argparse.ArgumentParser(description='Verifica atualizacoes das leis no repositorio de origem.')
    parser.add_argument('--repo', help='Repositorio upstream no formato dono/nome')
    parser.add_argument('--branch', help='Branch do repositorio upstream')
    parser.add_argument('--output', default=STATUS_PATH, help='Caminho de saida do status.json')
    args = parser.parse_args()

    repo_cfg, branch_cfg, token = carregar_config()
    repo = args.repo or repo_cfg
    branch = args.branch or branch_cfg

    with open(CATALOG_PATH, 'r', encoding='utf-8') as fp:
        catalogo = json.load(fp)

    verificado_em = agora_iso()
    leis_status = {}
    resumo = {'total': len(catalogo), 'em_dia': 0, 'atualizada': 0, 'sem_origem': 0, 'erro': 0}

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
            resumo['sem_origem'] += 1
            leis_status[lei_id] = registro
            print(f'[SEM ORIGEM] {lei_id}')
            continue

        sha_remoto, html_url, erro = consultar_sha_remoto(repo, branch, src_path, token)
        if erro:
            registro['status'] = 'erro'
            registro['detalhe'] = erro
            resumo['erro'] += 1
            print(f'[ERRO] {lei_id}: {erro}')
        else:
            registro['sha_remoto'] = sha_remoto
            registro['url_upstream'] = html_url
            if sha_remoto == sha_local:
                registro['status'] = 'em_dia'
                resumo['em_dia'] += 1
                print(f'[OK] {lei_id}: em dia')
            else:
                registro['status'] = 'atualizada'
                registro['detalhe'] = 'O arquivo no upstream tem hash diferente do snapshot local.'
                resumo['atualizada'] += 1
                print(f'[ATUALIZADA] {lei_id}: {sha_local[:12]} -> {sha_remoto[:12]}')
        leis_status[lei_id] = registro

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
