from datetime import date
from itertools import permutations

import pytest

from prospec.anm.colunas import SITUACOES_EM_VIGOR, SITUACOES_FORA_VIGOR
from prospec.dominio.validade import Selo, Titulo, classificar

HOJE = date(2026, 12, 13)
V = sorted(SITUACOES_EM_VIGOR)[0]
F = sorted(SITUACOES_FORA_VIGOR)[0]


def um(vencimento, situacao=V, publicacao=date(2020, 1, 1)):
    return classificar([Titulo(situacao, publicacao, vencimento)], HOJE)


def test_textos_dos_selos():
    assert [s.value for s in Selo] == ["Válido", "Sem vencimento", "Vencido", "Sem título"]


@pytest.mark.parametrize("vencimento", ["22/08/2029", "2029-08-22", " 2029-08-22 "])
def test_vencimento_futuro_valido(vencimento):
    r = um(vencimento)
    assert r.selo == Selo.VALIDO
    assert r.vencimento == date(2029, 8, 22)
    assert r.vencimento_texto == "22/08/2029"
    assert r.avisos == []


@pytest.mark.parametrize("vencimento", ["13/12/2026", "2026-12-13"])
def test_vencimento_hoje_valido(vencimento):
    assert um(vencimento).selo == Selo.VALIDO


@pytest.mark.parametrize("vencimento", ["12/12/2026", "2026-12-12"])
def test_vencimento_passado_vencido(vencimento):
    r = um(vencimento)
    assert r.selo == Selo.VENCIDO
    assert r.vencimento == date(2026, 12, 12)
    assert r.vencimento_texto == "12/12/2026"


@pytest.mark.parametrize("vencimento", ["INDETERMINADO", " indeterminado ", "Indeterminada"])
def test_indeterminado_variacoes(vencimento):
    r = um(vencimento)
    assert r.selo == Selo.VALIDO
    assert r.vencimento is None
    assert r.vencimento_texto == "Indeterminado"
    assert r.avisos == []


@pytest.mark.parametrize("vencimento", [None, "", "   "])
def test_vencimento_em_branco(vencimento):
    r = um(vencimento)
    assert r.selo == Selo.SEM_VENCIMENTO
    assert r.vencimento is None
    assert r.vencimento_texto == "—"
    assert r.avisos == []


@pytest.mark.parametrize("vencimento", ["xx", "31/02/2029", "2029-13-01", "20290822", "a definir"])
def test_vencimento_ilegivel_sem_vencimento_com_aviso(vencimento):
    r = um(vencimento)
    assert r.selo == Selo.SEM_VENCIMENTO
    assert r.vencimento is None
    assert r.vencimento_texto == "—"
    assert any(vencimento in a for a in r.avisos)


def test_sem_titulos():
    r = classificar([], HOJE)
    assert r.selo == Selo.SEM_TITULO
    assert (r.vencimento, r.vencimento_texto, r.avisos) == (None, "—", [])


@pytest.mark.parametrize("situacao", sorted(SITUACOES_FORA_VIGOR))
def test_titulo_cancelado_com_data_futura_nao_e_valido(situacao):
    r = um("22/08/2029", situacao=situacao)
    assert r.selo == Selo.SEM_TITULO
    assert (r.vencimento, r.vencimento_texto, r.avisos) == (None, "—", [])


@pytest.mark.parametrize("situacao", sorted(SITUACOES_EM_VIGOR))
def test_todas_as_situacoes_em_vigor_podem_ser_validas(situacao):
    assert um("22/08/2029", situacao=situacao).selo == Selo.VALIDO


@pytest.mark.parametrize("situacao", ["XYZ", None, ""])
def test_situacao_desconhecida_nunca_valido(situacao):
    r = um("22/08/2029", situacao=situacao)
    assert r.selo == Selo.SEM_TITULO
    assert any(repr(situacao) in a for a in r.avisos)


def test_situacao_desconhecida_em_ato_antigo_tambem_gera_aviso():
    r = classificar(
        [Titulo("XYZ", date(2010, 1, 1), "22/08/2029"), Titulo(V, date(2020, 1, 1), "22/08/2029")],
        HOJE,
    )
    assert r.selo == Selo.VALIDO
    assert any("XYZ" in a for a in r.avisos)


def test_varios_titulos_usa_mais_recente_em_vigor():
    titulos = [
        Titulo(V, date(2010, 1, 1), "01/01/2015"),
        Titulo(V, date(2020, 1, 1), "01/01/2030"),
    ]
    for ordem in permutations(titulos):
        r = classificar(list(ordem), HOJE)
        assert r.selo == Selo.VALIDO
        assert r.vencimento == date(2030, 1, 1)


@pytest.mark.parametrize("situacao", [F, None, "XYZ"])
def test_ato_mais_recente_fora_de_vigor_deixa_sem_titulo(situacao):
    titulos = [
        Titulo(V, date(2010, 1, 1), "01/01/2030"),
        Titulo(situacao, date(2020, 1, 1), None),
    ]
    for ordem in permutations(titulos):
        assert classificar(list(ordem), HOJE).selo == Selo.SEM_TITULO


def test_empate_na_data_mais_recente_com_um_fora_de_vigor_deixa_sem_titulo():
    titulos = [
        Titulo(V, date(2010, 1, 1), "01/01/2030"),
        Titulo(V, date(2020, 1, 1), "01/01/2030"),
        Titulo(F, date(2020, 1, 1), None),
    ]
    for ordem in permutations(titulos):
        assert classificar(list(ordem), HOJE).selo == Selo.SEM_TITULO


@pytest.mark.parametrize(
    "vencimentos, esperado",
    [
        (["01/01/2030", "01/01/2020"], Selo.VENCIDO),
        (["01/01/2030", None], Selo.SEM_VENCIMENTO),
        ([None, "01/01/2020"], Selo.VENCIDO),
        (["01/01/2030", "ilegivel"], Selo.SEM_VENCIMENTO),
    ],
)
def test_empate_em_vigor_vale_o_pior_resultado(vencimentos, esperado):
    titulos = [Titulo(V, date(2020, 1, 1), v) for v in vencimentos]
    for ordem in permutations(titulos):
        assert classificar(list(ordem), HOJE).selo == esperado


def test_empate_entre_validos_usa_o_vencimento_mais_proximo():
    titulos = [
        Titulo(V, date(2020, 1, 1), v) for v in ["Indeterminado", "01/01/2031", "01/01/2030"]
    ]
    for ordem in permutations(titulos):
        assert classificar(list(ordem), HOJE).vencimento == date(2030, 1, 1)


def test_data_de_publicacao_ausente_conta_como_a_mais_antiga():
    r = classificar(
        [Titulo(F, None, None), Titulo(V, date(1934, 5, 29), "01/01/2030")],
        HOJE,
    )
    assert r.selo == Selo.VALIDO

    r = classificar(
        [Titulo(V, None, "01/01/2030"), Titulo(V, date(1934, 5, 29), "01/01/2020")],
        HOJE,
    )
    assert r.selo == Selo.VENCIDO


def test_todos_sem_data_de_publicacao_empatam():
    assert classificar([Titulo(V, None, "01/01/2030"), Titulo(F, None, None)], HOJE).selo == Selo.SEM_TITULO
    assert classificar([Titulo(V, None, "01/01/2030"), Titulo(V, None, None)], HOJE).selo == Selo.SEM_VENCIMENTO
