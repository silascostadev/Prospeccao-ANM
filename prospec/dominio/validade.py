"""Regra do selo de validade (spec §3). Na dúvida, nunca "Válido"."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum

from prospec.anm.colunas import SITUACOES_EM_VIGOR, SITUACOES_FORA_VIGOR


class Selo(str, Enum):
    VALIDO = "Válido"
    SEM_VENCIMENTO = "Sem vencimento"
    VENCIDO = "Vencido"
    SEM_TITULO = "Sem título"


@dataclass
class Titulo:
    situacao: str
    data_publicacao: date | None
    vencimento_raw: str | None


@dataclass
class ResultadoValidade:
    selo: Selo
    vencimento: date | None
    vencimento_texto: str  # "22/08/2029", "Indeterminado" ou "—"
    avisos: list[str] = field(default_factory=list)


_SEM_DATA = "—"
_INDETERMINADO = ("indeterminado", "indeterminada")
_FORMATOS_DATA = ("%Y-%m-%d", "%d/%m/%Y")  # o real é aaaa-mm-dd
# desempate entre títulos da mesma data: o pior resultado vence
_GRAVIDADE = {Selo.VALIDO: 0, Selo.SEM_VENCIMENTO: 1, Selo.VENCIDO: 2}


def _ler_data(texto: str) -> date | None:
    for formato in _FORMATOS_DATA:
        try:
            return datetime.strptime(texto, formato).date()
        except ValueError:
            pass
    return None


def _avaliar(titulo: Titulo, hoje: date) -> ResultadoValidade:
    """Selo de um único título que está em vigor."""
    texto = (titulo.vencimento_raw or "").strip()
    if not texto:
        return ResultadoValidade(Selo.SEM_VENCIMENTO, None, _SEM_DATA)
    if texto.casefold() in _INDETERMINADO:
        return ResultadoValidade(Selo.VALIDO, None, "Indeterminado")
    vencimento = _ler_data(texto)
    if vencimento is None:
        aviso = f"data de vencimento ilegível: {titulo.vencimento_raw!r}"
        return ResultadoValidade(Selo.SEM_VENCIMENTO, None, _SEM_DATA, [aviso])
    selo = Selo.VALIDO if vencimento >= hoje else Selo.VENCIDO
    return ResultadoValidade(selo, vencimento, f"{vencimento:%d/%m/%Y}")


def classificar(titulos: list[Titulo], hoje: date) -> ResultadoValidade:
    """Selo do processo a partir de todos os seus títulos (atos).

    Decide pelos atos da data de publicação mais recente (sem data = a mais antiga).
    Se algum deles está fora de vigor, ou tem situação desconhecida, o processo não
    tem título em vigor. Senão, vale o pior resultado entre eles.
    """
    conhecidas = SITUACOES_EM_VIGOR | SITUACOES_FORA_VIGOR
    avisos = [
        f"situação de título desconhecida: {situacao!r}"
        for situacao in sorted({t.situacao for t in titulos if t.situacao not in conhecidas}, key=repr)
    ]
    sem_titulo = ResultadoValidade(Selo.SEM_TITULO, None, _SEM_DATA, avisos)
    if not titulos:
        return sem_titulo

    ultima = max(t.data_publicacao or date.min for t in titulos)
    recentes = [t for t in titulos if (t.data_publicacao or date.min) == ultima]
    if any(t.situacao not in SITUACOES_EM_VIGOR for t in recentes):
        return sem_titulo

    resultados = [_avaliar(t, hoje) for t in recentes]
    # com o mesmo selo, fica o vencimento mais próximo (resultado independe da ordem)
    pior = min(resultados, key=lambda r: (-_GRAVIDADE[r.selo], r.vencimento or date.max))
    for resultado in resultados:
        avisos.extend(a for a in resultado.avisos if a not in avisos)
    return ResultadoValidade(pior.selo, pior.vencimento, pior.vencimento_texto, avisos)
