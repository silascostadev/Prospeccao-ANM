import sqlite3
from datetime import date, timedelta

import pytest

from prospec.busca.filtros import Filtros, Obra
from prospec.salvas.mudancas import FotoLinha
from prospec.salvas.store import BuscaSalva, Store
from prospec.substancias import GRUPOS_PADRAO

D = date(2026, 12, 13)


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "app.sqlite")


def _linha(p, fase="Licenciamento", selo="Válido", venc="14/10/2029", dou=None, no_resultado=True):
    return FotoLinha(p, fase, selo, venc, dou, no_resultado)


# ---------------------------------------------------------------- buscas
def test_roundtrip_busca_com_obra(store):
    f = Filtros(fases=["Licenciamento"], substancias=["grupo:Areia"], ufs=["MG"], area_min=1.5, dou="com")
    obra = Obra(-19.92, -43.94, 80)
    i = store.criar_busca("Areia perto da obra", f, obra)
    b = store.obter_busca(i)
    assert isinstance(b, BuscaSalva)
    assert (b.id, b.nome, b.filtros, b.obra) == (i, "Areia perto da obra", f, obra)


def test_busca_sem_obra_listar_atualizar_excluir(store):
    a = store.criar_busca("A", Filtros(), None)
    b = store.criar_busca("B", Filtros(selos=[]), Obra(-20.0, -44.0, 0))
    assert [x.nome for x in store.listar_buscas()] == ["A", "B"]
    assert store.obter_busca(a).obra is None

    store.atualizar_busca(b, "B2", Filtros(fases=["Licenciamento"]), None)
    nova = store.obter_busca(b)
    assert (nova.nome, nova.filtros, nova.obra) == ("B2", Filtros(fases=["Licenciamento"]), None)

    store.excluir_busca(a)
    assert [x.id for x in store.listar_buscas()] == [b]
    with pytest.raises(KeyError):
        store.obter_busca(a)
    with pytest.raises(KeyError):
        store.atualizar_busca(a, "x", Filtros(), None)


def test_nome_vazio_recusado(store):
    with pytest.raises(ValueError):
        store.criar_busca("   ", Filtros(), None)


# ---------------------------------------------------------------- fotos
def test_fotos_roundtrip_e_ultimas_duas(store):
    i = store.criar_busca("A", Filtros(), None)
    assert store.ultimas_duas_fotos(i) == (None, None)

    f1 = [_linha("1/2020", dou=date(2020, 1, 2)), _linha("2/2020", fase=None, selo="Sem título", venc=None)]
    store.gravar_foto(i, D, f1)
    assert store.ultimas_duas_fotos(i) == (None, f1)

    f2 = [_linha("1/2020"), _linha("3/2020", selo="Vencido", no_resultado=False)]
    store.gravar_foto(i, D + timedelta(days=1), f2)
    assert store.ultimas_duas_fotos(i) == (f1, f2)


def test_foto_da_mesma_data_substitui(store):
    i = store.criar_busca("A", Filtros(), None)
    store.gravar_foto(i, D, [_linha("1/2020")])
    store.gravar_foto(i, D + timedelta(days=1), [_linha("2/2020")])
    store.gravar_foto(i, D + timedelta(days=1), [_linha("3/2020")])
    anterior, atual = store.ultimas_duas_fotos(i)
    assert [l.processo for l in anterior] == ["1/2020"]  # compara com a data anterior, não com a substituída
    assert [l.processo for l in atual] == ["3/2020"]


def test_foto_antes_de(store):
    i = store.criar_busca("A", Filtros(), None)
    store.gravar_foto(i, D, [_linha("1/2020")])
    store.gravar_foto(i, D + timedelta(days=1), [_linha("2/2020")])
    assert store.foto_antes_de(i, D) is None
    assert [l.processo for l in store.foto_antes_de(i, D + timedelta(days=1))] == ["1/2020"]
    assert [l.processo for l in store.foto_antes_de(i, D + timedelta(days=9))] == ["2/2020"]


def test_foto_grande_comprimida(store, tmp_path):
    i = store.criar_busca("A", Filtros(), None)
    linhas = [_linha(f"{n}/2020", dou=date(2020, 1, 1) + timedelta(days=n % 300)) for n in range(64000)]
    store.gravar_foto(i, D, linhas)
    assert store.ultimas_duas_fotos(i)[1] == linhas
    con = sqlite3.connect(tmp_path / "app.sqlite")
    try:
        n_blobs, tamanho = con.execute("SELECT count(*), max(length(dados)) FROM fotos").fetchone()
    finally:
        con.close()
    assert n_blobs == 1          # uma linha por (busca, data)
    assert tamanho < 1_000_000   # comprimida


