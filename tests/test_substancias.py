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


def test_brita_inclui_nomes_decididos_pelo_usuario():
    brita = set(GRUPOS_PADRAO["Brita"])
    esperados = {
        "GRANITO", "BASALTO", "GNAISSE", "DIABÁSIO", "MIGMATITO", "GABRO",
        "CHARNOQUITO", "DIORITO", "GRANODIORITO",
        "GRANITO P/ BRITA", "BASALTO P/ BRITA", "DIABÁSIO P/ BRITA",
        "GNAISSE P/ BRITA", "MIGMATITO P/ BRITA", "CALCÁRIO P/ BRITA",
        "DIORITO P/ BRITA", "BRITA DE GRANITO",
        "GRANITO GNÁISSICO", "CALCÁRIO", "QUARTZITO", "SIENITO",
    }
    assert esperados <= brita


def test_areia_contem_todos_os_nomes_areia():
    areia = set(GRUPOS_PADRAO["Areia"])
    assert all(nome.startswith("AREIA") for nome in areia)
    assert {"AREIA", "AREIA QUARTZOSA", "AREIA P/ VIDRO", "AREIA FINA"} <= areia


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
