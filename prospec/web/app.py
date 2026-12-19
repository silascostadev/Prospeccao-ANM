"""API web local (FastAPI) e a página do app.

- anm.duckdb é aberto só para leitura a cada requisição e fechado no fim (a atualização substitui o
  arquivo). Sem base, as rotas que precisam dela respondem 503 com mensagem em português.
- app.sqlite (buscas salvas, fotos, grupos) fica com o Store, uma conexão por operação.
- Só atende Host localhost/127.0.0.1, não tem CORS e as rotas POST/PUT só aceitam JSON: outra página
  aberta no navegador não consegue usar a API.
- Erros sempre como {"detail": "<mensagem em português>"}.

O contrato de cada rota está no relatório da Tarefa 9 (.superpowers/sdd/.../task-9-report.md).
"""
from __future__ import annotations

import dataclasses
import json
import logging
import math
import mimetypes
import re
import threading
import time
import unicodedata
from collections import OrderedDict
from contextlib import ExitStack, asynccontextmanager, contextmanager
from datetime import date, datetime, timedelta
from http import HTTPStatus
from pathlib import Path
from typing import Callable, Literal

import duckdb
import httpx
import shapely
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

import prospec.agendador as agendador
import prospec.atualizar as mod_atualizar
from prospec.anm.colunas import normalizar_processo
from prospec.busca import servico
from prospec.busca.filtros import NOME_OBRA_MAX, RAIO_MAX_KM, SELOS_PADRAO, Filtros, Obra
from prospec.busca.geo import distancias_km
from prospec.busca.servico import Linha
from prospec.config import Config, save_config
from prospec.dominio.documento import formatar_documento
from prospec.dominio.validade import Selo
from prospec.exportar import documento_titular, texto_arrendatario
from prospec.exportar.excel import gerar_excel
from prospec.exportar.kmz import gerar_kmz
from prospec.ordem_colunas import normalizar_colunas
from prospec.salvas import mudancas as mod_mudancas
from prospec.salvas.mudancas import Mudancas, comparar
from prospec.salvas.store import Store

log = logging.getLogger("prospec.web")

PASTA_STATIC = Path(__file__).parent / "static"
HOSTS_PERMITIDOS = ["localhost", "127.0.0.1"]
LIMITE_MAPA = 5000        # features por /api/geojson
LIMITE_KMZ = 5000         # processos por KMZ
MAX_POR_PAGINA = 1000
NOMINATIM = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "ProspeccaoANM-local"
_get_nominatim = httpx.get  # trocado nos testes (nenhum teste acessa a rede)
_INTERVALO_NOMINATIM_S = 1.0  # política de uso do Nominatim: no máximo 1 consulta por segundo
_CACHE_ENTRADAS = 2
_CACHE_MAX_LINHAS = 300_000  # a base inteira tem ~263 mil processos

_DECIMAIS_DEMAIS = re.compile(r"(\.\d{6})\d+")
MIME_XLSX ="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MIME_KMZ = "application/vnd.google-earth.kmz"

SELOS = [s.value for s in (Selo.VALIDO, Selo.SEM_VENCIMENTO, Selo.VENCIDO, Selo.SEM_TITULO)]
CATEGORIAS = (  # (chave na resposta, rótulo por linha, atributo de Mudancas)
    ("novos", "novo", "novos"),
    ("fase_mudou", "fase_mudou", "fase_mudou"),
    ("venceram", "venceu", "venceram"),
    ("nova_dou", "nova_dou", "nova_dou"),
    ("sairam", "saiu", "sairam"),
)
_HORARIO = re.compile(r"(?:[01]\d|2[0-3]):[0-5]\d")
MSG_ERRO_INTERNO = ("Erro interno no app: a operação não foi concluída. Tente de novo; se continuar, "
                    "reinicie o app (o detalhe fica no registro do servidor).")
MSG_HORARIO ="Horário inválido: use HH:MM, de 00:00 a 23:59 (por exemplo 07:00)."
CACHE_TAREFA_S = 600.0             # por quanto tempo vale a consulta "a tarefa diária existe?"
INTERVALO_VERIFICACAO_S = 3600.0   # app aberto: de quanto em quanto tempo vê se a base precisa atualizar
IDADE_ALERTA = timedelta(hours=30)  # base mais velha que isto: faixa amarela de base desatualizada


# =============================================================================
# Modelos de entrada (validados; erros viram 422 com mensagem em português)
# =============================================================================
class _Modelo(BaseModel):
    model_config = ConfigDict(extra="forbid")


_Lista = Field(default_factory=list, max_length=2000)


class FiltrosIn(_Modelo):
    fases: list[str] = _Lista
    selos: list[Literal["Válido", "Sem vencimento", "Vencido", "Sem título"]] = Field(
        default_factory=lambda: list(SELOS_PADRAO), max_length=4)
    vence_em_dias: int | None = Field(None, ge=0, le=36500)
    substancias: list[str] = _Lista
    usos: list[str] = _Lista
    ufs: list[str] = _Lista
    municipios: list[str] = _Lista
    area_min: float | None = Field(None, ge=0, allow_inf_nan=False)
    area_max: float | None = Field(None, ge=0, allow_inf_nan=False)
    texto: str | None = Field(None, max_length=200)
    dou: Literal["tanto_faz", "com", "sem"] = "tanto_faz"

    @model_validator(mode="after")
    def _faixa_de_area(self):
        if self.area_min is not None and self.area_max is not None and self.area_min > self.area_max:
            raise ValueError("a área mínima não pode ser maior que a máxima")
        return self

    def para_filtros(self) -> Filtros:
        return Filtros(**self.model_dump())


class ObraIn(_Modelo):
    lat: float = Field(ge=-90, le=90, allow_inf_nan=False)
    lon: float = Field(ge=-180, le=180, allow_inf_nan=False)
    raio_km: float = Field(ge=0, le=RAIO_MAX_KM, allow_inf_nan=False)
    nome: str | None = Field(None, max_length=NOME_OBRA_MAX)  # rótulo (endereço); não muda o resultado

    def para_obra(self) -> Obra:
        return Obra(self.lat, self.lon, self.raio_km, nome=self.nome)


