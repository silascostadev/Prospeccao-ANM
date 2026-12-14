"""Download dos arquivos da ANM.

O arquivo é gravado em `destino.part`, em blocos (nunca inteiro na memória). Só vira `destino`
depois de conferido: tamanho igual ao Content-Length e, para .zip, todos os CRCs corretos.
Qualquer falha levanta DownloadError e não deixa nada para trás.
"""
from __future__ import annotations

import os
import time
import zipfile
from pathlib import Path

import httpx

URL_SIGMINE = "https://dadosabertos.anm.gov.br/SIGMINE/PROCESSOS_MINERARIOS/BRASIL.zip"
URL_SCM = "https://dadosabertos.anm.gov.br/SCM/microdados/microdados-scm.zip"
USER_AGENT = "ProspeccaoANM-local"
_BLOCO = 1024 * 1024


class DownloadError(Exception):
    """O arquivo não pôde ser baixado por inteiro e íntegro."""


def baixar(url: str, destino: Path, timeout: float = 600, *, prazo: float = 3600,
           transport: httpx.BaseTransport | None = None) -> Path:
    """Baixa `url` para `destino`. `timeout`: segundos sem resposta/sem dados até desistir;
    `prazo`: segundos para o download inteiro (um servidor lento demais também é falha).

    `transport` é só para testes.
    """
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    parte = destino.with_name(destino.name + ".part")
    try:
        _baixar_parte(url, parte, timeout, prazo, transport)
        if destino.suffix.lower() == ".zip":
            _conferir_zip(parte, destino.name)
        os.replace(parte, destino)
    except DownloadError:
        _apagar(parte)
        raise
    except httpx.TimeoutException as e:
        _apagar(parte)
        raise DownloadError(f"{destino.name}: o servidor da ANM parou de responder ({e})") from e
    except httpx.HTTPError as e:
        _apagar(parte)
        raise DownloadError(f"{destino.name}: erro de conexão com {url} ({e})") from e
    except OSError as e:
        _apagar(parte)
        raise DownloadError(f"{destino.name}: erro ao gravar o arquivo ({e})") from e
    except BaseException:
        _apagar(parte)
        raise
    return destino


def _baixar_parte(url: str, parte: Path, timeout: float, prazo: float, transport) -> None:
    limite = time.monotonic() + prazo
    # identity: Content-Length passa a ser o tamanho exato dos bytes gravados
    headers = {"User-Agent": USER_AGENT, "Accept-Encoding": "identity"}
    with httpx.Client(transport=transport, headers=headers, follow_redirects=True,
                      timeout=httpx.Timeout(timeout, connect=min(timeout, 30))) as cliente:
        with cliente.stream("GET", url) as r:
            if r.status_code != 200:
                raise DownloadError(f"{parte.stem}: o servidor respondeu HTTP {r.status_code} para {url}")
            esperado = r.headers.get("Content-Length")
            recebido = 0
            with open(parte, "wb", buffering=_BLOCO) as f:  # junta os pedaços antes de ir ao disco
                # sem tamanho de bloco: senão o httpx segura os dados até completá-lo e o prazo não é conferido
                for bloco in r.iter_raw():
                    f.write(bloco)
                    recebido += len(bloco)
                    if time.monotonic() > limite:
                        raise DownloadError(f"{parte.stem}: o download passou do limite de {prazo / 60:.0f} "
                                            f"minutos ({recebido} bytes recebidos); a ANM está lenta demais agora")
    if esperado is not None and esperado.isdigit() and recebido != int(esperado):
        raise DownloadError(f"{parte.stem}: download incompleto ({recebido} de {esperado} bytes)")


def _conferir_zip(caminho: Path, nome: str) -> None:
    try:
        with zipfile.ZipFile(caminho) as z:
            ruim = z.testzip()
    except (zipfile.BadZipFile, zipfile.LargeZipFile, EOFError, ValueError) as e:
        raise DownloadError(f"{nome}: arquivo baixado corrompido (não é um zip válido: {e})") from e
    except Exception as e:  # zlib.error e afins com dados estragados
        raise DownloadError(f"{nome}: arquivo baixado corrompido ({e})") from e
    if ruim is not None:
        raise DownloadError(f"{nome}: arquivo baixado corrompido ({ruim} com CRC errado)")


def _apagar(caminho: Path) -> None:
    try:
        caminho.unlink(missing_ok=True)
    except OSError:
        pass
