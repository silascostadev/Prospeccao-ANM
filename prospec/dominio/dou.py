"""Publicação no D.O.U. a partir dos eventos do processo."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from prospec.anm.colunas import DOU_REGRA


@dataclass
class Evento:
    data: date | None
    descricao: str  # Evento.DSEvento
    id_evento: str | None
    publicacao_dou: str | None = None  # ProcessoEvento.DSPublicacaoDOU


def eh_publicacao_dou(ev: Evento) -> bool:
    """True se há texto publicado no D.O.U. ou a descrição do evento casa com DOU_REGRA."""
    if (ev.publicacao_dou or "").strip():
        return True
    return DOU_REGRA.search(ev.descricao or "") is not None


def ultima_publicacao_dou(eventos: list[Evento]) -> date | None:
    """Data mais recente entre os eventos de publicação; None se não houver."""
    return max((ev.data for ev in eventos if ev.data and eh_publicacao_dou(ev)), default=None)
