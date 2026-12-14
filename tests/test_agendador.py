"""Tarefa do Agendador de Tarefas do Windows.

Nenhum teste registra, altera ou consulta uma tarefa de verdade: subprocess.run é sempre trocado.
"""
import subprocess
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

import pytest

from prospec import agendador
from prospec.agendador import NOME_TAREFA, comando_schtasks, registrar_tarefa, tarefa_existe, xml_tarefa
from prospec.config import Config

PYTHONW = Path(r"C:\ProspeccaoANM\venv\Scripts\pythonw.exe")
PROJETO = Path(r"C:\Users\fulano\OneDrive\Documentos\Projeto")
NS = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
HOJE = date(2026, 12, 14)


def _valor(cmd, opcao):
    return cmd[cmd.index(opcao) + 1]


def _xml(texto: str) -> ET.Element:
    return ET.fromstring(texto.encode("utf-16"))


def _campo(raiz, caminho):
    el = raiz.find(caminho, NS)
    assert el is not None, caminho
    return el.text


# ---------------------------------------------------------------- XML da tarefa
def test_xml_tarefa_diaria_no_horario():
    raiz = _xml(xml_tarefa("07:00", PYTHONW, PROJETO, HOJE))
    assert _campo(raiz, "t:Triggers/t:CalendarTrigger/t:StartBoundary") == "2026-12-14T07:00:00"
    assert _campo(raiz, "t:Triggers/t:CalendarTrigger/t:ScheduleByDay/t:DaysInterval") == "1"
    assert _campo(raiz, "t:Actions/t:Exec/t:Command") == str(PYTHONW)
    assert _campo(raiz, "t:Actions/t:Exec/t:Arguments") == "-m prospec.atualizar"
    assert _campo(raiz, "t:Actions/t:Exec/t:WorkingDirectory") == str(PROJETO)


def test_xml_tarefa_roda_depois_de_perder_o_horario_e_na_bateria():
    raiz = _xml(xml_tarefa("05:30", PYTHONW, PROJETO, HOJE))
    assert _campo(raiz, "t:Settings/t:StartWhenAvailable") == "true"
    assert _campo(raiz, "t:Settings/t:DisallowStartIfOnBatteries") == "false"
    assert _campo(raiz, "t:Settings/t:StopIfGoingOnBatteries") == "false"
    assert _campo(raiz, "t:Settings/t:MultipleInstancesPolicy") == "IgnoreNew"
    assert _campo(raiz, "t:Principals/t:Principal/t:LogonType") == "InteractiveToken"
    assert _campo(raiz, "t:Triggers/t:CalendarTrigger/t:StartBoundary").endswith("T05:30:00")


def test_xml_tarefa_escapa_caminhos():
    pythonw = Path(r"C:\Program Files\P&D <ANM>\venv\Scripts\pythonw.exe")
    raiz = _xml(xml_tarefa("07:00", pythonw, PROJETO, HOJE))
    assert _campo(raiz, "t:Actions/t:Exec/t:Command") == str(pythonw)


@pytest.mark.parametrize("horario", ["7:00", "24:00", "07:60", "0700", "", "07:00; del", None])
def test_xml_tarefa_horario_invalido(horario):
    with pytest.raises(ValueError):
        xml_tarefa(horario, PYTHONW, PROJETO, HOJE)


def test_comando_schtasks_usa_xml():
    arquivo = Path(r"C:\Temp\tarefa com espaço.xml")
    cmd = comando_schtasks(arquivo)
    assert cmd[0].lower() in ("schtasks", "schtasks.exe")
    assert "/Create" in cmd and "/F" in cmd
    assert _valor(cmd, "/TN") == NOME_TAREFA == "ProspeccaoANM-Atualizar"
    assert _valor(cmd, "/XML") == str(arquivo)


# ---------------------------------------------------------------- registrar
def test_registrar_tarefa(monkeypatch, tmp_path):
    chamadas = []

    def run(cmd, **kw):
        xml = Path(_valor(cmd, "/XML"))
        chamadas.append((cmd, kw, xml, xml.read_bytes()))
        return subprocess.CompletedProcess(cmd, 0, stdout=b"ok", stderr=b"")

    monkeypatch.setattr(agendador.subprocess, "run", run)

    registrar_tarefa(Config(data_dir=tmp_path, horario_atualizacao="06:15"))

    (cmd, kw, xml, conteudo), = chamadas
    assert _valor(cmd, "/TN") == "ProspeccaoANM-Atualizar"
    assert kw.get("shell") in (None, False)
    assert conteudo.startswith(b"\xff\xfe")  # UTF-16 com BOM, o que o schtasks /XML espera
    raiz = _xml(conteudo.decode("utf-16"))
    assert _campo(raiz, "t:Triggers/t:CalendarTrigger/t:StartBoundary").endswith("T06:15:00")
    assert _campo(raiz, "t:Actions/t:Exec/t:Command").lower().endswith("pythonw.exe")
    assert not xml.exists()  # o XML temporário é apagado


