import json
from datetime import date

import duckdb
import pytest
import shapely

from prospec.anm.carga import FormatoANMError, RelatorioCarga, construir_base

HOJE = date(2026, 12, 13)


@pytest.fixture
def base(zips_exemplo, tmp_path):
    sig, scm = zips_exemplo()
    destino = tmp_path / "anm.duckdb"
    rel = construir_base(sig, scm, destino, HOJE)
    con = duckdb.connect(str(destino), read_only=True)
    yield con, rel
    con.close()


def _linha(con, processo):
    cur = con.execute("SELECT * FROM processos WHERE processo = ?", [processo])
    nomes = [d[0] for d in cur.description]
    linha = cur.fetchone()
    assert linha is not None, processo
    return dict(zip(nomes, linha))


def test_carga_um_registro_por_processo(base):
    con, rel = base
    assert isinstance(rel, RelatorioCarga)
    assert rel.n_processos == 5
    processos = [r[0] for r in con.execute("SELECT processo FROM processos ORDER BY processo").fetchall()]
    assert processos == ["999001/2010", "999002/2019", "999003/2015", "999004/2020", "999005/2018"]
    p1 = _linha(con, "999001/2010")
    assert p1["area_ha"] == pytest.approx(210.75)
    geom = shapely.from_wkb(p1["geom_wkb"])
    assert geom.geom_type == "MultiPolygon" and len(geom.geoms) == 2
    assert not shapely.has_z(geom)
    assert (p1["minx"], p1["miny"], p1["maxx"], p1["maxy"]) == pytest.approx((-44.0, -20.0, -43.97, -19.99))


def test_geometria_invalida_reparada(base):
    con, _ = base
    geom = shapely.from_wkb(_linha(con, "999003/2015")["geom_wkb"])
    assert geom.is_valid and geom.area > 0 and geom.geom_type in ("Polygon", "MultiPolygon")


def test_carga_campos_derivados(base):
    con, _ = base
    p1 = _linha(con, "999001/2010")
    assert p1["fase"] == "Licenciamento"
    assert p1["selo"] == "Válido"
    assert p1["vencimento"] == date(2029, 10, 14)
    assert p1["vencimento_texto"] == "14/10/2029"
    assert p1["dou_data"] == date(2016, 3, 8)  # evento PUBL de 2027 ignorado
    assert p1["titular"] == "MINERADORA EXEMPLO LTDA"
    assert p1["titular_doc"] == "12345678000199"  # titular encerrado (ANTIGO TITULAR) não entra
    assert p1["arrendatario"] == "FULANO DE TAL"
    assert p1["arrendatario_doc"] == "***456789**"  # CPF mascarado pela ANM, como veio
    assert p1["uf"] == "MG"
    assert p1["municipios"] == "BELO HORIZONTE"
    assert p1["substancias"] == "AREIA"  # GRANITO só começa em 2027
    assert p1["usos"] == "Construção civil"

    p2 = _linha(con, "999002/2019")
    assert (p2["fase"], p2["selo"], p2["vencimento_texto"]) == ("Autorização de Pesquisa", "Vencido", "01/10/2023")
    assert p2["dou_data"] == date(2019, 9, 23)  # só pela regra \bPUBL\b
    # relações que só começam em 2027 ainda não estão em vigor
    assert (p2["titular"], p2["titular_doc"]) == ("FULANO DE TAL", "***456789**")
    assert p2["arrendatario"] is None and p2["arrendatario_doc"] is None

    p3 = _linha(con, "999003/2015")
    assert (p3["fase"], p3["selo"], p3["vencimento"], p3["vencimento_texto"]) == (
        "Concessão de Lavra", "Sem vencimento", None, "—")
    assert p3["dou_data"] is None
    assert p3["substancias"] == "AREIA; GRANITO"  # SAIBRO encerrada não entra
    assert p3["usos"] == "Brita; Construção civil"
    assert p3["municipios"] == "BELO HORIZONTE; CONTAGEM"

    p5 = _linha(con, "999005/2018")
    assert (p5["selo"], p5["vencimento"]) == ("Válido", date(2027, 2, 1))
    assert p5["dou_data"] == date(2025, 3, 10)  # só pelo texto DSPublicacaoDOU
    assert p5["titular"] == "AREAL DOIS IRMAOS LTDA; ZÉ DA SILVA\x81"
    assert p5["titular_doc"] == "98765432000155; ***111222**"
    assert p5["arrendatario"] == "BRITAS ARRENDA LTDA"  # fim de vigência futuro = vigente
    assert p5["arrendatario_doc"] == "11222333000144"
    assert p5["uf"] == "MG"  # SIGMINE sem UF: vem do município do SCM


