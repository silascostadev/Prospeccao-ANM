from prospec.ordem_colunas import CHAVES_PADRAO, normalizar_colunas


def test_padrao_quando_vazio():
    assert normalizar_colunas(None) == list(CHAVES_PADRAO)
    assert normalizar_colunas([]) == list(CHAVES_PADRAO)


def test_faltantes_entram_depois_do_precedente():
    assert normalizar_colunas(["c", "a"], padrao=["a", "b", "c", "d"]) == ["c", "d", "a", "b"]
    assert normalizar_colunas(["b"], padrao=["a", "b", "c"]) == ["a", "b", "c"]


def test_descarta_desconhecidas_e_repetidas():
    assert normalizar_colunas(["b", "x", "a", "b"], padrao=["a", "b"]) == ["b", "a"]


def test_com_chaves_reais():
    r = normalizar_colunas(["distancia_km", "processo"])
    assert r == ["distancia_km", *CHAVES_PADRAO[:-1]]
