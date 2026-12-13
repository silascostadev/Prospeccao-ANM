import shutil
import sqlite3
from datetime import date, timedelta

import duckdb
import pytest

from prospec.busca.filtros import Filtros, Obra
from prospec.config import Config
from prospec.salvas.mudancas import (FotoLinha, Mudancas, atualizar_busca_com_foto, comparar, criar_busca_com_foto,
                                     fotografar, recalcular_fotos, salvar_grupos_com_fotos)
from prospec.salvas.store import Store
from prospec.substancias import GRUPOS_PADRAO

HOJE = date(2026, 12, 13)        # = HOJE_EXEMPLO (base de exemplo)
APOS_999005 = date(2027, 2, 2)   # 999005/2018 vence em 01/02/2027
TODOS_SELOS = ["Válido", "Sem vencimento", "Vencido", "Sem título"]


def L(p, fase="Licenciamento", selo="Válido", venc="14/10/2029", dou=None, no_resultado=True):
    return FotoLinha(p, fase, selo, venc, dou, no_resultado)


def _vazia(m: Mudancas) -> bool:
    return not (m.novos or m.fase_mudou or m.venceram or m.nova_dou or m.sairam)


# ---------------------------------------------------------------- comparar
def test_comparar_categorias():
    anterior = [
        L("1/2020"),                                           # igual
        L("2/2020", fase="Autorização de Pesquisa"),           # muda de fase
        L("3/2020", selo="Válido", venc="01/01/2026"),          # vence
        L("4/2020", dou=date(2020, 1, 1)),                     # nova publicação
        L("5/2020", dou=None),                                 # primeira publicação
        L("6/2020"),                                           # sai
    ]
    atual = [
        L("1/2020"),
        L("2/2020", fase="Concessão de Lavra"),
        L("3/2020", selo="Vencido", venc="01/01/2026"),
        L("4/2020", dou=date(2026, 12, 1)),
        L("5/2020", dou=date(2026, 12, 2)),
        L("7/2020"),                                           # novo
    ]
    m = comparar(anterior, atual)
    assert m == Mudancas(novos={"7/2020"}, fase_mudou={"2/2020"}, venceram={"3/2020"},
                         nova_dou={"4/2020", "5/2020"}, sairam={"6/2020"})


def test_dou_mais_antiga_ou_igual_nao_conta():
    m = comparar([L("1/2020", dou=date(2026, 1, 1)), L("2/2020", dou=date(2026, 1, 1))],
                 [L("1/2020", dou=date(2026, 1, 1)), L("2/2020", dou=None)])
    assert _vazia(m)


def test_ja_vencido_antes_nao_conta_como_venceu():
    m = comparar([L("1/2020", selo="Vencido")], [L("1/2020", selo="Vencido")])
    assert m.venceram == set()
    assert _vazia(m)


def test_primeira_foto_sem_mudancas():
    m = comparar(None, [L("1/2020"), L("2/2020", selo="Vencido")])
    assert m == Mudancas(set(), set(), set(), set(), set())


def test_saiu_porque_venceu_conta_em_venceram_e_nao_em_sairam():
    # filtro padrão (sem Vencido): o processo some do resultado e a foto guarda o estado atual dele
    m = comparar([L("1/2020"), L("2/2020")],
                 [L("1/2020"), L("2/2020", selo="Vencido", no_resultado=False)])
    assert (m.venceram, m.sairam, m.novos) == ({"2/2020"}, set(), set())


def test_saiu_por_mudar_de_fase():
    m = comparar([L("1/2020", fase="Autorização de Pesquisa")],
                 [L("1/2020", fase="Requerimento de Lavra", no_resultado=False)])
    assert (m.fase_mudou, m.sairam, m.venceram) == ({"1/2020"}, {"1/2020"}, set())


def test_saiu_com_nova_publicacao_conta_em_nova_dou():
    # busca com dou="sem": a primeira publicação tira o processo do resultado
    m = comparar([L("1/2020", dou=None), L("2/2020", dou=date(2020, 1, 1))],
                 [L("1/2020", dou=date(2026, 12, 1), no_resultado=False),
                  L("2/2020", dou=date(2026, 12, 2), no_resultado=False)])
    assert (m.nova_dou, m.sairam) == ({"1/2020", "2/2020"}, {"1/2020", "2/2020"})


