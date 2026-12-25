"""Atualiza em assets/leis/catalogo.json a ultima alteracao oficial de cada lei.

Le as notas de alteracao do texto local (assets/leis/<id>.md) e grava:
    ultima_alteracao_em    (YYYY-MM-DD)
    ultima_alteracao_norma (ex.: "Lei nº 15.517/2026")

A cf88 e ignorada aqui porque o texto compilado cita as emendas apenas com o
ano; a data exata (ex.: EC 143/2026, de 11/12/2026) vem do Planalto no
status.json gerado por tools/verificar_atualizacoes.py.
"""
import json
import os
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CATALOG_PATH = os.path.join(BASE_DIR, 'assets', 'leis', 'catalogo.json')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from leis_alteracoes import extrair_ultima_alteracao  # noqa: E402


def aplicar_em_entrada(entrada, texto):
    lei_id = entrada.get('id')
    if lei_id == 'cf88':
        entrada.pop('ultima_alteracao_em', None)
        entrada.pop('ultima_alteracao_norma', None)
        return '', ''
    data, norma = extrair_ultima_alteracao(texto)
    if data:
        entrada['ultima_alteracao_em'] = data
        entrada['ultima_alteracao_norma'] = norma
    else:
        entrada.pop('ultima_alteracao_em', None)
        entrada.pop('ultima_alteracao_norma', None)
    return data, norma


def main():
    with open(CATALOG_PATH, 'r', encoding='utf-8') as fp:
        catalogo = json.load(fp)

    atualizadas = 0
    for lei in catalogo:
        arquivo = os.path.join(BASE_DIR, lei.get('arquivo', ''))
        if not os.path.isfile(arquivo):
            print(f"[WARN] {lei.get('id')}: arquivo nao encontrado ({lei.get('arquivo')})")
            continue
        with open(arquivo, 'r', encoding='utf-8', errors='ignore') as fp:
            texto = fp.read()
        data, norma = aplicar_em_entrada(lei, texto)
        if data:
            atualizadas += 1
            print(f"[OK] {lei.get('id')}: {data} | {norma}")
        else:
            print(f"[--] {lei.get('id')}: sem alteracao datada no texto")

    with open(CATALOG_PATH, 'w', encoding='utf-8', newline='\n') as fp:
        json.dump(catalogo, fp, ensure_ascii=False, indent=2)
        fp.write('\n')

    print(f'\nConcluido: {atualizadas} lei(s) com ultima alteracao registrada.')


if __name__ == '__main__':
    main()