def test_registrar_tarefa_falha(monkeypatch, tmp_path):
    arquivos = []

    def run(cmd, **kw):
        arquivos.append(Path(_valor(cmd, "/XML")))
        return subprocess.CompletedProcess(cmd, 1, stdout=b"", stderr="ERRO: Acesso negado.".encode("cp850"))

    monkeypatch.setattr(agendador.subprocess, "run", run)

    with pytest.raises(RuntimeError, match="Acesso negado"):
        registrar_tarefa(Config(data_dir=tmp_path))
    assert not arquivos[0].exists()


def test_registrar_tarefa_horario_invalido_nao_chama_schtasks(monkeypatch, tmp_path):
    monkeypatch.setattr(agendador.subprocess, "run", lambda *a, **k: pytest.fail("não devia rodar"))
    with pytest.raises(ValueError):
        registrar_tarefa(Config(data_dir=tmp_path, horario_atualizacao="25:00"))


# ---------------------------------------------------------------- consultar
@pytest.mark.parametrize("codigo, esperado", [(0, True), (1, False)])
def test_tarefa_existe(monkeypatch, codigo, esperado):
    chamadas = []

    def run(cmd, **kw):
        chamadas.append(cmd)
        return subprocess.CompletedProcess(cmd, codigo, stdout=b"", stderr=b"")

    monkeypatch.setattr(agendador.subprocess, "run", run)
    assert tarefa_existe() is esperado
    cmd, = chamadas
    assert "/Query" in cmd and _valor(cmd, "/TN") == NOME_TAREFA
    assert "/Create" not in cmd and "/Delete" not in cmd


@pytest.mark.parametrize("erro", [FileNotFoundError("sem schtasks"), subprocess.TimeoutExpired("schtasks", 10)])
def test_tarefa_existe_desconhecido(monkeypatch, erro):
    def run(cmd, **kw):
        raise erro

    monkeypatch.setattr(agendador.subprocess, "run", run)
    assert tarefa_existe() is None


# ---------------------------------------------------------------- linha de comando (Instalar.bat)
def test_main_registra_no_horario_da_config(monkeypatch, tmp_path, capsys):
    monkeypatch.delenv("PROSPEC_SEM_TAREFA", raising=False)
    monkeypatch.setenv("PROSPEC_DATA_DIR", str(tmp_path))
    (tmp_path / "config.json").write_text('{"horario_atualizacao": "05:45"}', encoding="utf-8")
    chamadas = []
    monkeypatch.setattr(agendador, "registrar_tarefa", lambda cfg: chamadas.append(cfg.horario_atualizacao))

    assert agendador.main([]) == 0
    assert chamadas == ["05:45"]
    assert "05:45" in capsys.readouterr().out
    assert list(tmp_path.iterdir()) == [tmp_path / "config.json"]  # nada gravado na pasta de dados


def test_main_pula_com_prospec_sem_tarefa(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("PROSPEC_SEM_TAREFA", "1")
    monkeypatch.setenv("PROSPEC_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(agendador, "registrar_tarefa", lambda cfg: pytest.fail("não devia registrar"))

    assert agendador.main([]) == 0
    assert "PROSPEC_SEM_TAREFA" in capsys.readouterr().out


def test_main_falha_avisa_em_portugues(monkeypatch, tmp_path, capsys):
    monkeypatch.delenv("PROSPEC_SEM_TAREFA", raising=False)
    monkeypatch.setenv("PROSPEC_DATA_DIR", str(tmp_path))

    def falha(cfg):
        raise RuntimeError("Não foi possível agendar a atualização diária: Acesso negado.")

    monkeypatch.setattr(agendador, "registrar_tarefa", falha)
    assert agendador.main([]) == 1
    saida = capsys.readouterr().out
    assert "AVISO" in saida and "Acesso negado" in saida and "Configurações" in saida
