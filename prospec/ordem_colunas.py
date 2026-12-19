"""Ordem das colunas da tabela e do Excel (as mesmas chaves de ordenação da API).

A tela usa a mesma regra em static/js/estado.js.
"""
from collections.abc import Sequence

CHAVES_PADRAO = ("processo", "fase", "selo", "vencimento", "dou_data", "substancias", "usos", "area_ha",
                 "titular", "titular_doc", "arrendatario", "municipios", "uf", "distancia_km")


def normalizar_colunas(colunas: list[str] | None, padrao: Sequence[str] = CHAVES_PADRAO) -> list[str]:
    """Todas as chaves de `padrao`, uma vez cada, na ordem de `colunas`.

    Chaves desconhecidas e repetidas são descartadas; a que falta entra logo depois da que a precede
    em `padrao` (assim uma coluna nova não some nem vai parar no fim).
    """
    ordem = list(dict.fromkeys(c for c in colunas or () if c in padrao))
    if not ordem:
        return list(padrao)
    for i, chave in enumerate(padrao):
        if chave not in ordem:
            ordem.insert(ordem.index(padrao[i - 1]) + 1 if i else 0, chave)
    return ordem
