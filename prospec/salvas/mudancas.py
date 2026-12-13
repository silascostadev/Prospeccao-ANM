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
      estavam no resultado antes e continuam nele, ou que saíram e cujo estado atual a foto guardou;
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
        n = agora.get(p)
        if n is not None:
            if n.fase != a.fase:
                m.fase_mudou.add(p)
            if n.selo == VENCIDO and a.selo != VENCIDO:
                m.venceram.add(p)
            if n.dou_data is not None and (a.dou_data is None or n.dou_data > a.dou_data):
                m.nova_dou.add(p)
            continue
        n = fora.get(p)
        if n is not None and n.fase != a.fase:
            m.fase_mudou.add(p)
        if n is not None and n.selo == VENCIDO and a.selo != VENCIDO:
            m.venceram.add(p)
        else:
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


def _gravar_foto_de_partida(store: "Store", con, busca_id: int, filtros: Filtros, obra: Obra | None,
                            hoje: date) -> None:
    if con is None:  # ainda não há base: a primeira atualização grava a primeira foto
        return
    store.gravar_foto(busca_id, hoje, fotografar(con, filtros, obra, store.carregar_grupos(), hoje, None))


def criar_busca_com_foto(store: "Store", con, nome: str, filtros: Filtros, obra: Obra | None, hoje: date) -> int:
    """Cria a busca salva e grava a foto de partida (com `con` = conexão à base; None = sem base)."""
    busca_id = store.criar_busca(nome, filtros, obra)
    _gravar_foto_de_partida(store, con, busca_id, filtros, obra, hoje)
    return busca_id


def atualizar_busca_com_foto(store: "Store", con, busca_id: int, nome: str, filtros: Filtros, obra: Obra | None,
                             hoje: date) -> None:
    """Grava a busca. Se os filtros ou a obra mudaram, apaga as fotos e grava uma nova foto de partida
    (as fotos antigas são de outra pesquisa e gerariam mudanças falsas). Só renomear mantém as fotos."""
    antiga = store.obter_busca(busca_id)
    store.atualizar_busca(busca_id, nome, filtros, obra)
    if antiga.filtros != filtros or antiga.obra != obra:
        store.apagar_fotos(busca_id)
        _gravar_foto_de_partida(store, con, busca_id, filtros, obra, hoje)


def recalcular_fotos(cfg: Config, hoje: date) -> None:
    """Grava a foto de hoje de cada busca salva e apaga as fotos com mais de 90 dias.

    Usada como `pos_carga` da atualização. Uma busca com erro não impede as outras; no fim, se alguma
    falhou, levanta RuntimeError com os nomes (a atualização registra isso como aviso).
    """
    from prospec.salvas.store import Store

    pasta = Path(cfg.data_dir)
    store = Store(pasta / ARQ_APP)
    falhas: list[str] = []
    ids = store.ids_buscas()
    if ids:
        grupos = store.carregar_grupos()
        con = duckdb.connect(str(pasta / ARQ_BASE), read_only=True)
        try:
            for busca_id in ids:
                try:
                    busca = store.obter_busca(busca_id)
                except Exception as e:
                    log.error("busca salva %d ilegível: %s", busca_id, e, exc_info=True)
                    falhas.append(_nome_bruto(store, busca_id))
                    continue
                try:
                    anterior = store.foto_antes_de(busca_id, hoje)
                    foto = fotografar(con, busca.filtros, busca.obra, grupos, hoje, anterior)
                    store.gravar_foto(busca_id, hoje, foto)
                except Exception as e:
                    log.error("foto da busca salva %r falhou: %s", busca.nome, e, exc_info=True)
                    falhas.append(busca.nome)
        finally:
            con.close()
    store.limpar_fotos(antes_de=hoje - timedelta(days=DIAS_HISTORICO))
    if falhas:
        raise RuntimeError("não foi possível atualizar a(s) busca(s) salva(s): " + ", ".join(falhas))


def _nome_bruto(store: "Store", busca_id: int) -> str:
    """Nome de uma busca cujos filtros não puderam ser lidos (para a mensagem de erro)."""
    try:
        return store.nome_busca(busca_id)
    except Exception:
        return f"#{busca_id}"
