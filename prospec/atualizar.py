"""Atualização diária da base da ANM.

Fluxo: baixa os zips para data_dir/staging -> monta anm.new.duckdb (construir_base) -> troca
anm.duckdb por os.replace -> pos_carga(cfg, hoje) -> grava status.json.

Garantias:
- qualquer falha antes da troca mantém o anm.duckdb anterior intacto; o erro (em português) vai
  para status.json["erro"] e `ultima_ok` não muda;
- só uma atualização por vez (trava em data_dir/atualizar.lock, liberada pelo sistema operacional
  se o processo morrer); `atualizacao_em_andamento(cfg)` diz ao app web se há uma em curso;
- status.json é gravado de forma atômica; um arquivo corrompido é tratado como ausente;
- roda sem console (pythonw.exe): o registro vai para data_dir/atualizar.log (tamanho limitado).

Linha de comando: python -m prospec.atualizar [--se-desatualizado]
"""
from __future__ import annotations

import argparse
import json
import logging
import logging.handlers
import os
import shutil
import sys
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Callable

import duckdb

from prospec.anm.carga import FormatoANMError, construir_base
from prospec.anm.download import URL_SCM, URL_SIGMINE, DownloadError, baixar
from prospec.config import Config, load_config

ARQ_BASE = "anm.duckdb"
ARQ_NOVA = "anm.new.duckdb"
ARQ_STATUS = "status.json"
ARQ_TRAVA = "atualizar.lock"
ARQ_LOG = "atualizar.log"
PASTA_STAGING = "staging"
LOG_MAX_BYTES = 1024 * 1024
LOG_BACKUPS = 2
# O app web abre anm.duckdb só para leitura a cada requisição; no Windows o os.replace falha
# enquanto ele estiver aberto. Tenta de novo por este tempo antes de desistir.
ESPERA_TROCA_S = 120.0
INTERVALO_TROCA_S = 0.5
ESPERA_TRAVA_S = 2.0  # cobre a verificação momentânea de atualizacao_em_andamento
IDADE_MAXIMA = timedelta(hours=24)
# Prazo total dos dois downloads juntos, além do limite por leitura do baixar (um servidor que
# manda dados a conta-gotas nunca estoura o limite por leitura).
PRAZO_DOWNLOADS_S = 60 * 60.0

log = logging.getLogger("prospec.atualizar")


@dataclass
class RelatorioAtualizacao:
    ok: bool
    data_base: datetime | None
    erro: str | None
    avisos: list[str] = field(default_factory=list)


class AtualizacaoError(Exception):
    """Falha da atualização com mensagem já pronta para o usuário."""


# =============================================================================
# status.json
# =============================================================================
def _status_vazio() -> dict:
    return {"ultima_ok": None, "ultima_tentativa": None, "erro": None, "avisos": [],
            "situacoes_desconhecidas": [], "erro_recalculo": None}


