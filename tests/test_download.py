import io
import zipfile

import httpx
import pytest

from prospec.anm.download import USER_AGENT, DownloadError, baixar

URL = "https://dadosabertos.anm.gov.br/SIGMINE/PROCESSOS_MINERARIOS/BRASIL.zip"


def _zip_valido() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("BRASIL.shp", b"conteudo " * 1000)
    return buf.getvalue()


def _transporte(status=200, corpo=b"", content_length=None, vistos=None):
    def handler(request):
        if vistos is not None:
            vistos.append(request)
        headers = {}
        if content_length is not None:
            headers["Content-Length"] = str(content_length)
        return httpx.Response(status, headers=headers, stream=httpx.ByteStream(corpo))

    return httpx.MockTransport(handler)


def test_baixar_ok(tmp_path):
    corpo = _zip_valido()
    vistos = []
    destino = tmp_path / "staging" / "BRASIL.zip"

    r = baixar(URL, destino, transport=_transporte(corpo=corpo, content_length=len(corpo), vistos=vistos))

    assert r == destino
    assert destino.read_bytes() == corpo
    assert not (tmp_path / "staging" / "BRASIL.zip.part").exists()
    assert vistos[0].headers["User-Agent"] == USER_AGENT == "ProspeccaoANM-local"


def test_baixar_incompleto(tmp_path):
    corpo = _zip_valido()
    destino = tmp_path / "BRASIL.zip"

    with pytest.raises(DownloadError, match="incompleto"):
        baixar(URL, destino, transport=_transporte(corpo=corpo[:-100], content_length=len(corpo)))

    assert not destino.exists()
    assert not list(tmp_path.iterdir())


def test_baixar_zip_corrompido(tmp_path):
    corpo = bytearray(_zip_valido())
    corpo[60:70] = b"XXXXXXXXXX"  # dados comprimidos estragados, tamanho certo
    destino = tmp_path / "BRASIL.zip"

    with pytest.raises(DownloadError, match="corrompido"):
        baixar(URL, destino, transport=_transporte(corpo=bytes(corpo), content_length=len(corpo)))

    assert not list(tmp_path.iterdir())


def test_baixar_nao_zip(tmp_path):
    with pytest.raises(DownloadError, match="corrompido"):
        baixar(URL, tmp_path / "BRASIL.zip", transport=_transporte(corpo=b"<html>manutencao</html>"))


def test_baixar_http_404(tmp_path):
    with pytest.raises(DownloadError, match="404"):
        baixar(URL, tmp_path / "BRASIL.zip", transport=_transporte(status=404, corpo=b"nao achei"))

    assert not list(tmp_path.iterdir())


def test_baixar_prazo_total(tmp_path, monkeypatch):
    """Servidor a conta-gotas: cada bloco chega antes do limite por leitura, mas o total passa do prazo."""
    import prospec.anm.download as D
    t = [0.0]
    monkeypatch.setattr(D.time, "monotonic", lambda: t[0])

    consumidos = []

    class Lento(httpx.SyncByteStream):
        def __iter__(self):
            for i in range(10):
                consumidos.append(i)
                t[0] += 100.0
                yield b"x" * 10

    def handler(request):
        return httpx.Response(200, stream=Lento())

    with pytest.raises(DownloadError, match="minutos"):
        baixar(URL, tmp_path / "BRASIL.zip", prazo=300.0, transport=httpx.MockTransport(handler))

    assert len(consumidos) == 4  # abortou no 1º bloco além do prazo, sem esperar o resto
    assert not list(tmp_path.iterdir())


def test_baixar_prazo_padrao_de_uma_hora():
    import inspect
    assert inspect.signature(baixar).parameters["prazo"].default == 3600


def test_baixar_erro_de_rede(tmp_path):
    def handler(request):
        raise httpx.ConnectError("falhou", request=request)

    with pytest.raises(DownloadError, match="(?i)conex"):
        baixar(URL, tmp_path / "BRASIL.zip", transport=httpx.MockTransport(handler))

    assert not list(tmp_path.iterdir())
