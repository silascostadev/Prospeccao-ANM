"""API web (prospec/web/app.py) com a base de exemplo do conftest.

Nenhum teste escreve em C:\\ProspeccaoANM\\dados, acessa a rede ou registra tarefa no Windows: as
funções que fariam isso são trocadas por falsas numa fixture automática.
"""
import io
import json
import shutil
import sqlite3
import threading
import zipfile
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

import prospec.agendador
import prospec.atualizar
from prospec.config import Config, load_config
from prospec.ordem_colunas import CHAVES_PADRAO
from prospec.salvas.mudancas import FotoLinha
from prospec.salvas.store import Store
from prospec.web import app as modulo_app
from prospec.web.app import create_app

AGORA = datetime(2026, 12, 13, 10, 0, 0)  # = HOJE_EXEMPLO da base de exemplo
OBRA = {"lat": -19.995, "lon": -43.995, "raio_km": 150}
TODOS_SELOS = ["Válido", "Sem vencimento", "Vencido", "Sem título"]
PADRAO = ["999001/2010", "999003/2015", "999005/2018"]  # filtro padrão: Válido + Sem vencimento


@pytest.fixture(autouse=True)
def sem_efeitos_externos(monkeypatch):
    def proibido(*a, **k):
        raise AssertionError("efeito externo não simulado neste teste")

    monkeypatch.setattr(prospec.agendador, "registrar_tarefa", proibido)
    monkeypatch.setattr(prospec.agendador, "tarefa_existe", lambda: True)
    monkeypatch.setattr(prospec.atualizar, "atualizar", proibido)
    monkeypatch.setattr(modulo_app, "_get_nominatim", proibido)


def _status(pasta, **dados):
    st = {"ultima_ok": "2026-12-13T09:00:00", "ultima_tentativa": "2026-12-13T08:55:00", "erro": None,
          "avisos": []}
    st.update(dados)
    (pasta / "status.json").write_text(json.dumps(st), encoding="utf-8")


@pytest.fixture
def pasta(tmp_path, base_exemplo):
    p = tmp_path / "dados"
    p.mkdir()
    shutil.copy(base_exemplo, p / "anm.duckdb")
    _status(p)
    return p


def _cliente(pasta, **kw) -> TestClient:
    cfg = Config(data_dir=pasta)
    app = create_app(cfg, atualizar_ao_iniciar=kw.pop("atualizar_ao_iniciar", False), relogio=lambda: AGORA, **kw)
    return TestClient(app, base_url="http://localhost")


@pytest.fixture
def client(pasta):
    with _cliente(pasta) as c:
        yield c


def _pesquisar(client, filtros=None, obra=None, **kw):
    corpo = {"filtros": filtros if filtros is not None else {}, "obra": obra, **kw}
    return client.post("/api/pesquisar", json=corpo)


def _procs(resp):
    return [l["processo"] for l in resp.json()["linhas"]]


# ---------------------------------------------------------------- pesquisar
def test_pesquisar_paginado_total(client):
    r = _pesquisar(client, pagina=1, por_pagina=2)
    assert r.status_code == 200
    d = r.json()
    assert d["total"] == 3 and d["pagina"] == 1 and d["por_pagina"] == 2
    assert _procs(r) == PADRAO[:2]
    assert "mudancas" not in d
    r2 = _pesquisar(client, pagina=2, por_pagina=2)
    assert _procs(r2) == PADRAO[2:] and r2.json()["total"] == 3
    assert _pesquisar(client, pagina=3, por_pagina=2).json()["linhas"] == []


def test_pesquisar_linha_formatada(client):
    linhas = {l["processo"]: l for l in _pesquisar(client, {"selos": []}).json()["linhas"]}
    l1 = linhas["999001/2010"]
    assert l1["titular_doc"] == "12.345.678/0001-99"
    assert l1["arrendatario_doc"] == "***456789**"
    assert l1["vencimento"] == "2029-10-14" and l1["vencimento_texto"] == "14/10/2029"
    assert l1["dou_data"] == "2016-03-08"
    assert l1["distancia_km"] is None
    assert linhas["999005/2018"]["arrendatario_doc"] == "11.222.333/0001-44"
    assert linhas["999005/2018"]["arrendatario_texto"] == "BRITAS ARRENDA LTDA (11.222.333/0001-44)"
    assert linhas["999003/2015"]["titular_doc"] == "não informado"


def test_pesquisar_com_obra_tem_distancia(client):
    r = _pesquisar(client, {"selos": []}, OBRA)
    d = r.json()
    assert d["com_distancia"] is True
    assert d["linhas"][0]["processo"] == "999001/2010" and d["linhas"][0]["distancia_km"] == 0
    dists = [l["distancia_km"] for l in d["linhas"]]
    assert dists == sorted(dists)


@pytest.mark.parametrize("coluna,desc,esperado", [
    ("area_ha", True, ["999001/2010", "999003/2015", "999005/2018"]),
    ("area_ha", False, ["999005/2018", "999003/2015", "999001/2010"]),
    ("processo", True, ["999005/2018", "999003/2015", "999001/2010"]),
    ("selo", False, ["999001/2010", "999005/2018", "999003/2015"]),  # ordem dos selos, não alfabética
    ("selo", True, ["999003/2015", "999001/2010", "999005/2018"]),
    ("vencimento", False, ["999005/2018", "999001/2010", "999003/2015"]),  # vazio sempre no fim
    ("vencimento", True, ["999001/2010", "999005/2018", "999003/2015"]),
])
def test_pesquisar_ordem(client, coluna, desc, esperado):
    r = _pesquisar(client, ordem={"coluna": coluna, "desc": desc})
    assert r.status_code == 200, r.text
    assert _procs(r) == esperado


