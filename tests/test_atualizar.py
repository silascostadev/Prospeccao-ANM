import json
import shutil
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import duckdb
import pytest

from prospec import atualizar as A
from prospec.anm.download import DownloadError
from prospec.atualizar import (RelatorioAtualizacao, atualizacao_em_andamento, atualizar, ler_status,
                               precisa_atualizar)
from prospec.config import Config

HOJE = date(2026, 12, 13)
ULTIMA_OK_ANTIGA = "2026-12-12T07:05:00"
CONTEUDO_ANTIGO = b"base antiga (nao e um duckdb de verdade)"


@pytest.fixture
def cfg(tmp_path):
    c = Config(data_dir=tmp_path / "dados")
    c.data_dir.mkdir()
    return c


@pytest.fixture
def base_antiga(cfg):
    """anm.duckdb e status.json de uma atualização anterior que deu certo."""
    (cfg.data_dir / "anm.duckdb").write_bytes(CONTEUDO_ANTIGO)
    (cfg.data_dir / "status.json").write_text(json.dumps(
        {"ultima_ok": ULTIMA_OK_ANTIGA, "ultima_tentativa": ULTIMA_OK_ANTIGA, "erro": None, "avisos": ["aviso antigo"]}),
        encoding="utf-8")
    return cfg.data_dir / "anm.duckdb"


def baixar_de(sig: Path, scm: Path):
    """baixar_fn falso: "baixa" os zips de exemplo copiando-os para o destino."""
    origem = {"BRASIL.zip": sig, "microdados-scm.zip": scm}

    def baixar_fn(url, destino, timeout=600, **kw):
        destino = Path(destino)
        assert url.endswith(destino.name)
        assert destino.parent.name == "staging"
        shutil.copyfile(origem[destino.name], destino)
        return destino

    return baixar_fn


def _assert_base_antiga_intacta(cfg, base_antiga, rel):
    assert rel.ok is False
    assert rel.erro
    assert base_antiga.read_bytes() == CONTEUDO_ANTIGO
    st = ler_status(cfg)
    assert st["erro"] == rel.erro
    assert st["ultima_ok"] == ULTIMA_OK_ANTIGA
    assert st["ultima_tentativa"] != ULTIMA_OK_ANTIGA
    assert rel.data_base == datetime.fromisoformat(ULTIMA_OK_ANTIGA)
    assert not (cfg.data_dir / "anm.new.duckdb").exists()
    assert not any((cfg.data_dir / "staging").glob("*"))
    assert not atualizacao_em_andamento(cfg)


def test_falha_no_download_mantem_base_antiga(cfg, base_antiga):
    def baixar_fn(url, destino, timeout=600, **kw):
        raise DownloadError("conexão recusada")

    rel = atualizar(cfg, HOJE, baixar_fn=baixar_fn)

    _assert_base_antiga_intacta(cfg, base_antiga, rel)
    assert "download" in rel.erro.lower()
    assert "conexão recusada" in rel.erro


def test_formato_invalido_mantem_base_antiga(cfg, base_antiga, zips_exemplo):
    sig, scm = zips_exemplo(sem_coluna=("ProcessoTitulo.txt", "DTVencimento"))

    rel = atualizar(cfg, HOJE, baixar_fn=baixar_de(sig, scm))

    _assert_base_antiga_intacta(cfg, base_antiga, rel)
    assert "DTVencimento" in rel.erro


def test_erro_inesperado_vira_status_erro(cfg, base_antiga):
    def baixar_fn(url, destino, timeout=600, **kw):
        raise RuntimeError("algo estranho")

    rel = atualizar(cfg, HOJE, baixar_fn=baixar_fn)

    _assert_base_antiga_intacta(cfg, base_antiga, rel)
    assert "algo estranho" in rel.erro


