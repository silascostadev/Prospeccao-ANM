"""Inspeção dos dados abertos reais da ANM (Tarefa 1 - descoberta).

Uso (PowerShell):
    C:\\ProspeccaoANM\\venv\\Scripts\\python.exe -I scripts\\inspecionar_anm.py C:\\ProspeccaoANM\\dados\\descoberta

A pasta indicada deve conter BRASIL.zip (SIGMINE) e microdados-scm.zip (SCM).
O script:
  1. extrai cada zip numa pasta nova e vazia (sigmine/, scm/) se ela ainda não existir;
  2. transcodifica os .txt do SCM (Windows-1252) para UTF-8 em scm_utf8/;
  3. lista arquivos, colunas, 5 linhas de exemplo e contagens de valores distintos;
  4. imprime as evidências usadas em docs/superpowers/specs/anm-dados-reais.md.

Os arquivos baixados são tratados como dados não confiáveis: nada deles é
executado, e nomes de pessoas e CPF/CNPJ são mascarados na saída.
"""
from __future__ import annotations

import os
import re
import sys
import warnings
import zipfile

import duckdb

HOJE = "2026-12-13"


# --------------------------------------------------------------------------- util
def titulo(txt: str) -> None:
    print()
    print("=" * 100)
    print(txt)
    print("=" * 100)


def mascarar_doc(v):
    if v is None:
        return None
    s = str(v)
    return f"<{len(s)} dígitos>" if s.isdigit() else f"<{len(s)} chars>"


def mascarar_nome(v):
    if v is None:
        return None
    return f"<nome {len(str(v))} chars>"


def extrair(zip_path: str, destino: str) -> None:
    if os.path.isdir(destino):
        return
    os.makedirs(destino)
    with zipfile.ZipFile(zip_path) as z:
        for n in z.namelist():
            if "/" in n or "\\" in n or ".." in n or ":" in n:
                raise ValueError(f"nome suspeito no zip: {n!r}")
        z.extractall(destino)


def _cp1252_fallback(err: UnicodeDecodeError):
    # bytes 0x81, 0x8D, 0x8F, 0x90, 0x9D não existem no cp1252: mantém como latin-1
    b = err.object[err.start:err.end]
    return "".join(chr(x) for x in b), err.end


import codecs  # noqa: E402

codecs.register_error("cp1252_latin1", _cp1252_fallback)


def transcodificar(origem: str, destino: str) -> None:
    if os.path.isdir(destino):
        return
    os.makedirs(destino)
    for f in sorted(os.listdir(origem)):
        if not f.lower().endswith(".txt"):
            continue
        with open(os.path.join(origem, f), "rb") as fi, open(
            os.path.join(destino, f), "w", encoding="utf-8", newline=""
        ) as fo:
            while True:
                bloco = fi.read(16 * 1024 * 1024)
                if not bloco:
                    break
                fo.write(bloco.decode("cp1252", errors="cp1252_latin1"))


class Base:
    def __init__(self, scm_utf8: str):
        self.dir = scm_utf8.replace("\\", "/")
        self.con = duckdb.connect()
        for f in sorted(os.listdir(scm_utf8)):
            nome = f[:-4]
            self.con.sql(
                f"create view {nome} as select * from read_csv('{self.dir}/{f}', "
                "delim=';', header=true, quote='', escape='', all_varchar=true, "
                "strict_mode=true, null_padding=false)"
            )

    def q(self, sql: str, limite: int | None = None, mascarar: dict | None = None):
        r = self.con.sql(sql)
        cols = r.columns
        linhas = r.fetchall()
        if limite is not None:
            linhas = linhas[:limite]
        for row in linhas:
            d = dict(zip(cols, row))
            if mascarar:
                for c, fn in mascarar.items():
                    if c in d:
                        d[c] = fn(d[c])
            print("  ", d)
        return linhas

    def um(self, sql: str):
        return self.con.sql(sql).fetchall()[0]


MASC_PESSOA = {"NRCPFCNPJ": mascarar_doc, "NMPessoa": mascarar_nome}
RE_DS = r"^\d{3}\.\d{3}/\d{4}$"