def test_sem_cpf_vira_nao_informado(base):
    con, _ = base
    p3 = _linha(con, "999003/2015")
    assert p3["titular"] == "PEDREIRA SEM DOCUMENTO LTDA"
    assert p3["titular_doc"] == "não informado"


def test_processo_sem_scm_vira_sem_titulo(base):
    con, rel = base
    p4 = _linha(con, "999004/2020")
    assert p4["selo"] == "Sem título"
    assert p4["vencimento"] is None and p4["vencimento_texto"] == "—"
    assert p4["fase"] == "Requerimento de Pesquisa"  # do SIGMINE, escrita como no domínio do SCM
    assert p4["substancias"] == "AREIA" and p4["usos"] == "Construção civil"  # do SIGMINE
    assert (p4["titular"], p4["titular_doc"]) == ("SICRANO MINERACAO", "não informado")  # NOME do SIGMINE
    assert p4["arrendatario"] is None
    assert any("1 processo" in a and "Cadastro Mineiro" in a for a in rel.avisos)


def test_situacao_desconhecida_aviso_uma_vez(base):
    _, rel = base
    avisos = [a for a in rel.avisos if "Situação Nova de Teste" in a]
    assert len(avisos) == 1
    assert "1 processo" in avisos[0]  # quantos processos têm a situação


def test_situacoes_desconhecidas_com_numero_de_processos(base):
    _, rel = base
    assert rel.situacoes_desconhecidas == {"Situação Nova de Teste": 1}


def test_tabelas_de_detalhe(base):
    con, _ = base
    titulos = con.execute(
        "SELECT numero, descricao, tipo, situacao, data_publicacao, vencimento_texto FROM titulos "
        "WHERE processo = '999002/2019' ORDER BY data_publicacao").fetchall()
    assert titulos == [
        ("99002", "APU2 AUT PESQ/ALVARÁ DE PESQUISA 02 ANOS PUBL", "Alvará de Pesquisa", "Outorgado",
         date(2020, 9, 23), "23/09/2022"),
        ("99002", "VENCIMENTO ALVARÁ ALTERADO RESOLUÇÃO 76/2021 - COVID", "Alvará de Pesquisa",
         "Prorrogado - Covid 19", date(2021, 10, 1), "01/10/2023"),
    ]
    eventos = con.execute(
        "SELECT data, descricao, eh_dou FROM eventos WHERE processo = '999002/2019' ORDER BY data").fetchall()
    assert eventos == [
        (date(2019, 2, 1), "REQ LICEN/REQUERIMENTO LICENCIAMENTO PROTOC", False),
        (date(2019, 3, 8), "REQ PESQ/DOCUMENTO DIVERSO PROTOC", False),
        (date(2019, 9, 23), "AUT PESQ/ALVARÁ DE PESQUISA 03 ANOS PUBL", True),
    ]
    assert con.execute("SELECT substancia, uso FROM proc_substancias WHERE processo = '999002/2019'").fetchall() == [
        ("GNAISSE", "Brita")]
    pessoas = con.execute(
        "SELECT tipo, nome, documento FROM proc_pessoas WHERE processo = '999001/2010' ORDER BY nome").fetchall()
    assert pessoas == [
        ("Responsável Técnico", "BELTRANO GEOLOGO", "***987654**"),
        ("Arrendatário", "FULANO DE TAL", "***456789**"),
        ("Titular\\Requerente", "MINERADORA EXEMPLO LTDA", "12345678000199"),
    ]
    assert con.execute(
        "SELECT municipio, uf FROM proc_municipios WHERE processo = '999003/2015' ORDER BY municipio").fetchall() == [
        ("BELO HORIZONTE", "MG"), ("CONTAGEM", "MG")]


def test_so_processos_do_sigmine(base):
    con, _ = base
    for tabela in ("titulos", "eventos", "proc_substancias", "proc_pessoas", "proc_municipios"):
        n = con.execute(f"SELECT count(*) FROM {tabela} WHERE processo = '999009/2000'").fetchone()[0]
        assert n == 0, tabela


def test_meta(base):
    con, _ = base
    meta = dict(con.execute("SELECT chave, valor FROM meta").fetchall())
    assert meta["data_base"] == "2026-12-13"
    assert json.loads(meta["substancias_sem_grupo"]) == []  # AREIA, GNAISSE, GRANITO estão em grupos


def test_coluna_faltando_levanta_formato_error(zips_exemplo, tmp_path):
    sig, scm = zips_exemplo(sem_coluna=("ProcessoTitulo.txt", "DTVencimento"))
    destino = tmp_path / "anm.duckdb"
    with pytest.raises(FormatoANMError, match="DTVencimento"):
        construir_base(sig, scm, destino, HOJE)
    assert not destino.exists()


