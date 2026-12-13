from dataclasses import fields
from datetime import date

import duckdb
import pytest
from shapely.geometry.base import BaseGeometry

from prospec.busca.filtros import Filtros, Obra
from prospec.busca.servico import Linha, detalhes, geometrias, pesquisar
from prospec.substancias import GRUPOS_PADRAO

HOJE = date(2026, 12, 13)  # = HOJE_EXEMPLO do conftest (data da carga da base de exemplo)

TODOS_SELOS = ["Válido", "Sem vencimento", "Vencido", "Sem título"]
# obra dentro do 1º quadrado de 999001/2010 (x -44,00..-43,99; y -20,00..-19,99)
OBRA_LAT, OBRA_LON = -19.995, -43.995


@pytest.fixture
def con(base_exemplo):
    c = duckdb.connect(str(base_exemplo), read_only=True)
    yield c
    c.close()


def _buscar(con, obra=None, hoje=HOJE, **kw):
    return pesquisar(con, Filtros(**kw), obra, GRUPOS_PADRAO, hoje)


def _procs(linhas):
    return [l.processo for l in linhas]


# ---------------------------------------------------------------- Filtros / Obra
def test_filtros_padrao():
    f = Filtros()
    assert f.selos == ["Válido", "Sem vencimento"]
    assert (f.fases, f.substancias, f.usos, f.ufs, f.municipios) == ([], [], [], [], [])
    assert (f.vence_em_dias, f.area_min, f.area_max, f.texto, f.dou) == (None, None, None, None, "tanto_faz")
    assert Filtros().selos is not f.selos  # listas não compartilhadas


def test_filtros_e_obra_to_dict_from_dict():
    f = Filtros(fases=["Licenciamento"], selos=["Vencido"], vence_em_dias=90, substancias=["grupo:Areia", "GNAISSE"],
                usos=["Brita"], ufs=["MG"], municipios=["BETIM"], area_min=1.5, area_max=100.0,
                texto="areal", dou="com")
    assert Filtros.from_dict(f.to_dict()) == f
    assert Filtros.from_dict({}) == Filtros()
    o = Obra(-19.92, -43.94, 80)
    assert Obra.from_dict(o.to_dict()) == o


def test_obra_nome_opcional():
    o = Obra(-19.92, -43.94, 80, nome="  Av. Exemplo, Belo Horizonte ")
    assert o.nome == "Av. Exemplo, Belo Horizonte"
    d = o.to_dict()
    assert d == {"lat": -19.92, "lon": -43.94, "raio_km": 80, "nome": "Av. Exemplo, Belo Horizonte"}
    assert Obra.from_dict(d).nome == "Av. Exemplo, Belo Horizonte"
    # sem nome: o dicionário fica como antes (buscas salvas antigas e respostas da API iguais)
    assert Obra(-19.92, -43.94, 80).to_dict() == {"lat": -19.92, "lon": -43.94, "raio_km": 80}
    assert Obra.from_dict({"lat": -19.92, "lon": -43.94, "raio_km": 80}).nome is None
    assert Obra(-19.92, -43.94, 80, nome="   ").nome is None
    # o nome é só um rótulo: não muda os critérios da busca
    assert Obra(-19.92, -43.94, 80, nome="A") == Obra(-19.92, -43.94, 80, nome="B") == Obra(-19.92, -43.94, 80)


def test_obra_nome_invalido_erro():
    with pytest.raises(ValueError):
        Obra(-19.92, -43.94, 80, nome=123)
    with pytest.raises(ValueError):
        Obra(-19.92, -43.94, 80, nome="x" * 201)
    Obra(-19.92, -43.94, 80, nome="x" * 200)


def test_dou_invalido_erro():
    with pytest.raises(ValueError):
        Filtros(dou="talvez")


def test_raio_fora_da_faixa_erro():
    with pytest.raises(ValueError):
        Obra(-19.92, -43.94, 151)
    with pytest.raises(ValueError):
        Obra(-19.92, -43.94, -0.1)
    Obra(-19.92, -43.94, 0)
    Obra(-19.92, -43.94, 150)


# ---------------------------------------------------------------- filtros
def test_sem_filtro_de_selo_traz_todos_ordenados_por_processo(con):
    linhas = _buscar(con, selos=TODOS_SELOS)
    assert _procs(linhas) == ["999001/2010", "999002/2019", "999003/2015", "999004/2020", "999005/2018"]
    assert _procs(_buscar(con, selos=[])) == _procs(linhas)  # lista vazia = sem restrição