ColunaOrdem = Literal["processo", "fase", "selo", "vencimento", "dou_data", "substancias", "usos", "area_ha",
                      "titular", "titular_doc", "arrendatario", "municipios", "uf", "distancia_km"]


class OrdemIn(_Modelo):
    coluna: ColunaOrdem
    desc: bool = False


class ColunasIn(_Modelo):
    colunas: list[ColunaOrdem] = Field(max_length=50)


class PesquisaIn(_Modelo):
    filtros: FiltrosIn | None = None
    obra: ObraIn | None = None
    busca_id: int | None = None
    pagina: int = Field(1, ge=1)
    por_pagina: int = Field(100, ge=1, le=MAX_POR_PAGINA)
    ordem: OrdemIn | None = None
    so_mudancas: bool = False

    @model_validator(mode="after")
    def _so_mudancas_com_busca(self):
        if self.so_mudancas and self.busca_id is None:
            raise ValueError("“mostrar só as mudanças” exige uma busca salva (busca_id)")
        return self


class MapaIn(_Modelo):
    filtros: FiltrosIn = Field(default_factory=FiltrosIn)
    obra: ObraIn | None = None


class ExportarIn(_Modelo):
    filtros: FiltrosIn = Field(default_factory=FiltrosIn)
    obra: ObraIn | None = None
    processos: list[str] | None = Field(None, max_length=1_000_000)
    ordem: OrdemIn | None = None
    colunas: list[ColunaOrdem] | None = Field(None, max_length=50)


