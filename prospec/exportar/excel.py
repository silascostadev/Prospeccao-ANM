"""Resultado da pesquisa em .xlsx (spec §2, item 4).

Usa o modo `write_only` do openpyxl: a exportação pode ter a base inteira (~262 mil linhas).
"""
from __future__ import annotations

import io

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from prospec.busca.servico import Linha
from prospec.exportar import documento_titular, limpar, texto_arrendatario, texto_dou
from prospec.ordem_colunas import normalizar_colunas

# (chave, cabeçalho, largura, formato numérico), na ordem padrão; a distância só entra quando há obra
_COLUNAS = (
    ("processo", "Processo", 14, None),
    ("fase", "Fase atual", 26, None),
    ("selo", "Validade", 16, None),
    ("vencimento", "Vencimento", 14, "dd/mm/yyyy"),
    ("dou_data", "Publicação D.O.U.", 18, None),
    ("substancias", "Substância", 28, None),
    ("usos", "Tipo de uso", 24, None),
    ("area_ha", "Área (ha)", 12, "#,##0.00"),       # o Excel mostra com os separadores do Windows (pt-BR: 48,90)
    ("titular", "Titular", 46, None),
    ("titular_doc", "CPF/CNPJ", 18, None),
    ("arrendatario", "Arrendatário (CPF/CNPJ)", 46, None),
    ("municipios", "Município", 28, None),
    ("uf", "UF", 6, None),
    ("distancia_km", "Distância da obra (km)", 22, "#,##0.0"),
)
COLUNAS_EXCEL = [nome for _, nome, _, _ in _COLUNAS]
_POR_CHAVE = {c[0]: c[1:] for c in _COLUNAS}
_MAX_TEXTO = 32767  # limite de uma célula do Excel


def _valores(l: Linha) -> dict:
    # o Excel não representa datas anteriores a 1900: nesses casos vai o texto
    vencimento = l.vencimento if l.vencimento and l.vencimento.year >= 1900 else l.vencimento_texto
    return {"processo": l.processo, "fase": l.fase, "selo": l.selo, "vencimento": vencimento,
            "dou_data": texto_dou(l), "substancias": l.substancias, "usos": l.usos, "area_ha": l.area_ha,
            "titular": l.titular, "titular_doc": documento_titular(l), "arrendatario": texto_arrendatario(l),
            "municipios": l.municipios, "uf": l.uf, "distancia_km": l.distancia_km}


def gerar_excel(linhas: list[Linha], com_distancia: bool, colunas: list[str] | None = None) -> bytes:
    chaves = [c for c in normalizar_colunas(colunas) if com_distancia or c != "distancia_km"]
    colunas = [_POR_CHAVE[c] for c in chaves]
    wb = Workbook(write_only=True)
    ws = wb.create_sheet("Processos")
    ws.freeze_panes = "A2"
    for i, (_, largura, _) in enumerate(colunas, start=1):
        ws.column_dimensions[get_column_letter(i)].width = largura
    ws.auto_filter.ref = f"A1:{get_column_letter(len(colunas))}{len(linhas) + 1}"

    negrito = Font(bold=True)
    cabecalho = []
    for nome, _, _ in colunas:
        celula = WriteOnlyCell(ws, nome)
        celula.font = negrito
        cabecalho.append(celula)
    ws.append(cabecalho)

    # Uma célula reaproveitada por coluna: a linha é gravada no próprio append.
    formatadas = []
    for _, _, formato in colunas:
        celula = WriteOnlyCell(ws)
        if formato:
            celula.number_format = formato
        formatadas.append(celula)
    como_texto = [WriteOnlyCell(ws) for _ in colunas]

    for linha in linhas:
        por_chave = _valores(linha)
        valores = [por_chave[c] for c in chaves]
        for i, valor in enumerate(valores):
            if isinstance(valor, str):
                valor = limpar(valor)[:_MAX_TEXTO]
                # "=..." viraria fórmula e "#N/A" viraria erro: o tipo é forçado para texto
                if valor.startswith(("=", "#")):
                    celula = como_texto[i]
                    celula.value = valor
                    celula.data_type = "s"
                    valor = celula
                valores[i] = valor
            elif valor is not None and colunas[i][2]:
                formatadas[i].value = valor
                valores[i] = formatadas[i]
        ws.append(valores)

    saida = io.BytesIO()
    wb.save(saida)
    return saida.getvalue()