def test_linha_tem_as_colunas(con):
    (l,) = [l for l in _buscar(con) if l.processo == "999005/2018"]
    assert isinstance(l, Linha)
    assert (l.fase, l.selo, l.vencimento, l.vencimento_texto, l.dou_data) == (
        "Licenciamento", "Válido", date(2027, 2, 1), "01/02/2027", date(2025, 3, 10))
    assert (l.substancias, l.usos, l.area_ha) == ("AREIA", "Construção civil", pytest.approx(12.34))
    assert (l.titular, l.titular_doc) == ("AREAL DOIS IRMAOS LTDA; ZÉ DA SILVA\x81", "98765432000155; ***111222**")
    assert (l.arrendatario, l.arrendatario_doc) == ("BRITAS ARRENDA LTDA", "11222333000144")
    assert (l.municipios, l.uf, l.distancia_km) == ("BETIM", "MG", None)
    assert "geom_wkb" not in {f.name for f in fields(Linha)}


def test_varias_fases_juntas(con):
    linhas = _buscar(con, fases=["Concessão de Lavra", "Licenciamento"])
    assert {l.fase for l in linhas} == {"Concessão de Lavra", "Licenciamento"}
    assert _procs(linhas) == ["999001/2010", "999003/2015", "999005/2018"]


def test_filtro_padrao_exclui_vencido_e_sem_titulo(con):
    linhas = _buscar(con)
    assert _procs(linhas) == ["999001/2010", "999003/2015", "999005/2018"]
    assert {l.selo for l in linhas} == {"Válido", "Sem vencimento"}


def test_valido_que_venceu_depois_da_carga_vira_vencido(con):
    # a base foi montada em 13/12/2026; 999005/2018 vence em 01/02/2027
    depois = date(2027, 2, 2)
    assert "999005/2018" not in _procs(_buscar(con, hoje=depois))
    (l,) = _buscar(con, hoje=depois, selos=["Vencido"], texto="999005")
    assert (l.selo, l.vencimento) == ("Vencido", date(2027, 2, 1))
    # vencimento igual a hoje ainda é Válido
    (l,) = _buscar(con, hoje=date(2027, 2, 1), texto="999005")
    assert l.selo == "Válido"


def test_vence_em_90_dias(con):
    assert _procs(_buscar(con, vence_em_dias=90)) == ["999005/2018"]  # vence em 01/02/2027 (50 dias)
    assert _procs(_buscar(con, vence_em_dias=49)) == []
    assert _procs(_buscar(con, vence_em_dias=50)) == ["999005/2018"]
    # só Válido: o vencido 999002/2019 nunca entra
    assert _procs(_buscar(con, vence_em_dias=100000, selos=TODOS_SELOS)) == ["999001/2010", "999005/2018"]
    # já vencido em relação a hoje: não "vence em"
    assert _procs(_buscar(con, vence_em_dias=90, hoje=date(2027, 2, 2), selos=TODOS_SELOS)) == []


def test_grupo_brita_acha_gnaisse(con):
    linhas = _buscar(con, substancias=["grupo:Brita"], selos=TODOS_SELOS)
    assert _procs(linhas) == ["999002/2019", "999003/2015"]  # GNAISSE e GRANITO
    assert _procs(_buscar(con, substancias=["GNAISSE"], selos=TODOS_SELOS)) == ["999002/2019"]
    # grupo e nome exato misturados
    assert _procs(_buscar(con, substancias=["grupo:Cascalho/Saibro", "GNAISSE"], selos=TODOS_SELOS)) == [
        "999002/2019"]  # SAIBRO de 999003/2015 está encerrada


def test_usos_ufs_municipios_area(con):
    assert _procs(_buscar(con, usos=["Brita"], selos=TODOS_SELOS)) == ["999002/2019", "999003/2015"]
    assert _procs(_buscar(con, ufs=["MG"], selos=TODOS_SELOS)) == [
        "999001/2010", "999002/2019", "999003/2015", "999004/2020", "999005/2018"]
    assert _procs(_buscar(con, ufs=["SP"], selos=TODOS_SELOS)) == []
    assert _procs(_buscar(con, municipios=["CONTAGEM"], selos=TODOS_SELOS)) == ["999002/2019", "999003/2015"]
    assert _procs(_buscar(con, area_min=48.9, area_max=210.75, selos=TODOS_SELOS)) == [
        "999001/2010", "999003/2015"]


def test_texto_acha_cnpj_do_arrendatario(con):
    assert _procs(_buscar(con, texto="11.222.333/0001-44")) == ["999005/2018"]
    assert _procs(_buscar(con, texto="11222333000144")) == ["999005/2018"]
    # 999002/2019 tem esse arrendatário só a partir de 2027: não entra
    assert _procs(_buscar(con, texto="11.222.333/0001-44", selos=TODOS_SELOS)) == ["999005/2018"]