class BuscaIn(_Modelo):
    nome: str = Field(max_length=200)
    filtros: FiltrosIn = Field(default_factory=FiltrosIn)
    obra: ObraIn | None = None

    @field_validator("nome")
    @classmethod
    def _nome(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("o nome da busca não pode ficar vazio")
        return v.strip()


class ConfigIn(_Modelo):
    horario_atualizacao: str

    @field_validator("horario_atualizacao")
    @classmethod
    def _horario(cls, v: str) -> str:
        if not _HORARIO.fullmatch(v):
            raise ValueError(MSG_HORARIO)
        return v


class GruposIn(_Modelo):
    grupos: dict[str, list[str]] = Field(max_length=500)

    @field_validator("grupos")
    @classmethod
    def _grupos(cls, v: dict[str, list[str]]) -> dict[str, list[str]]:
        limpos: dict[str, list[str]] = {}
        for nome, nomes in v.items():
            nome = nome.strip()
            if not nome or len(nome) > 100:
                raise ValueError("cada grupo precisa de um nome (até 100 caracteres)")
            if nome in limpos:
                raise ValueError(f"grupo repetido: {nome}")
            itens = [n.strip() for n in nomes]
            if any(not n for n in itens):
                raise ValueError(f"o grupo {nome} tem uma substância sem nome")
            limpos[nome] = list(dict.fromkeys(itens))
        return limpos


class VistasIn(_Modelo):
    nomes: list[str] = Field(max_length=5000)


# =============================================================================
# Mensagens de validação em português
# =============================================================================
_ROTULOS = {
    "filtros": "Filtros", "obra": "Obra", "fases": "Fase", "selos": "Validade", "vence_em_dias": "Vence em até (dias)",
    "substancias": "Substâncias", "usos": "Tipo de uso", "ufs": "UF", "municipios": "Municípios",
    "area_min": "Área mínima", "area_max": "Área máxima", "texto": "Titular / CPF-CNPJ / nº do processo",
    "dou": "Publicação D.O.U.", "lat": "Latitude da obra", "lon": "Longitude da obra", "raio_km": "Raio",
    "busca_id": "Busca salva", "pagina": "Página", "por_pagina": "Linhas por página", "ordem": "Ordenação",
    "coluna": "Coluna de ordenação", "desc": "Ordem decrescente", "so_mudancas": "Mostrar só as mudanças",
    "processos": "Processos", "nome": "Nome da busca", "horario_atualizacao": "Horário", "grupos": "Grupos",
    "p": "Processo", "q": "Endereço", "id": "Busca salva", "nomes": "Nomes de substância",
}


def _num(v) -> str:
    return f"{v:g}".replace(".", ",") if isinstance(v, float) else str(v)


def _mensagem_erro(e: dict) -> str:
    tipo, ctx = e.get("type", ""), e.get("ctx") or {}
    campos = [str(x) for x in e.get("loc", ()) if isinstance(x, str) and x not in ("body", "query", "path")]
    if campos and campos[-1] == "horario_atualizacao":
        return MSG_HORARIO
    if tipo == "json_invalid":
        return "O corpo da requisição não é um JSON válido."
    if tipo == "missing" and not campos:
        return "Faltou o corpo da requisição (JSON)."
    if tipo == "extra_forbidden":
        return f"Campo desconhecido: {'.'.join(campos)}."
    if campos[-2:] == ["obra", "nome"]:
        rotulo = "Nome da obra"
    else:
        rotulo = next((_ROTULOS[c] for c in reversed(campos) if c in _ROTULOS), ".".join(campos) or "Requisição")
    if tipo == "value_error":
        texto = str(ctx.get("error") or e.get("msg", ""))
        if not campos:
            return texto[:1].upper() + texto[1:] + "."
    elif tipo == "missing":
        texto = "é obrigatório"
    elif tipo in ("float_type", "float_parsing", "finite_number"):
        texto = "deve ser um número"
    elif tipo in ("int_type", "int_parsing", "int_from_float"):
        texto = "deve ser um número inteiro"
    elif tipo in ("greater_than_equal", "greater_than"):
        texto = f"deve ser no mínimo {_num(ctx.get('ge', ctx.get('gt')))}"
    elif tipo in ("less_than_equal", "less_than"):
        texto = f"deve ser no máximo {_num(ctx.get('le', ctx.get('lt')))}"
    elif tipo == "literal_error":
        texto = f"valor {e.get('input')!r} não aceito (use {str(ctx.get('expected', '')).replace(' or ', ' ou ')})"
    elif tipo == "list_type":
        texto = "deve ser uma lista"
    elif tipo in ("string_type", "string_unicode"):
        texto = "deve ser texto"
    elif tipo in ("dict_type", "model_type", "model_attributes_type"):
        texto = "deve ser um objeto"
    elif tipo in ("bool_type", "bool_parsing"):
        texto = "deve ser verdadeiro ou falso"
    elif tipo == "string_too_long":
        texto = f"deve ter no máximo {ctx.get('max_length')} caracteres"
    elif tipo in ("too_long", "too_short"):
        texto = "tem quantidade de itens fora do limite"
    else:
        texto = "valor inválido"
    if rotulo == "Raio" and tipo.startswith(("greater", "less")):
        texto += " km"
    return f"{rotulo}: {texto}."


def _detalhe_validacao(erros) -> str:
    return " ".join(dict.fromkeys(_mensagem_erro(e) for e in erros))


_PADRAO_HTTP = {404: "Endereço não encontrado.", 405: "Método não permitido nesta rota."}


# =============================================================================
# Linhas: formatação, ordenação e JSON
# =============================================================================
def _formatada(l: Linha) -> Linha:
    """CNPJ pontuado no titular e no arrendatário (CPF mascarado fica como está)."""
    return dataclasses.replace(l, titular_doc=formatar_documento(l.titular_doc),
                               arrendatario_doc=formatar_documento(l.arrendatario_doc))


def _iso(d: date | None) -> str | None:
    return d.isoformat() if d else None


def _linha_json(l: Linha) -> dict:
    f = _formatada(l)
    return {
        "processo": f.processo, "fase": f.fase, "selo": f.selo,
        "vencimento": _iso(f.vencimento), "vencimento_texto": f.vencimento_texto,
        "dou_data": _iso(f.dou_data),
        "substancias": f.substancias, "usos": f.usos, "area_ha": f.area_ha,
        "titular": f.titular, "titular_doc": documento_titular(f),
        "arrendatario": f.arrendatario, "arrendatario_doc": f.arrendatario_doc,
        "arrendatario_texto": texto_arrendatario(f),
        "municipios": f.municipios, "uf": f.uf,
        "distancia_km": None if f.distancia_km is None else round(f.distancia_km, 3),
    }


def _texto_ord(s: str) -> str:
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii").casefold()


def _chave_texto(atributo: str):
    def f(l: Linha):
        v = getattr(l, atributo)
        return _texto_ord(v) if v else None
    return f


_ORDEM_SELO = {s: i for i, s in enumerate(SELOS)}
_CHAVES: dict[str, Callable] = {
    "processo": lambda l: servico._chave_processo(l.processo),
    "selo": lambda l: _ORDEM_SELO.get(l.selo, len(SELOS)) if l.selo else None,
    "vencimento": lambda l: l.vencimento,
    "dou_data": lambda l: l.dou_data,
    "area_ha": lambda l: l.area_ha,
    "distancia_km": lambda l: l.distancia_km,
    "titular_doc": lambda l: re.sub(r"\D", "", l.titular_doc) or l.titular_doc if l.titular_doc else None,
    **{c: _chave_texto(c) for c in ("fase", "substancias", "usos", "titular", "arrendatario", "municipios", "uf")},
}


def _ordenar(linhas: list[Linha], ordem: OrdemIn | None) -> list[Linha]:
    """Ordem estável pela coluna; valores vazios sempre no fim, nos dois sentidos."""
    if ordem is None:
        return linhas
    chave = _CHAVES[ordem.coluna]
    com, sem = [], []
    for l in linhas:
        k = chave(l)
        (sem if k is None else com).append((k, l))
    com.sort(key=lambda par: par[0], reverse=ordem.desc)
    return [l for _, l in com] + [l for _, l in sem]


def _linha_vazia(processo: str) -> Linha:
    return Linha(processo, None, None, None, None, None, None, None, None, None, None, None, None, None, None)


def _com_distancias(con, linhas: list[Linha], obra: Obra | None) -> list[Linha]:
    if obra is None or not linhas:
        return linhas
    geoms = servico.geometrias(con, [l.processo for l in linhas])
    dist = distancias_km(obra.lat, obra.lon, [geoms.get(l.processo) for l in linhas])
    return [dataclasses.replace(l, distancia_km=None if math.isnan(d) else float(d)) for l, d in zip(linhas, dist)]


def _numero(n: int) -> str:
    return f"{n:,}".replace(",", ".")


# =============================================================================
# Estado do app
# =============================================================================
class _CacheResultados:
    """Últimos resultados de pesquisa (paginar e ordenar sem refazer a consulta)."""

    def __init__(self):
        self._dados: OrderedDict = OrderedDict()
        self._trava = threading.Lock()

    def obter(self, chave, calcular):
        with self._trava:
            if chave in self._dados:
                self._dados.move_to_end(chave)
                return self._dados[chave]
        valor = calcular()
        if len(valor) <= _CACHE_MAX_LINHAS:
            with self._trava:
                self._dados[chave] = valor
                # no máximo _CACHE_ENTRADAS resultados e _CACHE_MAX_LINHAS linhas (~230 MB) no total
                while (len(self._dados) > _CACHE_ENTRADAS
                       or sum(len(v) for v in self._dados.values()) > _CACHE_MAX_LINHAS):
                    self._dados.popitem(last=False)
        return valor


class _Estado:
    def __init__(self, cfg: Config, relogio: Callable[[], datetime]):
        self.cfg = cfg
        self.relogio = relogio
        self.pasta = Path(cfg.data_dir)
        self.pasta.mkdir(parents=True, exist_ok=True)
        self.store = Store(self.pasta / mod_mudancas.ARQ_APP)
        self.cache = _CacheResultados()
        self.trava_config = threading.Lock()
        self.trava_atualizacao = threading.Lock()
        self.trava_sonda = threading.Lock()
        self.thread: threading.Thread | None = None
        self.trava_nominatim = threading.Lock()
        self.ultima_nominatim = 0.0
        self.trava_tarefa = threading.Lock()
        self._tarefa: tuple[bool | None, float] | None = None  # (existe?, quando foi consultada)
        self.parar = threading.Event()
        self.vigia: threading.Thread | None = None

    # ---------------------------------------------------------------- tarefa do Windows
    def tarefa_agendada(self) -> bool | None:
        """A tarefa diária existe no Agendador? (consulta guardada por CACHE_TAREFA_S; None = não se sabe)"""
        with self.trava_tarefa:
            if self._tarefa is None or time.monotonic() - self._tarefa[1] >= CACHE_TAREFA_S:
                try:
                    existe = agendador.tarefa_existe()
                except Exception:
                    log.exception("não foi possível consultar a tarefa agendada")
                    existe = None
                self._tarefa = (existe, time.monotonic())
            return self._tarefa[0]

    def marcar_tarefa(self, existe: bool | None) -> None:
        with self.trava_tarefa:
            self._tarefa = (existe, time.monotonic())

    # ---------------------------------------------------------------- datas
    def hoje(self) -> date:
        return self.relogio().date()

    def proxima(self) -> datetime:
        agora = self.relogio()
        h, m = (int(x) for x in self.cfg.horario_atualizacao.split(":"))
        alvo = agora.replace(hour=h, minute=m, second=0, microsecond=0)
        return alvo if alvo > agora else alvo + timedelta(days=1)

    # ---------------------------------------------------------------- base ANM
    @property
    def caminho_base(self) -> Path:
        return self.pasta / mod_atualizar.ARQ_BASE

    def atualizando(self) -> bool:
        if self.thread is not None and self.thread.is_alive():
            return True
        # Duas sondagens simultâneas da trava neste processo: a segunda veria a trava "ocupada" pela
        # primeira e diria que há atualização. Uma de cada vez.
        with self.trava_sonda:
            return mod_atualizar.atualizacao_em_andamento(self.cfg)

    @contextmanager
    def base(self):
        """(conexão só leitura, identidade do arquivo); 503 se não há base ou ela não abre agora."""
        try:
            st = self.caminho_base.stat()
            con = duckdb.connect(str(self.caminho_base), read_only=True)
        except FileNotFoundError:
            msg = "A base da ANM ainda não está disponível."
            if self.atualizando():
                msg += " A primeira atualização está em andamento (pode levar alguns minutos)."
            else:
                msg += " Use “Atualizar agora” para baixar os dados da ANM."
            raise HTTPException(503, msg)
        except (duckdb.Error, OSError) as e:
            log.warning("base indisponível: %s", e)
            raise HTTPException(503, "A base da ANM está sendo substituída ou não pôde ser aberta. "
                                     "Tente de novo em alguns instantes.")
        try:
            yield con, (st.st_mtime_ns, st.st_size)
        finally:
            con.close()

    @contextmanager
    def base_ou_none(self):
        """Como `base`, mas sem base devolve None (para gravar fotos quando possível)."""
        with ExitStack() as pilha:
            try:
                con, _ = pilha.enter_context(self.base())
            except HTTPException:
                con = None
            yield con

    def resultado(self, con, ident, filtros: Filtros, obra: Obra | None, grupos: dict) -> list[Linha]:
        hoje = self.hoje()
        chave = (ident, hoje, json.dumps(filtros.to_dict(), sort_keys=True, ensure_ascii=False),
                 json.dumps(obra.criterios() if obra else None), json.dumps(grupos, sort_keys=True, ensure_ascii=False))
        return self.cache.obter(chave, lambda: servico.pesquisar(con, filtros, obra, grupos, hoje))

    # ---------------------------------------------------------------- atualização
    def disparar_atualizacao(self) -> bool:
        with self.trava_atualizacao:
            if self.atualizando():
                return False
            self.thread = threading.Thread(target=self._rodar_atualizacao, name="atualizacao-anm", daemon=True)
            self.thread.start()
            return True

    def verificar_atualizacao(self) -> None:
        """Dispara a atualização se a base precisa (sem atualização boa há mais de 24 h ou sem base)."""
        try:
            if mod_atualizar.precisa_atualizar(self.cfg, self.relogio()):
                self.disparar_atualizacao()
        except Exception:
            log.exception("não foi possível verificar/iniciar a atualização")

    def _vigiar(self) -> None:
        while not self.parar.wait(INTERVALO_VERIFICACAO_S):
            self.verificar_atualizacao()

    def iniciar_vigia(self) -> None:
        """App aberto por dias: confere de hora em hora (a tarefa do Windows pode faltar ou falhar)."""
        self.parar.clear()
        self.vigia = threading.Thread(target=self._vigiar, name="vigia-atualizacao", daemon=True)
        self.vigia.start()

    def parar_vigia(self) -> None:
        self.parar.set()
        if self.vigia is not None:
            self.vigia.join(timeout=5)

    def _rodar_atualizacao(self) -> None:
        try:
            mod_atualizar.atualizar(self.cfg, pos_carga=mod_mudancas.recalcular_fotos)
        except Exception:
            log.exception("atualização iniciada pelo app falhou")

    # ---------------------------------------------------------------- buscas salvas
    def obter_busca(self, busca_id: int):
        try:
            return self.store.obter_busca(busca_id)
        except KeyError:
            raise HTTPException(404, f"Busca salva {busca_id} não encontrada.")
        except Exception as e:
            log.warning("busca salva %s ilegível: %s", busca_id, e)
            raise HTTPException(500, "Esta busca salva não pôde ser lida (dados gravados inválidos). "
                                     "Salve-a de novo com os filtros desejados ou exclua-a.")

    def mudancas(self, busca_id: int) -> tuple[Mudancas, date | None, date | None, list | None]:
        """(mudanças, data da foto atual, data da foto anterior, foto atual) das duas últimas fotos."""
        fotos = self.store.ultimas_fotos(busca_id, 2)
        atual = fotos[0][1] if fotos else None
        anterior = fotos[1][1] if len(fotos) > 1 else None
        data_atual = fotos[0][0] if atual is not None else None
        data_anterior = fotos[1][0] if anterior is not None and atual is not None else None
        m = comparar(anterior, atual) if atual is not None else comparar(None, [])
        return m, data_atual, data_anterior, atual

    def resumo_busca(self, busca_id: int) -> dict | None:
        item = {"id": busca_id, "nome": None, "filtros": None, "obra": None, "n_processos": None,
                "data_foto": None, "data_anterior": None, "contagens": {c: 0 for c, _, _ in CATEGORIAS},
                "erro": None}
        try:
            b = self.store.obter_busca(busca_id)
            item.update(nome=b.nome, filtros=b.filtros.to_dict(), obra=b.obra.to_dict() if b.obra else None)
            m, data_atual, data_anterior, atual = self.mudancas(busca_id)
            if atual is not None:
                item["n_processos"] = sum(1 for l in atual if l.no_resultado)
            item.update(data_foto=_iso(data_atual), data_anterior=_iso(data_anterior),
                        contagens={c: len(getattr(m, a)) for c, _, a in CATEGORIAS})
        except KeyError:
            return None  # excluída durante a listagem
        except Exception as e:
            log.warning("busca salva %s ilegível: %s", busca_id, e)
            item["nome"] = mod_mudancas._nome_bruto(self.store, busca_id)
            item["erro"] = ("Esta busca salva não pôde ser lida (dados gravados inválidos). "
                            "Salve-a de novo com os filtros desejados ou exclua-a.")
        return item


# =============================================================================
# App
# =============================================================================
def create_app(cfg: Config, atualizar_ao_iniciar: bool = True,
               relogio: Callable[[], datetime] = datetime.now) -> FastAPI:
    estado = _Estado(cfg, relogio)

    @asynccontextmanager
    async def ciclo_de_vida(app: FastAPI):
        if atualizar_ao_iniciar:
            estado.verificar_atualizacao()
            estado.iniciar_vigia()
        try:
            yield
        finally:
            estado.parar_vigia()

    app = FastAPI(title="Prospecção ANM", lifespan=ciclo_de_vida, docs_url=None, redoc_url=None,
                  openapi_url=None)
    app.state.estado = estado

    # ------------------------------------------------------------ erros em português
    @app.exception_handler(RequestValidationError)
    async def _erro_validacao(request: Request, exc: RequestValidationError):
        return JSONResponse({"detail": _detalhe_validacao(exc.errors())}, status_code=422)

    @app.exception_handler(StarletteHTTPException)
    async def _erro_http(request: Request, exc: StarletteHTTPException):
        detalhe = exc.detail
        if not isinstance(detalhe, str) or detalhe == HTTPStatus(exc.status_code).phrase:
            detalhe = _PADRAO_HTTP.get(exc.status_code, "Não foi possível atender a requisição.")
        return JSONResponse({"detail": detalhe}, status_code=exc.status_code, headers=getattr(exc, "headers", None))

    @app.exception_handler(Exception)
    async def _erro_inesperado(request: Request, exc: Exception):  # rede de segurança fora do middleware
        log.error("erro inesperado em %s %s", request.method, request.url.path, exc_info=exc)
        return JSONResponse({"detail": MSG_ERRO_INTERNO}, status_code=500)

    # ------------------------------------------------------------ segurança
    @app.middleware("http")
    async def _so_json(request: Request, call_next):
        if request.method in ("POST", "PUT", "PATCH"):
            tipo = request.headers.get("content-type", "").split(";")[0].strip().lower()
            if tipo != "application/json":
                return JSONResponse({"detail": "Envie os dados em JSON (Content-Type: application/json)."},
                                    status_code=415)
        try:
            resp = await call_next(request)
        except Exception:
            log.exception("erro inesperado em %s %s", request.method, request.url.path)
            resp = JSONResponse({"detail": MSG_ERRO_INTERNO}, status_code=500)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        # o OpenStreetMap exige o Referer nos mapas de fundo (403 sem ele); para fora vai só a origem
        resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if request.url.path.startswith("/static/"):
            resp.headers.setdefault("Cache-Control", "no-cache")  # revalida os módulos JS após atualizar o app
        return resp

    # por último = mais externo: o Host é conferido antes de tudo
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=HOSTS_PERMITIDOS)

    # ------------------------------------------------------------ página
    @app.get("/", include_in_schema=False)
    def index():
        pagina = PASTA_STATIC / "index.html"
        if not pagina.is_file():
            raise HTTPException(404, "A página do app (static/index.html) não foi encontrada.")
        return FileResponse(pagina, media_type="text/html; charset=utf-8", headers={"Cache-Control": "no-cache"})

    # O registro do Windows pode mapear .js para text/plain; com nosniff o navegador recusaria o script.
    mimetypes.add_type("text/javascript", ".js")
    mimetypes.add_type("text/css", ".css")
    if PASTA_STATIC.is_dir():
        app.mount("/static", StaticFiles(directory=PASTA_STATIC), name="static")

    # ------------------------------------------------------------ status, config, atualizar
    @app.get("/api/status")
    def status():
        st = mod_atualizar.ler_status(cfg)
        tarefa = estado.tarefa_agendada()
        ultima = mod_atualizar._data(st["ultima_ok"])
        base_disponivel = estado.caminho_base.is_file()
        st.update(atualizando=estado.atualizando(),
                  # sem a tarefa no Windows não há "próxima" a prometer (None = não deu para consultar)
                  proxima=None if tarefa is False else estado.proxima().isoformat(timespec="seconds"),
                  tarefa_agendada=tarefa,
                  horario_atualizacao=cfg.horario_atualizacao, base_disponivel=base_disponivel,
                  desatualizada=bool(base_disponivel and ultima is not None
                                     and relogio() - ultima > IDADE_ALERTA))
        return st

    @app.get("/api/config")
    def ler_config():
        return {"horario_atualizacao": cfg.horario_atualizacao}

    @app.put("/api/config")
    def gravar_config(corpo: ConfigIn):
        with estado.trava_config:
            anterior = cfg.horario_atualizacao
            novo = dataclasses.replace(cfg, horario_atualizacao=corpo.horario_atualizacao)
            try:
                agendador.registrar_tarefa(novo)
            except (RuntimeError, ValueError, OSError) as e:
                log.warning("registrar_tarefa falhou: %s", e)
                texto = str(e)
                if not texto.lower().startswith("não foi possível agendar"):
                    texto = f"Não foi possível agendar a atualização diária: {texto}"
                raise HTTPException(500, f"{texto} O horário continua {anterior}.")
            try:
                save_config(novo)
            except OSError as e:
                try:
                    agendador.registrar_tarefa(cfg)  # a tarefa volta ao horário que a config ainda diz
                except Exception:
                    log.exception("não foi possível devolver a tarefa ao horário %s", anterior)
                raise HTTPException(500, f"O novo horário não pôde ser gravado ({e}). O horário continua {anterior}.")
            cfg.horario_atualizacao = novo.horario_atualizacao
            estado.marcar_tarefa(True)
        return {"horario_atualizacao": cfg.horario_atualizacao}

    @app.get("/api/colunas")
    def ler_colunas():
        return {"colunas": normalizar_colunas(cfg.colunas)}

    @app.put("/api/colunas")
    def gravar_colunas(corpo: ColunasIn):
        # rota própria: a de /api/config reagenda a tarefa do Windows
        with estado.trava_config:
            lista = normalizar_colunas(corpo.colunas)
            try:
                save_config(dataclasses.replace(cfg, colunas=lista))
            except OSError as e:
                raise HTTPException(500, f"A ordem das colunas não pôde ser gravada ({e}).")
            cfg.colunas = lista
        return {"colunas": lista}

    @app.post("/api/atualizar", status_code=202)
    def atualizar_agora():
        if not estado.disparar_atualizacao():
            raise HTTPException(409, "Já existe uma atualização em andamento.")
        return {"iniciada": True}

    # ------------------------------------------------------------ opções e grupos
    def _substancias(con) -> list[str]:
        nomes = [r[0] for r in con.execute("SELECT DISTINCT substancia FROM proc_substancias "
                                           "WHERE substancia IS NOT NULL").fetchall()]
        return sorted(nomes, key=_texto_ord)

    def _sem_grupo(todas: list[str], grupos: dict) -> list[str]:
        agrupados = {n for nomes in grupos.values() for n in nomes}
        return [n for n in todas if n not in agrupados]

    def _novas_sem_grupo(todas: list[str], grupos: dict) -> list[str]:
        """Nomes que apareceram na base depois da referência gravada e que não estão em nenhum grupo."""
        sem = set(_sem_grupo(todas, grupos))
        return [n for n in estado.store.substancias_novas(todas) if n in sem]

    @app.get("/api/opcoes")
    def opcoes():
        grupos = estado.store.carregar_grupos()
        with estado.base() as (con, _):
            def coluna(sql: str) -> list:
                return [r[0] for r in con.execute(sql).fetchall()]

            fases = coluna("SELECT DISTINCT fase FROM processos WHERE fase IS NOT NULL")
            subs = _substancias(con)
            usos = coluna("SELECT DISTINCT uso FROM proc_substancias WHERE uso IS NOT NULL")
            ufs = coluna("SELECT uf FROM proc_municipios WHERE uf IS NOT NULL UNION "
                         "SELECT uf FROM processos WHERE uf IS NOT NULL")
            muns = con.execute("SELECT DISTINCT uf, municipio FROM proc_municipios "
                               "WHERE uf IS NOT NULL AND municipio IS NOT NULL").fetchall()
        ufs = sorted(u for u in ufs if re.fullmatch(r"[A-Z]{2}", u))
        por_uf: dict[str, list[str]] = {}
        for uf, mun in muns:
            por_uf.setdefault(uf, []).append(mun)
        return {
            "fases": sorted(fases, key=_texto_ord),
            "selos": SELOS,
            "substancias": subs,
            "grupos": grupos,
            "usos": sorted(usos, key=_texto_ord),
            "ufs": ufs,
            "municipios": {uf: sorted(por_uf[uf], key=_texto_ord) for uf in sorted(por_uf)},
            "substancias_sem_grupo": _sem_grupo(subs, grupos),
            "substancias_novas_sem_grupo": _novas_sem_grupo(subs, grupos),
        }

    @app.get("/api/grupos")
    def ler_grupos():
        grupos = estado.store.carregar_grupos()
        with estado.base_ou_none() as con:
            subs = _substancias(con) if con is not None else None
        return {"grupos": grupos, "substancias": subs,
                "substancias_sem_grupo": _sem_grupo(subs, grupos) if subs is not None else None,
                "substancias_novas_sem_grupo": _novas_sem_grupo(subs, grupos) if subs is not None else None}

    @app.post("/api/substancias/vistas")
    def substancias_vistas(corpo: VistasIn):
        """Dispensa o aviso de nomes novos: estes nomes passam a contar como já vistos."""
        estado.store.marcar_substancias_vistas([n.strip() for n in corpo.nomes if n.strip()])
        with estado.base_ou_none() as con:
            subs = _substancias(con) if con is not None else None
        novas = _novas_sem_grupo(subs, estado.store.carregar_grupos()) if subs is not None else None
        return {"substancias_novas_sem_grupo": novas}

    @app.put("/api/grupos")
    def gravar_grupos(corpo: GruposIn):
        aviso = None
        ids: list[int] = []
        with estado.base_ou_none() as con:
            try:
                ids = mod_mudancas.salvar_grupos_com_fotos(estado.store, con, corpo.grupos, estado.hoje())
            except RuntimeError as e:
                aviso = f"Os grupos foram salvos, mas houve um problema: {e}"
        resp = ler_grupos()
        resp.update(buscas_recomecadas=ids, aviso=aviso)
        return resp

    # ------------------------------------------------------------ pesquisa
    @app.post("/api/pesquisar")
    def pesquisar(corpo: PesquisaIn):
        busca = estado.obter_busca(corpo.busca_id) if corpo.busca_id is not None else None
        if busca is not None and corpo.filtros is None:  # filtros ausentes ou null: critérios da busca salva
            filtros = busca.filtros
            obra =corpo.obra.para_obra() if corpo.obra else busca.obra  # obra ausente ou null: a salva
        else:
            filtros = (corpo.filtros or FiltrosIn()).para_filtros()
            obra = corpo.obra.para_obra() if corpo.obra else None
        grupos = estado.store.carregar_grupos()
        hoje = estado.hoje()

        with estado.base() as (con, ident):
            linhas = estado.resultado(con, ident, filtros, obra, grupos)
            resp: dict = {"total_resultado": len(linhas), "com_distancia": obra is not None}
            rotulos: dict[str, list[str]] = {}
            fora: list[Linha] = []
            ausentes: set[str] = set()
            if busca is not None:
                m, data_atual, data_anterior, _ = estado.mudancas(busca.id)
                for _, rotulo, atributo in CATEGORIAS:
                    for p in getattr(m, atributo):
                        rotulos.setdefault(p, []).append(rotulo)
                presentes = {l.processo for l in linhas}
                faltam = sorted(set(rotulos) - presentes, key=servico._chave_processo)
                achadas = {l.processo: l for l in _com_distancias(con, servico.situacao_hoje(con, faltam, hoje), obra)}
                ausentes = {p for p in faltam if p not in achadas}
                fora = [achadas.get(p) or _linha_vazia(p) for p in faltam]

        def js(l: Linha, no_resultado: bool) -> dict:
            d = _linha_json(l)
            if busca is not None:
                d.update(mudancas=rotulos.get(l.processo, []), no_resultado=no_resultado,
                         na_base=l.processo not in ausentes)
            return d

        if corpo.so_mudancas:
            lista = [(l, True) for l in linhas if l.processo in rotulos] + [(l, False) for l in fora]
        else:
            lista = [(l, True) for l in linhas]
        no_res = {id(l): n for l, n in lista}
        ordenadas = _ordenar([l for l, _ in lista], corpo.ordem)
        inicio = (corpo.pagina - 1) * corpo.por_pagina
        pagina = ordenadas[inicio:inicio + corpo.por_pagina]
        resp.update(total=len(ordenadas), pagina=corpo.pagina, por_pagina=corpo.por_pagina,
                    linhas=[js(l, no_res[id(l)]) for l in pagina])
        if busca is not None:
            resp["mudancas"] = {
                "data_atual": _iso(data_atual), "data_anterior": _iso(data_anterior),
                **{c: sorted(getattr(m, a), key=servico._chave_processo) for c, _, a in CATEGORIAS},
                "contagens": {c: len(getattr(m, a)) for c, _, a in CATEGORIAS},
                "fora_do_resultado": [js(l, False) for l in fora],
            }
        return resp

    # ------------------------------------------------------------ mapa
    @app.post("/api/geojson")
    def geojson(corpo: MapaIn):
        if corpo.obra is None:
            return {"type": "FeatureCollection", "features": [], "total": 0, "truncado": False}
        filtros, obra = corpo.filtros.para_filtros(), corpo.obra.para_obra()
        grupos = estado.store.carregar_grupos()
        with estado.base() as (con, ident):
            linhas = estado.resultado(con, ident, filtros, obra, grupos)  # já pela distância
            escolhidas = linhas[:LIMITE_MAPA]
            geoms = servico.geometrias(con, [l.processo for l in escolhidas])
        partes = []
        for l in escolhidas:
            g = geoms.get(l.processo)
            if g is None or g.is_empty:
                continue
            f = _formatada(l)
            props = {"processo": f.processo, "selo": f.selo, "fase": f.fase, "substancias": f.substancias,
                     "area_ha": f.area_ha, "titular": f.titular, "titular_doc": documento_titular(f),
                     "arrendatario": f.arrendatario, "arrendatario_doc": f.arrendatario_doc}
            geometria = _DECIMAIS_DEMAIS.sub(r"\1", shapely.to_geojson(g))  # 6 casas ~ 0,1 m
            partes.append('{"type":"Feature","geometry":' + geometria + ',"properties":'
                          + json.dumps(props, ensure_ascii=False) + "}")
        texto = ('{"type":"FeatureCollection","features":[' + ",".join(partes) + '],"total":' + str(len(linhas))
                 + ',"truncado":' + ("true" if len(linhas) > LIMITE_MAPA else "false") + "}")
        return Response(texto, media_type="application/json")

    # ------------------------------------------------------------ processo
    @app.get("/api/processo")
    def processo(p: str = Query(..., max_length=50)):
        try:
            numero = normalizar_processo(p)
        except ValueError:
            numero = p.strip()
        with estado.base() as (con, _):
            try:
                det = servico.detalhes(con, numero)
            except KeyError:
                raise HTTPException(404, f"Processo {p.strip()} não encontrado na base da ANM.")
            linha = servico.situacao_hoje(con, [numero], estado.hoje())[0]
        for pessoa in det["pessoas"]:
            pessoa["documento"] = formatar_documento(pessoa["documento"])
        return jsonable_encoder({"processo": _linha_json(linha), **det})

    # ------------------------------------------------------------ exportar
    def _linhas_exportar(corpo: ExportarIn, maximo: int | None) -> tuple[list[Linha], Obra | None, dict | None]:
        """Linhas a exportar (CNPJ pontuado). `processos` null = todos os resultados da busca; senão os
        pedidos, na ordem pedida, que existem na base. `maximo` (KMZ): também lê as geometrias."""
        filtros = corpo.filtros.para_filtros()
        obra = corpo.obra.para_obra() if corpo.obra else None
        pedidos = list(dict.fromkeys(corpo.processos)) if corpo.processos is not None else None
        if maximo is not None and pedidos is not None and len(pedidos) > maximo:
            _recusar_kmz(len(pedidos), maximo)
        grupos = estado.store.carregar_grupos()
        with estado.base() as (con, ident):
            if pedidos is None:
                linhas = estado.resultado(con, ident, filtros, obra, grupos)
                if maximo is not None and len(linhas) > maximo:
                    _recusar_kmz(len(linhas), maximo)
            else:
                achadas = {l.processo: l for l in servico.situacao_hoje(con, pedidos, estado.hoje())}
                linhas = _com_distancias(con, [achadas[p] for p in pedidos if p in achadas], obra)
            linhas = [_formatada(l) for l in _ordenar(linhas, corpo.ordem)]
            geoms = servico.geometrias(con, [l.processo for l in linhas]) if maximo is not None else None
        return linhas, obra, geoms

    def _recusar_kmz(n: int, maximo: int):
        raise HTTPException(422, f"O KMZ aceita no máximo {_numero(maximo)} processos por arquivo, e esta "
                                 f"exportação tem {_numero(n)}. Selecione menos processos ou use filtros mais "
                                 "restritos (o Excel não tem esse limite).")

    def _anexo(conteudo: bytes, extensao: str, mime: str) -> Response:
        nome = f"prospeccao-{estado.hoje().isoformat()}.{extensao}"
        return Response(conteudo, media_type=mime, headers={"Content-Disposition": f'attachment; filename="{nome}"'})

    @app.post("/api/exportar/excel")
    def exportar_excel(corpo: ExportarIn):
        linhas, obra, _ = _linhas_exportar(corpo, None)
        return _anexo(gerar_excel(linhas, com_distancia=obra is not None, colunas=corpo.colunas), "xlsx", MIME_XLSX)

    @app.post("/api/exportar/kmz")
    def exportar_kmz(corpo: ExportarIn):
        linhas, obra, geoms = _linhas_exportar(corpo, LIMITE_KMZ)
        return _anexo(gerar_kmz(linhas, geoms, obra), "kmz", MIME_KMZ)

    # ------------------------------------------------------------ buscas salvas
    @app.get("/api/buscas")
    def listar_buscas():
        itens = (estado.resumo_busca(i) for i in estado.store.ids_buscas())
        return [i for i in itens if i is not None]

    @app.get("/api/buscas/{busca_id}")
    def obter_busca(busca_id: int):
        b = estado.obter_busca(busca_id)
        return {"id": b.id, "nome": b.nome, "filtros": b.filtros.to_dict(),
                "obra": b.obra.to_dict() if b.obra else None}

    @app.post("/api/buscas", status_code=201)
    def criar_busca(corpo: BuscaIn):
        obra = corpo.obra.para_obra() if corpo.obra else None
        aviso = None
        with estado.base_ou_none() as con:
            try:
                busca_id = mod_mudancas.criar_busca_com_foto(estado.store, con, corpo.nome,
                                                             corpo.filtros.para_filtros(), obra, estado.hoje())
            except mod_mudancas.FotoDePartidaError as e:  # a busca ficou salva: não devolver erro (duplicaria)
                busca_id, aviso = e.busca_id, _aviso_foto(e)
        return {"id": busca_id, "aviso": aviso}

    @app.put("/api/buscas/{busca_id}")
    def editar_busca(busca_id: int, corpo: BuscaIn):
        obra = corpo.obra.para_obra() if corpo.obra else None
        aviso = None
        with estado.base_ou_none() as con:
            try:
                mod_mudancas.atualizar_busca_com_foto(estado.store, con, busca_id, corpo.nome,
                                                      corpo.filtros.para_filtros(), obra, estado.hoje())
            except KeyError:
                raise HTTPException(404, f"Busca salva {busca_id} não encontrada.")
            except mod_mudancas.FotoDePartidaError as e:
                aviso = _aviso_foto(e)
        return {"id": busca_id, "aviso": aviso}

    def _aviso_foto(e: Exception) -> str:
        return (f"A busca foi salva, mas a foto de hoje não pôde ser gravada ({e.__cause__ or e}). "
                "As mudanças passam a aparecer depois da próxima atualização.")

    @app.delete("/api/buscas/{busca_id}")
    def excluir_busca(busca_id: int):
        if busca_id not in estado.store.ids_buscas():
            raise HTTPException(404, f"Busca salva {busca_id} não encontrada.")
        estado.store.excluir_busca(busca_id)
        return {"excluida": busca_id}

    # ------------------------------------------------------------ endereço
    @app.get("/api/geocodificar")
    def geocodificar(q: str = Query("", max_length=200)):
        texto = q.strip()
        if not texto:
            raise HTTPException(422, "Digite um endereço, uma cidade ou coordenadas.")
        coord = _coordenadas(texto)
        if coord is not None:  # coordenadas coladas: nada sai do PC
            return [{"nome": texto, "lat": coord[0], "lon": coord[1]}]
        params = {"q": texto, "format": "jsonv2", "limit": "5", "countrycodes": "br"}
        try:
            with estado.trava_nominatim:
                espera = estado.ultima_nominatim + _INTERVALO_NOMINATIM_S - time.monotonic()
                if espera > 0:
                    time.sleep(espera)
                try:
                    r = _get_nominatim(NOMINATIM, params=params, headers={"User-Agent": USER_AGENT}, timeout=10.0)
                finally:
                    estado.ultima_nominatim = time.monotonic()
            r.raise_for_status()
            dados = r.json()
            resultado = [{"nome": str(d["display_name"]), "lat": float(d["lat"]), "lon": float(d["lon"])}
                         for d in dados]
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
            log.warning("Nominatim falhou: %s", e)
            raise HTTPException(502, "Não foi possível buscar o endereço agora (sem internet ou serviço "
                                     "indisponível). Tente de novo, cole as coordenadas ou clique no mapa.")
        return resultado

    return app


