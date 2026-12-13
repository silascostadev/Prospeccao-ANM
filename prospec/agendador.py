"""Tarefa diária do Agendador de Tarefas do Windows (schtasks).

A tarefa roda `pythonw.exe -m prospec.atualizar` (sem janela). O schtasks não permite escolher
a pasta de trabalho, então o pacote `prospec` precisa estar instalado no ambiente Python
(`pip install -e <projeto>`, feito pelo Instalar.bat); assim `-m prospec.atualizar` funciona de
qualquer pasta.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

from prospec.config import Config

NOME_TAREFA = "ProspeccaoANM-Atualizar"
_MAX_TR = 261  # limite do schtasks para /TR
_HORARIO = re.compile(r"(?:[01]\d|2[0-3]):[0-5]\d")


def comando_schtasks(horario: str, pythonw: Path, projeto: Path) -> list[str]:
    """Argumentos do `schtasks /Create` (para subprocess.run com lista, sem shell).

    `projeto` é a pasta do código; a tarefa depende do pacote instalado no ambiente (ver acima).
    """
    if not isinstance(horario, str) or not _HORARIO.fullmatch(horario):
        raise ValueError(f"horário inválido: {horario!r} (use HH:MM, por exemplo 07:00)")
    # /TR é um único argumento; as aspas em volta do caminho (que pode ter espaços) são escapadas
    # como \" pelo subprocess.list2cmdline, a forma que o schtasks entende.
    tr = f'"{Path(pythonw)}" -m prospec.atualizar'
    if len(tr) > _MAX_TR:
        raise ValueError(f"caminho do Python longo demais para o Agendador de Tarefas ({len(tr)} > {_MAX_TR})")
    return ["schtasks.exe", "/Create", "/TR", tr,
            "/SC", "DAILY", "/ST", horario, "/TN", NOME_TAREFA, "/F"]


def registrar_tarefa(cfg: Config) -> None:
    """Cria ou substitui a tarefa diária no horário de `cfg`. Levanta RuntimeError se falhar."""
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    projeto = Path(__file__).resolve().parents[1]
    cmd = comando_schtasks(cfg.horario_atualizacao, pythonw, projeto)
    r = subprocess.run(cmd, capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode != 0:
        msg = _texto(r.stderr) or _texto(r.stdout) or f"código {r.returncode}"
        raise RuntimeError(f"Não foi possível agendar a atualização diária: {msg}")


def _texto(dados) -> str:
    if not dados:
        return ""
    if isinstance(dados, str):
        return dados.strip()
    # o schtasks escreve na página de código OEM do console (cp850 no Windows em português)
    for cod in ("utf-8", "cp850"):
        try:
            return dados.decode(cod).strip()
        except UnicodeDecodeError:
            continue
    return dados.decode("cp850", errors="replace").strip()
