from prospec.substancias import GRUPOS_PADRAO, expandir, nomes_sem_grupo


def test_expandir_grupo_e_nome_exato():
    resultado = expandir(["grupo:Brita", "AREIA"], GRUPOS_PADRAO)
    assert "GNAISSE" in resultado
    assert "AREIA" in resultado


def test_expandir_grupo_inexistente_vazio():
    assert expandir(["grupo:Inexistente"], {}) == set()


def test_nomes_sem_grupo():
    assert nomes_sem_grupo({"AREIA", "OURO"}, GRUPOS_PADRAO) == {"OURO"}


def test_grupos_padrao_tem_as_tres_chaves():
    assert set(GRUPOS_PADRAO) == {"Areia", "Brita", "Cascalho/Saibro"}


def test_brita_conjunto_exato():
    esperado = {
        "GRANITO", "BASALTO", "GNAISSE", "DIABÁSIO", "MIGMATITO", "GABRO",
        "CHARNOQUITO", "DIORITO", "GRANODIORITO",
        "GRANITO P/ BRITA", "BASALTO P/ BRITA", "DIABÁSIO P/ BRITA",
        "GNAISSE P/ BRITA", "MIGMATITO P/ BRITA", "CALCÁRIO P/ BRITA",
        "DIORITO P/ BRITA", "GRANODIORITO P/ BRITA", "MONZONITO P/ BRITA",
        "SIENITO P/ BRITA", "BRITA DE GRANITO",
        "GRANITO GNÁISSICO", "CALCÁRIO", "QUARTZITO", "SIENITO",
    }
    assert set(GRUPOS_PADRAO["Brita"]) == esperado


def test_areia_conjunto_exato():
    esperado = {
        "AREIA", "AREIA DE FUNDIÇÃO", "AREIA QUARTZOSA", "AREIA INDUSTRIAL",
        "AREIA P/ VIDRO", "AREIA COMUM", "AREIA ALUVIONAR", "AREIA LAVADA",
        "AREIA IN NATURA", "AREIA FLUVIAL", "AREIA P/ FILTROS",
        "AREIA P/ JATEAMENTO", "AREIA P/ PERFURAÇÃO", "AREIA DE BARRANCO",
        "AREIA SILICOSA", "AREIA FINA",
    }
    assert set(GRUPOS_PADRAO["Areia"]) == esperado


def test_areia_monazitica_fica_fora_do_grupo():
    assert "AREIA MONAZÍTICA" not in GRUPOS_PADRAO["Areia"]


def test_cascalho_saibro_exclui_minerios():
    cascalho = set(GRUPOS_PADRAO["Cascalho/Saibro"])
    assert {"CASCALHO", "SAIBRO", "LATERITA", "SEIXOS"} <= cascalho
    assert not any(
        nome.endswith(("DIAMANTÍFERO", "AURÍFERO", "ESTANÍFERO"))
        for nome in cascalho
    )


def test_grupos_nao_se_sobrepoem():
    nomes = [n for grupo in GRUPOS_PADRAO.values() for n in grupo]
    assert len(nomes) == len(set(nomes))
