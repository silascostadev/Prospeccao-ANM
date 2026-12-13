"""Estado do usuário em SQLite (data_dir/app.sqlite): buscas salvas, fotos diárias e grupos de substâncias.

- Uma conexão por operação: o app web é multi-thread e a atualização roda em outro processo.
- Cada foto é um único blob comprimido (zlib + JSON) por (busca, data): a busca padrão tem ~64 mil
  linhas e as fotos ficam 90 dias. Gravar de novo na mesma data substitui a foto.
"""
from __future__ import annotations

import copy
import json
import logging
import sqlite3
import zlib
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from prospec.busca.filtros import Filtros, Obra
from prospec.salvas.mudancas import FotoLinha
from prospec.substancias import GRUPOS_PADRAO, PREFIXO_GRUPO

log = logging.getLogger("prospec.salvas")
ESPERA_TRAVA_S = 30.0
_VERSAO_FOTO = 1

_ESQUEMA = """
CREATE TABLE IF NOT EXISTS buscas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nome TEXT NOT NULL,
    filtros TEXT NOT NULL,
    obra TEXT,
    criada_em TEXT NOT NULL,
    alterada_em TEXT NOT NULL,
    versao INTEGER NOT NULL DEFAULT 1  -- sobe quando os critérios (filtros, obra, grupos usados) mudam
);
CREATE TABLE IF NOT EXISTS fotos (
    busca_id INTEGER NOT NULL REFERENCES buscas(id) ON DELETE CASCADE,
    data TEXT NOT NULL,
    n_resultado INTEGER NOT NULL,
    dados BLOB NOT NULL,
    PRIMARY KEY (busca_id, data)
);
CREATE TABLE IF NOT EXISTS preferencias (
    chave TEXT PRIMARY KEY,
    valor TEXT NOT NULL
);
"""


@dataclass
class BuscaSalva:
    id: int
    nome: str
    filtros: Filtros
    obra: Obra | None
    versao: int = 1  # passe a gravar_foto(versao=...) para não gravar foto de critérios que já mudaram