@pytest.mark.parametrize("corpo", [
    {"filtros": {"area_min": "abc"}},
    {"filtros": {"area_min": 10, "area_max": 5}},
    {"filtros": {"area_min": -1}},
    {"filtros": {"selos": ["Verde"]}},
    {"filtros": {"dou": "talvez"}},
    {"filtros": {"vence_em_dias": -3}},
    {"filtros": {"fases": "Licenciamento"}},
    {"filtros": {"fases": [1]}},
    {"filtros": {"coisa": 1}},
    {"filtros": {}, "obra": {"lat": -19.9, "lon": -43.9, "raio_km": 151}},
    {"filtros": {}, "obra": {"lat": -99, "lon": -43.9, "raio_km": 10}},
    {"filtros": {}, "pagina": 0},
    {"filtros": {}, "por_pagina": 100000},
    {"filtros": {}, "ordem": {"coluna": "senha", "desc": False}},
])
def test_pesquisar_valida_entrada(client, corpo):
    r = client.post("/api/pesquisar", json=corpo)
    assert r.status_code == 422
    detalhe = r.json()["detail"]
    assert isinstance(detalhe, str) and detalhe  # mensagem única em português
    assert "Field required" not in detalhe and "Input should" not in detalhe


def test_pesquisar_sem_base_responde_503(tmp_path):
    pasta = tmp_path / "vazia"
    pasta.mkdir()
    with _cliente(pasta) as c:
        assert c.get("/api/status").status_code == 200
        r = _pesquisar(c)
        assert r.status_code == 503
        assert "base" in r.json()["detail"].lower()
        assert c.get("/api/opcoes").status_code == 503


# ---------------------------------------------------------------- buscas salvas e mudanças
def _criar_busca(client, nome="Areia BH", filtros=None, obra=None):
    r = client.post("/api/buscas", json={"nome": nome, "filtros": filtros or {}, "obra": obra})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def F(p, fase="Licenciamento", selo="Válido", venc="14/10/2029", dou=None, no_resultado=True):
    return FotoLinha(p, fase, selo, venc, dou, no_resultado)


def _fotos_com_mudancas(pasta, busca_id):
    store = Store(pasta / "app.sqlite")
    store.gravar_foto(busca_id, date(2026, 12, 10), [
        F("999001/2010", fase="Autorização de Pesquisa"),
        F("999002/2019", selo="Válido"),
        F("999003/2015", selo="Sem vencimento", venc=None),
        F("888888/2000"),
    ])
    store.gravar_foto(busca_id, date(2026, 12, 13), [
        F("999001/2010"),
        F("999003/2015", selo="Sem vencimento", venc=None),
        F("999005/2018", venc="01/02/2027"),
        F("999002/2019", fase="Autorização de Pesquisa", selo="Vencido", venc="01/10/2023", no_resultado=False),
    ])


def test_pesquisar_com_busca_id_mudancas(client, pasta):
    i = _criar_busca(client)
    _fotos_com_mudancas(pasta, i)
    d = _pesquisar(client, busca_id=i).json()
    m = d["mudancas"]
    assert m["data_anterior"] == "2026-12-10" and m["data_atual"] == "2026-12-13"
    assert m["novos"] == ["999005/2018"]
    assert m["venceram"] == ["999002/2019"]
    assert m["sairam"] == ["888888/2000"]
    assert sorted(m["fase_mudou"]) == ["999001/2010", "999002/2019"]
    assert m["nova_dou"] == []
    assert m["contagens"] == {"novos": 1, "fase_mudou": 2, "venceram": 1, "nova_dou": 0, "sairam": 1}
    linhas = {l["processo"]: l for l in d["linhas"]}
    assert linhas["999005/2018"]["mudancas"] == ["novo"]
    assert linhas["999001/2010"]["mudancas"] == ["fase_mudou"]
    assert linhas["999003/2015"]["mudancas"] == []
    fora = {l["processo"]: l for l in m["fora_do_resultado"]}
    assert set(fora) == {"999002/2019", "888888/2000"}
    assert fora["999002/2019"]["no_resultado"] is False and fora["999002/2019"]["selo"] == "Vencido"
    assert fora["999002/2019"]["mudancas"] == ["fase_mudou", "venceu"]
    assert fora["888888/2000"]["na_base"] is False and fora["888888/2000"]["mudancas"] == ["saiu"]

    so = _pesquisar(client, busca_id=i, so_mudancas=True, por_pagina=10).json()
    assert so["total"] == 4 and so["total_resultado"] == 3
    assert sorted(_procs_json(so)) == ["888888/2000", "999001/2010", "999002/2019", "999005/2018"]


def _procs_json(d):
    return [l["processo"] for l in d["linhas"]]


def test_pesquisar_busca_id_sem_filtros_usa_os_salvos(client):
    i = _criar_busca(client, filtros={"selos": ["Vencido"]})
    d = client.post("/api/pesquisar", json={"busca_id": i}).json()
    assert _procs_json(d) == ["999002/2019"]
    assert d["mudancas"]["data_atual"] == "2026-12-13" and d["mudancas"]["data_anterior"] is None