def test_saiu_ja_vencido_ou_sumiu_da_base_conta_em_sairam():
    m = comparar([L("1/2020", selo="Vencido"), L("2/2020")],
                 [L("1/2020", selo="Vencido", no_resultado=False)])  # 2/2020 nem está mais na base
    assert (m.sairam, m.venceram, m.fase_mudou) == ({"1/2020", "2/2020"}, set(), set())


def test_fora_do_resultado_nao_conta_como_novo_nem_como_presente():
    # 1/2020 saiu ontem (guardado fora do resultado) e voltou hoje: é novo de novo.
    # 2/2020 está fora do resultado nas duas fotos: não é novo, nem saiu, nem venceu.
    anterior = [L("1/2020", no_resultado=False), L("2/2020", selo="Válido", no_resultado=False)]
    atual = [L("1/2020"), L("2/2020", selo="Vencido", fase="Outra", no_resultado=False),
             L("3/2020", no_resultado=False)]
    m = comparar(anterior, atual)
    assert m == Mudancas(novos={"1/2020"}, fase_mudou=set(), venceram=set(), nova_dou=set(), sairam=set())


# ---------------------------------------------------------------- com a base de exemplo
@pytest.fixture
def cfg(tmp_path, base_exemplo):
    pasta = tmp_path / "dados"
    pasta.mkdir()
    shutil.copy(base_exemplo, pasta / "anm.duckdb")
    return Config(data_dir=pasta)


@pytest.fixture
def store(cfg):
    return Store(cfg.data_dir / "app.sqlite")


@pytest.fixture
def con(base_exemplo):
    c = duckdb.connect(str(base_exemplo), read_only=True)
    yield c
    c.close()


def _procs(linhas, no_resultado=True):
    return sorted(l.processo for l in linhas if l.no_resultado == no_resultado)


def test_fotografar_resultado_e_quem_saiu(con):
    f = Filtros()  # Válido + Sem vencimento
    foto1 = fotografar(con, f, None, GRUPOS_PADRAO, HOJE, None)
    assert _procs(foto1) == ["999001/2010", "999003/2015", "999005/2018"]
    assert _procs(foto1, False) == []
    l = next(x for x in foto1 if x.processo == "999001/2010")
    assert (l.fase, l.selo, l.vencimento_texto, l.dou_data) == ("Licenciamento", "Válido", "14/10/2029",
                                                                 date(2016, 3, 8))

    foto2 = fotografar(con, f, None, GRUPOS_PADRAO, APOS_999005, foto1)
    assert _procs(foto2) == ["999001/2010", "999003/2015"]
    saiu = [x for x in foto2 if not x.no_resultado]
    assert [(x.processo, x.selo) for x in saiu] == [("999005/2018", "Vencido")]


def test_recalcular_fotos_dia_a_dia(cfg, store):
    i = store.criar_busca("Padrão", Filtros(), None)
    j = store.criar_busca("Todos com obra", Filtros(selos=TODOS_SELOS), Obra(-19.995, -43.995, 150))

    recalcular_fotos(cfg, HOJE)
    for b in (i, j):
        assert _vazia(comparar(*store.ultimas_duas_fotos(b)))

    recalcular_fotos(cfg, APOS_999005)
    m = comparar(*store.ultimas_duas_fotos(i))
    assert m == Mudancas(set(), set(), {"999005/2018"}, set(), set())
    m = comparar(*store.ultimas_duas_fotos(j))
    assert m.venceram == {"999005/2018"} and m.sairam == set()

    # no dia seguinte quem saiu já não é acompanhado
    recalcular_fotos(cfg, APOS_999005 + timedelta(days=1))
    anterior, atual = store.ultimas_duas_fotos(i)
    assert _vazia(comparar(anterior, atual))
    assert _procs(atual, False) == []


