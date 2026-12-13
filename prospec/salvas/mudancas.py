"""Fotos diárias do resultado das buscas salvas e o que mudou entre duas fotos (spec §2 item 10, §9).

Uma foto guarda o resultado da busca (no_resultado=True) e também o estado de hoje dos processos que
estavam no resultado da foto da data anterior mas saíram dele (no_resultado=False). Assim, com o filtro
padrão (que não mostra "Vencido"), um processo que venceu aparece em `venceram`, e não só em `sairam`.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import TYPE_CHECKING

import duckdb

from prospec.busca.filtros import Filtros, Obra
from prospec.busca.servico import pesquisar, situacao_hoje
from prospec.config import Config
from prospec.dominio.validade import Selo

if TYPE_CHECKING:
    from prospec.salvas.store import Store

ARQ_APP = "app.sqlite"
ARQ_BASE = "anm.duckdb"
DIAS_HISTORICO = 90
VENCIDO = Selo.VENCIDO.value

log = logging.getLogger("prospec.atualizar.fotos")  # vai para o atualizar.log


@dataclass
class FotoLinha:
    processo: str
    fase: str | None
    selo: str
    vencimento_texto: str | None
    dou_data: date | None
    no_resultado: bool = True  # False: saiu do resultado desde a foto anterior; guardado só para classificar


@dataclass
class Mudancas:
    novos: set[str]
    fase_mudou: set[str]
    venceram: set[str]
    nova_dou: set[str]
    sairam: set[str]


def comparar(anterior: list[FotoLinha] | None, atual: list[FotoLinha]) -> Mudancas:
    """O que mudou de `anterior` para `atual`. Sem foto anterior, nada mudou.

    - novos: no resultado agora e fora do resultado antes;
    - fase_mudou / venceram (Vencido agora e não antes) / nova_dou (publicação mais recente): processos que
      estavam no resultado antes, continuem nele ou tenham saído (a foto guarda o estado atual de quem saiu;
      ex.: numa busca "sem D.O.U." a primeira publicação tira o processo do resultado e conta em nova_dou);
    - sairam: estavam no resultado e não estão mais, exceto os que saíram por terem vencido.
    """
    m = Mudancas(set(), set(), set(), set(), set())
    if anterior is None:
        return m
    antes = {l.processo: l for l in anterior if l.no_resultado}
    agora = {l.processo: l for l in atual if l.no_resultado}
    fora = {l.processo: l for l in atual if not l.no_resultado}

    m.novos = set(agora) - set(antes)
    for p, a in antes.items():
        n = agora.get(p) or fora.get(p)
        venceu = n is not None and n.selo == VENCIDO and a.selo != VENCIDO
        if n is not None:
            if n.fase != a.fase:
                m.fase_mudou.add(p)
            if venceu:
                m.venceram.add(p)
            if n.dou_data is not None and (a.dou_data is None or n.dou_data > a.dou_data):
                m.nova_dou.add(p)
        if p not in agora and not venceu:
            m.sairam.add(p)
    return m


def _foto_linha(l, no_resultado: bool) -> FotoLinha:
    return FotoLinha(l.processo, l.fase, l.selo, l.vencimento_texto, l.dou_data, no_resultado)


def fotografar(con, filtros: Filtros, obra: Obra | None, grupos: dict, hoje: date,
               anterior: list[FotoLinha] | None) -> list[FotoLinha]:
    """Foto de hoje: o resultado da busca e o estado atual de quem estava no resultado de `anterior` e saiu."""
    resultado = pesquisar(con, filtros, obra, grupos, hoje)
    foto = [_foto_linha(l, True) for l in resultado]
    presentes = {l.processo for l in resultado}
    sairam = sorted({l.processo for l in anterior or [] if l.no_resultado} - presentes)
    foto += [_foto_linha(l, False) for l in situacao_hoje(con, sairam, hoje)]
    return foto


def _tirar_e_gravar(store: "Store", con, busca_id: int, hoje: date, anterior_de_ontem: bool) -> bool:
    """Lê a busca (com a versão) e depois os grupos, fotografa e grava só se a versão não mudou nesse meio
    tempo (busca editada ou grupos alterados durante a foto). Devolve se gravou."""
    busca = store.obter_busca(busca_id)
    grupos = store.carregar_grupos()
    anterior = store.foto_antes_de(busca_id, hoje) if anterior_de_ontem else None
    foto = fotografar(con, busca.filtros, busca.obra, grupos, hoje, anterior)
    gravou = store.gravar_foto(busca_id, hoje, foto, versao=busca.versao)
    if not gravou:
        log.info("busca salva %r mudou durante a foto; foto descartada", busca.nome)
    return gravou


class FotoDePartidaError(RuntimeError):
    """A busca foi gravada, mas a foto de partida falhou (a próxima atualização grava uma foto).
    `busca_id` diz qual busca ficou gravada, para não criar outra ao tentar de novo."""

    def __init__(self, busca_id: int, causa: Exception):
        super().__init__(f"a busca foi salva, mas a foto de partida falhou: {causa}")
        self.busca_id = busca_id


def _gravar_foto_de_partida(store: "Store", con, busca_id: int, hoje: date) -> None:
    if con is None:  # ainda não há base: a primeira atualização grava a primeira foto
        return
    _tirar_e_gravar(store, con, busca_id, hoje, anterior_de_ontem=False)


def _foto_de_partida_ou_erro(store: "Store", con, busca_id: int, hoje: date) -> None:
    try:
        _gravar_foto_de_partida(store, con, busca_id, hoje)
    except Exception as e:
        log.error("foto de partida da busca salva %d falhou: %s", busca_id, e, exc_info=True)
        raise FotoDePartidaError(busca_id, e) from e


def criar_busca_com_foto(store: "Store", con, nome: str, filtros: Filtros, obra: Obra | None, hoje: date) -> int:
    """Cria a busca salva e grava a foto de partida (com `con` = conexão à base; None = sem base).
    Se só a foto falhar, levanta FotoDePartidaError (com o id da busca já gravada)."""
    busca_id = store.criar_busca(nome, filtros, obra)
    _foto_de_partida_ou_erro(store, con, busca_id, hoje)
    return busca_id


def atualizar_busca_com_foto(store: "Store", con, busca_id: int, nome: str, filtros: Filtros, obra: Obra | None,
                             hoje: date) -> None:
    """Grava a busca. Se os filtros ou a obra mudaram, as fotos são apagadas (eram de outra pesquisa e
    gerariam mudanças falsas) e uma nova foto de partida é gravada. Só renomear mantém as fotos.
    Se só a foto falhar, levanta FotoDePartidaError (a edição já está gravada)."""
    if store.atualizar_busca(busca_id, nome, filtros, obra):
        _foto_de_partida_ou_erro(store, con, busca_id, hoje)


def salvar_grupos_com_fotos(store: "Store", con, grupos: dict, hoje: date) -> list[int]:
    """Grava os grupos de substâncias e recomeça as fotos (nova foto de partida) de cada busca salva cujos
    filtros usam um grupo incluído, removido ou alterado: o "grupo:X" passou a significar outra coisa.
    Devolve os ids dessas buscas. Uma busca com erro não impede as outras (RuntimeError no fim)."""
    ids = store.salvar_grupos_e_recomecar(grupos)
    falhas = []
    for busca_id in ids:
        try:
            _gravar_foto_de_partida(store, con, busca_id, hoje)
        except Exception as e:
            log.error("foto de partida da busca salva %d falhou: %s", busca_id, e, exc_info=True)
            falhas.append(_nome_bruto(store, busca_id))
    if falhas:
        raise RuntimeError("grupos salvos, mas a foto de partida falhou para: " + ", ".join(falhas))
    return ids


def recalcular_fotos(cfg: Config, hoje: date) -> None:
    """Grava a foto de hoje de cada busca salva e apaga as fotos com mais de 90 dias.

    Usada como `pos_carga` da atualização. Uma busca com erro não impede as outras; no fim, se alguma
    falhou, levanta RuntimeError com os nomes (a atualização registra isso como aviso). Uma busca editada
    durante a própria foto não é falha: a foto é descartada (a edição já gravou a foto de partida).
    Uma foto anterior ilegível conta como nenhuma.
    """
    from prospec.salvas.store import Store

    pasta = Path(cfg.data_dir)
    store = Store(pasta / ARQ_APP)
    falhas: list[str] = []
    ids = store.ids_buscas()
    if ids:
        con = duckdb.connect(str(pasta / ARQ_BASE), read_only=True)
        try:
            for busca_id in ids:
                try:
                    _tirar_e_gravar(store, con, busca_id, hoje, anterior_de_ontem=True)
                except Exception as e:
                    if isinstance(e, KeyError) and busca_id not in store.ids_buscas():
                        continue  # excluída durante a atualização
                    log.error("foto da busca salva %d falhou: %s", busca_id, e, exc_info=True)
                    falhas.append(_nome_bruto(store, busca_id))
        finally:
            con.close()
    store.limpar_fotos(antes_de=hoje - timedelta(days=DIAS_HISTORICO))
    if falhas:
        raise RuntimeError("não foi possível atualizar a(s) busca(s) salva(s): " + ", ".join(falhas))


def _nome_bruto(store: "Store", busca_id: int) -> str:
    """Nome da busca para mensagens de erro (mesmo com filtros ilegíveis)."""
    try:
        return store.nome_busca(busca_id)
    except Exception:
        return f"#{busca_id}"


