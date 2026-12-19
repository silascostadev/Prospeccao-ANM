"""Configuração do aplicativo, guardada em data_dir/config.json.

A pasta de dados é a da variável de ambiente PROSPEC_DATA_DIR ou, sem ela,
C:\\ProspeccaoANM\\dados. Ela não é gravada no arquivo, porque o próprio
arquivo fica dentro dela.
"""

import json
import os
from dataclasses import dataclass, field
from pathlib import Path


def _data_dir_efetivo() -> Path:
    return Path(os.environ.get("PROSPEC_DATA_DIR") or r"C:\ProspeccaoANM\dados")


@dataclass
class Config:
    data_dir: Path = field(default_factory=_data_dir_efetivo)
    horario_atualizacao: str = "07:00"
    porta: int = 8765
    colunas: list[str] | None = None  # ordem das colunas na tela e no Excel (None = a original)


def load_config(path: Path | None = None) -> Config:
    cfg = Config()
    path = path or cfg.data_dir / "config.json"
    if not path.exists():
        return cfg
    # utf-8-sig: o Bloco de Notas pode gravar o arquivo com BOM.
    dados = json.loads(path.read_text(encoding="utf-8-sig"))
    cfg.horario_atualizacao = dados.get("horario_atualizacao", cfg.horario_atualizacao)
    cfg.porta = dados.get("porta", cfg.porta)
    colunas = dados.get("colunas")
    if isinstance(colunas, list) and all(isinstance(c, str) for c in colunas):
        cfg.colunas = colunas
    return cfg


def save_config(cfg: Config, path: Path | None = None) -> None:
    path = path or cfg.data_dir / "config.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    dados = {"horario_atualizacao": cfg.horario_atualizacao, "porta": cfg.porta, "colunas": cfg.colunas}
    # grava ao lado e troca: uma falha no meio (disco cheio, queda) não deixa o config.json cortado,
    # que impediria o programa de abrir
    temporario = path.with_name(path.name + ".tmp")
    try:
        temporario.write_text(json.dumps(dados, indent=2), encoding="utf-8")
        os.replace(temporario, path)
    finally:
        temporario.unlink(missing_ok=True)
