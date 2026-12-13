"""Grupos de substâncias: nomes reais da ANM (Substancia.NMSubstancia) agrupados por uso.

Os grupos casam por nome, não por ID, porque o mesmo nome aparece com IDs diferentes.
"""

PREFIXO_GRUPO = "grupo:"

GRUPOS_PADRAO: dict[str, list[str]] = {
    "Areia": [
        "AREIA",
        "AREIA DE FUNDIÇÃO",
        "AREIA QUARTZOSA",
        "AREIA INDUSTRIAL",
        "AREIA P/ VIDRO",
        "AREIA COMUM",
        "AREIA ALUVIONAR",
        "AREIA LAVADA",
        "AREIA IN NATURA",
        "AREIA FLUVIAL",
        "AREIA P/ FILTROS",
        "AREIA P/ JATEAMENTO",
        "AREIA P/ PERFURAÇÃO",
        "AREIA DE BARRANCO",
        "AREIA SILICOSA",
        "AREIA FINA",
    ],
    "Brita": [
        "GRANITO",
        "BASALTO",
        "GNAISSE",
        "DIABÁSIO",
        "MIGMATITO",
        "GABRO",
        "CHARNOQUITO",
        "DIORITO",
        "GRANODIORITO",
        "GRANITO P/ BRITA",
        "BASALTO P/ BRITA",
        "DIABÁSIO P/ BRITA",
        "GNAISSE P/ BRITA",
        "MIGMATITO P/ BRITA",
        "CALCÁRIO P/ BRITA",
        "DIORITO P/ BRITA",
        "GRANODIORITO P/ BRITA",
        "MONZONITO P/ BRITA",
        "SIENITO P/ BRITA",
        "BRITA DE GRANITO",
        "GRANITO GNÁISSICO",
        "CALCÁRIO",
        "QUARTZITO",
        "SIENITO",
    ],
    "Cascalho/Saibro": [
        "CASCALHO",
        "SAIBRO",
        "LATERITA",
        "SEIXOS",
        "SEIXOS ROLADOS",
        "PEDREGULHO",
        "CASCALHO SILICOSO",
    ],
}


def expandir(selecao: list[str], grupos: dict[str, list[str]]) -> set[str]:
    """Converte a seleção em nomes: "grupo:X" vira os nomes do grupo X; o resto é nome exato."""
    nomes: set[str] = set()
    for item in selecao:
        if item.startswith(PREFIXO_GRUPO):
            nomes.update(grupos.get(item[len(PREFIXO_GRUPO):], []))
        else:
            nomes.add(item)
    return nomes


def nomes_sem_grupo(todos: set[str], grupos: dict[str, list[str]]) -> set[str]:
    """Nomes de `todos` que não pertencem a nenhum grupo."""
    agrupados: set[str] = set()
    for nomes in grupos.values():
        agrupados.update(nomes)
    return set(todos) - agrupados