# --------------------------------------------------------------------------- seções
def secao_zips(pasta: str) -> None:
    titulo("1. Conteúdo dos zips")
    for z in ("BRASIL.zip", "microdados-scm.zip"):
        p = os.path.join(pasta, z)
        print(f"{z}: {os.path.getsize(p)} bytes")
        with zipfile.ZipFile(p) as zf:
            for i in zf.infolist():
                print(f"   {i.filename:40s} {i.file_size:>12d}  {i.date_time}")


def secao_codificacao(scm: str) -> None:
    titulo("2. Codificação / delimitador / fim de linha (arquivos brutos do SCM)")
    for f in sorted(os.listdir(scm)):
        with open(os.path.join(scm, f), "rb") as fh:
            cab = fh.readline()
            amostra = fh.read(4 * 1024 * 1024)
        bom = cab.startswith(b"\xef\xbb\xbf")
        crlf = cab.endswith(b"\r\n")
        try:
            (cab + amostra).decode("utf-8")
            utf8 = "decodifica como UTF-8"
        except UnicodeDecodeError:
            utf8 = "NÃO é UTF-8"
        c1 = sorted({hex(x) for x in amostra if 0x80 <= x <= 0x9F})
        print(f"   {f:35s} BOM={bom} CRLF={crlf} {utf8}; bytes C1 (amostra 4MB)={c1}")


def secao_tabelas(b: Base) -> None:
    titulo("3. Tabelas do SCM: colunas, linhas e 5 exemplos")
    for (nome,) in b.con.sql("select view_name from duckdb_views() where not internal order by 1").fetchall():
        cols = [c[0] for c in b.con.sql(f"describe {nome}").fetchall()]
        n = b.um(f"select count(*) from {nome}")[0]
        print(f"\n-- {nome}: {n} linhas; colunas = {cols}")
        masc = dict(MASC_PESSOA)
        if nome == "ProcessoEvento":
            masc.update({"OBEvento": lambda v: v if v is None else v[:80],
                         "DSPublicacaoDOU": lambda v: v if v is None else v[:80]})
        b.q(f"select * from {nome} limit 5", mascarar=masc)


def secao_dominios(b: Base) -> None:
    titulo("4. Valores distintos com contagem (todas as linhas / só BTAtivo='S')")
    print("\n-- Processo.BTAtivo")
    b.q("select BTAtivo, count(*) n from Processo group by 1 order by 2 desc")

    print("\n-- Situação do título (ProcessoTitulo.IDSituacaoDocumentoLegal -> SituacaoDocumentoLegal)")
    b.q("""
        select t.IDSituacaoDocumentoLegal id, s.DSSituacaoDocumentoLegal ds, count(*) n,
               count(*) filter (where p.BTAtivo='S') n_ativos,
               count(t.DTVencimento) com_venc,
               count(*) filter (where t.DTVencimento >= '%s') venc_futuro
        from ProcessoTitulo t
        left join SituacaoDocumentoLegal s using (IDSituacaoDocumentoLegal)
        left join Processo p using (DSProcesso)
        group by all order by n desc""" % HOJE)

    print("\n-- TipoRelacao (ProcessoPessoa.IDTipoRelacao -> TipoRelacao)")
    b.q("""
        select pp.IDTipoRelacao id, r.DSTipoRelacao ds, count(*) n,
               count(*) filter (where pp.DTFimVigencia is null) sem_fim_vigencia,
               count(*) filter (where p.BTAtivo='S') n_ativos
        from ProcessoPessoa pp left join TipoRelacao r using (IDTipoRelacao)
        left join Processo p using (DSProcesso)
        group by all order by n desc""")

    print("\n-- FaseProcesso (Processo.IDFaseProcesso -> FaseProcesso)")
    b.q("""
        select p.IDFaseProcesso id, f.DSFaseProcesso ds, count(*) n,
               count(*) filter (where p.BTAtivo='S') n_ativos
        from Processo p left join FaseProcesso f using (IDFaseProcesso)
        group by all order by n desc""")

    print("\n-- TipoUsoSubstancia (ProcessoSubstancia.IDTipoUsoSubstancia -> TipoUsoSubstancia)")
    b.q("""
        select s.IDTipoUsoSubstancia id, u.DSTipoUsoSubstancia ds, count(*) n
        from ProcessoSubstancia s left join TipoUsoSubstancia u using (IDTipoUsoSubstancia)
        group by all order by n desc""")

    print("\n-- TipoDocumentoLegal dos títulos")
    b.q("""
        select t.IDTipoDocumentoLegal id, d.DSTipoDocumentoLegal ds, count(*) n,
               count(t.DTVencimento) com_venc
        from ProcessoTitulo t left join TipoDocumentoLegal d using (IDTipoDocumentoLegal)
        group by all order by n desc""")

    print("\n-- DocumentoLegal dos títulos (top 40)")
    b.q("""
        select t.IDDocumentoLegal id, d.DSDocumentoLegal ds, count(*) n, count(t.DTVencimento) com_venc
        from ProcessoTitulo t left join DocumentoLegal d using (IDDocumentoLegal)
        group by all order by n desc limit 40""")