def test_sucesso_troca_base(cfg, base_antiga, zips_exemplo):
    sig, scm = zips_exemplo()
    chamadas = []
    durante = []

    def pos_carga(c, hoje):
        chamadas.append((c, hoje))

    def baixar_fn(url, destino, timeout=600, **kw):
        durante.append(atualizacao_em_andamento(cfg))
        return baixar_de(sig, scm)(url, destino, timeout)

    antes = datetime.now().replace(microsecond=0)
    rel = atualizar(cfg, HOJE, baixar_fn=baixar_fn, pos_carga=pos_carga)

    assert isinstance(rel, RelatorioAtualizacao)
    assert rel.ok is True, rel.erro
    assert rel.erro is None
    assert rel.data_base >= antes
    assert any("Situação Nova de Teste" in a for a in rel.avisos)
    assert durante == [True, True]
    assert chamadas == [(cfg, HOJE)]

    con = duckdb.connect(str(base_antiga), read_only=True)
    try:
        assert con.execute("SELECT count(*) FROM processos").fetchone()[0] == 5
        assert con.execute("SELECT valor FROM meta WHERE chave = 'data_base'").fetchone()[0] == "2026-12-13"
    finally:
        con.close()

    st = ler_status(cfg)
    assert st["erro"] is None
    assert datetime.fromisoformat(st["ultima_ok"]) == rel.data_base
    assert st["avisos"] == rel.avisos
    assert not (cfg.data_dir / "anm.new.duckdb").exists()
    assert not any((cfg.data_dir / "staging").glob("*"))
    assert not list(cfg.data_dir.glob(".anm.new.duckdb.carga-*"))
    assert not atualizacao_em_andamento(cfg)


def test_sem_base_anterior(cfg, zips_exemplo):
    sig, scm = zips_exemplo()

    rel = atualizar(cfg, HOJE, baixar_fn=baixar_de(sig, scm))

    assert rel.ok is True, rel.erro
    assert (cfg.data_dir / "anm.duckdb").is_file()


def test_falha_no_pos_carga_vira_aviso(cfg, base_antiga, zips_exemplo):
    sig, scm = zips_exemplo()

    def pos_carga(c, hoje):
        raise RuntimeError("fotos quebradas")

    rel = atualizar(cfg, HOJE, baixar_fn=baixar_de(sig, scm), pos_carga=pos_carga)

    assert rel.ok is True
    assert any("fotos quebradas" in a for a in rel.avisos)
    st = ler_status(cfg)
    assert st["erro"] is None
    assert st["ultima_ok"] != ULTIMA_OK_ANTIGA
    assert base_antiga.read_bytes() != CONTEUDO_ANTIGO
    # visível à parte (faixa no app), não só no meio dos avisos
    assert "recálculo das buscas salvas falhou" in st["erro_recalculo"]
    assert "fotos quebradas" in st["erro_recalculo"]

    # a próxima atualização boa limpa o erro de recálculo
    assert atualizar(cfg, HOJE, baixar_fn=baixar_de(sig, scm), pos_carga=lambda c, h: None).ok
    assert ler_status(cfg)["erro_recalculo"] is None


def test_situacoes_desconhecidas_no_status(cfg, zips_exemplo):
    sig, scm = zips_exemplo()

    rel = atualizar(cfg, HOJE, baixar_fn=baixar_de(sig, scm))

    assert rel.ok is True, rel.erro
    assert ler_status(cfg)["situacoes_desconhecidas"] == [{"situacao": "Situação Nova de Teste", "processos": 1}]


def test_ler_status_ignora_situacoes_mal_formadas(cfg):
    (cfg.data_dir / "status.json").write_text(json.dumps(
        {"situacoes_desconhecidas": [{"situacao": "X", "processos": 3}, {"situacao": 1}, "lixo",
                                     {"situacao": "Y", "processos": "2"}],
         "erro_recalculo": 5}), encoding="utf-8")
    st = ler_status(cfg)
    assert st["situacoes_desconhecidas"] == [{"situacao": "X", "processos": 3}]
    assert st["erro_recalculo"] is None


def test_prazo_total_dos_downloads(cfg, base_antiga, monkeypatch):
    """Os dois downloads juntos têm um prazo total; o segundo recebe só o que sobrou dele."""
    t = [0.0]
    monkeypatch.setattr(A.time, "monotonic", lambda: t[0])
    prazos = []

    def baixar_fn(url, destino, timeout=600, prazo=None):
        prazos.append(prazo)
        t[0] += 3000.0
        if len(prazos) == 2:
            raise DownloadError("passou do prazo")
        Path(destino).write_bytes(b"x")
        return destino

    rel = atualizar(cfg, HOJE, baixar_fn=baixar_fn)

    assert rel.ok is False
    assert prazos[0] == pytest.approx(A.PRAZO_DOWNLOADS_S)
    assert prazos[1] == pytest.approx(A.PRAZO_DOWNLOADS_S - 3000.0)
    assert base_antiga.read_bytes() == CONTEUDO_ANTIGO


