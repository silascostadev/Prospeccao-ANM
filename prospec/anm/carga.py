"""Carga da base: BRASIL.zip (SIGMINE) + microdados-scm.zip (SCM) -> anm.duckdb.

Universo: só os processos do SIGMINE (ativos). Do SCM entram apenas as linhas desses processos,
filtradas enquanto o arquivo é lido (o SCM tem ~975 mil processos e ~9,7 milhões de eventos).

Os .txt do SCM são cp1252 com bytes indefinidos: cada arquivo é transcodificado em blocos com
`colunas.decodificar_scm` para um CSV UTF-8 temporário, que o DuckDB lê. Tudo é montado numa pasta
temporária ao lado de `destino`; o arquivo final só aparece em `destino` (os.replace) se a carga
inteira der certo.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import zipfile
from dataclasses import dataclass, field
from datetime import date
from itertools import groupby
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pyogrio
import shapely

from prospec.anm import colunas as C
from prospec.dominio.dou import Evento, eh_publicacao_dou
from prospec.dominio.validade import Titulo, classificar
from prospec.substancias import GRUPOS_PADRAO, nomes_sem_grupo


class FormatoANMError(Exception):
    """Os arquivos da ANM não têm o formato esperado (arquivo/coluna ausente, data ilegível...)."""


@dataclass
class RelatorioCarga:
    n_processos: int
    avisos: list[str] = field(default_factory=list)
    # situação de título fora de colunas.SITUACOES_* -> nº de processos com algum título nela
    situacoes_desconhecidas: dict[str, int] = field(default_factory=dict)


# Colunas do SIGMINE que a carga usa (NOME, ID, ULT_EVENTO... não são necessárias).
SIG_COLUNAS_USADAS = (C.COL_SIG_DSPROCESSO, C.COL_SIG_AREA_HA, C.COL_SIG_FASE, C.COL_SIG_SUBS,
                      C.COL_SIG_USO, C.COL_SIG_UF, C.COL_SIG_NOME)
NAO_INFORMADO = "não informado"
# Proteção contra base "esvaziada" por mudança de formato: acima desta fração de processos do
# SIGMINE sem dados no SCM, a carga falha. Só vale com pelo menos MIN_PROCESSOS_REGRA_SEM_SCM processos.
MAX_FRACAO_SEM_SCM = 0.05
MIN_PROCESSOS_REGRA_SEM_SCM = 100
_BLOCO = 16 * 1024 * 1024  # bytes lidos por vez dos .txt do SCM
_SEP = "; "

# arquivo do SCM -> nome da tabela de trabalho
_TABELAS_SCM = {
    C.SCM_ARQ_PROCESSO: "t_processo",
    C.SCM_ARQ_TITULO: "t_titulo",
    C.SCM_ARQ_EVENTO: "t_evento",
    C.SCM_ARQ_PESSOA: "t_pp",
    C.SCM_ARQ_SUBSTANCIA: "t_ps",
    C.SCM_ARQ_MUNICIPIO: "t_pm",
    C.SCM_ARQ_CAD_PESSOA: "d_pessoa",
    C.SCM_ARQ_CAD_EVENTO: "d_evento",
    C.SCM_ARQ_CAD_SUBSTANCIA: "d_substancia",
    C.SCM_ARQ_CAD_MUNICIPIO: "d_municipio",
    C.SCM_ARQ_SITUACAO: "d_situacao",
    C.SCM_ARQ_TIPO_DOCUMENTO_LEGAL: "d_tipo_doc",
    C.SCM_ARQ_DOCUMENTO_LEGAL: "d_doc",
    C.SCM_ARQ_FASE: "d_fase",
    C.SCM_ARQ_TIPO_RELACAO: "d_relacao",
    C.SCM_ARQ_TIPO_USO: "d_uso",
}
# arquivos Processo*: só as linhas dos processos do SIGMINE
_FILTRADOS = {C.SCM_ARQ_PROCESSO, C.SCM_ARQ_TITULO, C.SCM_ARQ_EVENTO, C.SCM_ARQ_PESSOA,
              C.SCM_ARQ_SUBSTANCIA, C.SCM_ARQ_MUNICIPIO}
_COL_EH_DOU = "eh_dou"  # coluna acrescentada ao CSV de eventos


def construir_base(sigmine_zip: Path, scm_zip: Path, destino: Path, hoje: date) -> RelatorioCarga:
    sigmine_zip, scm_zip, destino = Path(sigmine_zip), Path(scm_zip), Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=f".{destino.name}.carga-", dir=destino.parent))
    try:
        shp = _validar(sigmine_zip, scm_zip, tmp)
        saida = tmp / "anm.duckdb"
        relatorio = _montar(shp, scm_zip, tmp, saida, hoje)
        os.replace(saida, destino)
        return relatorio
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# =============================================================================
# Validação (antes de carregar qualquer coisa)
# =============================================================================
def _abrir_zip(caminho: Path) -> zipfile.ZipFile:
    try:
        return zipfile.ZipFile(caminho)
    except FileNotFoundError:
        raise FormatoANMError(f"arquivo não encontrado: {caminho}") from None
    except zipfile.BadZipFile as e:
        raise FormatoANMError(f"zip inválido ({caminho.name}): {e}") from None


def _cabecalho(z: zipfile.ZipFile, nome: str) -> list[str]:
    with z.open(nome) as f:
        linha = f.readline()
    return C.decodificar_scm(linha).rstrip("\r\n").split(C.SCM_DELIMITADOR)


def _validar(sigmine_zip: Path, scm_zip: Path, tmp: Path) -> Path:
    """Confere arquivos e colunas dos dois zips; extrai o shapefile para `tmp`. Devolve o .shp."""
    problemas: list[str] = []
    with _abrir_zip(sigmine_zip) as z:
        nomes = set(z.namelist())
        faltando = [a for a in C.SIG_ARQUIVOS_OBRIGATORIOS if a not in nomes]
        if faltando:
            problemas.append(f"{sigmine_zip.name}: faltam os arquivos {', '.join(faltando)}")
        else:
            pasta = tmp / "sigmine"
            pasta.mkdir()
            for nome in C.SIG_ARQUIVOS_OBRIGATORIOS:
                with z.open(nome) as orig, open(pasta / nome, "wb") as dest:
                    shutil.copyfileobj(orig, dest, _BLOCO)
            shp = pasta / C.SIG_ARQ_SHP
            try:
                campos = set(pyogrio.read_info(shp)["fields"])
            except Exception as e:  # shapefile corrompido
                raise FormatoANMError(f"{sigmine_zip.name}: não foi possível ler {C.SIG_ARQ_SHP}: {e}") from e
            faltando = [c for c in SIG_COLUNAS_USADAS if c not in campos]
            if faltando:
                problemas.append(f"{sigmine_zip.name}/{C.SIG_ARQ_SHP}: faltam as colunas {', '.join(faltando)}")

    with _abrir_zip(scm_zip) as z:
        nomes = set(z.namelist())
        for arquivo, obrigatorias in C.SCM_COLUNAS_OBRIGATORIAS.items():
            if arquivo not in nomes:
                problemas.append(f"{scm_zip.name}: falta o arquivo {arquivo}")
                continue
            cab = _cabecalho(z, arquivo)
            faltando = [c for c in obrigatorias if c not in cab]
            if faltando:
                problemas.append(f"{scm_zip.name}/{arquivo}: faltam as colunas {', '.join(faltando)}")

    if problemas:
        raise FormatoANMError("formato dos arquivos da ANM mudou: " + "; ".join(problemas))
    return shp


# =============================================================================
# SIGMINE
# =============================================================================
def _poligonal(g):
    """Só as partes poligonais (make_valid pode devolver GeometryCollection com linhas)."""
    if g is None or g.geom_type in ("Polygon", "MultiPolygon"):
        return g
    partes = [p for p in shapely.get_parts(g) if p.geom_type in ("Polygon", "MultiPolygon")]
    return shapely.union_all(partes) if partes else shapely.Polygon()


def _sem_dado(v):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return None
    v = str(v).strip()
    return None if not v or v == C.SIG_VALOR_NAO_CADASTRADO else v


def _ler_sigmine(shp: Path, avisos: list[str]) -> pd.DataFrame:
    gdf = pyogrio.read_dataframe(shp, columns=list(SIG_COLUNAS_USADAS))
    if gdf.crs is None:
        raise FormatoANMError(f"{C.SIG_ARQ_SHP}: sem sistema de coordenadas (.prj)")
    if gdf.crs.to_epsg() != 4326:
        gdf = gdf.to_crs(4326)

    geoms = shapely.force_2d(gdf.geometry.values)
    invalidas = ~shapely.is_valid(geoms)
    if invalidas.any():
        geoms[invalidas] = [_poligonal(g) for g in shapely.make_valid(geoms[invalidas])]

    ds = gdf[C.COL_SIG_DSPROCESSO].astype(str).str.strip().to_numpy()
    canonico = {}
    for v in pd.unique(ds):
        try:
            canonico[v] = C.normalizar_processo(v)
        except ValueError as e:
            raise FormatoANMError(f"{C.SIG_ARQ_SHP}/{C.COL_SIG_DSPROCESSO}: {e}") from None

    # um registro por processo: área somada, atributos do primeiro polígono, polígonos unidos
    atributos = pd.DataFrame({
        "ds": ds,
        "area_ha": pd.to_numeric(gdf[C.COL_SIG_AREA_HA], errors="coerce").to_numpy(),
        "fase_sig": gdf[C.COL_SIG_FASE].to_numpy(),
        "subs_sig": gdf[C.COL_SIG_SUBS].to_numpy(),
        "uso_sig": gdf[C.COL_SIG_USO].to_numpy(),
        "uf_sig": gdf[C.COL_SIG_UF].to_numpy(),
        "nome_sig": gdf[C.COL_SIG_NOME].to_numpy(),
    })
    grupos = atributos.groupby("ds", sort=True)
    df = grupos.agg(area_ha=("area_ha", "sum"), fase_sig=("fase_sig", "first"), subs_sig=("subs_sig", "first"),
                    uso_sig=("uso_sig", "first"), uf_sig=("uf_sig", "first"),
                    nome_sig=("nome_sig", "first")).reset_index()
    df["area_ha"] = df["area_ha"].round(2)
    for coluna in ("fase_sig", "subs_sig", "uso_sig", "uf_sig", "nome_sig"):
        df[coluna] = df[coluna].map(_sem_dado)
    df.insert(1, "processo", df["ds"].map(canonico))
    if df["processo"].duplicated().any():
        raise FormatoANMError(f"{C.SIG_ARQ_SHP}: números de processo que colidem após normalizar")

    indices = grupos.indices
    geo = np.empty(len(df), dtype=object)
    for k, valor in enumerate(df["ds"]):
        idx = indices[valor]
        g = _poligonal(geoms[idx[0]] if len(idx) == 1 else shapely.union_all(geoms[idx]))
        geo[k] = None if g is None or g.is_empty else g
    n_vazias = int(pd.isna(geo).sum())
    if n_vazias:
        avisos.append(f"{n_vazias} processo(s) do SIGMINE sem geometria válida")
    caixas = shapely.bounds(geo)
    df["geom_wkb"] = [None if g is None else shapely.to_wkb(g) for g in geo]
    df["minx"], df["miny"], df["maxx"], df["maxy"] = caixas.T
    return df


# =============================================================================
# SCM
# =============================================================================
def _linhas(z: zipfile.ZipFile, nome: str):
    """Linhas decodificadas (sem fim de linha) de um .txt do SCM, lidas em blocos."""
    resto = ""
    with z.open(nome) as f:
        while bloco := f.read(_BLOCO):
            texto = resto + C.decodificar_scm(bloco)
            partes = texto.split("\n")
            resto = partes.pop()
            for p in partes:
                yield p.rstrip("\r")
    if resto.rstrip("\r"):
        yield resto.rstrip("\r")


def _descricoes_eventos(z: zipfile.ZipFile) -> dict[str, str]:
    it = _linhas(z, C.SCM_ARQ_CAD_EVENTO)
    cab = next(it).split(C.SCM_DELIMITADOR)
    i_id, i_ds = cab.index(C.COL_EVENTO_ID), cab.index(C.COL_EVENTO_DESCRICAO)
    descr = {}
    for linha in it:
        campos = linha.split(C.SCM_DELIMITADOR)
        if len(campos) == len(cab):
            descr[campos[i_id].strip()] = campos[i_ds]
    return descr


def _transcodificar(z: zipfile.ZipFile, nome: str, destino: Path, ds_sigmine: set[str] | None,
                    descr_eventos: dict[str, str] | None = None) -> None:
    """Copia `nome` para `destino` em UTF-8; com `ds_sigmine`, só as linhas desses processos.

    Para ProcessoEvento (descr_eventos dado), acrescenta a coluna eh_dou (regra de dominio.dou).
    """
    it = _linhas(z, nome)
    cab_txt = next(it)
    cab = cab_txt.split(C.SCM_DELIMITADOR)
    i_ds = cab.index(C.COL_DSPROCESSO) if ds_sigmine is not None else None
    if descr_eventos is not None:
        i_ev, i_pub = cab.index(C.COL_EVENTO_ID), cab.index(C.COL_EVENTO_PUBLICACAO_DOU)
        cab_txt += C.SCM_DELIMITADOR + _COL_EH_DOU
    sep = C.SCM_DELIMITADOR
    with open(destino, "w", encoding="utf-8", newline="\n") as out:
        out.write(cab_txt + "\n")
        for linha in it:
            if i_ds is not None:
                if linha.split(sep, i_ds + 1)[i_ds].strip() not in ds_sigmine:
                    continue
            if descr_eventos is not None:
                campos = linha.split(sep)
                if len(campos) == len(cab):
                    id_ev = campos[i_ev].strip()
                    ev = Evento(None, descr_eventos.get(id_ev, ""), id_ev, campos[i_pub])
                    linha += sep + ("true" if eh_publicacao_dou(ev) else "false")
            out.write(linha + "\n")


def _carregar_scm(con, scm_zip: Path, tmp: Path, ds_sigmine: set[str]) -> None:
    with _abrir_zip(scm_zip) as z:
        descr = _descricoes_eventos(z)
        for arquivo, tabela in _TABELAS_SCM.items():
            csv = tmp / f"{tabela}.csv"
            _transcodificar(z, arquivo, csv, ds_sigmine if arquivo in _FILTRADOS else None,
                            descr if arquivo == C.SCM_ARQ_EVENTO else None)
            try:
                con.execute(
                    f"CREATE TABLE {tabela} AS SELECT * FROM read_csv(?, delim=?, quote=?, escape=?, "
                    "header=true, all_varchar=true, auto_detect=true)",
                    [str(csv), C.SCM_DELIMITADOR, C.SCM_ASPAS, C.SCM_ESCAPE])
            except duckdb.Error as e:
                raise FormatoANMError(f"{scm_zip.name}/{arquivo}: não foi possível ler: {e}") from e
            csv.unlink()


# =============================================================================
# Montagem
# =============================================================================
def _sql_texto(s: str) -> str:
    return s.replace("'", "''")


def _data(coluna: str, fmt: str = C.SCM_FORMATO_DATA) -> str:
    return f"CAST(try_strptime(nullif(trim({coluna}), ''), '{fmt}') AS DATE)"


def _ilegiveis(con, tabela: str, coluna: str) -> tuple[int, list[str]]:
    sql = (f"SELECT {coluna} FROM {tabela} WHERE nullif(trim({coluna}), '') IS NOT NULL "
           f"AND {_data(coluna)} IS NULL")
    n = con.execute(f"SELECT count(*) FROM ({sql})").fetchone()[0]
    exemplos = [r[0] for r in con.execute(sql + " LIMIT 3").fetchall()] if n else []
    return n, exemplos


def _vigente(inicio: str, fim: str) -> str:
    """Relação/substância em vigor ($hoje): início vazio ou <= hoje E fim vazio ou >= hoje.

    Data ilegível (não vazia) não conta como vigente; vira aviso em _montar.
    """
    return (f"((nullif(trim({inicio}), '') IS NULL OR {_data(inicio)} <= $hoje) AND "
            f"(nullif(trim({fim}), '') IS NULL OR {_data(fim)} >= $hoje))")


def _montar(shp: Path, scm_zip: Path, tmp: Path, saida: Path, hoje: date) -> RelatorioCarga:
    avisos: list[str] = []
    sig = _ler_sigmine(shp, avisos)

    con = duckdb.connect(str(tmp / "trabalho.duckdb"))
    try:
        con.execute(f"SET temp_directory = '{_sql_texto((tmp / 'spill').as_posix())}'")
        con.execute("SET memory_limit = '4GB'")
        con.execute("SET preserve_insertion_order = false")
        con.register("sig_df", sig)
        con.execute("CREATE TABLE sig AS SELECT * FROM sig_df")
        con.unregister("sig_df")
        ds_sigmine = set(sig["ds"])
        del sig

        _carregar_scm(con, scm_zip, tmp, ds_sigmine)

        n, ex = _ilegiveis(con, "t_titulo", C.COL_TITULO_DATA_PUBLICACAO)
        if n:
            raise FormatoANMError(
                f"{C.SCM_ARQ_TITULO}/{C.COL_TITULO_DATA_PUBLICACAO}: {n} data(s) ilegível(is), ex.: {ex}")
        for tabela, arquivo, coluna in (
            ("t_evento", C.SCM_ARQ_EVENTO, C.COL_EVENTO_DATA),
            ("t_pp", C.SCM_ARQ_PESSOA, C.COL_PP_INICIO_VIGENCIA),
            ("t_pp", C.SCM_ARQ_PESSOA, C.COL_PP_FIM_VIGENCIA),
            ("t_ps", C.SCM_ARQ_SUBSTANCIA, C.COL_PS_INICIO_VIGENCIA),
            ("t_ps", C.SCM_ARQ_SUBSTANCIA, C.COL_PS_FIM_VIGENCIA),
        ):
            n, ex = _ilegiveis(con, tabela, coluna)
            if n:
                avisos.append(f"{arquivo}/{coluna}: {n} data(s) ilegível(is) (não vigente), ex.: {ex}")

        _tabelas_trabalho(con, hoje)
        n_sem_scm = _conferir_conteudo(con)
        if n_sem_scm:
            avisos.insert(0, f"{n_sem_scm} processo(s) do SIGMINE sem dados no Cadastro Mineiro (SCM): "
                             "selo Sem título, titular do SIGMINE")
        _titular_do_sigmine(con)
        desconhecidas = _selos(con, hoje, avisos)

        con.execute(f"ATTACH '{_sql_texto(saida.as_posix())}' AS saida")
        _tabelas_finais(con, hoje)
        n_processos = con.execute("SELECT count(*) FROM saida.processos").fetchone()[0]
        con.execute("DETACH saida")
    finally:
        con.close()
    return RelatorioCarga(n_processos=n_processos, avisos=avisos, situacoes_desconhecidas=desconhecidas)


def _conferir_conteudo(con) -> int:
    """Falha se a base sairia "esvaziada" por mudança de formato. Devolve nº de processos sem SCM."""
    problemas = []
    relacoes = {r[0] for r in con.execute(f"SELECT {C.COL_TIPO_RELACAO_DESCRICAO} FROM d_relacao").fetchall()}
    for papel, descricoes in (("titular", C.TIPO_RELACAO_TITULAR), ("arrendatário", C.TIPO_RELACAO_ARRENDATARIO)):
        if not descricoes & relacoes:
            problemas.append(f"{C.SCM_ARQ_TIPO_RELACAO}: não há a relação de {papel} "
                             f"({', '.join(sorted(descricoes))})")
    n_titulares = con.execute("SELECT count(*) FROM w_pessoas WHERE list_contains(?, tipo)",
                              [sorted(C.TIPO_RELACAO_TITULAR)]).fetchone()[0]
    if n_titulares == 0:
        problemas.append(f"{C.SCM_ARQ_PESSOA}: nenhuma relação de titular em vigor")
    if con.execute("SELECT count(*) FROM w_eventos WHERE eh_dou").fetchone()[0] == 0:
        problemas.append(f"{C.SCM_ARQ_EVENTO}: nenhum evento de publicação no D.O.U.")
    n_sig, n_sem_scm = con.execute(
        "SELECT count(*), count(*) FILTER (ds NOT IN (SELECT DSProcesso FROM t_processo)) FROM sig").fetchone()
    if n_sig >= MIN_PROCESSOS_REGRA_SEM_SCM and n_sem_scm > MAX_FRACAO_SEM_SCM * n_sig:
        problemas.append(f"{n_sem_scm} de {n_sig} processos do SIGMINE sem dados no Cadastro Mineiro "
                         f"(limite {MAX_FRACAO_SEM_SCM:.0%})")
    if problemas:
        raise FormatoANMError("dados da ANM incompletos: " + "; ".join(problemas))
    return n_sem_scm


def _titular_do_sigmine(con) -> None:
    """Processo sem dados no SCM: titular = NOME do SIGMINE, documento "não informado"."""
    con.execute(f"""
        INSERT INTO w_pessoas
        SELECT processo, ?, nome_sig, '{NAO_INFORMADO}' FROM sig
        WHERE nome_sig IS NOT NULL AND ds NOT IN (SELECT {C.COL_DSPROCESSO} FROM t_processo)
    """, [sorted(C.TIPO_RELACAO_TITULAR)[0]])


def _tabelas_trabalho(con, hoje: date) -> None:
    p = {"hoje": hoje}
    con.execute(f"""
        CREATE TABLE w_titulos AS
        SELECT s.processo,
               t.{C.COL_TITULO_NUMERO} AS numero,
               dl.{C.COL_DOCUMENTO_LEGAL_DESCRICAO} AS descricao,
               td.{C.COL_TIPO_DOCUMENTO_LEGAL_DESCRICAO} AS tipo,
               coalesce(nullif(trim(st.{C.COL_SITUACAO_DESCRICAO}), ''),
                        '(sem descrição: {C.COL_TITULO_SITUACAO} ' || coalesce(t.{C.COL_TITULO_SITUACAO}, 'vazio') || ')'
               ) AS situacao,
               {_data('t.' + C.COL_TITULO_DATA_PUBLICACAO)} AS data_publicacao,
               {_data('t.' + C.COL_TITULO_VENCIMENTO)} AS vencimento,
               t.{C.COL_TITULO_VENCIMENTO} AS vencimento_raw
        FROM t_titulo t
        JOIN sig s ON s.ds = t.{C.COL_DSPROCESSO}
        LEFT JOIN d_doc dl ON dl.{C.COL_DOCUMENTO_LEGAL_ID} = t.{C.COL_TITULO_DOCUMENTO_ID}
        LEFT JOIN d_tipo_doc td ON td.{C.COL_TIPO_DOCUMENTO_LEGAL_ID} = t.{C.COL_TITULO_TIPO_ID}
        LEFT JOIN d_situacao st ON st.{C.COL_SITUACAO_ID} = t.{C.COL_TITULO_SITUACAO}
    """)
    con.execute(f"""
        CREATE TABLE w_eventos AS
        SELECT s.processo,
               {_data('e.' + C.COL_EVENTO_DATA)} AS data,
               coalesce(de.{C.COL_EVENTO_DESCRICAO}, '(evento ' || e.{C.COL_EVENTO_ID} || ')') AS descricao,
               CAST(e.{_COL_EH_DOU} AS BOOLEAN) AS eh_dou,
               e.{C.COL_EVENTO_PUBLICACAO_DOU} AS texto_dou
        FROM t_evento e
        JOIN sig s ON s.ds = e.{C.COL_DSPROCESSO}
        LEFT JOIN d_evento de ON de.{C.COL_EVENTO_ID} = e.{C.COL_EVENTO_ID}
    """)
    con.execute(f"""
        CREATE TABLE w_pessoas AS
        SELECT DISTINCT s.processo,
               coalesce(nullif(trim(r.{C.COL_TIPO_RELACAO_DESCRICAO}), ''),
                        '(sem descrição: {C.COL_PP_TIPO_RELACAO} ' || coalesce(pp.{C.COL_PP_TIPO_RELACAO}, 'vazio') || ')'
               ) AS tipo,
               coalesce(nullif(trim(pe.{C.COL_PESSOA_NOME}), ''), '{NAO_INFORMADO}') AS nome,
               coalesce(nullif(trim(pe.{C.COL_PESSOA_DOC}), ''), '{NAO_INFORMADO}') AS documento
        FROM t_pp pp
        JOIN sig s ON s.ds = pp.{C.COL_DSPROCESSO}
        LEFT JOIN d_pessoa pe ON pe.{C.COL_PESSOA_ID} = pp.{C.COL_PP_PESSOA_ID}
        LEFT JOIN d_relacao r ON r.{C.COL_TIPO_RELACAO_ID} = pp.{C.COL_PP_TIPO_RELACAO}
        WHERE {_vigente('pp.' + C.COL_PP_INICIO_VIGENCIA, 'pp.' + C.COL_PP_FIM_VIGENCIA)}
    """, p)
    con.execute(f"""
        CREATE TABLE w_substancias AS
        SELECT DISTINCT s.processo, su.{C.COL_SUBSTANCIA_NOME} AS substancia, u.{C.COL_USO_DESCRICAO} AS uso
        FROM t_ps ps
        JOIN sig s ON s.ds = ps.{C.COL_DSPROCESSO}
        JOIN d_substancia su ON su.{C.COL_SUBSTANCIA_ID} = ps.{C.COL_PS_SUBSTANCIA_ID}
        LEFT JOIN d_uso u ON u.{C.COL_USO_ID} = ps.{C.COL_PS_USO_ID}
        WHERE {_vigente('ps.' + C.COL_PS_INICIO_VIGENCIA, 'ps.' + C.COL_PS_FIM_VIGENCIA)}
    """, p)
    # sem substância vigente no SCM: usa a do SIGMINE (uma só)
    con.execute("""
        INSERT INTO w_substancias
        SELECT processo, subs_sig, uso_sig FROM sig
        WHERE subs_sig IS NOT NULL AND processo NOT IN (SELECT processo FROM w_substancias)
    """)
    con.execute(f"""
        CREATE TABLE w_municipios AS
        SELECT DISTINCT s.processo, m.{C.COL_MUNICIPIO_NOME} AS municipio, m.{C.COL_MUNICIPIO_UF} AS uf
        FROM t_pm pm
        JOIN sig s ON s.ds = pm.{C.COL_DSPROCESSO}
        JOIN d_municipio m ON m.{C.COL_MUNICIPIO_ID} = pm.{C.COL_PM_MUNICIPIO_ID}
    """)


def _selos(con, hoje: date, avisos: list[str]) -> dict[str, int]:
    """Selo de cada processo com `classificar`, a partir das situações (descrições) dos títulos.

    Cada aviso de `classificar` entra uma vez em `avisos`, com o nº de processos em que apareceu.
    Devolve {situação desconhecida: nº de processos com algum título nela}.
    """
    linhas = con.execute("""
        SELECT s.processo, t.situacao, t.data_publicacao, t.vencimento_raw
        FROM sig s LEFT JOIN w_titulos t USING (processo)
        ORDER BY s.processo
    """).fetchall()
    conhecidas = C.SITUACOES_EM_VIGOR | C.SITUACOES_FORA_VIGOR
    contagem: dict[str, int] = {}
    desconhecidas: dict[str, int] = {}
    resultado = []
    for processo, grupo in groupby(linhas, key=lambda r: r[0]):
        titulos = [Titulo(situacao, pub, venc) for _, situacao, pub, venc in grupo if situacao is not None]
        r = classificar(titulos, hoje)
        for a in dict.fromkeys(r.avisos):
            contagem[a] = contagem.get(a, 0) + 1
        for situacao in {t.situacao for t in titulos if t.situacao not in conhecidas}:
            desconhecidas[situacao] = desconhecidas.get(situacao, 0) + 1
        resultado.append((processo, r.selo.value,
                          r.vencimento.isoformat() if r.vencimento else None, r.vencimento_texto))
    vistos = set(avisos)
    for a, n in contagem.items():
        if a not in vistos:
            avisos.append(f"{a} ({n} processo{'' if n == 1 else 's'})")
    df = pd.DataFrame(resultado, columns=["processo", "selo", "vencimento", "vencimento_texto"])
    con.register("selos_df", df)
    con.execute("CREATE TABLE w_selos AS SELECT processo, selo, CAST(vencimento AS DATE) AS vencimento, "
                "vencimento_texto FROM selos_df")
    con.unregister("selos_df")
    return dict(sorted(desconhecidas.items(), key=lambda par: (-par[1], par[0])))


def _juntar(coluna: str) -> str:
    return f"array_to_string(list_sort(list_distinct(list({coluna}))), '{_SEP}')"


def _tabelas_finais(con, hoje: date) -> None:
    p = {"hoje": hoje, "titular": sorted(C.TIPO_RELACAO_TITULAR),
         "arrendatario": sorted(C.TIPO_RELACAO_ARRENDATARIO)}
    con.execute("""
        CREATE TABLE saida.processos (
            processo VARCHAR PRIMARY KEY, fase VARCHAR, area_ha DOUBLE, uf VARCHAR, municipios VARCHAR,
            substancias VARCHAR, usos VARCHAR, titular VARCHAR, titular_doc VARCHAR, arrendatario VARCHAR,
            arrendatario_doc VARCHAR, selo VARCHAR NOT NULL, vencimento DATE, vencimento_texto VARCHAR,
            dou_data DATE, geom_wkb BLOB, minx DOUBLE, miny DOUBLE, maxx DOUBLE, maxy DOUBLE)
    """)
    # nomes e documentos na mesma ordem (nome, documento), separados por "; "
    pessoas = """
        SELECT processo,
               string_agg(nome, '; ' ORDER BY nome, documento) AS nomes,
               string_agg(documento, '; ' ORDER BY nome, documento) AS docs
        FROM w_pessoas WHERE list_contains(${papel}, tipo) GROUP BY processo
    """
    con.execute(f"""
        INSERT INTO saida.processos
        WITH ti AS ({pessoas.format(papel='titular')}),
             ar AS ({pessoas.format(papel='arrendatario')}),
             su AS (SELECT processo, {_juntar('substancia')} AS substancias, {_juntar('uso')} AS usos
                    FROM w_substancias GROUP BY processo),
             mu AS (SELECT processo, {_juntar('municipio')} AS municipios, {_juntar('uf')} AS ufs
                    FROM w_municipios GROUP BY processo),
             dou AS (SELECT processo, max(data) AS dou_data FROM w_eventos
                     WHERE eh_dou AND data <= $hoje GROUP BY processo)
        SELECT s.processo,
               coalesce(nullif(trim(f.{C.COL_FASE_DESCRICAO}), ''), fs.{C.COL_FASE_DESCRICAO}, s.fase_sig),
               s.area_ha,
               coalesce(s.uf_sig, nullif(mu.ufs, '')),
               nullif(mu.municipios, ''),
               nullif(su.substancias, ''), nullif(su.usos, ''),
               ti.nomes, ti.docs, ar.nomes, ar.docs,
               se.selo, se.vencimento, se.vencimento_texto,
               dou.dou_data,
               s.geom_wkb, s.minx, s.miny, s.maxx, s.maxy
        FROM sig s
        JOIN w_selos se USING (processo)
        LEFT JOIN t_processo pr ON pr.{C.COL_DSPROCESSO} = s.ds
        LEFT JOIN d_fase f ON f.{C.COL_FASE_ID} = pr.{C.COL_PROCESSO_FASE_ID}
        -- fase do SIGMINE (MAIÚSCULAS) escrita como no domínio do SCM, quando existe lá
        LEFT JOIN (SELECT upper(trim({C.COL_FASE_DESCRICAO})) AS chave, any_value(trim({C.COL_FASE_DESCRICAO}))
                          AS {C.COL_FASE_DESCRICAO}
                   FROM d_fase WHERE nullif(trim({C.COL_FASE_DESCRICAO}), '') IS NOT NULL GROUP BY 1
                  ) fs ON fs.chave = upper(s.fase_sig)
        LEFT JOIN ti USING (processo) LEFT JOIN ar USING (processo)
        LEFT JOIN su USING (processo) LEFT JOIN mu USING (processo) LEFT JOIN dou USING (processo)
        ORDER BY s.processo
    """, p)
    con.execute("""
        CREATE TABLE saida.titulos AS
        SELECT processo, numero, descricao, tipo, situacao, data_publicacao, vencimento,
               CASE WHEN vencimento IS NOT NULL THEN strftime(vencimento, '%d/%m/%Y')
                    WHEN nullif(trim(vencimento_raw), '') IS NULL THEN '—'
                    WHEN lower(trim(vencimento_raw)) IN ('indeterminado', 'indeterminada') THEN 'Indeterminado'
                    ELSE vencimento_raw END AS vencimento_texto
        FROM w_titulos ORDER BY processo, data_publicacao, numero
    """)
    con.execute("CREATE TABLE saida.eventos AS SELECT processo, data, descricao, eh_dou, texto_dou "
                "FROM w_eventos ORDER BY processo, data")
    con.execute("CREATE TABLE saida.proc_substancias AS SELECT processo, substancia, uso "
                "FROM w_substancias ORDER BY processo, substancia, uso")
    con.execute("CREATE TABLE saida.proc_pessoas AS SELECT processo, tipo, nome, documento "
                "FROM w_pessoas ORDER BY processo, tipo, nome")
    con.execute("CREATE TABLE saida.proc_municipios AS SELECT processo, municipio, uf "
                "FROM w_municipios ORDER BY processo, municipio")

    nomes = {r[0] for r in con.execute("SELECT DISTINCT substancia FROM w_substancias").fetchall()}
    sem_grupo = sorted(nomes_sem_grupo(nomes, GRUPOS_PADRAO))
    con.execute("CREATE TABLE saida.meta (chave VARCHAR PRIMARY KEY, valor VARCHAR)")
    con.executemany("INSERT INTO saida.meta VALUES (?, ?)", [
        ("data_base", hoje.isoformat()),
        ("substancias_sem_grupo", json.dumps(sem_grupo, ensure_ascii=False)),
    ])
