# Ordem das colunas arrastável — plano de implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Objetivo:** arrastar os cabeçalhos da tabela da Pesquisa muda a ordem das colunas. A ordem fica no
`config.json` e o Excel sai nessa ordem.

**Arquitetura:** a ordem é uma lista de chaves de coluna (as mesmas de `ColunaOrdem`). Uma função de
normalização (servidor e tela, mesma regra) completa a lista que vier incompleta ou estranha. O
servidor guarda a lista em `Config.colunas`, serve e recebe por `GET/PUT /api/colunas` e a usa no
`gerar_excel`. A tela guarda a lista em `estado.colunas`, desenha a tabela nessa ordem, troca a ordem
com arrastar e soltar nativo e manda a lista em toda exportação Excel (Pesquisa e Mapa).

**Tecnologias:** Python 3.12, FastAPI, pydantic, openpyxl, pytest; JavaScript puro (módulos ES), sem
biblioteca de arrastar.

**Spec:** `docs/superpowers/specs/2026-12-18-ordem-colunas-design.md`

Testes (PowerShell): `C:\ProspeccaoANM\venv\Scripts\python -m pytest -q`, abreviado como `$PY -m pytest`.

## Restrições gerais
- Chaves, nesta ordem padrão: `processo, fase, selo, vencimento, dou_data, substancias, usos, area_ha,
  titular, titular_doc, arrendatario, municipios, uf, distancia_km`.
- Regra de normalização (servidor e tela, idênticas): descarta chaves desconhecidas e repetidas (fica a
  primeira); cada chave que falta, percorrida na ordem padrão, entra logo depois da chave que a
  precede na ordem padrão (ou no início, se não há precedente); lista vazia, `null` ou ausente = ordem
  padrão.
- `distancia_km` tem posição mesmo sem obra; sem obra ela só não é mostrada nem exportada.
- `PUT /api/config` não muda: ela reagenda a tarefa do Windows. A ordem usa só `/api/colunas`.
- Salvar o horário não pode apagar a ordem, nem salvar a ordem pode apagar o horário.
- Caixa de seleção (primeira coluna) e link KMZ (última) não se movem.
- Textos de interface em português, no tom dos existentes.

## Foco da revisão
- `config.json` antigo, sem `colunas`, ou com `colunas` que não é lista de textos: abre na ordem padrão,
  sem erro (Tarefa 1).
- Ordem gravada com chave que deixou de existir ou sem uma chave nova: a coluna nova aparece no lugar
  dela, nada some (Tarefas 1 e 3).
- Disco cheio ou sem permissão ao gravar a ordem: erro claro, a ordem anterior continua valendo no
  servidor (Tarefa 2).
- Exportar Excel sem obra com `distancia_km` no meio da ordem: a coluna some e as outras não se
  desalinham dos formatos (Tarefa 2).
- Arrastar uma coluna sobre ela mesma, ou soltar fora do cabeçalho: nada muda e nada é gravado
  (Tarefa 3, verificação manual).

---

### Tarefa 1: Normalização e gravação no `config.json`

**Arquivos:**
- Criar: `prospec/ordem_colunas.py`
- Modificar: `prospec/config.py`
- Testes: `tests/test_ordem_colunas.py` (novo), `tests/test_config.py`

**Interfaces:**
- Produz: `CHAVES_PADRAO: tuple[str, ...]` e
  `normalizar_colunas(colunas: list[str] | None, padrao: Sequence[str] = CHAVES_PADRAO) -> list[str]`
  em `prospec/ordem_colunas.py`; campo `Config.colunas: list[str] | None = None`.

- [ ] **Passo 1: testes que falham**

```python
# tests/test_ordem_colunas.py
from prospec.ordem_colunas import CHAVES_PADRAO, normalizar_colunas

def test_padrao_quando_vazio():
    assert normalizar_colunas(None) == list(CHAVES_PADRAO)
    assert normalizar_colunas([]) == list(CHAVES_PADRAO)

def test_faltantes_entram_depois_do_precedente():
    assert normalizar_colunas(["c", "a"], padrao=["a", "b", "c", "d"]) == ["c", "d", "a", "b"]
    assert normalizar_colunas(["b"], padrao=["a", "b", "c"]) == ["a", "b", "c"]

def test_descarta_desconhecidas_e_repetidas():
    assert normalizar_colunas(["b", "x", "a", "b"], padrao=["a", "b"]) == ["b", "a"]

def test_com_chaves_reais():
    r = normalizar_colunas(["distancia_km", "processo"])
    assert r == ["distancia_km", *CHAVES_PADRAO[:-1]]
```