def test_recalcular_duas_vezes_no_mesmo_dia_compara_com_o_dia_anterior(cfg, store):
    i = store.criar_busca("Padrão", Filtros(), None)
    recalcular_fotos(cfg, HOJE)
    recalcular_fotos(cfg, APOS_999005)
    recalcular_fotos(cfg, APOS_999005)
    assert comparar(*store.ultimas_duas_fotos(i)).venceram == {"999005/2018"}


def test_recalcular_limpa_fotos_antigas(cfg, store):
    i = store.criar_busca("Padrão", Filtros(), None)
    store.gravar_foto(i, HOJE - timedelta(days=91), [L("1/2000")])
    store.gravar_foto(i, HOJE - timedelta(days=90), [L("2/2000")])
    recalcular_fotos(cfg, HOJE)
    assert store.foto_antes_de(i, HOJE - timedelta(days=90)) is None
    assert _procs(store.foto_antes_de(i, HOJE)) == ["2/2000"]


def test_busca_quebrada_nao_impede_as_outras(cfg, store):
    ruim = store.criar_busca("Quebrada", Filtros(), None)
    boa = store.criar_busca("Boa", Filtros(), None)
    con = sqlite3.connect(cfg.data_dir / "app.sqlite")
    with con:
        con.execute("UPDATE buscas SET filtros = ? WHERE id = ?", ('{"dou": "talvez"}', ruim))
    con.close()
    with pytest.raises(Exception, match="Quebrada"):
        recalcular_fotos(cfg, HOJE)
    assert store.ultimas_duas_fotos(boa)[1] is not None
    assert store.ultimas_duas_fotos(ruim) == (None, None)


def test_recalcular_nao_grava_foto_se_criterios_mudaram_durante(cfg, store, monkeypatch):
    import prospec.salvas.mudancas as M
    editada = store.criar_busca("Editada", Filtros(), None)
    renomeada = store.criar_busca("Renomeada", Filtros(), None)
    original = M.fotografar

    def fotografar_e_editar(con, filtros, obra, grupos, hoje, anterior):
        store.atualizar_busca(editada, "Editada", Filtros(selos=[]), None)
        store.atualizar_busca(renomeada, "Novo nome", Filtros(), None)
        return original(con, filtros, obra, grupos, hoje, anterior)

    monkeypatch.setattr(M, "fotografar", fotografar_e_editar)
    recalcular_fotos(cfg, HOJE)  # não é falha
    assert store.ultimas_duas_fotos(editada) == (None, None)
    assert store.ultimas_duas_fotos(renomeada)[1] is not None


def test_recalcular_busca_excluida_durante_nao_e_falha(cfg, store, monkeypatch):
    import prospec.salvas.mudancas as M
    i = store.criar_busca("Some", Filtros(), None)
    original = M.fotografar

    def fotografar_e_excluir(*a):
        store.excluir_busca(i)
        return original(*a)

    monkeypatch.setattr(M, "fotografar", fotografar_e_excluir)
    recalcular_fotos(cfg, HOJE)
    assert store.ultimas_duas_fotos(i) == (None, None)


def test_recalcular_com_foto_anterior_ilegivel(cfg, store):
    i = store.criar_busca("Padrão", Filtros(), None)
    store.gravar_foto(i, HOJE - timedelta(days=1), [L("999001/2010")])
    con = sqlite3.connect(cfg.data_dir / "app.sqlite")
    with con:
        con.execute("UPDATE fotos SET dados = ?", (b"lixo",))
    con.close()
    recalcular_fotos(cfg, HOJE)
    anterior, atual = store.ultimas_duas_fotos(i)
    assert anterior is None and "999001/2010" in _procs(atual)


def test_recalcular_sem_buscas_cria_o_banco(cfg):
    recalcular_fotos(cfg, HOJE)
    assert Store(cfg.data_dir / "app.sqlite").listar_buscas() == []


# ---------------------------------------------------------------- foto de partida ao criar/editar
def test_criar_busca_grava_foto_de_partida(store, con):
    i = criar_busca_com_foto(store, con, "Padrão", Filtros(), None, HOJE)
    anterior, atual = store.ultimas_duas_fotos(i)
    assert anterior is None
    assert _procs(atual) == ["999001/2010", "999003/2015", "999005/2018"]