@pytest.mark.parametrize("texto, esperado", [
    ("areal dois", ["999005/2018"]),           # titular, minúsculas
    ("ze da silva", ["999005/2018"]),          # sem acento
    ("BRITAS arrenda", ["999005/2018"]),       # arrendatário
    ("fulano", ["999001/2010", "999002/2019"]),  # arrendatário em 001, titular em 002
    ("999.001/2010", ["999001/2010"]),         # processo com ponto
    ("999001/2010", ["999001/2010"]),
    ("98.765.432/0001-55", ["999005/2018"]),   # CNPJ do 2º titular
    # ***987654** é do responsável técnico (não entra); 98765432000155 é do titular de 999005/2018
    ("987654", ["999005/2018"]),
    ("123.456.789-01", ["999001/2010", "999002/2019"]),  # CPF completo casa com o mascarado ***456789**
    ("***456789**", ["999001/2010", "999002/2019"]),     # mascarado como a ANM mostra
    ("beltrano", []),                           # responsável técnico não é titular nem arrendatário
    ("%", []), ("_", []), ("areal%", []),       # % e _ são literais
    ("  ", ["999001/2010", "999002/2019", "999003/2015", "999004/2020", "999005/2018"]),  # vazio = sem filtro
])
def test_texto(con, texto, esperado):
    assert _procs(_buscar(con, texto=texto, selos=TODOS_SELOS)) == esperado


# arrendatários de 999003/2015 com º, ª e ´ (o termo e as colunas passam pela mesma normalização)
@pytest.mark.parametrize("texto", [
    "11º Batalhão de Engenharia e Construção",
    "11º batalhao",
    "Construtora Tomaz Ltdª",
    "tomaz ltdª",
    "Serra D´agua",
    "mineracao serra d´agua",
])
def test_texto_com_ordinal_e_acento_agudo_solto(con, texto):
    assert _procs(_buscar(con, texto=texto, selos=TODOS_SELOS)) == ["999003/2015"]


def test_dou_sem(con):
    assert _procs(_buscar(con, dou="sem", selos=TODOS_SELOS)) == ["999003/2015", "999004/2020"]
    assert _procs(_buscar(con, dou="com", selos=TODOS_SELOS)) == ["999001/2010", "999002/2019", "999005/2018"]


# ---------------------------------------------------------------- obra
def test_obra_ordena_por_distancia_e_preenche_distancia(con):
    linhas = _buscar(con, obra=Obra(OBRA_LAT, OBRA_LON, 150), selos=TODOS_SELOS)
    assert _procs(linhas) == ["999001/2010", "999002/2019", "999003/2015", "999005/2018", "999004/2020"]
    d = [l.distancia_km for l in linhas]
    assert d[0] == 0.0
    assert all(x is not None for x in d) and d == sorted(d)
    assert d[1] == pytest.approx(14.5, abs=0.3)  # canto de 999002/2019: 0,095° de lon e de lat
    # raio menor corta os mais distantes; o filtro de selo continua valendo
    assert _procs(_buscar(con, obra=Obra(OBRA_LAT, OBRA_LON, 15), selos=TODOS_SELOS)) == [
        "999001/2010", "999002/2019"]
    assert _procs(_buscar(con, obra=Obra(OBRA_LAT, OBRA_LON, 15))) == ["999001/2010"]


def test_obra_raio_zero_so_areas_que_contem(con):
    linhas = _buscar(con, obra=Obra(OBRA_LAT, OBRA_LON, 0), selos=TODOS_SELOS)
    assert [(l.processo, l.distancia_km) for l in linhas] == [("999001/2010", 0.0)]


def test_sem_obra_distancia_none(con):
    assert all(l.distancia_km is None for l in _buscar(con, selos=TODOS_SELOS))


# ---------------------------------------------------------------- geometrias / detalhes
def test_geometrias(con):
    g = geometrias(con, ["999001/2010", "999002/2019", "000000/0000"])
    assert set(g) == {"999001/2010", "999002/2019"}
    assert all(isinstance(v, BaseGeometry) for v in g.values())
    assert g["999001/2010"].geom_type == "MultiPolygon"
    assert geometrias(con, []) == {}


def test_detalhes(con):
    d = detalhes(con, "999002/2019")
    assert set(d) == {"titulos", "eventos", "substancias", "pessoas", "municipios"}
    # mais recente primeiro
    assert [(t["situacao"], t["data_publicacao"], t["vencimento_texto"]) for t in d["titulos"]] == [
        ("Prorrogado - Covid 19", date(2021, 10, 1), "01/10/2023"), ("Outorgado", date(2020, 9, 23), "23/09/2022")]
    assert [(e["data"], e["eh_dou"]) for e in d["eventos"]] == [
        (date(2019, 9, 23), True), (date(2019, 3, 8), False), (date(2019, 2, 1), False)]  # mais recente primeiro
    assert d["substancias"] == [{"substancia": "GNAISSE", "uso": "Brita"}]
    assert d["pessoas"] == [{"tipo": "Titular\\Requerente", "nome": "FULANO DE TAL", "documento": "***456789**"}]
    assert d["municipios"] == [{"municipio": "CONTAGEM", "uf": "MG"}]


def test_detalhes_processo_inexistente(con):
    with pytest.raises(KeyError):
        detalhes(con, "000000/0000")
