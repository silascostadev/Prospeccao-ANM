"""Instalar.bat e constraints.txt: outro PC recebe as versões validadas e a tarefa diária."""
from importlib.metadata import version
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
VALIDADAS = {
    "duckdb": "2.0.1", "pandas": "3.1.2", "fastapi": "0.168.0", "starlette": "1.10.0", "uvicorn": "0.56.0",
    "shapely": "2.2.0", "pyogrio": "0.13.0", "geopandas": "1.2.1", "pyproj": "3.8.0", "numpy": "2.5.5",
    "openpyxl": "3.1.5", "httpx": "0.29.0",
}


def _pins() -> dict[str, str]:
    pins = {}
    for linha in (RAIZ / "constraints.txt").read_text(encoding="utf-8").splitlines():
        linha = linha.split("#", 1)[0].strip()
        if linha:
            nome, versao = linha.split("==")
            pins[nome.lower().replace("_", "-")] = versao
    return pins


@pytest.mark.parametrize("pacote", sorted(VALIDADAS))
def test_constraints_fixa_versao_validada(pacote):
    assert _pins()[pacote] == VALIDADAS[pacote]


def test_constraints_igual_ao_ambiente():
    for nome, versao in _pins().items():
        assert version(nome) == versao, nome


def test_instalar_usa_constraints_e_agenda_tarefa():
    bat = (RAIZ / "Instalar.bat").read_text(encoding="utf-8")
    assert "-c constraints.txt" in bat
    assert "-m prospec.agendador" in bat
    assert bat.index("pip install") < bat.index("-m prospec.agendador")
