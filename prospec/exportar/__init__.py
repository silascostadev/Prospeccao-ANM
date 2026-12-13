"""Exportação dos resultados (Excel e KMZ): textos comuns aos dois formatos.

Os textos da ANM são dados não confiáveis: passam por `limpar` antes de irem para o XML.
"""
from __future__ import annotations

import re

from prospec.busca.servico import Linha

# Tudo o que o XML 1.0 não aceita (controles, surrogates, U+FFFE/U+FFFF)
_ILEGAIS_XML = re.compile("[^\t\n\r\x20-퟿-�\U00010000-\U0010ffff]")
NAO_INFORMADO = "não informado"
_SEP = "; "  # separador de vários titulares/arrendatários na base


def limpar(texto: str) -> str:
    return _ILEGAIS_XML.sub("", texto)


def numero_br(valor: float, casas: int) -> str:
    """1234.5 -> "1.234,50"."""
    return f"{valor:,.{casas}f}".translate(str.maketrans(",.", ".,"))


def texto_dou(linha: Linha) -> str:
    return f"Sim · {linha.dou_data:%d/%m/%Y}" if linha.dou_data else "Não"


def documento_titular(linha: Linha) -> str | None:
    return linha.titular_doc or (NAO_INFORMADO if linha.titular else None)


def texto_arrendatario(linha: Linha) -> str | None:
    """"Nome (documento); Nome (documento)" (spec §3b)."""
    if not linha.arrendatario:
        return None
    nomes = linha.arrendatario.split(_SEP)
    docs = (linha.arrendatario_doc or NAO_INFORMADO).split(_SEP)
    if len(nomes) != len(docs):  # um nome com "; " impede parear: mostra as duas listas inteiras
        return f"{linha.arrendatario} ({_SEP.join(docs)})"
    return _SEP.join(f"{n} ({d})" for n, d in zip(nomes, docs))