def ler_status(cfg: Config) -> dict:
    """Conteúdo de data_dir/status.json; ausente ou corrompido -> tudo vazio."""
    st = _status_vazio()
    try:
        dados = json.loads((Path(cfg.data_dir) / ARQ_STATUS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return st
    if not isinstance(dados, dict):
        return st
    for chave in ("ultima_ok", "ultima_tentativa", "erro", "erro_recalculo"):
        if isinstance(dados.get(chave), str):
            st[chave] = dados[chave]
    if isinstance(dados.get("avisos"), list):
        st["avisos"] = [str(a) for a in dados["avisos"]]
    if isinstance(dados.get("situacoes_desconhecidas"), list):
        st["situacoes_desconhecidas"] = [
            {"situacao": s["situacao"], "processos": s["processos"]} for s in dados["situacoes_desconhecidas"]
            if isinstance(s, dict) and isinstance(s.get("situacao"), str)
            and type(s.get("processos")) is int]
    return st


def _gravar_status(cfg: Config, st: dict) -> None:
    destino = Path(cfg.data_dir) / ARQ_STATUS
    tmp = destino.with_name(destino.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    _substituir(tmp, destino, espera=5.0)


def _data(texto: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(texto) if texto else None
    except ValueError:
        return None


def precisa_atualizar(cfg: Config, agora: datetime) -> bool:
    """Verdadeiro sem atualização boa registrada, com ela mais velha que 24 h, ou sem anm.duckdb."""
    ultima = _data(ler_status(cfg)["ultima_ok"])
    if ultima is None or not (Path(cfg.data_dir) / ARQ_BASE).is_file():
        return True
    return agora - ultima > IDADE_MAXIMA


# =============================================================================
# Trava (uma atualização por vez)
# =============================================================================
class _Trava:
    """Bloqueio de 1 byte em data_dir/atualizar.lock.

    O bloqueio é do sistema operacional: se o processo morrer, ele some junto, e o arquivo que
    sobrar não impede a próxima execução.
    """

    def __init__(self, caminho: Path):
        self.caminho = caminho
        self._f = None

    def tentar(self) -> bool:
        f = open(self.caminho, "a+b")
        try:
            f.seek(0)
            if sys.platform == "win32":
                import msvcrt
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            f.close()
            return False
        self._f = f
        return True

    def adquirir(self, espera: float) -> bool:
        limite = time.monotonic() + espera
        while not self.tentar():
            if time.monotonic() >= limite:
                return False
            time.sleep(0.1)
        return True

    def liberar(self) -> None:
        if self._f is None:
            return
        try:
            self._f.seek(0)
            if sys.platform == "win32":
                import msvcrt
                msvcrt.locking(self._f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self._f.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        finally:
            self._f.close()
            self._f = None


def atualizacao_em_andamento(cfg: Config) -> bool:
    """Para o app web: há uma atualização rodando agora (neste ou em outro processo)?"""
    pasta = Path(cfg.data_dir)
    if not pasta.is_dir():
        return False
    trava = _Trava(pasta / ARQ_TRAVA)
    try:
        if trava.tentar():
            trava.liberar()
            return False
    except OSError:
        return False
    return True


# =============================================================================
# Atualização
# =============================================================================
def atualizar(cfg: Config, hoje: date | None = None, baixar_fn=baixar,
              pos_carga: Callable[[Config, date], object] | None = None) -> RelatorioAtualizacao:
    inicio = datetime.now()
    hoje = hoje or inicio.date()
    pasta = Path(cfg.data_dir)
    pasta.mkdir(parents=True, exist_ok=True)
    handler = _ligar_log(pasta)
    trava = _Trava(pasta / ARQ_TRAVA)
    try:
        if not trava.adquirir(ESPERA_TRAVA_S):
            msg = "Já existe uma atualização em andamento; esta foi ignorada."
            log.warning(msg)
            return RelatorioAtualizacao(False, _data(ler_status(cfg)["ultima_ok"]), msg, [])
        try:
            return _atualizar_com_trava(cfg, pasta, hoje, inicio, baixar_fn, pos_carga)
        finally:
            trava.liberar()
    finally:
        _desligar_log(handler)


def _atualizar_com_trava(cfg, pasta: Path, hoje: date, inicio: datetime, baixar_fn,
                         pos_carga) -> RelatorioAtualizacao:
    st = ler_status(cfg)
    st["ultima_tentativa"] = inicio.isoformat(timespec="seconds")
    log.info("atualização iniciada (hoje=%s, pasta=%s)", hoje.isoformat(), pasta)
    try:
        avisos, situacoes = _baixar_montar_trocar(pasta, hoje, baixar_fn)
    except Exception as e:
        erro = _mensagem(e)
        log.error("atualização falhou: %s", erro, exc_info=not isinstance(e, (AtualizacaoError, DownloadError,
                                                                               FormatoANMError)))
        st["erro"] = erro
        _gravar_status_seguro(cfg, st)
        return RelatorioAtualizacao(False, _data(st["ultima_ok"]), erro, [])

    data_base = datetime.now().replace(microsecond=0)
    erro_recalculo = None
    if pos_carga is not None:
        try:
            pos_carga(cfg, hoje)
        except Exception as e:
            erro_recalculo = (f"A base foi atualizada, mas o recálculo das buscas salvas falhou: {str(e).rstrip('.')}. "
                              "As mudanças das buscas salvas podem estar incompletas até a próxima atualização.")
            log.error(erro_recalculo, exc_info=True)
            avisos.append(erro_recalculo)
    st.update(ultima_ok=data_base.isoformat(), erro=None, avisos=avisos, erro_recalculo=erro_recalculo,
              situacoes_desconhecidas=[{"situacao": s, "processos": n} for s, n in situacoes.items()])
    _gravar_status_seguro(cfg, st)
    log.info("atualização concluída em %.0f s (%d aviso(s))", (datetime.now() - inicio).total_seconds(),
             len(avisos))
    return RelatorioAtualizacao(True, data_base, None, avisos)


def _baixar_montar_trocar(pasta: Path, hoje: date, baixar_fn) -> tuple[list[str], dict[str, int]]:
    staging = pasta / PASTA_STAGING
    nova = pasta / ARQ_NOVA
    _limpar_sobras(pasta, staging, nova)
    staging.mkdir(parents=True, exist_ok=True)
    try:
        arquivos = []
        limite = time.monotonic() + PRAZO_DOWNLOADS_S
        for url in (URL_SIGMINE, URL_SCM):
            t = time.monotonic()
            destino = staging / url.rsplit("/", 1)[-1]
            if limite - t <= 0:
                raise DownloadError(f"os downloads passaram do limite de {PRAZO_DOWNLOADS_S / 60:.0f} minutos "
                                    f"({destino.name} não foi baixado)")
            caminho = Path(baixar_fn(url, destino, prazo=limite - t))
            log.info("baixado %s (%d bytes, %.0f s)", caminho.name, caminho.stat().st_size, time.monotonic() - t)
            arquivos.append(caminho)

        t = time.monotonic()
        rel = construir_base(arquivos[0], arquivos[1], nova, hoje)
        log.info("base montada: %d processos, %d aviso(s), %.0f s", rel.n_processos, len(rel.avisos),
                 time.monotonic() - t)
        _conferir_base_nova(nova)
        _trocar_base(nova, pasta / ARQ_BASE)
        log.info("base substituída")
        return list(rel.avisos), dict(rel.situacoes_desconhecidas)
    finally:
        _limpar_sobras(pasta, staging, nova)


def _limpar_sobras(pasta: Path, staging: Path, nova: Path) -> None:
    """Remove o que uma execução interrompida pode ter deixado (só com a trava em mãos)."""
    if staging.exists():
        for item in staging.iterdir():
            if item.is_dir():
                shutil.rmtree(item, ignore_errors=True)
            else:
                _apagar(item)
    _apagar(nova)
    _apagar(nova.with_name(nova.name + ".wal"))
    for tmp in pasta.glob(f".{ARQ_NOVA}.carga-*"):
        shutil.rmtree(tmp, ignore_errors=True)


def _apagar(caminho: Path) -> None:
    try:
        caminho.unlink(missing_ok=True)
    except OSError as e:
        log.warning("não foi possível apagar %s: %s", caminho, e)


def _conferir_base_nova(nova: Path) -> None:
    try:
        con = duckdb.connect(str(nova), read_only=True)
        try:
            n = con.execute("SELECT count(*) FROM processos").fetchone()[0]
        finally:
            con.close()
    except duckdb.Error as e:
        raise AtualizacaoError(f"A base nova não pôde ser aberta para conferência: {e}") from e
    if n == 0:
        raise AtualizacaoError("A base nova ficou sem nenhum processo; a base anterior foi mantida.")


def _substituir(origem: Path, destino: Path, espera: float) -> None:
    """os.replace com novas tentativas enquanto o destino estiver em uso (PermissionError no Windows)."""
    limite = time.monotonic() + espera
    while True:
        try:
            os.replace(origem, destino)
            return
        except PermissionError:
            if time.monotonic() >= limite:
                raise
            time.sleep(INTERVALO_TROCA_S)


def _trocar_base(nova: Path, base: Path) -> None:
    try:
        _substituir(nova, base, ESPERA_TROCA_S)
    except PermissionError as e:
        raise AtualizacaoError(
            f"Não foi possível substituir a base: o arquivo {base.name} está em uso há mais de "
            f"{ESPERA_TROCA_S:.0f} s. A base anterior foi mantida; a próxima atualização tentará de novo."
        ) from e


def _gravar_status_seguro(cfg: Config, st: dict) -> None:
    try:
        _gravar_status(cfg, st)
    except Exception:
        log.exception("não foi possível gravar %s", ARQ_STATUS)


def _mensagem(e: BaseException) -> str:
    if isinstance(e, AtualizacaoError):
        return str(e)
    if isinstance(e, DownloadError):
        return f"Falha no download dos dados da ANM: {e}"
    if isinstance(e, FormatoANMError):
        return f"Os arquivos da ANM não puderam ser carregados: {e}"
    if isinstance(e, MemoryError):
        return "Memória insuficiente para montar a base da ANM."
    if isinstance(e, OSError):
        return f"Erro de arquivo durante a atualização: {e}"
    return f"Erro inesperado durante a atualização ({type(e).__name__}): {e}"


# =============================================================================
# Registro (log)
# =============================================================================
def _ligar_log(pasta: Path) -> logging.Handler | None:
    try:
        h = logging.handlers.RotatingFileHandler(pasta / ARQ_LOG, maxBytes=LOG_MAX_BYTES,
                                                 backupCount=LOG_BACKUPS, encoding="utf-8", delay=True)
    except OSError:
        return None
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S"))
    log.addHandler(h)
    log.setLevel(logging.INFO)
    return h


def _desligar_log(h: logging.Handler | None) -> None:
    if h is not None:
        log.removeHandler(h)
        h.close()


# =============================================================================
# Linha de comando
# =============================================================================
def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m prospec.atualizar",
                                description="Baixa os dados da ANM e atualiza a base local.")
    p.add_argument("--se-desatualizado", action="store_true",
                   help="só atualiza se a última atualização boa tiver mais de 24 horas")
    args = p.parse_args(argv)

    console = None
    if sys.stderr is not None:  # com pythonw.exe não há console
        console = logging.StreamHandler(sys.stderr)
        console.setFormatter(logging.Formatter("%(message)s"))
        log.addHandler(console)
    log.setLevel(logging.INFO)
    try:
        try:
            cfg = load_config()
        except Exception as e:
            cfg = Config()
            log.warning("config.json ilegível (%s); usando a configuração padrão", e)
        if args.se_desatualizado and not precisa_atualizar(cfg, datetime.now()):
            h = _ligar_log(Path(cfg.data_dir)) if Path(cfg.data_dir).is_dir() else None
            log.info("base em dia; nada a fazer")
            _desligar_log(h)
            return 0
        from prospec.salvas.mudancas import recalcular_fotos
        rel = atualizar(cfg, baixar_fn=baixar, pos_carga=recalcular_fotos)
        return 0 if rel.ok else 1
    finally:
        if console is not None:
            log.removeHandler(console)


if __name__ == "__main__":
    sys.exit(main())