def _agora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _codificar_foto(linhas: list[FotoLinha]) -> bytes:
    dados = {"v": _VERSAO_FOTO,
             "linhas": [[l.processo, l.fase, l.selo, l.vencimento_texto,
                         l.dou_data.isoformat() if l.dou_data else None, bool(l.no_resultado)] for l in linhas]}
    return zlib.compress(json.dumps(dados, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 6)


def _decodificar_ou_none(blob: bytes) -> list[FotoLinha] | None:
    """Foto ilegível (corrompida, versão desconhecida) conta como nenhuma."""
    try:
        return _decodificar_foto(blob)
    except Exception as e:
        log.warning("foto ilegível ignorada: %s", e)
        return None


def _usa_grupos(filtros_json: str, nomes: set[str]) -> bool:
    try:
        subs = json.loads(filtros_json).get("substancias") or []
    except (ValueError, AttributeError):
        return False
    return any(isinstance(s, str) and s.startswith(PREFIXO_GRUPO) and s[len(PREFIXO_GRUPO):] in nomes
               for s in subs)


def _decodificar_foto(blob: bytes) -> list[FotoLinha]:
    dados = json.loads(zlib.decompress(blob).decode("utf-8"))
    if dados.get("v") != _VERSAO_FOTO:
        raise ValueError(f"versão de foto desconhecida: {dados.get('v')!r}")
    return [FotoLinha(p, fase, selo, venc, date.fromisoformat(dou) if dou else None, bool(no_res))
            for p, fase, selo, venc, dou, no_res in dados["linhas"]]


def _grupos_alterados(antes: dict, depois: dict) -> set[str]:
    """Grupos cujo conjunto de nomes mudou (incluídos, removidos ou editados; a ordem não conta)."""
    return {g for g in set(antes) | set(depois) if set(antes.get(g) or []) != set(depois.get(g) or [])}


def _json_obra(obra: Obra | None) -> str | None:
    return json.dumps(obra.to_dict()) if obra else None


def _json_filtros(filtros: Filtros) -> str:
    return json.dumps(filtros.to_dict(), ensure_ascii=False)


class Store:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._conectar() as con:
            con.execute("PRAGMA journal_mode=WAL")  # leitores não bloqueiam a gravação das fotos
            con.executescript(_ESQUEMA)
            colunas = {r[1] for r in con.execute("PRAGMA table_info(buscas)")}
            if "versao" not in colunas:  # app.sqlite de antes da coluna
                con.execute("ALTER TABLE buscas ADD COLUMN versao INTEGER NOT NULL DEFAULT 1")

    @contextmanager
    def _conectar(self, escrita: bool = False):
        """Conexão nova, dentro de uma transação (commit no fim, rollback em erro), sempre fechada.

        `escrita=True` trava o banco para gravação desde o início (BEGIN IMMEDIATE), para que o que se lê
        na transação não mude antes de gravar.
        """
        con = sqlite3.connect(self.path, timeout=ESPERA_TRAVA_S)
        try:
            con.execute("PRAGMA foreign_keys=ON")
            with con:
                if escrita:
                    con.execute("BEGIN IMMEDIATE")
                yield con
        finally:
            con.close()

    # ------------------------------------------------------------ buscas
    @staticmethod
    def _nome_valido(nome: str) -> str:
        nome = (nome or "").strip()
        if not nome:
            raise ValueError("o nome da busca não pode ficar vazio")
        return nome

    @staticmethod
    def _busca(linha) -> BuscaSalva:
        i, nome, filtros, obra, versao = linha
        return BuscaSalva(i, nome, Filtros.from_dict(json.loads(filtros)),
                          Obra.from_dict(json.loads(obra)) if obra else None, versao)

    def criar_busca(self, nome: str, filtros: Filtros, obra: Obra | None) -> int:
        nome = self._nome_valido(nome)
        agora = _agora()
        with self._conectar() as con:
            cur = con.execute(
                "INSERT INTO buscas (nome, filtros, obra, criada_em, alterada_em) VALUES (?, ?, ?, ?, ?)",
                (nome, _json_filtros(filtros), _json_obra(obra), agora, agora))
            return cur.lastrowid

    def ids_buscas(self) -> list[int]:
        """Ids das buscas salvas, sem interpretar os filtros (para seguir adiante se uma estiver quebrada)."""
        with self._conectar() as con:
            return [r[0] for r in con.execute("SELECT id FROM buscas ORDER BY id")]

    def nome_busca(self, id: int) -> str:
        with self._conectar() as con:
            linha = con.execute("SELECT nome FROM buscas WHERE id = ?", (id,)).fetchone()
        if linha is None:
            raise KeyError(id)
        return linha[0]

    def listar_buscas(self) -> list[BuscaSalva]:
        with self._conectar() as con:
            linhas = con.execute("SELECT id, nome, filtros, obra, versao FROM buscas ORDER BY id").fetchall()
        return [self._busca(l) for l in linhas]

    def obter_busca(self, id: int) -> BuscaSalva:
        with self._conectar() as con:
            linha = con.execute("SELECT id, nome, filtros, obra, versao FROM buscas WHERE id = ?",
                                (id,)).fetchone()
        if linha is None:
            raise KeyError(id)
        return self._busca(linha)

    def atualizar_busca(self, id: int, nome: str, filtros: Filtros, obra: Obra | None) -> bool:
        """Grava a busca. Se filtros ou obra mudaram, na mesma transação apaga as fotos (eram de outra
        pesquisa) e sobe a versão; devolve True nesse caso. Só renomear mantém as fotos e devolve False.
        A nova foto de partida fica com mudancas.atualizar_busca_com_foto."""
        nome = self._nome_valido(nome)
        novos_filtros, nova_obra = _json_filtros(filtros), _json_obra(obra)
        with self._conectar(escrita=True) as con:
            linha = con.execute("SELECT filtros, obra FROM buscas WHERE id = ?", (id,)).fetchone()
            if linha is None:
                raise KeyError(id)
            try:
                antiga = self._busca((id, "", *linha, 0))
                mudou = antiga.filtros != filtros or antiga.obra != obra
            except Exception:  # critérios gravados ilegíveis: a edição os conserta
                mudou = True
            con.execute("UPDATE buscas SET nome = ?, filtros = ?, obra = ?, alterada_em = ?, "
                        "versao = versao + ? WHERE id = ?",
                        (nome, novos_filtros, nova_obra, _agora(), 1 if mudou else 0, id))
            if mudou:
                con.execute("DELETE FROM fotos WHERE busca_id = ?", (id,))
        return mudou

    def excluir_busca(self, id: int) -> None:
        """Exclui a busca e as fotos dela (não existe: nada acontece)."""
        with self._conectar() as con:
            con.execute("DELETE FROM buscas WHERE id = ?", (id,))

    # ------------------------------------------------------------ fotos
    def gravar_foto(self, busca_id: int, data: date, linhas: list[FotoLinha], versao: int | None = None) -> bool:
        """Grava a foto da data (substitui a que já existir na mesma data).

        Com `versao`: só grava se a busca ainda existe nessa versão (os critérios não mudaram desde que a
        foto foi tirada); devolve False sem gravar caso contrário.
        """
        blob = _codificar_foto(linhas)
        n = sum(1 for l in linhas if l.no_resultado)
        with self._conectar(escrita=True) as con:
            if versao is not None:
                linha = con.execute("SELECT versao FROM buscas WHERE id = ?", (busca_id,)).fetchone()
                if linha is None or linha[0] != versao:
                    return False
            con.execute("INSERT OR REPLACE INTO fotos (busca_id, data, n_resultado, dados) VALUES (?, ?, ?, ?)",
                        (busca_id, data.isoformat(), n, blob))
        return True

    def ultimas_duas_fotos(self, busca_id: int) -> tuple[list[FotoLinha] | None, list[FotoLinha] | None]:
        """(anterior, atual): as fotos das duas datas mais recentes; falta de foto vira None.

        Com uma só foto: (None, atual). Pronta para `comparar(*store.ultimas_duas_fotos(id))`.
        Uma foto ilegível conta como nenhuma.
        """
        with self._conectar() as con:
            blobs = [r[0] for r in con.execute(
                "SELECT dados FROM fotos WHERE busca_id = ? ORDER BY data DESC LIMIT 2", (busca_id,))]
        fotos = [_decodificar_ou_none(b) for b in blobs] + [None, None]
        return fotos[1], fotos[0]

    def ultimas_fotos(self, busca_id: int, n: int = 2) -> list[tuple[date, list[FotoLinha] | None]]:
        """As `n` fotos mais recentes, da mais nova para a mais velha, com a data de cada uma (lidas na
        mesma consulta). Uma foto ilegível vem como (data, None)."""
        with self._conectar() as con:
            linhas = con.execute("SELECT data, dados FROM fotos WHERE busca_id = ? ORDER BY data DESC LIMIT ?",
                                 (busca_id, n)).fetchall()
        return [(date.fromisoformat(d), _decodificar_ou_none(b)) for d, b in linhas]

    def foto_antes_de(self, busca_id: int, data: date) -> list[FotoLinha] | None:
        """A foto mais recente com data anterior a `data` (None se não houver ou se estiver ilegível)."""
        with self._conectar() as con:
            linha = con.execute("SELECT dados FROM fotos WHERE busca_id = ? AND data < ? ORDER BY data DESC LIMIT 1",
                                (busca_id, data.isoformat())).fetchone()
        return _decodificar_ou_none(linha[0]) if linha else None

    def apagar_fotos(self, busca_id: int) -> None:
        with self._conectar() as con:
            con.execute("DELETE FROM fotos WHERE busca_id = ?", (busca_id,))

    def limpar_fotos(self, antes_de: date) -> None:
        """Apaga as fotos com data anterior a `antes_de`."""
        with self._conectar() as con:
            con.execute("DELETE FROM fotos WHERE data < ?", (antes_de.isoformat(),))

    # ------------------------------------------------------------ grupos de substâncias
    @staticmethod
    def _ler_grupos(con) -> dict:
        linha = con.execute("SELECT valor FROM preferencias WHERE chave = 'grupos'").fetchone()
        return json.loads(linha[0]) if linha else copy.deepcopy(GRUPOS_PADRAO)

    def carregar_grupos(self) -> dict:
        """Grupos salvos pelo usuário; sem nenhum salvo, uma cópia de GRUPOS_PADRAO."""
        with self._conectar() as con:
            return self._ler_grupos(con)

    def salvar_grupos(self, grupos: dict) -> None:
        """Só grava os grupos. O app deve usar mudancas.salvar_grupos_com_fotos, que recomeça as fotos das
        buscas afetadas."""
        with self._conectar() as con:
            con.execute("INSERT OR REPLACE INTO preferencias (chave, valor) VALUES ('grupos', ?)",
                        (json.dumps(grupos, ensure_ascii=False),))

    # ------------------------------------------------------------ nomes de substância já vistos
    @staticmethod
    def _ler_vistas(con) -> set[str] | None:
        linha = con.execute("SELECT valor FROM preferencias WHERE chave = 'substancias_vistas'").fetchone()
        return set(json.loads(linha[0])) if linha else None

    @staticmethod
    def _gravar_vistas(con, nomes: set[str]) -> None:
        con.execute("INSERT OR REPLACE INTO preferencias (chave, valor) VALUES ('substancias_vistas', ?)",
                    (json.dumps(sorted(nomes), ensure_ascii=False),))

    def substancias_novas(self, todas: list[str]) -> list[str]:
        """Nomes de `todas` (os da base atual) que o app ainda não tinha visto, na ordem de `todas`.

        Na primeira vez com nomes, eles viram a referência e nada é novo. Uma lista vazia (sem base, base
        vazia) não grava referência. Consultar não marca nada como visto: isso é marcar_substancias_vistas.
        """
        if not todas:
            return []
        with self._conectar() as con:
            vistas = self._ler_vistas(con)
        if vistas is None:
            with self._conectar(escrita=True) as con:  # relê dentro da trava: outro pedido pode ter gravado
                vistas = self._ler_vistas(con)
                if vistas is None:
                    self._gravar_vistas(con, set(todas))
                    return []
        return [n for n in todas if n not in vistas]

    def marcar_substancias_vistas(self, nomes: list[str]) -> None:
        """O usuário dispensou o aviso destes nomes novos."""
        with self._conectar(escrita=True) as con:
            vistas = self._ler_vistas(con) or set()
            self._gravar_vistas(con, vistas | set(nomes))

    def salvar_grupos_e_recomecar(self, grupos: dict) -> list[int]:
        """Numa transação: grava os grupos e, em cada busca cujos filtros usam um grupo alterado, apaga as
        fotos e sobe a versão. Devolve os ids dessas buscas."""
        with self._conectar(escrita=True) as con:
            alterados = _grupos_alterados(self._ler_grupos(con), grupos)
            con.execute("INSERT OR REPLACE INTO preferencias (chave, valor) VALUES ('grupos', ?)",
                        (json.dumps(grupos, ensure_ascii=False),))
            ids = [i for i, f in con.execute("SELECT id, filtros FROM buscas ORDER BY id")
                   if _usa_grupos(f, alterados)]
            for i in ids:
                con.execute("UPDATE buscas SET versao = versao + 1 WHERE id = ?", (i,))
                con.execute("DELETE FROM fotos WHERE busca_id = ?", (i,))
        return ids