def secao_titulos(b: Base) -> None:
    titulo("5. Títulos: formatos de data e 'Indeterminado'")
    for col in ("DTPublicacao", "DTVencimento"):
        print(f"\n-- ProcessoTitulo.{col}: formatos")
        b.q(f"""
            select case when {col} is null then '<vazio>'
                        when regexp_full_match({col}, '\\d{{4}}-\\d{{2}}-\\d{{2}}') then 'aaaa-mm-dd'
                        when regexp_full_match({col}, '\\d{{4}}-\\d{{2}}-\\d{{2}} \\d{{2}}:\\d{{2}}:\\d{{2}}') then 'aaaa-mm-dd hh:mm:ss'
                        else 'OUTRO: ' || {col} end fmt, count(*) n
            from ProcessoTitulo group by 1 order by 2 desc limit 30""")
        b.q(f"select min({col}) mn, max({col}) mx from ProcessoTitulo")
    print("\n-- qualquer valor contendo 'indetermin' em qualquer coluna de ProcessoTitulo")
    b.q("""select count(*) n from ProcessoTitulo
           where lower(concat_ws('|', NRTitulo, DTPublicacao, DTVencimento)) like '%indetermin%'""")
    print("\n-- 'indetermin' em DocumentoLegal / TipoDocumentoLegal / SituacaoDocumentoLegal")
    b.q("select 'DocumentoLegal' t, * from DocumentoLegal where lower(DSDocumentoLegal) like '%indetermin%'")
    print("\n-- títulos por processo (distribuição)")
    b.q("select k, count(*) processos from (select DSProcesso, count(*) k from ProcessoTitulo group by 1) group by 1 order by 1 limit 10")
    print("\n-- vencimento por tipo de documento legal e situação (só BTAtivo='S')")
    b.q("""
        select d.DSTipoDocumentoLegal tipo, s.DSSituacaoDocumentoLegal sit, count(*) n,
               count(t.DTVencimento) com_venc,
               count(*) filter (where t.DTVencimento >= '%s') venc_futuro
        from ProcessoTitulo t join Processo p using (DSProcesso)
        left join TipoDocumentoLegal d using (IDTipoDocumentoLegal)
        left join SituacaoDocumentoLegal s using (IDSituacaoDocumentoLegal)
        where p.BTAtivo='S' group by all order by tipo, n desc""" % HOJE)


