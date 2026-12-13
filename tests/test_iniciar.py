"""Iniciar.bat -> python -m prospec.iniciar: servidor em 127.0.0.1:<porta> e navegador."""
import socket

import httpx
import pytest

from prospec import iniciar
from prospec.config import Config


class _Resp:
    def __init__(self, status, dados):
        self.status_code = status
        self._dados = dados

    def json(self):
        if isinstance(self._dados, Exception):
            raise self._dados
        return self._dados


STATUS_OK = _Resp(200, {"ultima_ok": None, "base_disponivel": True, "atualizando": False})


def _get_recusado(*a, **k):
    raise httpx.ConnectError("recusada")


@pytest.fixture
def cfg(tmp_path):
    return Config(data_dir=tmp_path, porta=8999)


def test_url_usa_127_0_0_1_e_a_porta_da_config(cfg):
    assert iniciar.url_do_app(cfg) == "http://127.0.0.1:8999/"


def test_app_rodando_reconhece_o_status_do_app():
    chamadas = []

    def get(url, **kw):
        chamadas.append(url)
        return STATUS_OK

    assert iniciar.app_rodando(8999, get=get) is True
    assert chamadas == ["http://127.0.0.1:8999/api/status"]


@pytest.mark.parametrize("get", [
    _get_recusado,
    lambda *a, **k: _Resp(404, {"detail": "x"}),
    lambda *a, **k: _Resp(200, ValueError("não é JSON")),
    lambda *a, **k: _Resp(200, {"outra": "coisa"}),
    lambda *a, **k: _Resp(200, ["lista"]),
])
def test_app_rodando_falso_para_outro_programa_ou_nada(get):
    assert iniciar.app_rodando(8999, get=get) is False


def test_segunda_vez_so_abre_o_navegador(cfg, capsys):
    abertos, rodou = [], []
    codigo = iniciar.main(cfg, get=lambda *a, **k: STATUS_OK, abrir=abertos.append,
                          rodar=lambda *a, **k: rodou.append(1))
    assert codigo == 0
    assert abertos == ["http://127.0.0.1:8999/"]
    assert rodou == []
    assert "já está aberto" in capsys.readouterr().out


def test_porta_ocupada_por_outro_programa(cfg, capsys):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        cfg.porta = s.getsockname()[1]
        abertos, rodou = [], []
        codigo = iniciar.main(cfg, get=_get_recusado, abrir=abertos.append,
                              rodar=lambda *a, **k: rodou.append(1))
    assert codigo == 1
    assert abertos == [] and rodou == []
    saida = capsys.readouterr().out
    assert "ERRO" in saida and str(cfg.porta) in saida and "config.json" in saida


def test_primeira_vez_roda_o_servidor_e_abre_o_navegador_quando_responde(cfg, monkeypatch):
    with socket.socket() as s:  # uma porta livre
        s.bind(("127.0.0.1", 0))
        cfg.porta = s.getsockname()[1]
    no_ar = {"sim": False}
    abertos, args_rodar = [], {}

    def get(*a, **k):
        if no_ar["sim"]:
            return STATUS_OK
        raise httpx.ConnectError("recusada")

    def rodar(app, **kw):
        args_rodar.update(kw, app=app)
        no_ar["sim"] = True           # o servidor "sobe"...
        for _ in range(200):           # ...e fica no ar até o navegador ser aberto
            if abertos:
                break
            iniciar.time.sleep(0.01)

    monkeypatch.setattr(iniciar, "_INTERVALO_S", 0.01)
    codigo = iniciar.main(cfg, get=get, abrir=abertos.append, rodar=rodar,
                          criar_app=lambda c: ("app", c))
    assert codigo == 0
    assert abertos == [f"http://127.0.0.1:{cfg.porta}/"]
    assert args_rodar["host"] == "127.0.0.1" and args_rodar["port"] == cfg.porta
    assert args_rodar["app"] == ("app", cfg)
