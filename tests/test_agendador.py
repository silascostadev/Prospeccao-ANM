import subprocess
from pathlib import Path

import pytest

from prospec import agendador
from prospec.agendador import NOME_TAREFA, comando_schtasks, registrar_tarefa
from prospec.config import Config

PYTHONW = Path(r"C:\ProspeccaoANM\venv\Scripts\pythonw.exe")
PROJETO = Path(r"C:\Users\fulano\OneDrive\Documentos\Projeto")


def _valor(cmd, opcao):
    return cmd[cmd.index(opcao) + 1]


def test_comando_schtasks():
    cmd = comando_schtasks("07:00", PYTHONW, PROJETO)

    assert cmd[0].lower().endswith("schtasks") or cmd[0].lower().endswith("schtasks.exe")
    assert "/Create" in cmd
    juntos = "\x00".join(cmd)
    assert "\x00".join(["/SC", "DAILY", "/ST", "07:00", "/TN", "ProspeccaoANM-Atualizar", "/F"]) in juntos
    assert NOME_TAREFA == "ProspeccaoANM-Atualizar"
    tr = _valor(cmd, "/TR")
    assert tr.endswith("-m prospec.atualizar")
    assert tr.startswith(f'"{PYTHONW}"')


def test_comando_schtasks_caminho_com_espacos():
    pythonw = Path(r"C:\Program Files\Prospecção ANM\venv\Scripts\pythonw.exe")

    cmd = comando_schtasks("05:30", pythonw, PROJETO)

    tr = _valor(cmd, "/TR")
    assert tr == f'"{pythonw}" -m prospec.atualizar'
    assert _valor(cmd, "/ST") == "05:30"
    # na linha de comando que o Windows recebe, as aspas internas viram \" (forma aceita pelo schtasks)
    linha = subprocess.list2cmdline(cmd)
    assert f'"\\"{pythonw}\\" -m prospec.atualizar"' in linha


@pytest.mark.parametrize("horario", ["7:00", "24:00", "07:60", "0700", "", "07:00; del"])
def test_comando_schtasks_horario_invalido(horario):
    with pytest.raises(ValueError):
        comando_schtasks(horario, PYTHONW, PROJETO)


def test_comando_schtasks_caminho_longo_demais():
    with pytest.raises(ValueError):
        comando_schtasks("07:00", Path("C:\\" + "x" * 250 + "\\pythonw.exe"), PROJETO)


def test_registrar_tarefa(monkeypatch, tmp_path):
    chamadas = []

    def run(cmd, **kw):
        chamadas.append((cmd, kw))
        return subprocess.CompletedProcess(cmd, 0, stdout=b"ok", stderr=b"")

    monkeypatch.setattr(agendador.subprocess, "run", run)

    registrar_tarefa(Config(data_dir=tmp_path, horario_atualizacao="06:15"))

    (cmd, kw), = chamadas
    assert _valor(cmd, "/ST") == "06:15"
    assert _valor(cmd, "/TN") == "ProspeccaoANM-Atualizar"
    assert "pythonw.exe" in _valor(cmd, "/TR").lower()
    assert kw.get("shell") in (None, False)


def test_registrar_tarefa_falha(monkeypatch, tmp_path):
    def run(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 1, stdout=b"", stderr="ERRO: Acesso negado.".encode("cp850"))

    monkeypatch.setattr(agendador.subprocess, "run", run)

    with pytest.raises(RuntimeError, match="Acesso negado"):
        registrar_tarefa(Config(data_dir=tmp_path))
