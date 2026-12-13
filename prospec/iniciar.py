"""Inicia o app (usado pelo Iniciar.bat): servidor em 127.0.0.1:<porta da config> e o navegador.

Se o app já está rodando nessa porta, só abre o navegador. Se outro programa ocupa a porta, mostra
um erro em português dizendo como mudar a porta (config.json na pasta de dados).
"""
from __future__ import annotations

import socket
import sys
import threading
import time
import webbrowser
from typing import Callable

import httpx

from prospec.config import Config, load_config

HOST = "127.0.0.1"
_INTERVALO_S = 0.25   # espera entre tentativas de ver se o servidor já responde
_ESPERA_MAX_S = 60.0  # o navegador abre assim que o servidor responde (ou desiste depois disso)


def url_do_app(cfg: Config) -> str:
    return f"http://{HOST}:{cfg.porta}/"


def app_rodando(porta: int, get: Callable = httpx.get) -> bool:
    """True se quem responde na porta é este app (pelo formato de /api/status)."""
    try:
        r = get(f"http://{HOST}:{porta}/api/status", timeout=2.0, trust_env=False)
        if r.status_code != 200:
            return False
        dados = r.json()
    except (httpx.HTTPError, ValueError, OSError):
        return False
    return isinstance(dados, dict) and "base_disponivel" in dados


def _porta_livre(porta: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind((HOST, porta))
        except OSError:
            return False
    return True


def _abrir_quando_pronto(cfg: Config, get: Callable, abrir: Callable) -> None:
    limite = time.monotonic() + _ESPERA_MAX_S
    while time.monotonic() < limite:
        if app_rodando(cfg.porta, get=get):
            abrir(url_do_app(cfg))
            return
        time.sleep(_INTERVALO_S)
    print(f"O navegador não foi aberto automaticamente. Abra {url_do_app(cfg)} manualmente.", flush=True)


def _criar_app(cfg: Config):
    from prospec.web.app import create_app
    return create_app(cfg)


def _rodar(app, **kw) -> None:
    import uvicorn
    uvicorn.run(app, **kw)


def main(cfg: Config | None = None, *, get: Callable = httpx.get, abrir: Callable = webbrowser.open,
         rodar: Callable = _rodar, criar_app: Callable = _criar_app) -> int:
    if cfg is None:
        try:
            cfg = load_config()
        except (OSError, ValueError) as e:
            print(f"ERRO: não foi possível ler o arquivo config.json da pasta de dados ({e}).", flush=True)
            return 1
    url = url_do_app(cfg)
    if app_rodando(cfg.porta, get=get):
        print(f"O Prospecção ANM já está aberto em {url}. Abrindo o navegador...", flush=True)
        abrir(url)
        return 0
    if not _porta_livre(cfg.porta):
        print(f"ERRO: a porta {cfg.porta} já está sendo usada por outro programa.\n"
              f"Feche esse programa ou mude o valor de \"porta\" no arquivo config.json "
              f"da pasta {cfg.data_dir} e abra o Iniciar.bat novamente.", flush=True)
        return 1
    app = criar_app(cfg)
    threading.Thread(target=_abrir_quando_pronto, args=(cfg, get, abrir), daemon=True).start()
    print(f"Prospecção ANM rodando em {url}\nDeixe esta janela aberta enquanto usa o app; "
          f"feche-a para encerrar.", flush=True)
    rodar(app, host=HOST, port=cfg.porta, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