def test_coluna_sigmine_faltando(zips_exemplo, tmp_path):
    sig, scm = zips_exemplo(sem_coluna=("BRASIL.shp", "AREA_HA"))
    with pytest.raises(FormatoANMError, match="AREA_HA"):
        construir_base(sig, scm, tmp_path / "anm.duckdb", HOJE)


@pytest.mark.parametrize("arquivo", ["Evento.txt", "BRASIL.dbf"])
def test_arquivo_faltando(zips_exemplo, tmp_path, arquivo):
    sig, scm = zips_exemplo(sem_arquivo=arquivo)
    with pytest.raises(FormatoANMError, match=arquivo.replace(".", r"\.")):
        construir_base(sig, scm, tmp_path / "anm.duckdb", HOJE)


def test_publicacao_ilegivel_levanta(zips_exemplo, tmp_path):
    sig, scm = zips_exemplo(alterar_scm={"ProcessoTitulo.txt": lambda t: t.replace("2023-05-05", "05/05/23")})
    with pytest.raises(FormatoANMError, match="DTPublicacao"):
        construir_base(sig, scm, tmp_path / "anm.duckdb", HOJE)


def test_falha_nao_deixa_destino_nem_restos(zips_exemplo, tmp_path):
    sig, scm = zips_exemplo(alterar_scm={"ProcessoTitulo.txt": lambda t: t.replace("2023-05-05", "xx")})
    destino = tmp_path / "saida" / "anm.duckdb"
    destino.parent.mkdir()
    with pytest.raises(FormatoANMError):
        construir_base(sig, scm, destino, HOJE)
    assert list(destino.parent.iterdir()) == []


def test_inicio_vigencia_obrigatorio(zips_exemplo, tmp_path):
    sig, scm = zips_exemplo(sem_coluna=("ProcessoPessoa.txt", "DTInicioVigencia"))
    with pytest.raises(FormatoANMError, match="DTInicioVigencia"):
        construir_base(sig, scm, tmp_path / "anm.duckdb", HOJE)


def test_muitos_processos_sem_scm_levanta(zips_exemplo, tmp_path, monkeypatch):
    from prospec.anm import carga
    sig, scm = zips_exemplo()  # 1 de 5 sem SCM = 20%
    monkeypatch.setattr(carga, "MIN_PROCESSOS_REGRA_SEM_SCM", 5)
    destino = tmp_path / "anm.duckdb"
    with pytest.raises(FormatoANMError, match="Cadastro Mineiro"):
        construir_base(sig, scm, destino, HOJE)
    assert not destino.exists()


def test_poucos_sem_scm_abaixo_do_minimo_passa(zips_exemplo, tmp_path):
    from prospec.anm import carga
    assert carga.MIN_PROCESSOS_REGRA_SEM_SCM == 100 and carga.MAX_FRACAO_SEM_SCM == 0.05
    sig, scm = zips_exemplo()
    assert construir_base(sig, scm, tmp_path / "anm.duckdb", HOJE).n_processos == 5


def _sem_titulares_vigentes(texto):
    linhas = texto.splitlines()
    saida = [linhas[0]]
    for l in linhas[1:]:
        c = l.split(";")
        if c[2] == "1":
            c[7] = "2000-01-01"
        saida.append(";".join(c))
    return "\n".join(saida) + "\n"


@pytest.mark.parametrize("alterar, trecho", [
    ({"ProcessoPessoa.txt": _sem_titulares_vigentes}, "titular"),
    ({"TipoRelacao.txt": lambda t: t.replace("Titular\\Requerente", "Titular/Requerente")}, "Titular"),
    ({"TipoRelacao.txt": lambda t: t.replace("Arrendatário", "Arrendatario")}, "Arrendatário"),
    ({"Evento.txt": lambda t: t.replace(" PUBL", " PUBLICADO EM:"),
      "ProcessoEvento.txt": lambda t: "\n".join(
          [t.splitlines()[0]] + [";".join(l.split(";")[:4] + [""]) for l in t.splitlines()[1:]]) + "\n"},
     "D.O.U."),
])
def test_base_esvaziada_levanta(zips_exemplo, tmp_path, alterar, trecho):
    sig, scm = zips_exemplo(alterar_scm=alterar)
    destino = tmp_path / "anm.duckdb"
    with pytest.raises(FormatoANMError, match=trecho):
        construir_base(sig, scm, destino, HOJE)
    assert not destino.exists()


def test_destino_existente_e_substituido(zips_exemplo, tmp_path):
    sig, scm = zips_exemplo()
    destino = tmp_path / "anm.duckdb"
    destino.write_bytes(b"lixo")
    construir_base(sig, scm, destino, HOJE)
    with duckdb.connect(str(destino), read_only=True) as con:
        assert con.execute("SELECT count(*) FROM processos").fetchone()[0] == 5