```python
# tests/test_config.py (acrescentar; e no topo: import json, import pytest)
def test_colunas_roundtrip_e_horario_nao_apaga(tmp_path):
    caminho = tmp_path / "config.json"
    save_config(Config(data_dir=tmp_path, colunas=["uf", "processo"]), caminho)
    cfg = load_config(caminho)
    assert cfg.colunas == ["uf", "processo"]
    cfg.horario_atualizacao = "05:30"
    save_config(cfg, caminho)
    assert load_config(caminho).colunas == ["uf", "processo"]

@pytest.mark.parametrize("valor", ["uf", 3, ["uf", 2], {"a": 1}])
def test_colunas_invalidas_no_arquivo_viram_none(tmp_path, valor):
    caminho = tmp_path / "config.json"
    caminho.write_text(json.dumps({"colunas": valor}), encoding="utf-8")
    assert load_config(caminho).colunas is None

def test_config_antigo_sem_colunas(tmp_path):
    caminho = tmp_path / "config.json"
    caminho.write_text(json.dumps({"horario_atualizacao": "06:00"}), encoding="utf-8")
    assert load_config(caminho).colunas is None
```

- [ ] **Passo 2:** `$PY -m pytest tests/test_ordem_colunas.py tests/test_config.py -q`. Esperado: falha
  na importação de `prospec.ordem_colunas` e no argumento `colunas` de `Config`.

- [ ] **Passo 3: implementar**
  - `prospec/ordem_colunas.py` com `CHAVES_PADRAO` (restrições gerais) e `normalizar_colunas` pela
    regra das restrições gerais. Um laço sobre `padrao`: se a chave falta, insere logo depois do índice
    do seu precedente no resultado (ou no índice 0).
  - `Config.colunas: list[str] | None = None`. `load_config` aceita só uma lista em que todo item é
    `str`; qualquer outra coisa vira `None`. `save_config` grava `"colunas"` sempre (pode ser `null`).
    O arquivo guarda a lista como veio; quem a usa normaliza.

- [ ] **Passo 4:** `$PY -m pytest -q`. Esperado: tudo passa.

- [ ] **Passo 5: commit**
  `git add prospec/ordem_colunas.py prospec/config.py tests/test_ordem_colunas.py tests/test_config.py`
  e `git commit -m "ordem das colunas: normalização e campo colunas no config.json"`

---

### Tarefa 2: API `/api/colunas` e Excel na ordem pedida

**Arquivos:**
- Modificar: `prospec/web/app.py`, `prospec/exportar/excel.py`
- Testes: `tests/test_api.py`, `tests/test_exportar.py`

**Interfaces:**
- Consome: `normalizar_colunas`, `Config.colunas` (Tarefa 1).
- Produz:
  - `GET /api/colunas` → `{"colunas": [...]}` (sempre normalizada, 14 chaves).
  - `PUT /api/colunas` com corpo `{"colunas": list[ColunaOrdem]}` (`max_length=50`) → 200 e
    `{"colunas": normalizada}`; chave desconhecida → 422 (o `Literal` já recusa).
  - `ExportarIn.colunas: list[ColunaOrdem] | None = Field(None, max_length=50)`.
  - `gerar_excel(linhas, com_distancia: bool, colunas: list[str] | None = None) -> bytes`.

- [ ] **Passo 1: testes que falham**

```python
# tests/test_exportar.py
def test_excel_na_ordem_pedida():
    ws = _planilha(gerar_excel([_linha(uf="MG", area_ha=48.9)], com_distancia=False,
                               colunas=["uf", "distancia_km", "area_ha", "processo"]))
    cab = [c.value for c in ws[1]]
    assert cab[:3] == ["UF", "Área (ha)", "Processo"]
    assert "Distância da obra (km)" not in cab and len(cab) == 13
    linha = list(ws.iter_rows(min_row=2, values_only=True))[0]
    assert linha[0] == "MG" and linha[1] == 48.9

def test_excel_formato_segue_a_coluna():
    wb = load_workbook(io.BytesIO(gerar_excel([_linha(area_ha=48.9)], com_distancia=False,
                                              colunas=["area_ha"])))
    assert wb.active["A2"].number_format == "#,##0.00"
    assert wb.active.column_dimensions["A"].width == 12
```

(`_linha(**campos)` e `_planilha(bytes)` já existem no arquivo e aceitam esses campos.)

