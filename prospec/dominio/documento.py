"""CPF/CNPJ para exibição (tela, Excel, KMZ).

A ANM publica o CNPJ só com dígitos e o CPF já mascarado (***456789**). O CNPJ ganha a pontuação
XX.XXX.XXX/XXXX-XX; todo o resto (CPF mascarado, "não informado", textos estranhos) fica como está.
"""
from __future__ import annotations

import re

_SEP = "; "  # separador de vários documentos na base
_CNPJ = re.compile(r"(\d{2})(\d{3})(\d{3})(\d{4})(\d{2})")


def _um(doc: str) -> str:
    m = _CNPJ.fullmatch(doc.strip())
    return "{}.{}.{}/{}-{}".format(*m.groups()) if m else doc


def formatar_documento(doc: str | None) -> str | None:
    """"12345678000199" -> "12.345.678/0001-99"; vários documentos separados por "; " um a um."""
    if not doc:
        return doc
    return _SEP.join(_um(d) for d in doc.split(_SEP))