def secao_dou(b: Base) -> None:
    titulo("6. Publicação no D.O.U. nos eventos")
    print("\n-- ProcessoEvento: preenchimento de DSPublicacaoDOU e formato de DTEvento")
    b.q("""select count(*) n, count(DSPublicacaoDOU) com_dou, count(OBEvento) com_ob,
                  count(*) filter (where regexp_full_match(DTEvento, '\\d{4}-\\d{2}-\\d{2}')) dt_iso,
                  min(DTEvento) mn, max(DTEvento) mx
           from ProcessoEvento""")
    print("\n-- Evento.DSEvento terminando em ' PUBL' (ou contendo PUBL) x DSPublicacaoDOU preenchido")
    b.q("""
        select (e.DSEvento like '%PUBL') termina_publ, (e.DSEvento like '%PUBL%') contem_publ,
               (pe.DSPublicacaoDOU is not null) tem_dou, count(*) n, count(distinct pe.IDEvento) eventos
        from ProcessoEvento pe left join Evento e using (IDEvento)
        group by all order by all""")
    print("\n-- eventos sem descrição em Evento (IDEvento órfão)")
    b.q("select count(*) n from ProcessoEvento pe anti join Evento e using (IDEvento)")
    print("\n-- primeiras 25 palavras-chave do início de DSPublicacaoDOU")
    b.q("""select regexp_extract(DSPublicacaoDOU, '^\\S+(\\s+\\S+)?') ini, count(*) n
           from ProcessoEvento where DSPublicacaoDOU is not null group by 1 order by 2 desc limit 25""")
    print("\n-- 10 exemplos de eventos com DSPublicacaoDOU (texto cortado em 120)")
    b.q("""select pe.DTEvento, pe.IDEvento, e.DSEvento, left(pe.OBEvento,120) ob, left(pe.DSPublicacaoDOU,120) dou
           from ProcessoEvento pe left join Evento e using (IDEvento)
           where DSPublicacaoDOU is not null using sample 10 rows (reservoir, 42)""")
    print("\n-- top 25 eventos com DSPublicacaoDOU preenchido")
    b.q("""select pe.IDEvento, e.DSEvento, count(*) n from ProcessoEvento pe left join Evento e using (IDEvento)
           where DSPublicacaoDOU is not null group by all order by n desc limit 25""")
    print("\n-- top 25 eventos terminando em PUBL SEM DSPublicacaoDOU")
    b.q("""select pe.IDEvento, e.DSEvento, count(*) n, min(DTEvento) mn, max(DTEvento) mx
           from ProcessoEvento pe left join Evento e using (IDEvento)
           where DSPublicacaoDOU is null and e.DSEvento like '%PUBL' group by all order by n desc limit 25""")
    print("\n-- top 25 eventos NÃO terminando em PUBL mas COM DSPublicacaoDOU")
    b.q("""select pe.IDEvento, e.DSEvento, count(*) n
           from ProcessoEvento pe left join Evento e using (IDEvento)
           where DSPublicacaoDOU is not null and coalesce(e.DSEvento,'') not like '%PUBL' group by all order by n desc limit 25""")
    print("\n-- DSPublicacaoDOU por ano do evento")
    b.q("""select left(DTEvento,4) ano, count(*) n, count(DSPublicacaoDOU) com_dou,
                  count(*) filter (where e.DSEvento like '%PUBL') ev_publ
           from ProcessoEvento pe left join Evento e using (IDEvento) where DTEvento >= '2000'
           group by 1 order by 1""")
    print("\n-- OBEvento: início mais comum quando há DSPublicacaoDOU")
    b.q("""select regexp_extract(OBEvento, '^\\S+(\\s+\\S+)?') ini, count(*) n
           from ProcessoEvento where DSPublicacaoDOU is not null group by 1 order by 2 desc limit 10""")