def test_prazo_total_esgotado_antes_do_segundo_download(cfg, base_antiga, monkeypatch):
    t = [0.0]
    monkeypatch.setattr(A.time, "monotonic", lambda: t[0])
    chamadas = []

    def baixar_fn(url, destino, timeout=600, prazo=None):
        chamadas.append(url)
        t[0] += A.PRAZO_DOWNLOADS_S + 1
        Path(destino).write_bytes(b"x")
        return destino

    rel = atualizar(cfg, HOJE, baixar_fn=baixar_fn)

    assert rel.ok is False and len(chamadas) == 1
    assert "minutos" in rel.erro
    assert base_antiga.read_bytes() == CONTEUDO_ANTIGO


def test_base_em_uso_mantem_base_antiga(cfg, zips_exemplo, monkeypatch):
    # base antiga de verdade, aberta só para leitura (como o app web fará): no Windows o os.replace falha
    sig, scm = zips_exemplo()
    assert atualizar(cfg, HOJE, baixar_fn=baixar_de(sig, scm)).ok
    base = cfg.data_dir / "anm.duckdb"
    conteudo = base.read_bytes()
    ultima_ok = ler_status(cfg)["ultima_ok"]
    monkeypatch.setattr(A, "ESPERA_TROCA_S", 0.3)
    monkeypatch.setattr(A, "INTERVALO_TROCA_S", 0.05)

    con = duckdb.connect(str(base), read_only=True)
    try:
        if sys.platform != "win32":
            pytest.skip("só no Windows o arquivo aberto impede a troca")
        rel = atualizar(cfg, HOJE, baixar_fn=baixar_de(sig, scm))
    finally:
        con.close()

    assert rel.ok is False
    assert "em uso" in rel.erro
    assert base.read_bytes() == conteudo
    st = ler_status(cfg)
    assert st["ultima_ok"] == ultima_ok
    assert st["erro"] == rel.erro
    assert not (cfg.data_dir / "anm.new.duckdb").exists()


def test_troca_espera_o_arquivo_ser_liberado(tmp_path, monkeypatch):
    nova, base = tmp_path / "nova", tmp_path / "base"
    nova.write_bytes(b"nova")
    base.write_bytes(b"velha")
    falhas = iter([PermissionError("em uso"), PermissionError("em uso")])
    replace_real = A.os.replace

    def replace(orig, dest):
        for erro in falhas:
            raise erro
        replace_real(orig, dest)

    monkeypatch.setattr(A.os, "replace", replace)
    monkeypatch.setattr(A, "INTERVALO_TROCA_S", 0.01)

    A._trocar_base(nova, base)

    assert base.read_bytes() == b"nova"


def test_atualizacao_concorrente_recusada(cfg, base_antiga, zips_exemplo):
    sig, scm = zips_exemplo()
    internos = []

    def baixar_fn(url, destino, timeout=600, **kw):
        if not internos:
            internos.append(atualizar(cfg, HOJE, baixar_fn=baixar_de(sig, scm)))
        return baixar_de(sig, scm)(url, destino, timeout)

    rel = atualizar(cfg, HOJE, baixar_fn=baixar_fn)

    assert rel.ok is True, rel.erro
    interno = internos[0]
    assert interno.ok is False
    assert "andamento" in interno.erro
    assert ler_status(cfg)["erro"] is None  # a recusa não grava status por cima da execução em curso


def test_trava_abandonada_nao_bloqueia(cfg, base_antiga, zips_exemplo):
    # arquivo de trava deixado por um processo morto (o SO já liberou o bloqueio)
    (cfg.data_dir / A.ARQ_TRAVA).write_text("pid 99999", encoding="utf-8")
    assert not atualizacao_em_andamento(cfg)
    sig, scm = zips_exemplo()

    rel = atualizar(cfg, HOJE, baixar_fn=baixar_de(sig, scm))

    assert rel.ok is True, rel.erro


def test_sobras_de_execucao_interrompida_sao_limpas(cfg, base_antiga, zips_exemplo):
    staging = cfg.data_dir / "staging"
    staging.mkdir()
    (staging / "BRASIL.zip.part").write_bytes(b"pela metade")
    (cfg.data_dir / "anm.new.duckdb").write_bytes(b"lixo")
    (cfg.data_dir / ".anm.new.duckdb.carga-abc").mkdir()
    sig, scm = zips_exemplo()

    rel = atualizar(cfg, HOJE, baixar_fn=baixar_de(sig, scm))

    assert rel.ok is True, rel.erro
    assert not any(staging.glob("*"))
    assert not (cfg.data_dir / ".anm.new.duckdb.carga-abc").exists()