```python
# tests/test_api.py
def test_colunas_padrao_e_gravacao(client, pasta):
    assert client.get("/api/colunas").json()["colunas"][0] == "processo"
    r = client.put("/api/colunas", json={"colunas": ["uf", "processo", "uf"]})
    assert r.status_code == 200, r.text
    assert r.json()["colunas"][:3] == ["uf", "processo", "fase"] and len(r.json()["colunas"]) == 14
    assert client.get("/api/colunas").json() == r.json()
    assert load_config(pasta / "config.json").colunas == r.json()["colunas"]

def test_colunas_chave_desconhecida(client):
    assert client.put("/api/colunas", json={"colunas": ["nada"]}).status_code == 422

def test_colunas_falha_ao_gravar(client, monkeypatch):
    def falha(*a, **k):
        raise OSError("disco cheio")
    monkeypatch.setattr(modulo_app, "save_config", falha)
    r = client.put("/api/colunas", json={"colunas": ["uf"]})
    assert r.status_code == 500 and "disco cheio" in r.json()["detail"]
    assert client.get("/api/colunas").json()["colunas"][0] == "processo"

def test_put_config_mantem_colunas(client, pasta, monkeypatch):
    monkeypatch.setattr(prospec.agendador, "registrar_tarefa", lambda cfg: None)
    client.put("/api/colunas", json={"colunas": ["uf"]})
    client.put("/api/config", json={"horario_atualizacao": "18:30"})
    assert load_config(pasta / "config.json").colunas[0] == "uf"

def test_exportar_excel_na_ordem_das_colunas(client):
    r = client.post("/api/exportar/excel", json={"filtros": {}, "obra": None, "processos": None,
                                                 "colunas": ["uf", "processo"]})
    assert _linhas_excel(r.content)[0][:2] == ("UF", "Processo")
```

- [ ] **Passo 2:** `$PY -m pytest tests/test_api.py tests/test_exportar.py -q`. Esperado: os novos
  falham (404 em `/api/colunas`, `TypeError` em `colunas=`, 422 por campo extra em `ExportarIn`).

- [ ] **Passo 3: implementar**
  - `excel.py`: cada item de `_COLUNAS` ganha a chave na frente: `(chave, cabeçalho, largura, formato)`,
    na ordem de `CHAVES_PADRAO`. `COLUNAS_EXCEL` continua sendo a lista de cabeçalhos na ordem padrão
    (os testes antigos seguem valendo). `_valores(l)` passa a devolver `dict[chave, valor]`, incluindo
    `distancia_km`. `gerar_excel` monta a lista de colunas com
    `normalizar_colunas(colunas)` e tira `distancia_km` quando `com_distancia` é falso. Cabeçalho,
    larguras, formatos e valores vêm dessa lista.
  - `app.py`: modelo `ColunasIn(_Modelo)` com `colunas: list[ColunaOrdem] = Field(max_length=50)`;
    `ExportarIn.colunas` como nas Interfaces. `GET /api/colunas` devolve
    `normalizar_colunas(cfg.colunas)`. `PUT /api/colunas`, dentro de `estado.trava_config`: normaliza,
    `save_config(dataclasses.replace(cfg, colunas=lista))`; em `OSError`, 500 com
    `f"A ordem das colunas não pôde ser gravada ({e})."` sem mudar `cfg`; em sucesso,
    `cfg.colunas = lista`. A exportação Excel passa `corpo.colunas` para `gerar_excel`.
  - `PUT /api/config` já usa `dataclasses.replace(cfg, ...)`, então leva `colunas` junto: só conferir
    pelo teste.

- [ ] **Passo 4:** `$PY -m pytest -q`. Esperado: tudo passa.

- [ ] **Passo 5: commit**
  `git add prospec/web/app.py prospec/exportar/excel.py tests/test_api.py tests/test_exportar.py`
  e `git commit -m "api: /api/colunas grava a ordem; Excel exporta na ordem pedida"`

---

### Tarefa 3: Tela — arrastar, voltar ao padrão, exportar na ordem

**Arquivos:**
- Modificar: `prospec/web/static/js/estado.js`, `prospec/web/static/js/pesquisa.js`,
  `prospec/web/static/js/exportar.js`, `prospec/web/static/app.js`, `prospec/web/static/index.html`,
  `prospec/web/static/style.css`

**Interfaces:**
- Consome: `GET/PUT /api/colunas`, `ExportarIn.colunas` (Tarefa 2).
- Produz em `estado.js`: `CHAVES_PADRAO` (array, mesma ordem do servidor),
  `normalizarColunas(lista) -> string[]` (mesma regra), `estado.colunas` (começa
  `[...CHAVES_PADRAO]`), `definirColunas(lista, { gravar = true } = {})`: normaliza, guarda em
  `estado.colunas`, `emitir('colunas')` e, se `gravar`, `api.put('/api/colunas', { colunas })`; numa
  falha, `mostrarAviso('erro', 'A ordem das colunas não pôde ser gravada: <mensagem>. Ela vale só até
  recarregar a página.', 8000)`. (`estado.js` importa `api` e `mostrarAviso` de `comum.js`, que não
  importa nada, então não há importação circular.)