def test_pesquisar_busca_id_filtros_null_usa_os_salvos(client):
    i = _criar_busca(client, filtros={"selos": ["Vencido"]}, obra=OBRA)
    d = client.post("/api/pesquisar", json={"busca_id": i, "filtros": None, "obra": None}).json()
    assert _procs_json(d) == ["999002/2019"]
    assert d["com_distancia"] is True  # obra null também fica com a salva


def test_pesquisar_busca_inexistente_404(client):
    assert _pesquisar(client, busca_id=999).status_code == 404


def test_buscas_crud(client, pasta):
    i = _criar_busca(client, obra=OBRA)
    lista = client.get("/api/buscas").json()
    assert len(lista) == 1
    b = lista[0]
    assert b["id"] == i and b["nome"] == "Areia BH" and b["n_processos"] == 3
    assert b["data_foto"] == "2026-12-13" and b["data_anterior"] is None
    assert b["obra"] == OBRA and b["filtros"]["selos"] == ["Válido", "Sem vencimento"]
    assert b["contagens"] == {"novos": 0, "fase_mudou": 0, "venceram": 0, "nova_dou": 0, "sairam": 0}
    assert b["erro"] is None
    assert client.get(f"/api/buscas/{i}").json()["nome"] == "Areia BH"

    r = client.put(f"/api/buscas/{i}", json={"nome": "Só vencidos", "filtros": {"selos": ["Vencido"]}, "obra": None})
    assert r.status_code == 200, r.text
    b = client.get("/api/buscas").json()[0]
    assert b["nome"] == "Só vencidos" and b["n_processos"] == 1 and b["obra"] is None

    assert client.post("/api/buscas", json={"nome": "  ", "filtros": {}, "obra": None}).status_code == 422
    assert client.put("/api/buscas/999", json={"nome": "x", "filtros": {}, "obra": None}).status_code == 404
    assert client.delete(f"/api/buscas/{i}").status_code == 200
    assert client.get("/api/buscas").json() == []
    assert client.get(f"/api/buscas/{i}").status_code == 404


def test_obra_com_nome_na_busca_salva(client):
    obra = {**OBRA, "nome": "Av. Exemplo, Belo Horizonte"}
    i = _criar_busca(client, obra=obra)
    assert client.get(f"/api/buscas/{i}").json()["obra"] == obra
    assert client.get("/api/buscas").json()[0]["obra"] == obra
    # mudar só o nome da obra é renomear: a foto de partida continua
    r = client.put(f"/api/buscas/{i}", json={"nome": "Areia BH", "filtros": {}, "obra": {**OBRA, "nome": "Outro"}})
    assert r.status_code == 200, r.text
    b = client.get("/api/buscas").json()[0]
    assert b["obra"]["nome"] == "Outro" and b["data_foto"] == "2026-12-13"


def test_obra_com_nome_aceita_na_pesquisa_mapa_e_exportacao(client):
    obra = {**OBRA, "nome": "Av. Exemplo, Belo Horizonte"}
    r = _pesquisar(client, {"selos": []}, obra)
    assert r.status_code == 200, r.text
    assert _procs(r) == _procs(_pesquisar(client, {"selos": []}, OBRA))
    g = client.post("/api/geojson", json={"filtros": {"selos": []}, "obra": obra})
    assert g.status_code == 200 and g.json()["features"]
    assert client.post("/api/exportar/excel", json={"filtros": {}, "obra": obra, "processos": None}).status_code == 200


def test_obra_com_nome_longo_demais_422(client):
    r = _pesquisar(client, {}, {**OBRA, "nome": "x" * 201})
    assert r.status_code == 422
    assert r.json()["detail"].startswith("Nome da obra")


def test_lista_de_buscas_com_contagens(client, pasta):
    i = _criar_busca(client)
    _fotos_com_mudancas(pasta, i)
    b = client.get("/api/buscas").json()[0]
    assert b["contagens"] == {"novos": 1, "fase_mudou": 2, "venceram": 1, "nova_dou": 0, "sairam": 1}
    assert b["data_anterior"] == "2026-12-10" and b["n_processos"] == 3


def test_busca_ilegivel_nao_quebra_a_lista(client, pasta):
    boa = _criar_busca(client, nome="Boa")
    ruim = _criar_busca(client, nome="Ruim")
    con = sqlite3.connect(pasta / "app.sqlite")
    with con:
        con.execute("UPDATE buscas SET filtros = '{\"dou\": \"xyz\"}' WHERE id = ?", (ruim,))
    con.close()
    lista = {b["id"]: b for b in client.get("/api/buscas").json()}
    assert lista[boa]["erro"] is None
    assert lista[ruim]["nome"] == "Ruim" and lista[ruim]["erro"]
    assert client.get(f"/api/buscas/{ruim}").status_code == 500


def test_criar_busca_sem_base(tmp_path):
    pasta = tmp_path / "vazia"
    pasta.mkdir()
    with _cliente(pasta) as c:
        i = _criar_busca(c)
        b = c.get("/api/buscas").json()[0]
        assert b["id"] == i and b["n_processos"] is None and b["data_foto"] is None


# ---------------------------------------------------------------- grupos e opções
def test_opcoes(client):
    d = client.get("/api/opcoes").json()
    assert "Licenciamento" in d["fases"] and None not in d["fases"]
    assert d["substancias"] == ["AREIA", "GNAISSE", "GRANITO"]
    assert set(d["grupos"]) == {"Areia", "Brita", "Cascalho/Saibro"}
    assert "Construção civil" in d["usos"] and "Brita" in d["usos"]
    assert d["ufs"] == ["MG"]
    assert d["municipios"] == {"MG": ["BELO HORIZONTE", "BETIM", "CONTAGEM"]}
    assert d["substancias_sem_grupo"] == []
    assert d["selos"] == TODOS_SELOS