def secao_processo(b: Base, sig) -> None:
    titulo("7. Formato do número do processo e chaves de ligação")
    for t in ("Processo", "ProcessoTitulo", "ProcessoEvento", "ProcessoPessoa", "ProcessoSubstancia",
              "ProcessoMunicipio"):
        b.q(f"""select '{t}' tabela, count(*) n,
                       count(*) filter (where regexp_full_match(DSProcesso, '\\d{{3}}\\.\\d{{3}}/\\d{{4}}')) ok
                from {t}""")
    print("\n-- exemplos fora do padrão em Processo")
    b.q("select DSProcesso from Processo where not regexp_full_match(DSProcesso, '\\d{3}\\.\\d{3}/\\d{4}') limit 10")
    print("\n-- Processo: DSProcesso único? DSProcesso = NRProcesso/NRAnoProcesso com zeros à esquerda?")
    b.q("""select count(*) n, count(distinct DSProcesso) distintos,
                  count(*) filter (where replace(DSProcesso,'.','') = lpad(NRProcesso,6,'0') || '/' || NRAnoProcesso) bate
           from Processo""")
    print("\n-- Processo: formatos de DTProtocolo, DTPrioridade e QTAreaHA")
    b.q("""select count(*) filter (where regexp_full_match(DTProtocolo, '\\d{4}-\\d{2}-\\d{2} \\d{2}:\\d{2}:\\d{2}')) prot_iso,
                  count(DTProtocolo) prot_n,
                  count(*) filter (where regexp_full_match(QTAreaHA, '-?\\d+,\\d+')) area_virgula,
                  count(*) filter (where QTAreaHA like '%.%') area_com_ponto, count(QTAreaHA) area_n
           from Processo""")

    if sig is not None:
        b.con.register("sig", sig)
        print("\n-- SIGMINE x SCM: ligação por DSProcesso (SIGMINE.DSProcesso = SCM.DSProcesso)")
        b.q("""select count(distinct s.DSProcesso) sig_proc,
                      count(distinct s.DSProcesso) filter (where p.DSProcesso is not null) com_scm,
                      count(distinct s.DSProcesso) filter (where p.BTAtivo='S') ativo_s,
                      count(distinct s.DSProcesso) filter (where p.BTAtivo='N') ativo_n
               from sig s left join Processo p using (DSProcesso)""")
        print("\n-- SIGMINE.PROCESSO = DSProcesso sem ponto e sem zeros à esquerda?")
        b.q("""select count(*) n, count(*) filter (where
                   cast(cast(split_part(replace(DSProcesso,'.',''),'/',1) as int) as varchar) || '/' || split_part(DSProcesso,'/',2) = PROCESSO) bate
               from sig""")
        print("\n-- FASE do SIGMINE x FaseProcesso do SCM (top 25)")
        b.q("""select s.FASE, f.DSFaseProcesso, count(*) n from sig s join Processo p using (DSProcesso)
               left join FaseProcesso f using (IDFaseProcesso) group by all order by n desc limit 25""")
        print("\n-- processos com BTAtivo='S' que não estão no SIGMINE")
        b.q("""select count(*) n from Processo p where BTAtivo='S'
               and not exists (select 1 from sig s where s.DSProcesso = p.DSProcesso)""")
        print("\n-- AREA_HA (SIGMINE) x QTAreaHA (SCM), processos de 1 polígono")
        b.q("""with u as (select DSProcesso, sum(AREA_HA) a, count(*) k from sig group by 1)
               select count(*) n, count(*) filter (where abs(u.a - cast(replace(p.QTAreaHA, ',', '.') as double)) <= 0.01) iguais
               from u join Processo p using (DSProcesso) where k=1""")


