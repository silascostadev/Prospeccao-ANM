import json
from pathlib import Path

import pytest

from prospec.config import Config, load_config, save_config


def test_config_padrao_e_roundtrip(tmp_path):
    caminho = tmp_path / "nao_existe" / "config.json"

    cfg = load_config(caminho)
    assert cfg.horario_atualizacao == "07:00"
    assert cfg.porta == 8765

    cfg.horario_atualizacao = "05:30"
    save_config(cfg, caminho)

    assert load_config(caminho).horario_atualizacao == "05:30"


def test_data_dir_padrao(monkeypatch):
    monkeypatch.delenv("PROSPEC_DATA_DIR", raising=False)

    assert Config().data_dir == Path(r"C:\ProspeccaoANM\dados")


def test_data_dir_pela_variavel_de_ambiente(monkeypatch, tmp_path):
    monkeypatch.setenv("PROSPEC_DATA_DIR", str(tmp_path))

    save_config(Config(horario_atualizacao="05:30"))

    assert (tmp_path / "config.json").is_file()
    cfg = load_config()
    assert cfg.data_dir == tmp_path
    assert cfg.horario_atualizacao == "05:30"


def test_colunas_roundtrip_e_horario_nao_apaga(tmp_path):
    caminho = tmp_path / "config.json"
    save_config(Config(data_dir=tmp_path, colunas=["uf", "processo"]), caminho)
    cfg = load_config(caminho)
    assert cfg.colunas == ["uf", "processo"]
    cfg.horario_atualizacao = "05:30"
    save_config(cfg, caminho)
    assert load_config(caminho).colunas == ["uf", "processo"]


@pytest.mark.parametrize("valor", ["uf", 3, ["uf", 2], {"a": 1}])
def test_colunas_invalidas_no_arquivo_viram_none(tmp_path, valor):
    caminho = tmp_path / "config.json"
    caminho.write_text(json.dumps({"colunas": valor}), encoding="utf-8")
    assert load_config(caminho).colunas is None


def test_config_antigo_sem_colunas(tmp_path):
    caminho = tmp_path / "config.json"
    caminho.write_text(json.dumps({"horario_atualizacao": "06:00"}), encoding="utf-8")
    assert load_config(caminho).colunas is None


def test_gravacao_que_falha_no_meio_nao_estraga_o_config(tmp_path, monkeypatch):
    caminho = tmp_path / "config.json"
    save_config(Config(data_dir=tmp_path, horario_atualizacao="05:30"), caminho)
    antes = caminho.read_bytes()
    escrever = Path.write_text

    def disco_cheio(self, texto, *a, **k):
        escrever(self, texto[:5], *a, **k)
        raise OSError("disco cheio")

    monkeypatch.setattr(Path, "write_text", disco_cheio)
    with pytest.raises(OSError):
        save_config(Config(data_dir=tmp_path, colunas=["uf"]), caminho)

    assert caminho.read_bytes() == antes
    assert list(tmp_path.iterdir()) == [caminho]  # sem sobra de arquivo temporário