def test_put_grupos_recalcula_sem_grupo_e_recomeca_fotos(client, pasta):
    i = _criar_busca(client, filtros={"substancias": ["grupo:Brita"], "selos": []})
    _fotos_com_mudancas(pasta, i)
    grupos = client.get("/api/grupos").json()["grupos"]
    grupos["Brita"] = ["GNAISSE"]
    r = client.put("/api/grupos", json={"grupos": grupos})
    assert r.status_code == 200, r.text
    assert r.json()["buscas_recomecadas"] == [i]
    assert client.get("/api/opcoes").json()["substancias_sem_grupo"] == ["GRANITO"]
    g = client.get("/api/grupos").json()
    assert g["grupos"]["Brita"] == ["GNAISSE"] and g["substancias_sem_grupo"] == ["GRANITO"]
    assert g["substancias"] == ["AREIA", "GNAISSE", "GRANITO"]
    b = client.get("/api/buscas").json()[0]  # fotos recomeçaram: só a de partida, sem mudanças
    assert b["data_anterior"] is None and b["n_processos"] == 1


@pytest.mark.parametrize("corpo", [{"grupos": {"": ["AREIA"]}}, {"grupos": {"A": "AREIA"}}, {"grupos": []},
                                   {"grupos": {"A": [""]}}])
def test_put_grupos_invalido(client, corpo):
    r = client.put("/api/grupos", json=corpo)
    assert r.status_code == 422 and isinstance(r.json()["detail"], str)


# ---------------------------------------------------------------- mapa
def test_geojson_popup_sem_distancia(client):
    d = client.post("/api/geojson", json={"filtros": {"selos": []}, "obra": OBRA}).json()
    assert d["type"] == "FeatureCollection" and d["truncado"] is False
    feats = d["features"]
    assert {f["properties"]["processo"] for f in feats} == {"999001/2010", "999002/2019", "999003/2015",
                                                            "999004/2020", "999005/2018"}
    for f in feats:
        assert set(f["properties"]) == {"processo", "selo", "fase", "substancias", "area_ha", "titular",
                                        "titular_doc", "arrendatario", "arrendatario_doc"}
        assert not any("dist" in k.lower() for k in f["properties"])
        assert not any("dist" in str(v).lower() for v in f["properties"].values())
        assert f["geometry"]["type"] in ("Polygon", "MultiPolygon")
    p1 = next(f for f in feats if f["properties"]["processo"] == "999001/2010")
    assert p1["properties"]["titular_doc"] == "12.345.678/0001-99"
    assert p1["geometry"]["type"] == "MultiPolygon"


def test_geojson_sem_obra_vazio(client):
    d = client.post("/api/geojson", json={"filtros": {}, "obra": None}).json()
    assert d == {"type": "FeatureCollection", "features": [], "total": 0, "truncado": False}


def test_geojson_truncado(client, monkeypatch):
    monkeypatch.setattr(modulo_app, "LIMITE_MAPA", 2)
    d = client.post("/api/geojson", json={"filtros": {"selos": []}, "obra": OBRA}).json()
    assert d["truncado"] is True and d["total"] == 5 and len(d["features"]) == 2
    # os mais próximos ficam
    assert d["features"][0]["properties"]["processo"] == "999001/2010"


