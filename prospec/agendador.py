"""Tarefa diária do Agendador de Tarefas do Windows (schtasks /XML).

A tarefa roda `pythonw.exe -m prospec.atualizar` (sem janela), na pasta do projeto. O pacote
`prospec` também está instalado no ambiente Python (`pip install -e <projeto>`, feito pelo
Instalar.bat), então `-m prospec.atualizar` funciona de qualquer pasta.

A tarefa é registrada a partir de um XML (e não só com /SC DAILY /ST) para poder ligar:
- "executar assim que possível depois de perder um início agendado" (StartWhenAvailable): com o PC
  desligado às 07:00, a atualização roda quando ele voltar;
- "iniciar mesmo na bateria" e "não parar ao passar para a bateria" (notebooks).

Linha de comando (usada pelo Instalar.bat): `python -m prospec.agendador` registra a tarefa no
horário do config.json. Com PROSPEC_SEM_TAREFA=1 não faz nada. Uma falha só avisa (código 1).
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

from prospec.config import Config, load_config

NOME_TAREFA = "ProspeccaoANM-Atualizar"
_HORARIO = re.compile(r"(?:[01]\d|2[0-3]):[0-5]\d")
_SEM_JANELA = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_TIMEOUT_S = 30


def xml_tarefa(horario: str, pythonw: Path, projeto: Path, hoje: date | None = None) -> str:
    """Definição da tarefa (Task Scheduler 1.2): todo dia em `horario`, a partir de `hoje`."""
    if not isinstance(horario, str) or not _HORARIO.fullmatch(horario):
        raise ValueError(f"horário inválido: {horario!r} (use HH:MM, por exemplo 07:00)")
    hoje = hoje or date.today()
    usuario = ""
    if os.environ.get("USERNAME"):
        nome = os.environ["USERNAME"]
        if os.environ.get("USERDOMAIN"):
            nome = f"{os.environ['USERDOMAIN']}\\{nome}"
        usuario = f"\n      <UserId>{escape(nome)}</UserId>"
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>Prospecção ANM: baixa os dados da ANM e atualiza a base local todo dia.</Description>
  </RegistrationInfo>
  <Triggers>
    <CalendarTrigger>
      <StartBoundary>{hoje.isoformat()}T{horario}:00</StartBoundary>
      <Enabled>true</Enabled>
      <ScheduleByDay>
        <DaysInterval>1</DaysInterval>
      </ScheduleByDay>
    </CalendarTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">{usuario}
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>false</Hidden>
    <WakeToRun>false</WakeToRun>
    <ExecutionTimeLimit>PT3H</ExecutionTimeLimit>
    <Priority>7</Priority>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{escape(str(Path(pythonw)))}</Command>
      <Arguments>-m prospec.atualizar</Arguments>
      <WorkingDirectory>{escape(str(Path(projeto)))}</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"""


def comando_schtasks(arquivo_xml: Path) -> list[str]:
    """Argumentos do `schtasks /Create /XML` (para subprocess.run com lista, sem shell)."""
    return ["schtasks.exe", "/Create", "/TN", NOME_TAREFA, "/XML", str(arquivo_xml), "/F"]


def registrar_tarefa(cfg: Config) -> None:
    """Cria ou substitui a tarefa diária no horário de `cfg`. Levanta RuntimeError se falhar."""
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    projeto = Path(__file__).resolve().parents[1]
    xml = xml_tarefa(cfg.horario_atualizacao, pythonw, projeto)
    fd, nome = tempfile.mkstemp(prefix="prospeccao-anm-tarefa-", suffix=".xml")
    arquivo = Path(nome)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(xml.encode("utf-16"))  # com BOM
        r = subprocess.run(comando_schtasks(arquivo), capture_output=True, creationflags=_SEM_JANELA,
                           timeout=_TIMEOUT_S)
    except subprocess.TimeoutExpired as e:
        raise RuntimeError("Não foi possível agendar a atualização diária: o schtasks não respondeu.") from e
    finally:
        try:
            arquivo.unlink(missing_ok=True)
        except OSError:
            pass
    if r.returncode != 0:
        msg = _texto(r.stderr) or _texto(r.stdout) or f"código {r.returncode}"
        raise RuntimeError(f"Não foi possível agendar a atualização diária: {msg}")


def tarefa_existe() -> bool | None:
    """A tarefa diária está registrada? None quando não dá para saber (sem schtasks, travou...)."""
    try:
        r = subprocess.run(["schtasks.exe", "/Query", "/TN", NOME_TAREFA], capture_output=True,
                           creationflags=_SEM_JANELA, timeout=_TIMEOUT_S)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode == 0:
        return True
    if r.returncode == 1:
        return False
    return None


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


def main(argv: list[str] | None = None) -> int:
    """Registra a tarefa no horário do config.json (Instalar.bat). 0 = feito ou pulado; 1 = falhou."""
    if os.environ.get("PROSPEC_SEM_TAREFA") == "1":
        print("PROSPEC_SEM_TAREFA=1: a tarefa diária não foi registrada.", flush=True)
        return 0
    try:
        cfg = load_config()
    except (OSError, ValueError) as e:
        cfg = Config()
        print(f"AVISO: o config.json da pasta de dados não pôde ser lido ({e}); usando o horário "
              f"padrão {cfg.horario_atualizacao}.", flush=True)
    try:
        registrar_tarefa(cfg)
    except (RuntimeError, ValueError, OSError) as e:
        print(f"AVISO: a atualização diária não foi agendada. {e}\n"
              f"O app funciona assim mesmo e atualiza a base quando é aberto. Para agendar depois, abra o "
              f"app, vá em Configurações e clique em “Salvar horário”.", flush=True)
        return 1
    print(f"Atualização diária agendada para as {cfg.horario_atualizacao} "
          f"(tarefa “{NOME_TAREFA}” do Agendador de Tarefas do Windows).", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
