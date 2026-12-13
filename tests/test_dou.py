from datetime import date

import pytest

from prospec.dominio.dou import Evento, eh_publicacao_dou, ultima_publicacao_dou

# Descrições reais de Evento.DSEvento (docs/superpowers/specs/anm-dados-reais.md)
PUBL = [
    "AUT PESQ/ALVARÁ DE PESQUISA 03 ANOS PUBL",
    "REQ LICEN/EXIGÊNCIA PUBL - PRAZO 30 DIAS",
    "PLG/RAL RETIFICADOR EXIGÊNCIA DE APRESENTAÇÃO PUBL",
]
SEM_PUBL = [
    "REQ PESQ/DOCUMENTO DIVERSO PROTOC",
    "REQ LICEN/REQUERIMENTO LICENCIAMENTO PROTOC",
    "LICEN/INTERDIÇÃO DA LAVRA APLICADA",
    "CONC LAV/IMISSÃO DE POSSE REALIZADA",
]
TEXTO_DOU = "Determina cumprimento de exigência- RAL RETIFICADOR/Prazo 30 dias"


def ev(descricao, data=date(2020, 1, 1), publicacao_dou=None):
    return Evento(data, descricao, "1", publicacao_dou)


def test_publicacao_dou_e_opcional():
    assert Evento(None, "x", None).publicacao_dou is None


@pytest.mark.parametrize("descricao", PUBL)
def test_descricao_com_publ_e_publicacao(descricao):
    assert eh_publicacao_dou(ev(descricao)) is True


@pytest.mark.parametrize("descricao", SEM_PUBL)
@pytest.mark.parametrize("publicacao_dou", [None, "", "   "])
def test_descricao_sem_publ_e_sem_texto_dou_nao_e_publicacao(descricao, publicacao_dou):
    assert eh_publicacao_dou(ev(descricao, publicacao_dou=publicacao_dou)) is False


@pytest.mark.parametrize("descricao", SEM_PUBL)
def test_texto_dou_preenchido_e_publicacao(descricao):
    assert eh_publicacao_dou(ev(descricao, publicacao_dou=TEXTO_DOU)) is True


@pytest.mark.parametrize("descricao", ["AREA LIVRE APÓS A PUBLICAÇÃO:", "PUBLICADO EM:"])
def test_publicacao_e_publicado_nao_casam(descricao):
    assert eh_publicacao_dou(ev(descricao)) is False


def test_ultima_publicacao_e_a_mais_recente_entre_os_eventos_dou():
    eventos = [
        ev(PUBL[0], date(2019, 9, 23)),
        ev(SEM_PUBL[2], date(2021, 5, 1), TEXTO_DOU),
        ev(PUBL[1], date(2016, 3, 8)),
        ev(SEM_PUBL[0], date(2025, 1, 1)),
        ev(PUBL[2], None),
    ]
    assert ultima_publicacao_dou(eventos) == date(2021, 5, 1)


@pytest.mark.parametrize(
    "eventos",
    [[], [ev(SEM_PUBL[0])], [ev(PUBL[0], None)]],
)
def test_sem_publicacao_datada_devolve_none(eventos):
    assert ultima_publicacao_dou(eventos) is None