def test_limpar_fotos_90_dias(store):
    i = store.criar_busca("A", Filtros(), None)
    limite = D - timedelta(days=90)
    for d in (limite - timedelta(days=1), limite, D):
        store.gravar_foto(i, d, [_linha(d.isoformat())])
    store.limpar_fotos(antes_de=limite)
    anterior, atual = store.ultimas_duas_fotos(i)
    assert [l.processo for l in anterior] == [limite.isoformat()]
    assert store.foto_antes_de(i, limite) is None


def test_apagar_fotos_e_excluir_busca_levam_as_fotos(store):
    a = store.criar_busca("A", Filtros(), None)
    b = store.criar_busca("B", Filtros(), None)
    for i in (a, b):
        store.gravar_foto(i, D, [_linha("1/2020")])
    store.apagar_fotos(a)
    assert store.ultimas_duas_fotos(a) == (None, None)
    store.excluir_busca(b)
    store.criar_busca("C", Filtros(), None)  # ids não são reaproveitados
    assert store.ultimas_duas_fotos(b) == (None, None)


def test_dados_persistem_entre_instancias(tmp_path):
    caminho = tmp_path / "app.sqlite"
    i = Store(caminho).criar_busca("A", Filtros(), None)
    Store(caminho).gravar_foto(i, D, [_linha("1/2020")])
    s = Store(caminho)
    assert s.obter_busca(i).nome == "A"
    assert s.ultimas_duas_fotos(i)[1] == [_linha("1/2020")]


def test_atualizar_busca_criterios_recomecam_fotos_e_versao(store):
    i = store.criar_busca("A", Filtros(), None)
    v0 = store.obter_busca(i).versao
    store.gravar_foto(i, D, [_linha("1/2020")])

    assert store.atualizar_busca(i, "Outro nome", Filtros(), None) is False  # só renomear
    assert store.obter_busca(i).versao == v0
    assert store.ultimas_duas_fotos(i)[1] is not None

    assert store.atualizar_busca(i, "Outro nome", Filtros(), Obra(-20.0, -44.0, 5)) is True
    assert store.obter_busca(i).versao == v0 + 1
    assert store.ultimas_duas_fotos(i) == (None, None)


def test_obra_com_nome_gravada_e_lida(store):
    i = store.criar_busca("A", Filtros(), Obra(-19.92, -43.94, 80, nome="Av. Exemplo, Belo Horizonte"))
    assert store.obter_busca(i).obra.nome == "Av. Exemplo, Belo Horizonte"
    assert store.listar_buscas()[0].obra.nome == "Av. Exemplo, Belo Horizonte"


def test_obra_gravada_sem_nome_continua_legivel(tmp_path):
    s = Store(tmp_path / "app.sqlite")
    con = sqlite3.connect(tmp_path / "app.sqlite")
    with con:  # como as buscas gravadas antes do campo nome
        con.execute("INSERT INTO buscas (nome, filtros, obra, criada_em, alterada_em) VALUES "
                    "('Antiga', '{}', '{\"lat\": -19.92, \"lon\": -43.94, \"raio_km\": 80}', 'x', 'x')")
    con.close()
    b = s.obter_busca(1)
    assert b.obra == Obra(-19.92, -43.94, 80) and b.obra.nome is None


def test_mudar_so_o_nome_da_obra_mantem_fotos(store):
    i = store.criar_busca("A", Filtros(), Obra(-20.0, -44.0, 5))
    v0 = store.obter_busca(i).versao
    store.gravar_foto(i, D, [_linha("1/2020")])
    assert store.atualizar_busca(i, "A", Filtros(), Obra(-20.0, -44.0, 5, nome="Rua Nova, Betim")) is False
    b = store.obter_busca(i)
    assert b.obra.nome == "Rua Nova, Betim" and b.versao == v0
    assert store.ultimas_duas_fotos(i)[1] is not None