def secao_pessoas(b: Base) -> None:
    titulo("8. Pessoas: CPF/CNPJ e tipo de pessoa")
    b.q("""select TPPessoa, count(*) n, count(NRCPFCNPJ) com_doc,
                  count(*) filter (where length(NRCPFCNPJ)=11) len11,
                  count(*) filter (where length(NRCPFCNPJ)=14) len14,
                  count(*) filter (where NRCPFCNPJ is not null and not regexp_full_match(NRCPFCNPJ,'\\d+')) nao_digito,
                  count(*) filter (where NRCPFCNPJ like '%*%') com_asterisco
           from Pessoa group by 1 order by 2 desc""")
    print("\n-- comprimentos de NRCPFCNPJ")
    b.q("select length(NRCPFCNPJ) len, count(*) n from Pessoa group by 1 order by 2 desc limit 10")
    print("\n-- formato mascarado (dígitos->9, letras->A) top 10")
    b.q("""select regexp_replace(regexp_replace(NRCPFCNPJ,'[0-9]','9','g'),'[A-Za-z]','A','g') fmt, count(*) n
           from Pessoa group by 1 order by 2 desc limit 10""")
    print("\n-- IDPessoa único? e órfãos em ProcessoPessoa")
    b.q("select count(*) n, count(distinct IDPessoa) d from Pessoa")
    b.q("select count(*) orfaos from ProcessoPessoa pp anti join Pessoa p using (IDPessoa)")
    print("\n-- titulares (IDTipoRelacao=1) vigentes por processo ativo")
    b.q("""select k, count(*) processos from (
             select pp.DSProcesso, count(*) k from ProcessoPessoa pp join Processo p using (DSProcesso)
             where p.BTAtivo='S' and pp.IDTipoRelacao='1' and pp.DTFimVigencia is null group by 1)
           group by 1 order by 1 limit 10""")
    b.q("""select count(*) ativos_sem_titular_vigente from Processo p where BTAtivo='S' and not exists (
             select 1 from ProcessoPessoa pp where pp.DSProcesso=p.DSProcesso and pp.IDTipoRelacao='1' and pp.DTFimVigencia is null)""")
    print("\n-- arrendatários (IDTipoRelacao=2): vigência")
    b.q("""select count(*) n, count(DTFimVigencia) com_fim, count(DTPrazoArrendamento) com_prazo,
                  count(*) filter (where DTFimVigencia is null) vigentes
           from ProcessoPessoa where IDTipoRelacao='2'""")
    print("\n-- formatos de datas em ProcessoPessoa")
    b.q("""select count(DTInicioVigencia) ini, count(*) filter (where regexp_full_match(DTInicioVigencia,'\\d{4}-\\d{2}-\\d{2}')) ini_iso,
                  count(DTFimVigencia) fim, count(*) filter (where regexp_full_match(DTFimVigencia,'\\d{4}-\\d{2}-\\d{2}')) fim_iso,
                  count(DTPrazoArrendamento) prazo, count(*) filter (where regexp_full_match(DTPrazoArrendamento,'\\d{4}-\\d{2}-\\d{2}')) prazo_iso
           from ProcessoPessoa""")


RE_GRUPOS = {
    "Areia": "areia",
    "Brita": "granito|gnaisse|basalto|brita|diab[aá]sio|calc[aá]rio|quartzito|migmatito|gabro|"
             "dolomito|riolito|sienito|charnoquito|anfibolito|diorito|milonito|xisto|rocha|pedra|"
             "andesito|tonalito|granodiorito|monzonito|metabasalto|serpentinito|filito|ardósia|ardosia",
    "Cascalho/Saibro": "cascalho|saibro|seixo|piçarra|picarra|laterita|pedregulho",
}


def secao_substancias(b: Base, sig) -> None:
    titulo("9. Substâncias por grupo (ProcessoSubstancia vigentes de processos ativos; SIGMINE.SUBS)")
    print("\n-- ProcessoSubstancia: formatos de data e vigência")
    b.q("""select count(*) n, count(DTFimVigencia) com_fim, count(IDMotivoEncerramentoSubstancia) com_motivo
           from ProcessoSubstancia""")
    print("\n-- IDSubstancia órfão")
    b.q("select count(*) n from ProcessoSubstancia ps anti join Substancia s using (IDSubstancia)")
    for g, rx in RE_GRUPOS.items():
        print(f"\n-- grupo {g}: regex /{rx}/ em Substancia.NMSubstancia")
        b.q(f"""select s.IDSubstancia, s.NMSubstancia,
                       count(ps.DSProcesso) filter (where p.BTAtivo='S' and ps.DTFimVigencia is null) proc_ativos,
                       count(ps.DSProcesso) total
                from Substancia s left join ProcessoSubstancia ps using (IDSubstancia)
                left join Processo p using (DSProcesso)
                where regexp_matches(lower(s.NMSubstancia), '{rx}')
                group by all order by proc_ativos desc""")
        if sig is not None:
            print(f"   SIGMINE.SUBS do grupo {g}:")
            b.q(f"""select SUBS, count(distinct DSProcesso) processos from sig
                    where regexp_matches(lower(SUBS), '{rx}') group by 1 order by 2 desc""")
    if sig is not None:
        print("\n-- SIGMINE.SUBS existe em Substancia.NMSubstancia?")
        b.q("""select count(distinct SUBS) subs, count(distinct SUBS) filter (where s.NMSubstancia is not null) achados
               from sig left join Substancia s on s.NMSubstancia = sig.SUBS""")
        b.q("""select distinct SUBS from sig left join Substancia s on s.NMSubstancia = sig.SUBS
               where s.NMSubstancia is null limit 20""")


