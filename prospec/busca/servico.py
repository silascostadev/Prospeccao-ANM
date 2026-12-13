"""Pesquisa na base ANM (anm.duckdb): filtros em SQL parametrizado, raio exato com shapely.

Todas as funções recebem a conexão (o app web abre uma por requisição, só leitura).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
import shapely
from shapely.geometry.base import BaseGeometry

from prospec.anm.colunas import normalizar_processo
from prospec.busca.filtros import Filtros, Obra
from prospec.busca.geo import bbox_graus, distancias_km, toca_raio
from prospec.dominio.validade import Selo
from prospec.substancias import expandir


@dataclass
class Linha:
    """Uma linha do resultado, nas colunas do spec §2."""
    processo: str
    fase: str | None
    selo: str
    vencimento: date | None
    vencimento_texto: str | None  # "14/10/2029", "Indeterminado" ou "—"
    dou_data: date | None         # data da publicação mais recente no D.O.U. (None = Não)
    substancias: str | None
    usos: str | None
    area_ha: float | None
    titular: str | None
    titular_doc: str | None
    arrendatario: str | None
    arrendatario_doc: str | None
    municipios: str | None
    uf: str | None
    distancia_km: float | None = None


_COLUNAS = ("processo", "fase", "selo", "vencimento", "vencimento_texto", "dou_data", "substancias", "usos",
            "area_ha", "titular", "titular_doc", "arrendatario", "arrendatario_doc", "municipios", "uf")

# Selo na data da consulta: a base pode ter dias; um "Válido" cuja data já passou é "Vencido".
_SELO_HOJE = (f"CASE WHEN selo = '{Selo.VALIDO.value}' AND vencimento < $hoje "
              f"THEN '{Selo.VENCIDO.value}' ELSE selo END")
# Texto livre com só dígitos e pontuação de documento/processo (ex.: 11.222.333/0001-44, 999.001/2010)
_SO_NUMERO = re.compile(r"[\d\s.\-/]+")
_SEP_DOCS = "; "  # separador de vários titulares/documentos na tabela processos


def _like_contendo(s: str) -> str:
    """Padrão LIKE '%s%' com %, _ e \\ literais (usar com ESCAPE '\\')."""
    return "%" + s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


# Termo e colunas passam pela MESMA normalização (a do DuckDB). Normalizar o termo em Python (NFKD)
# diverge do strip_accents em º, ª, ´ e NBSP, e "11º Batalhão" deixava de achar o próprio nome.
# strip_accents/lower não mexem em \, % e _, então o escape do LIKE continua valendo.
_NORMALIZAR = "lower(strip_accents({}))"


def _condicao_texto(texto: str, p: dict) -> str:
    """Processo, titular, arrendatário e os dois documentos; sem diferenciar maiúsculas e acentos."""
    p["txt"] = _like_contendo(texto)
    termo = _NORMALIZAR.format("$txt")
    campos = ("processo", "titular", "arrendatario", "titular_doc", "arrendatario_doc")
    partes = [_NORMALIZAR.format(f"coalesce({c}, '')") + f" LIKE {termo} ESCAPE '\\'" for c in campos]

    digitos = re.sub(r"\D", "", texto)
    if digitos and _SO_NUMERO.fullmatch(texto):
        # documentos e processo comparados só pelos dígitos (o usuário digita com pontos e barras)
        p["dig"] = _like_contendo(digitos)
        # CPF completo (11 dígitos): a ANM publica mascarado, ***456789** (4º ao 9º dígitos)
        p["mascara"] = f"***{digitos[3:9]}**" if len(digitos) == 11 else None
        docs = (f"string_split(coalesce(titular_doc, '') || '{_SEP_DOCS}' || coalesce(arrendatario_doc, ''), "
                f"'{_SEP_DOCS}')")
        partes.append(f"len(list_filter({docs}, lambda d: regexp_replace(d, '[^0-9]', '', 'g') LIKE $dig "
                      "OR d = $mascara)) > 0")
        partes.append("regexp_replace(processo, '[^0-9]', '', 'g') LIKE $dig")
        try:
            p["proc"] = normalizar_processo(texto)  # "001.341/1935" -> "1341/1935"
            partes.append("processo = $proc")
        except ValueError:
            pass
    return "(" + " OR ".join(partes) + ")"


def _sql_pesquisa(filtros: Filtros, obra: Obra | None, grupos: dict, hoje: date) -> tuple[str, dict]:
    p: dict = {"hoje": hoje}
    previo: list[str] = []  # sobre as colunas da tabela (antes do selo do dia)
    conds: list[str] = []   # sobre o selo do dia

    if obra is not None:
        p["minx"], p["miny"], p["maxx"], p["maxy"] = bbox_graus(obra.lat, obra.lon, obra.raio_km)
        previo.append("geom_wkb IS NOT NULL AND maxx >= $minx AND minx <= $maxx AND maxy >= $miny AND miny <= $maxy")
    if filtros.fases:
        p["fases"] = list(filtros.fases)
        previo.append("list_contains($fases, fase)")
    if filtros.area_min is not None:
        p["area_min"] = float(filtros.area_min)
        previo.append("area_ha >= $area_min")
    if filtros.area_max is not None:
        p["area_max"] = float(filtros.area_max)
        previo.append("area_ha <= $area_max")
    if filtros.dou == "com":
        previo.append("dou_data IS NOT NULL")
    elif filtros.dou == "sem":
        previo.append("dou_data IS NULL")
    if filtros.substancias:
        p["subs"] = sorted(expandir(filtros.substancias, grupos)) or [""]
        previo.append("processo IN (SELECT processo FROM proc_substancias WHERE list_contains($subs, substancia))")
    if filtros.usos:
        p["usos"] = list(filtros.usos)
        previo.append("processo IN (SELECT processo FROM proc_substancias WHERE list_contains($usos, uso))")
    if filtros.ufs:
        p["ufs"] = list(filtros.ufs)
        previo.append("(list_contains($ufs, uf) OR "
                      "processo IN (SELECT processo FROM proc_municipios WHERE list_contains($ufs, uf)))")
    if filtros.municipios:
        p["municipios"] = list(filtros.municipios)
        previo.append("processo IN (SELECT processo FROM proc_municipios WHERE list_contains($municipios, municipio))")
    if filtros.texto and filtros.texto.strip():
        previo.append(_condicao_texto(filtros.texto.strip(), p))

    if filtros.selos:
        p["selos"] = list(filtros.selos)
        conds.append("list_contains($selos, selo)")
    if filtros.vence_em_dias is not None:
        p["limite"] = hoje + timedelta(days=int(filtros.vence_em_dias))
        conds.append(f"selo = '{Selo.VALIDO.value}' AND vencimento BETWEEN $hoje AND $limite")

    colunas = ", ".join(_SELO_HOJE + " AS selo" if c == "selo" else c for c in _COLUNAS)
    if obra is not None:
        colunas += ", geom_wkb"
    onde_previo = " AND ".join(previo) or "TRUE"
    onde = " AND ".join(conds) or "TRUE"
    sql = (f"SELECT * FROM (SELECT {colunas} FROM processos WHERE {onde_previo}) WHERE {onde} "
           "ORDER BY TRY_CAST(split_part(processo, '/', 1) AS INTEGER), "
           "TRY_CAST(split_part(processo, '/', 2) AS INTEGER), processo")
    return sql, p


def _chave_processo(processo: str):
    numero, _, ano = processo.partition("/")
    try:
        return (0, int(numero), int(ano), processo)
    except ValueError:
        return (1, 0, 0, processo)


def pesquisar(con, filtros: Filtros, obra: Obra | None, grupos: dict, hoje: date) -> list[Linha]:
    """Processos que atendem a todos os filtros (e, com obra, que tocam o círculo do raio).

    Com obra: ordenados por distância e depois por processo, com `distancia_km` preenchida.
    Sem obra: ordenados por processo (número, depois ano), `distancia_km` = None.
    """
    sql, p = _sql_pesquisa(filtros, obra, grupos, hoje)
    linhas = con.execute(sql, p).fetchall()
    if obra is None:
        return [Linha(*r) for r in linhas]

    n = len(_COLUNAS)
    geoms = shapely.from_wkb(np.array([r[n] for r in linhas], dtype=object))
    dist = distancias_km(obra.lat, obra.lon, geoms)
    resultado = [Linha(*r[:n], distancia_km=float(d))
                 for r, d in zip(linhas, dist) if toca_raio(d, obra.raio_km)]
    resultado.sort(key=lambda l: (l.distancia_km, _chave_processo(l.processo)))
    return resultado


def situacao_hoje(con, processos: list[str], hoje: date) -> list[Linha]:
    """Linhas (com o selo na data `hoje`) dos processos pedidos que existem na base, sem filtro algum."""
    if not processos:
        return []
    colunas = ", ".join(_SELO_HOJE + " AS selo" if c == "selo" else c for c in _COLUNAS)
    linhas = con.execute(f"SELECT {colunas} FROM processos WHERE processo IN (SELECT unnest($ps))",
                         {"ps": list(processos), "hoje": hoje}).fetchall()
    return [Linha(*r) for r in linhas]


def geometrias(con, processos: list[str]) -> dict[str, BaseGeometry]:
    """Geometria (WGS84) de cada processo pedido que existe e tem área."""
    if not processos:
        return {}
    linhas = con.execute(
        "SELECT processo, geom_wkb FROM processos "
        "WHERE geom_wkb IS NOT NULL AND processo IN (SELECT unnest($ps))", {"ps": list(processos)}).fetchall()
    geoms = shapely.from_wkb(np.array([r[1] for r in linhas], dtype=object))
    return {r[0]: g for r, g in zip(linhas, geoms)}


def _dicts(cur) -> list[dict]:
    nomes = [d[0] for d in cur.description]
    return [dict(zip(nomes, r)) for r in cur.fetchall()]


def detalhes(con, processo: str) -> dict:
    """Títulos, eventos (com eh_dou), substâncias/usos, pessoas e municípios do processo.

    Títulos e eventos vêm do mais recente para o mais antigo. Levanta KeyError se o processo não existe.
    """
    if con.execute("SELECT 1 FROM processos WHERE processo = ?", [processo]).fetchone() is None:
        raise KeyError(processo)
    consultas = {
        "titulos": "SELECT numero, descricao, tipo, situacao, data_publicacao, vencimento, vencimento_texto "
                   "FROM titulos WHERE processo = ? ORDER BY data_publicacao DESC NULLS LAST, numero",
        "eventos": "SELECT data, descricao, eh_dou, texto_dou FROM eventos WHERE processo = ? "
                   "ORDER BY data DESC NULLS LAST, descricao",
        "substancias": "SELECT substancia, uso FROM proc_substancias WHERE processo = ? ORDER BY substancia, uso",
        "pessoas": "SELECT tipo, nome, documento FROM proc_pessoas WHERE processo = ? ORDER BY tipo, nome",
        "municipios": "SELECT municipio, uf FROM proc_municipios WHERE processo = ? ORDER BY municipio",
    }
    return {chave: _dicts(con.execute(sql, [processo])) for chave, sql in consultas.items()}
