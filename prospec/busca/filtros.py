"""Filtros da pesquisa e obra (local + raio). Serializáveis para as buscas salvas."""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field, fields

from prospec.dominio.validade import Selo

SELOS_PADRAO = [Selo.VALIDO.value, Selo.SEM_VENCIMENTO.value]
VALORES_DOU = ("tanto_faz", "com", "sem")
RAIO_MAX_KM = 150.0


def _de_dict(cls, dados: dict):
    """Monta `cls` com as chaves conhecidas de `dados` (chaves faltando ficam no padrão)."""
    nomes = {f.name for f in fields(cls)}
    return cls(**{k: v for k, v in dados.items() if k in nomes})


@dataclass
class Filtros:
    fases: list[str] = field(default_factory=list)
    selos: list[str] = field(default_factory=lambda: list(SELOS_PADRAO))  # [] = todos
    vence_em_dias: int | None = None
    substancias: list[str] = field(default_factory=list)  # nomes exatos e/ou "grupo:X"
    usos: list[str] = field(default_factory=list)
    ufs: list[str] = field(default_factory=list)
    municipios: list[str] = field(default_factory=list)
    area_min: float | None = None
    area_max: float | None = None
    texto: str | None = None
    dou: str = "tanto_faz"

    def __post_init__(self):
        if self.dou not in VALORES_DOU:
            raise ValueError(f"dou deve ser um de {VALORES_DOU}, não {self.dou!r}")
        selos_validos = {s.value for s in Selo}
        desconhecidos = [s for s in self.selos if s not in selos_validos]
        if desconhecidos:
            raise ValueError(f"selo(s) desconhecido(s): {desconhecidos}")
        if self.vence_em_dias is not None and self.vence_em_dias < 0:
            raise ValueError("vence_em_dias não pode ser negativo")

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, dados: dict) -> "Filtros":
        return _de_dict(cls, dados)


@dataclass
class Obra:
    lat: float
    lon: float
    raio_km: float

    def __post_init__(self):
        for nome, valor, limite in (("lat", self.lat, 90.0), ("lon", self.lon, 180.0)):
            if not isinstance(valor, (int, float)) or not math.isfinite(valor) or abs(valor) > limite:
                raise ValueError(f"{nome} inválida: {valor!r}")
        if not isinstance(self.raio_km, (int, float)) or not (0 <= self.raio_km <= RAIO_MAX_KM):
            raise ValueError(f"o raio deve estar entre 0 e {RAIO_MAX_KM:g} km, não {self.raio_km!r}")

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, dados: dict) -> "Obra":
        return _de_dict(cls, dados)