# Separador claro entre lat e lon: ";", vírgula seguida de espaço, ou espaço. Vírgula colada só entre
# números com ponto decimal ("-19.92,-43.94"); "-19,92" sozinho é ambíguo e vai para a busca de endereço.
_SEP_CLARO = r"(?:\s*;\s*|\s*,\s+|\s+)"
_COORD_PONTO_COLADO = re.compile(r"(-?\d{1,3}\.\d+),(-?\d{1,3}\.\d+)")
_COORD_PONTO = re.compile(rf"(-?\d{{1,3}}(?:\.\d+)?){_SEP_CLARO}(-?\d{{1,3}}(?:\.\d+)?)")
_COORD_VIRGULA = re.compile(rf"(-?\d{{1,3}},\d+){_SEP_CLARO}(-?\d{{1,3}},\d+)")


def _coordenadas(texto: str) -> tuple[float, float] | None:
    """"-19.92, -43.94", "-19.92,-43.94", "-19,92, -43,94", "-19,92 -43,94" ou "-19,92; -43,94" -> (lat, lon);
    outro texto -> None."""
    for regex in (_COORD_PONTO_COLADO, _COORD_PONTO, _COORD_VIRGULA):
        m = regex.fullmatch(texto)
        if m:
            lat, lon = (float(g.replace(",", ".")) for g in m.groups())
            if abs(lat) <= 90 and abs(lon) <= 180:
                return lat, lon
    return None
