import pytest

from prospec.anm import colunas
from prospec.anm.colunas import normalizar_processo


@pytest.mark.parametrize(
    "entrada, esperado",
    [
        ("831.204/2019", "831204/2019"),  # DSProcesso do SCM e do SIGMINE
        ("831204/2019", "831204/2019"),  # PROCESSO do SIGMINE
        ("001.341/1935", "1341/1935"),  # zeros à esquerda somem
        ("1341/1935", "1341/1935"),
        ("000.002/1959", "2/1959"),
        ("  860.366/2014 ", "860366/2014"),
    ],
)
def test_normalizar_processo(entrada, esperado):
    assert normalizar_processo(entrada) == esperado


@pytest.mark.parametrize("ruim", ["", "831204", "83.12.04/2019", "abc/2019", "831204/19", "1234567/2019"])
def test_normalizar_processo_rejeita_formato_desconhecido(ruim):
    with pytest.raises(ValueError):
        normalizar_processo(ruim)


def test_situacoes_classificadas_sem_sobreposicao():
    assert colunas.SITUACOES_EM_VIGOR.isdisjoint(colunas.SITUACOES_FORA_VIGOR)
    assert len(colunas.SITUACOES_EM_VIGOR | colunas.SITUACOES_FORA_VIGOR) == 13


def test_decodificar_scm_cp1252_com_bytes_indefinidos():
    # 0xE3 = ã, 0x96 = travessão no cp1252; 0x81 e 0x90 não existem no cp1252
    bruto = b"Concess\xe3o \x96 X\x81Y\x90Z"
    assert colunas.decodificar_scm(bruto) == "Concessão – X\x81Y\x90Z"


def test_decodificar_scm_texto_comum():
    assert colunas.decodificar_scm(b"1;Titular\\Requerente\r\n") == "1;Titular\\Requerente\r\n"


def test_formato_csv_sem_aspas():
    assert colunas.SCM_ASPAS == ""
    assert colunas.SCM_ESCAPE == ""


def test_regra_dou():
    assert colunas.DOU_REGRA.search("AUT PESQ/ALVARÁ DE PESQUISA 03 ANOS PUBL")
    assert colunas.DOU_REGRA.search("REQ LICEN/EXIGÊNCIA PUBL - PRAZO 30 DIAS")
    assert not colunas.DOU_REGRA.search("AUT PESQ/AREA LIVRE 30 DIAS APÓS PUBLICAÇÃO:")
    assert not colunas.DOU_REGRA.search("DOCUMENTO DIVERSO PROTOC")
