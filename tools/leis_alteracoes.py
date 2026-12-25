"""Extrai a data da ultima alteracao legislativa citada no texto compilado.

As notas do texto oficial seguem padroes como:
  (Redacao dada pela Lei no 15.517, de 22/9/2026)
  (Incluido pela Emenda Constitucional no 132, de 2023)  <- sem dia/mes, ignorada
  (Acrescido pelo art. 1o da Emenda Constitucional no 71, de 17 de junho de 2026.)

Para a Constituicao Federal o texto compilado costuma citar as emendas apenas
com o ano; nesse caso a data oficial exata e obtida pelo verificador na pagina
da emenda no Planalto.
"""
import re

RE_NOTA = re.compile(
    r'\(([^()]{0,700}?(?:reda[cç][aã]o dada|inclu[ií]d[oa]s?|acrescid[oa]s?|revogad[oa]s?|'
    r'alterad[oa]s?|renumerad[oa]s?|transformad[oa]s?|suprimido)[^()]{0,700}?)\)',
    re.IGNORECASE,
)
RE_NORMA_NUM_DATA = re.compile(
    r'\b(Emenda\s+Constitucional|Lei\s+Complementar|Lei|Medida\s+Provis[oó]ria|Decreto-Lei|Decreto|Resolu[cç][aã]o)'
    r'\s+n[ºo°º.]*\s*([\d.]+)\s*,?\s*de\s+(\d{1,2})\s*/\s*(\d{1,2})\s*/\s*(\d{4})',
    re.IGNORECASE,
)
RE_NORMA_NUM_DATA_EXT = re.compile(
    r'\b(Emenda\s+Constitucional|Lei\s+Complementar|Lei|Medida\s+Provis[oó]ria|Decreto-Lei|Decreto|Resolu[cç][aã]o)'
    r'\s+n[ºo°º.]*\s*([\d.]+)\s*,?\s*de\s+(\d{1,2})\s+de\s+([A-Za-zÀ-ÿ]+)\s+de\s+(\d{4})',
    re.IGNORECASE,
)
MESES = {
    'janeiro': 1, 'fevereiro': 2, 'marco': 3, 'março': 3, 'abril': 4, 'maio': 5,
    'junho': 6, 'julho': 7, 'agosto': 8, 'setembro': 9, 'outubro': 10,
    'novembro': 11, 'dezembro': 12,
}
TIPOS = {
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


def _formatar_norma(tipo, num, ano):
    tipo_norm = TIPOS.get(' '.join(tipo.lower().split()), tipo)
    num = num.strip().rstrip('.')
    return f'{tipo_norm} nº {num}/{ano}'


def extrair_ultima_alteracao(texto):
    """Retorna (data_iso, norma) da alteracao mais recente encontrada no texto."""
    achados = []
    for m in RE_NOTA.finditer(texto or ''):
        nota = m.group(1)
        if not re.search(r'\b(?:pela|pelo|emenda|lei|decreto|medida provis|resolu)', nota, re.I):
            continue
        for rx, extendido in ((RE_NORMA_NUM_DATA, False), (RE_NORMA_NUM_DATA_EXT, True)):
            for mm in rx.finditer(nota):
                tipo, num = mm.group(1), mm.group(2)
                if extendido:
                    dia, mes_txt, ano = mm.group(3), mm.group(4), mm.group(5)
                    mes = MESES.get(mes_txt.lower())
                    if not mes:
                        continue
                else:
                    dia, mes, ano = mm.group(3), mm.group(4), mm.group(5)
                    mes = int(mes)
                dia, ano = int(dia), int(ano)
                if not (1 <= dia <= 31 and 1 <= mes <= 12 and 1900 <= ano <= 2100):
                    continue
                iso = f'{ano:04d}-{mes:02d}-{dia:02d}'
                achados.append((iso, _formatar_norma(tipo, num, ano)))
    if not achados:
        return '', ''
    achados.sort(reverse=True)
    return achados[0]