def secao_sigmine(shp: str):
    titulo("10. SIGMINE (BRASIL.shp)")
    import pyogrio

    warnings.simplefilter("ignore")
    info = pyogrio.read_info(shp)
    for k in ("crs", "encoding", "geometry_type", "features", "total_bounds"):
        print(f"   {k}: {info.get(k)}")
    print("   campos:", list(zip(info["fields"], [str(x) for x in info["dtypes"]])))
    with open(shp[:-4] + ".prj", encoding="ascii") as fh:
        print("   .prj:", fh.read())
    with open(shp[:-4] + ".cpg", encoding="ascii") as fh:
        print("   .cpg:", fh.read())
    df = pyogrio.read_dataframe(shp, read_geometry=False)
    ex = df.head(5).copy()
    ex["NOME"] = ex["NOME"].map(mascarar_nome)
    print(ex.to_string())
    for c in ("FASE", "USO", "UF"):
        print(f"\n-- {c}")
        print(df[c].value_counts(dropna=False).to_string())
    print("\n-- ULT_EVENTO: formato '<id> - <descrição> EM dd/mm/aaaa'?",
          int(df.ULT_EVENTO.str.fullmatch(r"\d+ - .* EM \d{2}/\d{2}/\d{4}").sum()), "de", len(df))
    print("-- DSProcesso no padrão 999.999/9999:", int(df.DSProcesso.str.fullmatch(r"\d{3}\.\d{3}/\d{4}").sum()))
    print("-- PROCESSO no padrão 9+/9999:", int(df.PROCESSO.str.fullmatch(r"\d{1,6}/\d{4}").sum()))
    print("-- linhas:", len(df), " processos distintos:", df.DSProcesso.nunique())
    g = df.groupby("DSProcesso")
    for c in ("AREA_HA", "FASE", "ULT_EVENTO", "NOME", "SUBS", "USO", "UF"):
        print(f"   processos com mais de um valor de {c}: {int((g[c].nunique() > 1).sum())}")
    geo = pyogrio.read_dataframe(shp, columns=["DSProcesso"])
    print("-- tipos de geometria:", geo.geometry.geom_type.value_counts().to_dict())
    print("-- geometrias inválidas:", int((~geo.geometry.is_valid).sum()), " vazias:", int(geo.geometry.is_empty.sum()))
    print("-- tem Z:", bool(geo.geometry.has_z.any()))
    return df[["DSProcesso", "PROCESSO", "AREA_HA", "FASE", "SUBS", "USO", "UF"]]


def main(pasta: str) -> None:
    sig_dir = os.path.join(pasta, "sigmine")
    scm_dir = os.path.join(pasta, "scm")
    utf_dir = os.path.join(pasta, "scm_utf8")
    extrair(os.path.join(pasta, "BRASIL.zip"), sig_dir)
    extrair(os.path.join(pasta, "microdados-scm.zip"), scm_dir)
    transcodificar(scm_dir, utf_dir)
    secoes = set(sys.argv[2:]) or {str(i) for i in range(1, 11)}
    if "1" in secoes:
        secao_zips(pasta)
    if "2" in secoes:
        secao_codificacao(scm_dir)
    sig = secao_sigmine(os.path.join(sig_dir, "BRASIL.shp")) if secoes & {"7", "9", "10"} else None
    b = Base(utf_dir)
    if "3" in secoes:
        secao_tabelas(b)
    if "4" in secoes:
        secao_dominios(b)
    if "5" in secoes:
        secao_titulos(b)
    if "6" in secoes:
        secao_dou(b)
    if "7" in secoes:
        secao_processo(b, sig)
    if "8" in secoes:
        secao_pessoas(b)
    if "9" in secoes:
        secao_substancias(b, sig)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    import pandas as pd

    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 30)
    main(sys.argv[1])