def test_ler_status_ausente_ou_corrompido(cfg):
    vazio = {"ultima_ok": None, "ultima_tentativa": None, "erro": None, "avisos": [],
             "situacoes_desconhecidas": [], "erro_recalculo": None}
    assert ler_status(cfg) == vazio
    (cfg.data_dir / "status.json").write_text('{"ultima_ok": "2026-12-1', encoding="utf-8")
    assert ler_status(cfg) == vazio
    (cfg.data_dir / "status.json").write_text("[1, 2]", encoding="utf-8")
    assert ler_status(cfg) == vazio


def test_status_corrompido_nao_impede_atualizacao(cfg, zips_exemplo):
    (cfg.data_dir / "status.json").write_bytes(b"\x00\xff lixo")
    sig, scm = zips_exemplo()

    rel = atualizar(cfg, HOJE, baixar_fn=baixar_de(sig, scm))

    assert rel.ok is True, rel.erro
    assert ler_status(cfg)["ultima_ok"] is not None


def test_precisa_atualizar(cfg):
    agora = datetime(2026, 12, 13, 9, 0)
    assert precisa_atualizar(cfg, agora) is True  # sem status

    (cfg.data_dir / "anm.duckdb").write_bytes(b"x")
    for horas, esperado in ((25, True), (2, False)):
        (cfg.data_dir / "status.json").write_text(json.dumps(
            {"ultima_ok": (agora - timedelta(hours=horas)).isoformat(), "ultima_tentativa": None,
             "erro": None, "avisos": []}), encoding="utf-8")
        assert precisa_atualizar(cfg, agora) is esperado, horas


def test_precisa_atualizar_sem_arquivo_da_base(cfg):
    agora = datetime(2026, 12, 13, 9, 0)
    (cfg.data_dir / "status.json").write_text(json.dumps(
        {"ultima_ok": (agora - timedelta(hours=2)).isoformat()}), encoding="utf-8")

    assert precisa_atualizar(cfg, agora) is True


# --- linha de comando (também roda com pythonw.exe, sem console) ---------------------------------
@pytest.fixture
def sem_console(monkeypatch):
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)


def test_cli_se_desatualizado_com_base_em_dia(cfg, monkeypatch, sem_console):
    monkeypatch.setenv("PROSPEC_DATA_DIR", str(cfg.data_dir))
    (cfg.data_dir / "anm.duckdb").write_bytes(b"x")
    (cfg.data_dir / "status.json").write_text(json.dumps(
        {"ultima_ok": datetime.now().isoformat(timespec="seconds")}), encoding="utf-8")
    monkeypatch.setattr(A, "atualizar", lambda *a, **k: pytest.fail("não devia atualizar"))

    assert A.main(["--se-desatualizado"]) == 0
    assert (cfg.data_dir / A.ARQ_LOG).is_file()


def test_cli_falha_sem_console(cfg, monkeypatch, sem_console):
    monkeypatch.setenv("PROSPEC_DATA_DIR", str(cfg.data_dir))

    def falhar(url, destino, timeout=600, **kw):
        raise DownloadError("sem internet")

    monkeypatch.setattr(A, "baixar", falhar)

    assert A.main([]) == 1
    assert "sem internet" in ler_status(cfg)["erro"]
    assert "sem internet" in (cfg.data_dir / A.ARQ_LOG).read_text(encoding="utf-8")


def test_cli_sucesso(cfg, monkeypatch, zips_exemplo, sem_console):
    monkeypatch.setenv("PROSPEC_DATA_DIR", str(cfg.data_dir))
    sig, scm = zips_exemplo()
    monkeypatch.setattr(A, "baixar", baixar_de(sig, scm))

    assert A.main([]) == 0
    assert ler_status(cfg)["ultima_ok"] is not None


def test_cli_grava_fotos_das_buscas_salvas(cfg, monkeypatch, zips_exemplo, sem_console):
    from prospec.busca.filtros import Filtros
    from prospec.salvas.store import Store

    monkeypatch.setenv("PROSPEC_DATA_DIR", str(cfg.data_dir))
    sig, scm = zips_exemplo()
    monkeypatch.setattr(A, "baixar", baixar_de(sig, scm))
    store = Store(cfg.data_dir / "app.sqlite")
    i = store.criar_busca("Todos", Filtros(selos=[]), None)

    assert A.main([]) == 0
    assert not any("buscas salvas" in a for a in ler_status(cfg)["avisos"])
    anterior, atual = store.ultimas_duas_fotos(i)
    assert anterior is None and "999001/2010" in {l.processo for l in atual}