# ---------------------------------------------------------------- processo
def test_processo_com_barra(client):
    r = client.get("/api/processo", params={"p": "999001/2010"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["processo"]["processo"] == "999001/2010" and d["processo"]["selo"] == "Válido"
    assert d["titulos"] and d["titulos"][0]["vencimento"] == "2029-10-14"
    assert any(e["eh_dou"] for e in d["eventos"])
    docs = {p["nome"]: p["documento"] for p in d["pessoas"]}
    assert docs["MINERADORA EXEMPLO LTDA"] == "12.345.678/0001-99"
    assert docs["FULANO DE TAL"] == "***456789**"
    assert {"municipio": "BELO HORIZONTE", "uf": "MG"} in d["municipios"]
    assert client.get("/api/processo?p=999.001/2010").json()["processo"]["processo"] == "999001/2010"
    r404 = client.get("/api/processo", params={"p": "123/1999"})
    assert r404.status_code == 404 and "123/1999" in r404.json()["detail"]


# ---------------------------------------------------------------- exportar
def _linhas_excel(conteudo: bytes):
    ws = load_workbook(io.BytesIO(conteudo), read_only=True).active
    return list(ws.iter_rows(values_only=True))


def test_exportar_todos_quando_processos_null(client):
    total = _pesquisar(client, por_pagina=2).json()["total"]
    assert total > 2
    r = client.post("/api/exportar/excel", json={"filtros": {}, "obra": None, "processos": None})
    assert r.status_code == 200, r.text
    assert r.headers["content-disposition"] == 'attachment; filename="prospeccao-2026-12-13.xlsx"'
    assert r.headers["content-type"].startswith("application/vnd.openxmlformats-officedocument.spreadsheetml")
    linhas = _linhas_excel(r.content)
    assert len(linhas) - 1 == total
    assert [l[0] for l in linhas[1:]] == PADRAO
    assert linhas[1][9] == "12.345.678/0001-99"
    assert "Distância da obra (km)" not in linhas[0]


def test_exportar_excel_selecionados_e_ordem(client):
    r = client.post("/api/exportar/excel", json={"filtros": {}, "obra": OBRA,
                                                 "processos": ["999005/2018", "999002/2019", "000/0"]})
    linhas = _linhas_excel(r.content)
    assert [l[0] for l in linhas[1:]] == ["999005/2018", "999002/2019"]
    assert linhas[0][-1] == "Distância da obra (km)" and linhas[1][-1] is not None
    r = client.post("/api/exportar/excel", json={"filtros": {}, "obra": None, "processos": None,
                                                 "ordem": {"coluna": "area_ha", "desc": False}})
    assert [l[0] for l in _linhas_excel(r.content)[1:]] == ["999005/2018", "999003/2015", "999001/2010"]


def _uf_na_frente():
    return ["uf", "processo", *(c for c in CHAVES_PADRAO if c not in ("uf", "processo"))]


def test_exportar_excel_na_ordem_das_colunas(client):
    r = client.post("/api/exportar/excel", json={"filtros": {}, "obra": None, "processos": None,
                                                 "colunas": _uf_na_frente()})
    assert r.status_code == 200, r.text
    assert _linhas_excel(r.content)[0][:2] == ("UF", "Processo")


def test_colunas_padrao_e_gravacao(client, pasta):
    assert client.get("/api/colunas").json()["colunas"][0] == "processo"
    r = client.put("/api/colunas", json={"colunas": [*_uf_na_frente(), "uf"]})
    assert r.status_code == 200, r.text
    assert r.json()["colunas"][:3] == ["uf", "processo", "fase"] and len(r.json()["colunas"]) == 14
    assert client.get("/api/colunas").json() == r.json()
    assert load_config(pasta / "config.json").colunas == r.json()["colunas"]


def test_colunas_chave_desconhecida(client):
    assert client.put("/api/colunas", json={"colunas": ["nada"]}).status_code == 422


def test_colunas_falha_ao_gravar(client, monkeypatch):
    def falha(*a, **k):
        raise OSError("disco cheio")

    antes = client.put("/api/colunas", json={"colunas": _uf_na_frente()}).json()
    monkeypatch.setattr(modulo_app, "save_config", falha)
    r = client.put("/api/colunas", json={"colunas": list(reversed(CHAVES_PADRAO))})
    assert r.status_code == 500 and "disco cheio" in r.json()["detail"]
    assert client.get("/api/colunas").json() == antes


def test_put_config_mantem_colunas(client, pasta, monkeypatch):
    monkeypatch.setattr(prospec.agendador, "registrar_tarefa", lambda cfg: None)
    client.put("/api/colunas", json={"colunas": _uf_na_frente()})
    client.put("/api/config", json={"horario_atualizacao": "18:30"})
    assert load_config(pasta / "config.json").colunas[0] == "uf"


def test_exportar_kmz(client):
    r = client.post("/api/exportar/kmz", json={"filtros": {"selos": []}, "obra": OBRA, "processos": None})
    assert r.status_code == 200, r.text
    assert r.headers["content-disposition"] == 'attachment; filename="prospeccao-2026-12-13.kmz"'
    kml = zipfile.ZipFile(io.BytesIO(r.content)).read("doc.kml").decode("utf-8")
    assert "<name>999001/2010</name>" in kml and "12.345.678/0001-99" in kml
    assert "Raio de 150 km" in kml


def test_exportar_kmz_limite(client, monkeypatch):
    monkeypatch.setattr(modulo_app, "LIMITE_KMZ", 2)
    r = client.post("/api/exportar/kmz", json={"filtros": {}, "obra": None, "processos": None})
    assert r.status_code == 422
    assert "2" in r.json()["detail"] and "KMZ" in r.json()["detail"]
    ok = client.post("/api/exportar/kmz", json={"filtros": {}, "obra": None, "processos": ["999001/2010"]})
    assert ok.status_code == 200


# ---------------------------------------------------------------- status, config, atualizar
def test_status_com_erro(pasta):
    _status(pasta, erro="Falha no download dos dados da ANM: tempo esgotado")
    with _cliente(pasta) as c:
        d = c.get("/api/status").json()
    assert d["erro"] == "Falha no download dos dados da ANM: tempo esgotado"
    assert d["ultima_ok"] == "2026-12-13T09:00:00"
    assert d["atualizando"] is False and d["base_disponivel"] is True
    assert d["proxima"] == "2026-12-14T07:00:00" and d["horario_atualizacao"] == "07:00"


def test_put_config_chama_registrar_tarefa(client, pasta, monkeypatch):
    chamadas = []
    monkeypatch.setattr(prospec.agendador, "registrar_tarefa", lambda cfg: chamadas.append(cfg.horario_atualizacao))
    r = client.put("/api/config", json={"horario_atualizacao": "18:30"})
    assert r.status_code == 200, r.text
    assert chamadas == ["18:30"]
    assert client.get("/api/config").json() == {"horario_atualizacao": "18:30"}
    assert load_config(pasta / "config.json").horario_atualizacao == "18:30"
    assert client.get("/api/status").json()["proxima"] == "2026-12-13T18:30:00"


@pytest.mark.parametrize("horario", ["7:00", "24:00", "07:60", "0700", "", 700])
def test_put_config_horario_invalido(client, horario):
    r = client.put("/api/config", json={"horario_atualizacao": horario})
    assert r.status_code == 422 and "HH:MM" in r.json()["detail"]


@pytest.mark.parametrize("erro", [RuntimeError("schtasks recusou"), ValueError("caminho longo"),
                                  OSError("acesso negado")])
def test_put_config_falha_nao_muda_config(client, pasta, monkeypatch, erro):
    def falha(cfg):
        raise erro

    monkeypatch.setattr(prospec.agendador, "registrar_tarefa", falha)
    r = client.put("/api/config", json={"horario_atualizacao": "18:30"})
    assert r.status_code == 500
    assert "agendar" in r.json()["detail"].lower() and str(erro) in r.json()["detail"]
    assert client.get("/api/config").json() == {"horario_atualizacao": "07:00"}
    assert not (pasta / "config.json").exists()


class _AtualizacaoFalsa:
    def __init__(self):
        self.chamadas = []
        self.liberar = threading.Event()
        self.comecou = threading.Event()

    def __call__(self, cfg, **kw):
        self.chamadas.append(kw)
        self.comecou.set()
        self.liberar.wait(10)


def test_post_atualizar_em_thread(client, monkeypatch):
    from prospec.salvas.mudancas import recalcular_fotos
    falsa = _AtualizacaoFalsa()
    monkeypatch.setattr(prospec.atualizar, "atualizar", falsa)
    r = client.post("/api/atualizar", json={})
    assert r.status_code == 202
    assert falsa.comecou.wait(5)
    assert client.get("/api/status").json()["atualizando"] is True
    assert client.post("/api/atualizar", json={}).status_code == 409
    falsa.liberar.set()
    assert falsa.chamadas == [{"pos_carga": recalcular_fotos}]


def test_atualiza_ao_iniciar_se_precisa(tmp_path, monkeypatch):
    falsa = _AtualizacaoFalsa()
    falsa.liberar.set()
    monkeypatch.setattr(prospec.atualizar, "atualizar", falsa)
    pasta = tmp_path / "vazia"
    pasta.mkdir()
    with _cliente(pasta, atualizar_ao_iniciar=True):
        assert falsa.comecou.wait(5)
    assert len(falsa.chamadas) == 1


def test_nao_atualiza_ao_iniciar_com_base_recente(pasta, monkeypatch):
    falsa = _AtualizacaoFalsa()
    monkeypatch.setattr(prospec.atualizar, "atualizar", falsa)
    monkeypatch.setattr(prospec.atualizar, "precisa_atualizar", lambda cfg, agora: False)
    with _cliente(pasta, atualizar_ao_iniciar=True) as c:
        assert c.get("/api/status").status_code == 200
    assert falsa.chamadas == []


def test_status_sem_tarefa_agendada_nao_promete_proxima(pasta, monkeypatch):
    consultas = []

    def existe():
        consultas.append(1)
        return False

    monkeypatch.setattr(prospec.agendador, "tarefa_existe", existe)
    with _cliente(pasta) as c:
        d = c.get("/api/status").json()
        assert d["tarefa_agendada"] is False
        assert d["proxima"] is None
        assert d["horario_atualizacao"] == "07:00"
        c.get("/api/status")
    assert len(consultas) == 1  # consulta ao Agendador guardada (barata)


def test_status_tarefa_desconhecida_mantem_proxima(pasta, monkeypatch):
    monkeypatch.setattr(prospec.agendador, "tarefa_existe", lambda: None)
    with _cliente(pasta) as c:
        d = c.get("/api/status").json()
    assert d["tarefa_agendada"] is None and d["proxima"] == "2026-12-14T07:00:00"


def test_status_consulta_tarefa_de_novo_depois_do_prazo(pasta, monkeypatch):
    respostas = [False, True]
    monkeypatch.setattr(prospec.agendador, "tarefa_existe", lambda: respostas.pop(0))
    monkeypatch.setattr(modulo_app, "CACHE_TAREFA_S", 0.0)
    with _cliente(pasta) as c:
        assert c.get("/api/status").json()["tarefa_agendada"] is False
        assert c.get("/api/status").json()["tarefa_agendada"] is True


def test_put_config_marca_tarefa_agendada(pasta, monkeypatch):
    monkeypatch.setattr(prospec.agendador, "tarefa_existe", lambda: False)
    monkeypatch.setattr(prospec.agendador, "registrar_tarefa", lambda cfg: None)
    with _cliente(pasta) as c:
        assert c.get("/api/status").json()["proxima"] is None
        assert c.put("/api/config", json={"horario_atualizacao": "18:30"}).status_code == 200
        d = c.get("/api/status").json()
    assert d["tarefa_agendada"] is True and d["proxima"] == "2026-12-13T18:30:00"


@pytest.mark.parametrize("ultima_ok, esperado", [
    ("2026-12-13T09:00:00", False),   # 1 h
    ("2026-12-12T05:00:00", False),   # 29 h
    ("2026-12-12T03:00:00", True),    # 31 h
    (None, False),                    # nunca baixada: outro aviso
])
def test_status_base_desatualizada(pasta, ultima_ok, esperado):
    _status(pasta, ultima_ok=ultima_ok)
    with _cliente(pasta) as c:
        assert c.get("/api/status").json()["desatualizada"] is esperado


def test_status_situacoes_desconhecidas_e_erro_de_recalculo(pasta):
    _status(pasta, situacoes_desconhecidas=[{"situacao": "Nova", "processos": 12}],
            erro_recalculo="A base foi atualizada, mas o recálculo das buscas salvas falhou: disco cheio")
    with _cliente(pasta) as c:
        d = c.get("/api/status").json()
    assert d["situacoes_desconhecidas"] == [{"situacao": "Nova", "processos": 12}]
    assert "disco cheio" in d["erro_recalculo"]


def test_app_aberto_verifica_atualizacao_periodicamente(pasta, monkeypatch):
    falsa = _AtualizacaoFalsa()
    falsa.liberar.set()
    monkeypatch.setattr(prospec.atualizar, "atualizar", falsa)
    respostas = [False, False, True]  # ao abrir, 1ª verificação periódica, 2ª verificação periódica
    monkeypatch.setattr(prospec.atualizar, "precisa_atualizar",
                        lambda cfg, agora: respostas.pop(0) if respostas else False)
    monkeypatch.setattr(modulo_app, "INTERVALO_VERIFICACAO_S", 0.05)
    with _cliente(pasta, atualizar_ao_iniciar=True):
        assert falsa.comecou.wait(5)
    assert len(falsa.chamadas) == 1


# ---------------------------------------------------------------- geocodificar
class _RespostaFalsa:
    status_code = 200

    def raise_for_status(self):
        pass

    def json(self):
        return [{"display_name": "Belo Horizonte, Minas Gerais, Brasil", "lat": "-19.9227", "lon": "-43.9451"}]


def test_geocodificar_nominatim(client, monkeypatch):
    pedidos = []

    def get_falso(url, params, headers, timeout):
        pedidos.append((url, params, headers))
        return _RespostaFalsa()

    monkeypatch.setattr(modulo_app, "_get_nominatim", get_falso)
    r = client.get("/api/geocodificar", params={"q": "Belo Horizonte"})
    assert r.status_code == 200
    assert r.json() == [{"nome": "Belo Horizonte, Minas Gerais, Brasil", "lat": -19.9227, "lon": -43.9451}]
    url, params, headers = pedidos[0]
    assert "nominatim.openstreetmap.org" in url and params["q"] == "Belo Horizonte"
    assert headers["User-Agent"] == "ProspeccaoANM-local"


def test_geocodificar_coordenadas_sem_rede(client):
    r = client.get("/api/geocodificar", params={"q": "-19.92, -43.94"})
    assert r.json() == [{"nome": "-19.92, -43.94", "lat": -19.92, "lon": -43.94}]
    assert client.get("/api/geocodificar", params={"q": "  "}).status_code == 422


@pytest.mark.parametrize("q", ["-19.92,-43.94", "-19.92 -43.94", "-19.92;-43.94", "-19,92, -43,94",
                               "-19,92 -43,94", "-19,92; -43,94", "-19,92;-43,94"])
def test_geocodificar_formatos_de_coordenadas(client, q):
    assert client.get("/api/geocodificar", params={"q": q}).json() == [{"nome": q, "lat": -19.92, "lon": -43.94}]


@pytest.mark.parametrize("q", ["-19,92", "19,92", "-19,-43"])
def test_geocodificar_numero_com_virgula_nao_vira_coordenada(client, monkeypatch, q):
    pedidos = []

    def get_falso(url, params, headers, timeout):
        pedidos.append(params["q"])
        return _RespostaFalsa()

    monkeypatch.setattr(modulo_app, "_get_nominatim", get_falso)
    client.get("/api/geocodificar", params={"q": q})
    assert pedidos == [q]  # ambíguo: vai para a busca de endereço, não vira (-19, 92)


def test_geocodificar_falha_de_rede(client, monkeypatch):
    import httpx

    def falha(*a, **k):
        raise httpx.ConnectError("sem internet")

    monkeypatch.setattr(modulo_app, "_get_nominatim", falha)
    r = client.get("/api/geocodificar", params={"q": "Contagem"})
    assert r.status_code == 502 and "endereço" in r.json()["detail"]


# ---------------------------------------------------------------- página e segurança
def test_index(client):
    r = client.get("/")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")


def test_static_js_e_css_com_mime_certo_mesmo_com_registro_do_windows_errado(pasta):
    # No Windows, o registro pode mapear .js para text/plain; com nosniff o navegador bloquearia o script.
    import mimetypes
    mimetypes.add_type("text/plain", ".js")
    mimetypes.add_type("text/plain", ".css")
    with _cliente(pasta) as c:
        js = c.get("/static/app.js")
        css = c.get("/static/style.css")
    assert js.status_code == 200 and js.headers["content-type"].startswith("text/javascript")
    assert css.status_code == 200 and css.headers["content-type"].startswith("text/css")


def test_static_sem_cache_velho(client):
    # depois de atualizar o app, o navegador precisa revalidar os módulos JS (senão mistura versões)
    assert client.get("/static/app.js").headers["cache-control"] == "no-cache"


def test_mapa_de_fundo_recebe_o_referer_so_com_a_origem(client):
    # O OpenStreetMap responde 403 a pedidos sem Referer; a origem basta (nunca o caminho nem a busca).
    assert client.get("/").headers["referrer-policy"] == "strict-origin-when-cross-origin"


def test_host_estranho_recusado(pasta):
    app = create_app(Config(data_dir=pasta), atualizar_ao_iniciar=False, relogio=lambda: AGORA)
    with TestClient(app, base_url="http://exemplo.com") as c:
        assert c.get("/api/status").status_code == 400
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        assert c.get("/api/status").status_code == 200


def test_post_sem_json_recusado(client):
    r = client.post("/api/atualizar", content="{}", headers={"Content-Type": "text/plain"})
    assert r.status_code == 415
    r = client.post("/api/buscas", content='{"nome": "x", "filtros": {}}',
                    headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert r.status_code == 415
    assert "access-control-allow-origin" not in client.get("/api/status", headers={"Origin": "http://mal.com"}).headers


# ---------------------------------------------------------------- rodada de correções 1
def test_erro_inesperado_vira_json_em_portugues(client, monkeypatch):
    def quebra(cfg):
        raise ZeroDivisionError("bug")

    monkeypatch.setattr(prospec.atualizar, "ler_status", quebra)
    r = client.get("/api/status")
    assert r.status_code == 500
    assert r.headers["content-type"].startswith("application/json")
    assert "erro interno" in r.json()["detail"].lower()
    assert "bug" not in r.json()["detail"]  # detalhes técnicos ficam no log


def _foto_quebrada(monkeypatch):
    import prospec.salvas.mudancas as M

    def quebra(*a, **k):
        raise RuntimeError("disco cheio")

    monkeypatch.setattr(M, "fotografar", quebra)


def test_criar_busca_com_foto_falhando_salva_e_avisa(client, monkeypatch):
    _foto_quebrada(monkeypatch)
    r = client.post("/api/buscas", json={"nome": "A", "filtros": {}, "obra": None})
    assert r.status_code == 201
    d = r.json()
    assert isinstance(d["id"], int) and "disco cheio" in d["aviso"]
    lista = client.get("/api/buscas").json()
    assert [b["id"] for b in lista] == [d["id"]] and lista[0]["data_foto"] is None


def test_editar_busca_com_foto_falhando_salva_e_avisa(client, monkeypatch):
    i = _criar_busca(client)
    assert client.post("/api/buscas", json={"nome": "B", "filtros": {}, "obra": None}).json()["aviso"] is None
    _foto_quebrada(monkeypatch)
    r = client.put(f"/api/buscas/{i}", json={"nome": "A2", "filtros": {"selos": ["Vencido"]}, "obra": None})
    assert r.status_code == 200
    assert r.json()["id"] == i and "disco cheio" in r.json()["aviso"]
    b = client.get(f"/api/buscas/{i}").json()
    assert b["nome"] == "A2" and b["filtros"]["selos"] == ["Vencido"]


def test_sondagem_da_trava_nao_corre_em_paralelo(client, monkeypatch):
    import time as _time
    dentro, maximo = [0], [0]
    trava = threading.Lock()

    def sonda(cfg):
        with trava:
            dentro[0] += 1
            maximo[0] = max(maximo[0], dentro[0])
        _time.sleep(0.05)
        with trava:
            dentro[0] -= 1
        return False

    monkeypatch.setattr(prospec.atualizar, "atualizacao_em_andamento", sonda)
    estado = client.app.state.estado
    threads = [threading.Thread(target=estado.atualizando) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert maximo[0] == 1


# ---------------------------------------------------------------- nomes de substância novos sem grupo
def _nova_substancia(pasta, nome, processo="999001/2010"):
    import duckdb
    con = duckdb.connect(str(pasta / "anm.duckdb"))
    try:
        con.execute("INSERT INTO proc_substancias (processo, substancia, uso) VALUES (?, ?, 'Industrial')",
                    [processo, nome])
    finally:
        con.close()


def test_substancias_novas_sem_grupo(pasta):
    with _cliente(pasta) as c:   # primeira leitura: os nomes da base viram a referência, sem aviso
        assert c.get("/api/opcoes").json()["substancias_novas_sem_grupo"] == []
        assert c.get("/api/grupos").json()["substancias_novas_sem_grupo"] == []
    _nova_substancia(pasta, "TALCO")
    _nova_substancia(pasta, "AREIA LAVADA")        # nome novo, mas já está num grupo: não avisa
    with _cliente(pasta) as c:
        assert c.get("/api/opcoes").json()["substancias_novas_sem_grupo"] == ["TALCO"]
        g = c.get("/api/grupos").json()
        assert g["substancias_novas_sem_grupo"] == ["TALCO"] and "TALCO" in g["substancias_sem_grupo"]
        r = c.post("/api/substancias/vistas", json={"nomes": ["TALCO"]})
        assert r.status_code == 200, r.text
        assert r.json() == {"substancias_novas_sem_grupo": []}
        assert c.get("/api/opcoes").json()["substancias_novas_sem_grupo"] == []
        assert "TALCO" in c.get("/api/grupos").json()["substancias_sem_grupo"]  # a lista completa continua


def test_substancias_novas_sem_base_nao_grava_referencia(tmp_path, pasta):
    vazia = tmp_path / "sem_base"
    vazia.mkdir()
    with _cliente(vazia) as c:
        g = c.get("/api/grupos").json()
        assert g["substancias_novas_sem_grupo"] is None
        assert c.post("/api/substancias/vistas", json={"nomes": []}).json() == {"substancias_novas_sem_grupo": None}
    shutil.copy(pasta / "anm.duckdb", vazia / "anm.duckdb")
    with _cliente(vazia) as c:  # a base chegou: ela vira a referência (nada é "novo")
        assert c.get("/api/opcoes").json()["substancias_novas_sem_grupo"] == []


@pytest.mark.parametrize("corpo", [{}, {"nomes": "TALCO"}, {"nomes": ["TALCO"], "x": 1}])
def test_substancias_vistas_invalido(client, corpo):
    r = client.post("/api/substancias/vistas", json=corpo)
    assert r.status_code == 422 and isinstance(r.json()["detail"], str)