Sem testes automáticos de JavaScript no projeto: a verificação é no navegador (Passo 4).

- [ ] **Passo 1: estado e carga**
  - `estado.js`: o que está nas Interfaces.
  - `app.js`: na inicialização, `api.get('/api/colunas')` → `definirColunas(r.colunas, { gravar: false })`;
    numa falha, fica a ordem padrão e `console.warn`.

- [ ] **Passo 2: tabela**
  - `pesquisa.js`: em `desenharTabela`, as colunas vêm de `estado.colunas` mapeadas para os objetos de
    `COLUNAS` (pela chave `ordem`), depois o filtro de `soComObra` que já existe. Ouvir `'colunas'` →
    `desenhar()`.
  - Em `cabecalho`, cada `th` de coluna ganha `draggable: true` e `data-col` com a chave:
    - `dragstart`: `dataTransfer.setData('text/plain', chave)`, `effectAllowed = 'move'`, classe
      `arrastando`.
    - `dragover` em outro `th` de coluna: `preventDefault()`, classe `solta-antes` se o ponteiro está na
      metade esquerda, `solta-depois` na direita (tira a outra).
    - `dragleave`/`dragend`: tira `arrastando`, `solta-antes`, `solta-depois` de todos os `th`.
    - `drop`: monta a nova ordem sobre a lista completa `estado.colunas` (tira a chave arrastada e a
      insere antes ou depois da chave do alvo); se a ordem não mudou ou a chave é a do alvo, não faz
      nada; senão `definirColunas(nova)`.
    - O `onclick` de ordenar fica como está: o navegador não dispara clique depois de um arrasto.
  - O `th` da caixa e o `th` do KMZ não recebem `draggable`.

- [ ] **Passo 3: voltar ao padrão, exportar, estilo**
  - `index.html`: na `.bar`, depois de `b-mapa`, `<button class="link hidden" id="b-colunas-padrao"
    title="Voltar as colunas à ordem original">Ordem original das colunas</button>`.
  - `pesquisa.js`: o botão aparece só quando `estado.colunas` difere de `CHAVES_PADRAO` (atualizar em
    `desenhar` ou no ouvinte `'colunas'`); o clique chama `definirColunas([...CHAVES_PADRAO])`.
  - `exportar.js`: o corpo passa a levar `colunas: estado.colunas`. Isso cobre também o Excel do Mapa.
  - `style.css`: `th[draggable="true"] { cursor: grab; }` sem perder o `pointer` do `th.ord` (a regra
    `th.ord` vem depois ou junta os dois); `th.arrastando { opacity: .5; }`;
    `th.solta-antes { box-shadow: inset 3px 0 0 #1d4ed8; }`;
    `th.solta-depois { box-shadow: inset -3px 0 0 #1d4ed8; }`.

- [ ] **Passo 4: conferir no navegador** (iniciar com `Iniciar.bat` ou
  `$PY -m prospec.iniciar`, abrir `http://localhost:8765`)
  - Arrastar "UF" para antes de "Processo": a linha azul aparece no lado certo, a tabela redesenha
    com UF primeiro, as células acompanham o cabeçalho.
  - Clique simples em "Área (ha)" ainda ordena as linhas; arrastar não ordena.
  - Arrastar uma coluna sobre ela mesma ou soltar fora do cabeçalho: nada muda (aba Rede: nenhum PUT).
  - Recarregar a página: a ordem continua. Conferir `C:\ProspeccaoANM\dados\config.json` com
    `"colunas"`.
  - "Ordem original das colunas" aparece, volta à ordem padrão e some.
  - Com obra definida, Distância aparece na posição gravada; sem obra, some e o resto fica igual.
  - Exportar Excel (Pesquisa e Mapa): o cabeçalho da planilha está na ordem da tela; Área com
    `48,90` e Vencimento como data.
  - Salvar um horário em Configurações e recarregar: a ordem continua.
  - Console do navegador sem erros.

- [ ] **Passo 5:** `$PY -m pytest -q` passa. Commit:
  `git add prospec/web/static` e
  `git commit -m "interface: arrastar cabeçalhos muda a ordem das colunas (gravada), Excel na mesma ordem"`