def test_banco_sem_coluna_versao_e_migrado(tmp_path):
    caminho = tmp_path / "app.sqlite"
    con = sqlite3.connect(caminho)
    with con:
        con.execute("CREATE TABLE buscas (id INTEGER PRIMARY KEY AUTOINCREMENT, nome TEXT NOT NULL, "
                    "filtros TEXT NOT NULL, obra TEXT, criada_em TEXT NOT NULL, alterada_em TEXT NOT NULL)")
        con.execute("INSERT INTO buscas (nome, filtros, obra, criada_em, alterada_em) "
                    "VALUES ('Antiga', '{}', NULL, 'x', 'x')")
    con.close()
    s = Store(caminho)
    assert s.obter_busca(1).versao == 1
    assert s.gravar_foto(1, D, [_linha("1/2020")], versao=1) is True


def test_gravar_foto_com_versao_desatualizada_nao_grava(store):
    i = store.criar_busca("A", Filtros(), None)
    v = store.obter_busca(i).versao
    store.atualizar_busca(i, "A", Filtros(selos=[]), None)
    assert store.gravar_foto(i, D, [_linha("1/2020")], versao=v) is False
    assert store.ultimas_duas_fotos(i) == (None, None)
    assert store.gravar_foto(i, D, [_linha("1/2020")], versao=v + 1) is True
    store.excluir_busca(i)
    assert store.gravar_foto(i, D, [_linha("1/2020")], versao=v + 1) is False


def test_foto_ilegivel_conta_como_nenhuma(store, tmp_path):
    i = store.criar_busca("A", Filtros(), None)
    store.gravar_foto(i, D, [_linha("1/2020")])
    store.gravar_foto(i, D + timedelta(days=1), [_linha("2/2020")])
    con = sqlite3.connect(tmp_path / "app.sqlite")
    with con:
        con.execute("UPDATE fotos SET dados = ? WHERE data = ?", (b"lixo", D.isoformat()))
    con.close()
    anterior, atual = store.ultimas_duas_fotos(i)
    assert anterior is None and [l.processo for l in atual] == ["2/2020"]
    assert store.foto_antes_de(i, D + timedelta(days=1)) is None


# ---------------------------------------------------------------- grupos
def test_grupos_padrao_quando_vazio(store):
    g = store.carregar_grupos()
    assert g == GRUPOS_PADRAO
    g["Areia"].append("MEXIDO")  # devolve cópia
    assert store.carregar_grupos() == GRUPOS_PADRAO


def test_salvar_grupos(store):
    store.salvar_grupos({"Meu grupo": ["AREIA", "SAIBRO"]})
    assert store.carregar_grupos() == {"Meu grupo": ["AREIA", "SAIBRO"]}


def test_ultimas_fotos_com_datas(store):
    i = store.criar_busca("A", Filtros(), None)
    assert store.ultimas_fotos(i) == []
    store.gravar_foto(i, D - timedelta(days=2), [_linha("1/2020")])
    store.gravar_foto(i, D - timedelta(days=1), [_linha("2/2020"), _linha("3/2020", no_resultado=False)])
    store.gravar_foto(i, D, [_linha("4/2020")])
    fotos = store.ultimas_fotos(i)
    assert [d for d, _ in fotos] == [D, D - timedelta(days=1)]
    assert [l.processo for l in fotos[1][1]] == ["2/2020", "3/2020"]


# ---------------------------------------------------------------- nomes de substância já vistos (aviso de nomes novos)
def test_substancias_novas_primeira_vez_vira_base_silenciosa(store, tmp_path):
    assert store.substancias_novas(["AREIA", "OURO"]) == []
    assert store.substancias_novas(["AREIA", "OURO", "TALCO", "ARGILA"]) == ["TALCO", "ARGILA"]
    # persiste entre instâncias e não muda só por consultar
    assert Store(tmp_path / "app.sqlite").substancias_novas(["AREIA", "TALCO"]) == ["TALCO"]


def test_substancias_novas_base_vazia_nao_grava_base_vazia(store):
    assert store.substancias_novas([]) == []
    assert store.substancias_novas(["AREIA"]) == []          # esta é que vira a base
    assert store.substancias_novas(["AREIA", "OURO"]) == ["OURO"]


def test_marcar_substancias_vistas(store):
    store.substancias_novas(["AREIA"])
    store.marcar_substancias_vistas(["OURO", "OURO"])
    assert store.substancias_novas(["AREIA", "OURO", "TALCO"]) == ["TALCO"]


def test_marcar_vistas_antes_da_base_nao_esconde_os_outros(store):
    store.marcar_substancias_vistas(["OURO"])
    assert store.substancias_novas(["AREIA", "OURO", "TALCO"]) == ["AREIA", "TALCO"]