def test_criar_busca_sem_base_nao_grava_foto(store):
    i = criar_busca_com_foto(store, None, "Padrão", Filtros(), None, HOJE)
    assert store.obter_busca(i).nome == "Padrão"
    assert store.ultimas_duas_fotos(i) == (None, None)


def test_renomear_mantem_fotos(store, con):
    i = criar_busca_com_foto(store, con, "Padrão", Filtros(), None, HOJE - timedelta(days=1))
    store.gravar_foto(i, HOJE, [L("1/2000")])
    atualizar_busca_com_foto(store, con, i, "Novo nome", Filtros(), None, HOJE)
    anterior, atual = store.ultimas_duas_fotos(i)
    assert anterior is not None and _procs(atual) == ["1/2000"]
    assert store.obter_busca(i).nome == "Novo nome"


def test_salvar_grupos_recomeca_buscas_que_usam_grupo_alterado(store, con):
    usa_areia = criar_busca_com_foto(store, con, "Areia", Filtros(selos=TODOS_SELOS, substancias=["grupo:Areia"]),
                                     None, HOJE - timedelta(days=1))
    usa_cascalho = criar_busca_com_foto(store, con, "Cascalho", Filtros(substancias=["grupo:Cascalho/Saibro"]),
                                        None, HOJE - timedelta(days=1))
    usa_brita = criar_busca_com_foto(store, con, "Brita", Filtros(substancias=["grupo:Brita"]), None,
                                     HOJE - timedelta(days=1))
    sem_grupo = criar_busca_com_foto(store, con, "Sem grupo", Filtros(substancias=["AREIA"]), None,
                                     HOJE - timedelta(days=1))
    for i in (usa_areia, usa_cascalho, usa_brita, sem_grupo):
        store.gravar_foto(i, HOJE, [L("1/2000")])

    grupos = store.carregar_grupos()
    grupos["Areia"] = ["GNAISSE"]       # alterado
    del grupos["Cascalho/Saibro"]       # removido
    grupos["Novo"] = ["SAIBRO"]         # novo (nenhuma busca usa)
    recomecadas = salvar_grupos_com_fotos(store, con, grupos, HOJE)

    assert sorted(recomecadas) == sorted([usa_areia, usa_cascalho])
    assert store.carregar_grupos() == grupos
    anterior, atual = store.ultimas_duas_fotos(usa_areia)
    assert anterior is None and _procs(atual) == ["999002/2019"]  # já com o grupo novo
    assert store.ultimas_duas_fotos(usa_cascalho)[0] is None
    for i in (usa_brita, sem_grupo):
        anterior, atual = store.ultimas_duas_fotos(i)
        assert anterior is not None and _procs(atual) == ["1/2000"]


def test_salvar_grupos_sem_base_so_apaga_fotos(store):
    i = store.criar_busca("Areia", Filtros(substancias=["grupo:Areia"]), None)
    store.gravar_foto(i, HOJE, [L("1/2000")])
    assert salvar_grupos_com_fotos(store, None, {"Areia": ["SAIBRO"]}, HOJE) == [i]
    assert store.ultimas_duas_fotos(i) == (None, None)


@pytest.mark.parametrize("filtros, obra", [
    (Filtros(selos=TODOS_SELOS), None),
    (Filtros(), Obra(-19.995, -43.995, 150)),
])
def test_editar_criterios_recomeca_as_fotos(store, con, filtros, obra):
    i = criar_busca_com_foto(store, con, "Padrão", Filtros(), None, HOJE - timedelta(days=2))
    store.gravar_foto(i, HOJE - timedelta(days=1), [L("1/2000")])
    atualizar_busca_com_foto(store, con, i, "Padrão", filtros, obra, HOJE)
    anterior, atual = store.ultimas_duas_fotos(i)
    assert anterior is None
    assert "999001/2010" in _procs(atual)
    b = store.obter_busca(i)
    assert (b.filtros, b.obra) == (filtros, obra)
