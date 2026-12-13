# Prospecção ANM — Plano de implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Objetivo:** criar um webapp local que pesquisa processos minerários da ANM com filtros combináveis, selo de validade, mapa com raio da obra, buscas salvas que se atualizam todo dia mostrando o que mudou, e exportação para Excel e KMZ.

**Arquitetura:**
- Um programa em Python (FastAPI) roda em `localhost` e atende uma página HTML/JS sem etapa de build, com mapa Leaflet.
- Todo dia, os dados abertos da ANM (SIGMINE e microdados do Cadastro Mineiro) são baixados e montados num arquivo DuckDB novo. Esse arquivo só substitui o antigo depois de validado.
- O estado do usuário (buscas salvas, histórico de resultados e grupos de substâncias) fica num SQLite separado.
- Os cálculos geográficos usam shapely com pyproj, numa projeção azimutal equidistante centrada na obra.

**Tecnologias:** Python 3.12, FastAPI, uvicorn, DuckDB, pyogrio/geopandas, shapely 2, pyproj, openpyxl, simplekml, httpx, pytest. No navegador, Leaflet 1.9.4 via CDN.

**Spec:** `docs/superpowers/specs/2026-12-13-prospeccao-anm-design.md`. Leia junto com o esboço aprovado `.superpowers/brainstorm/esboco-telas-v2.html`.

## Restrições globais

- Interface em pt-BR. Datas no formato `dd/mm/aaaa` e números com vírgula decimal (`48,90`).
- O código fica na pasta do projeto (dentro do OneDrive). Os dados ficam em `C:\ProspeccaoANM\dados` e o ambiente Python em `C:\ProspeccaoANM\venv`. Os dois caminhos são configuráveis, e nada pesado vai para o OneDrive.
- Fontes de dados:
  - `https://dadosabertos.anm.gov.br/SIGMINE/PROCESSOS_MINERARIOS/BRASIL.zip`
  - `https://dadosabertos.anm.gov.br/SCM/microdados/microdados-scm.zip`
  - Só processos ativos. `PROCESSOS_INATIVOS.zip` não é usado.
- Selos, com os textos exatos: `Válido`, `Sem vencimento`, `Vencido`, `Sem título`.
- Filtro de validade padrão: `Válido` + `Sem vencimento`.
- O raio vai de 0 a 150 km. A distância é em linha reta, da obra até a borda mais próxima da área, e vale 0 quando a obra está dentro da área. Uma área entra no raio quando toca o círculo.
- A atualização diária começa às `07:00`, com horário configurável. O nome da tarefa no Windows é `ProspeccaoANM-Atualizar`. Se a base tem mais de 24 horas, o app atualiza ao abrir.
- O histórico de resultados das buscas salvas é guardado por 90 dias.
- O Excel só é gerado pelo botão, nunca na atualização.
- O balão do mapa **não** mostra distância.
- Busca de endereço: Nominatim (OpenStreetMap), com o User-Agent genérico `ProspeccaoANM-local`. Só o texto digitado sai do PC.
- Na dúvida, um processo nunca recebe o selo `Válido`. Uma situação de título desconhecida conta como fora de vigor e gera um aviso.
- Se a atualização falhar, a base anterior continua em uso e a interface mostra o erro e a data da última base boa.

## Riscos a revisar com atenção

1. **Download interrompido ou arquivo corrompido.** A base antiga continua intacta, `status.json` registra o erro e a interface mostra uma faixa vermelha. Teste na Tarefa 5.
2. **Valor de Situação do título que não está no mapeamento.** O processo não recebe `Válido`, e o valor desconhecido aparece em `avisos`. Teste na Tarefa 2.
3. **Vencimento igual a hoje e variações de "Indeterminado".** Vencimento igual a hoje conta como `Válido`. As formas `INDETERMINADO`, ` indeterminado ` e `Indeterminada` são todas reconhecidas. Teste na Tarefa 2.
4. **Obra dentro da área e raio de 0 km.** A distância é 0, e com raio 0 só aparecem as áreas que contêm o ponto. Teste na Tarefa 6.
5. **"Selecionar todos" com mais resultados do que os visíveis.** A exportação leva todos os N resultados da busca, não só as linhas na tela. Teste na Tarefa 9.

---

## Estrutura de arquivos

```
Projeto/
  Instalar.bat  Iniciar.bat  pyproject.toml  .gitignore
  prospec/
    config.py            # Config, load/save (data_dir/config.json)
    anm/colunas.py       # NOMES REAIS de arquivos/colunas da ANM (preenchido na Tarefa 1)
    anm/download.py      # baixar arquivos
    anm/carga.py         # zips -> anm.duckdb
    atualizar.py         # orquestra download+carga+troca+status+fotos; CLI
    agendador.py         # schtasks
    dominio/validade.py  # regra do selo
    dominio/dou.py       # publicação D.O.U.
    substancias.py       # grupos de substâncias
    busca/filtros.py  busca/geo.py  busca/servico.py
    salvas/store.py  salvas/mudancas.py
    exportar/excel.py  exportar/kmz.py
    web/app.py  web/static/{index.html, app.js, style.css}
  tests/ (um test_*.py por módulo; tests/conftest.py monta base mínima de exemplo)
```

Execução dos testes (PowerShell): `C:\ProspeccaoANM\venv\Scripts\python -m pytest -q`. Daqui em diante, esse comando aparece como `$PY -m pytest`.

---

### Tarefa 0: Ambiente e esqueleto

**Arquivos:**
- Criar: `pyproject.toml`
- Criar: `.gitignore` (`.superpowers/`, `__pycache__/`, `*.duckdb`, `*.sqlite`)
- Criar: `Instalar.bat`
- Criar: `prospec/__init__.py`
- Criar: `prospec/config.py`
- Testes: `tests/test_config.py`

**Interfaces:**
- Produz:
  - `@dataclass Config(data_dir: Path = Path(r"C:\ProspeccaoANM\dados"), horario_atualizacao: str = "07:00", porta: int = 8765)`;
  - `load_config(path: Path | None = None) -> Config`, que usa `data_dir/config.json` e devolve os valores padrão se o arquivo não existir;
  - `save_config(cfg: Config, path: Path | None = None) -> None`.

- [ ] **Passo 1:** pedir ao usuário para instalar o Python 3.12 e o Git (`winget install Python.Python.3.12` e `winget install Git.Git`). Confirmar com `python --version` e `git --version`. Depois rodar `git init` na pasta do projeto.
- [ ] **Passo 2:** criar o `Instalar.bat`. Ele cria o venv em `C:\ProspeccaoANM\venv` e roda `pip install -e .[dev]`. As dependências ficam no `pyproject.toml`, com a ferramenta de testes `pytest` em `[dev]`. Rodar o arquivo e conferir que termina sem erro.
- [ ] **Passo 3:** escrever o teste `test_config_padrao_e_roundtrip`. Com um caminho temporário inexistente, `load_config` devolve `horario_atualizacao == "07:00"`. Depois de salvar `"05:30"` e carregar de novo, o valor lido é `"05:30"`.
- [ ] **Passo 4:** rodar `$PY -m pytest tests/test_config.py`. Esperado: FAIL, porque o módulo ainda não existe.
- [ ] **Passo 5:** implementar `prospec/config.py`.
- [ ] **Passo 6:** rodar `$PY -m pytest`. Esperado: PASS.
- [ ] **Passo 7:** fazer o commit com `git add -A`, `git commit -m "esqueleto do projeto e config"`. O arquivo do spec e o esboço vão juntos, já que `.superpowers/` está ignorado e o spec mora em `docs/`.

### Tarefa 1: Descoberta dos dados da ANM (ponto de parada)

**Arquivos:**
- Criar: `prospec/anm/colunas.py`
- Criar: `docs/superpowers/specs/anm-dados-reais.md`
- Criar: `scripts/inspecionar_anm.py`

**Interfaces:**
- Produz (todas as tarefas seguintes usam só estas constantes, nunca nomes digitados à mão):
  - nomes dos arquivos dentro de cada zip: `SCM_ARQ_PROCESSO`, `SCM_ARQ_TITULO`, `SCM_ARQ_EVENTO`, `SCM_ARQ_PESSOA`, etc.;
  - nomes das colunas usadas, como `COL_TITULO_SITUACAO`, `COL_TITULO_DATA_PUBLICACAO`, `COL_TITULO_VENCIMENTO`, `COL_EVENTO_DATA`, `COL_EVENTO_DESCRICAO`, `COL_PESSOA_DOC`, `COL_SIG_PROCESSO`, `COL_SIG_AREA_HA` e as demais;
  - `SITUACOES_EM_VIGOR: frozenset[str]` e `SITUACOES_FORA_VIGOR: frozenset[str]`;
  - `TIPO_RELACAO_TITULAR: frozenset[str]` e `TIPO_RELACAO_ARRENDATARIO: frozenset[str]`;
  - `DOU_REGRA`: um regex, ou um conjunto de IDs de evento, que identifica uma publicação no D.O.U.;
  - `normalizar_processo(s: str) -> str`, que deixa o número no formato canônico `"831204/2019"`, igual nas duas bases.

- [ ] **Passo 1:** baixar os dois zips para `C:\ProspeccaoANM\dados\descoberta\`. Com o script, listar os arquivos de cada zip, as colunas e 5 linhas de exemplo de cada tabela listada no spec §7. Para Situação do título, TipoRelacao, FaseProcesso e TipoUsoSubstancia, listar os valores distintos e a contagem de cada um.
- [ ] **Passo 2:** confirmar os itens (a) a (d) do spec §7 e registrar as evidências em `anm-dados-reais.md`:
  - os nomes reais das colunas;
  - como aparece "Indeterminado";
  - como se identifica uma publicação no D.O.U.;
  - o formato do número do processo nas duas bases;
  - se o CPF/CNPJ vem nos dados.

  Classificar cada valor de Situação do título como "em vigor" ou "fora de vigor", com a justificativa.
- [ ] **Passo 3 (parada obrigatória):** se faltar a data de vencimento dos títulos, ou se não for possível identificar publicação no D.O.U. nos eventos, **parar e avisar o usuário** antes da Tarefa 2. Mostrar o que existe nos dados e propor alternativas. Se só o CPF/CNPJ faltar, seguir normalmente, porque o app mostrará "não informado".
- [ ] **Passo 4:** mostrar ao usuário a classificação das Situações (em vigor / fora de vigor) e a regra do D.O.U., e pedir confirmação.
- [ ] **Passo 5:** preencher `colunas.py`. Commit: `"mapeamento dos dados reais da ANM"`.

### Tarefa 2: Regra de validade e publicação no D.O.U.

**Arquivos:**
- Criar: `prospec/dominio/validade.py`
- Criar: `prospec/dominio/dou.py`
- Testes: `tests/test_validade.py`, `tests/test_dou.py`

**Interfaces:**
- Consome de `colunas.py`: `SITUACOES_EM_VIGOR`, `SITUACOES_FORA_VIGOR`, `DOU_REGRA`.
- Produz:
  - `class Selo(str, Enum)`, com `VALIDO="Válido"`, `SEM_VENCIMENTO="Sem vencimento"`, `VENCIDO="Vencido"`, `SEM_TITULO="Sem título"`;
  - `@dataclass Titulo(situacao: str, data_publicacao: date | None, vencimento_raw: str | None)`;
  - `@dataclass ResultadoValidade(selo: Selo, vencimento: date | None, vencimento_texto: str, avisos: list[str])`, em que `vencimento_texto` é `"22/08/2029"`, `"Indeterminado"` ou `"—"`;
  - `classificar(titulos: list[Titulo], hoje: date) -> ResultadoValidade`;
  - `@dataclass Evento(data: date | None, descricao: str, id_evento: str | None)`;
  - `eh_publicacao_dou(ev: Evento) -> bool`;
  - `ultima_publicacao_dou(eventos: list[Evento]) -> date | None`.

- [ ] **Passo 1:** escrever os testes em `tests/test_validade.py`, com `hoje = date(2026,12,13)` e `V` sendo uma situação de `SITUACOES_EM_VIGOR`:

| Teste | Títulos | Resultado esperado |
|---|---|---|
| `test_vencimento_futuro_valido` | um título `V` com vencimento `"22/08/2029"` | `selo == VALIDO` e `vencimento_texto == "22/08/2029"` |
| `test_vencimento_hoje_valido` | vencimento `"13/12/2026"` | `VALIDO` |
| `test_vencimento_passado_vencido` | vencimento `"12/12/2026"` | `VENCIDO` |
| `test_indeterminado_variacoes` | vencimento `"INDETERMINADO"`, `" indeterminado "` ou `"Indeterminada"` | sempre `VALIDO`, com `vencimento_texto == "Indeterminado"` |
| `test_vencimento_em_branco` | vencimento `None` ou `""` | `SEM_VENCIMENTO` e `vencimento_texto == "—"` |
| `test_sem_titulos` | lista `[]` | `SEM_TITULO` |
| `test_titulo_cancelado_com_data_futura_nao_e_valido` | um título só, fora de vigor, com data futura | `SEM_TITULO` |
| `test_situacao_desconhecida_nunca_valido` | situação `"XYZ"` com data futura | `selo != VALIDO` e `"XYZ"` aparece em `avisos` |
| `test_varios_titulos_usa_mais_recente_em_vigor` | um `V` publicado em 2010 e vencido, e um `V` publicado em 2020 que vence em 2030 | `VALIDO` |

- [ ] **Passo 2:** escrever os testes em `tests/test_dou.py`:
  - eventos montados com descrições reais copiadas de `anm-dados-reais.md` devolvem `True` e `False` corretamente;
  - `ultima_publicacao_dou` devolve a data mais recente entre os eventos de D.O.U.;
  - com nenhum evento de D.O.U., devolve `None`.
- [ ] **Passo 3:** rodar os testes e conferir que falham.
- [ ] **Passo 4:** implementar. A data de vencimento aceita os formatos `dd/mm/aaaa` e ISO.
- [ ] **Passo 5:** rodar `$PY -m pytest` e conferir PASS. Commit: `"regra de validade e D.O.U."`.

### Tarefa 3: Grupos de substâncias

**Arquivos:**
- Criar: `prospec/substancias.py`
- Testes: `tests/test_substancias.py`

**Interfaces:**
- Produz:
  - `GRUPOS_PADRAO: dict[str, list[str]]`, com as chaves `"Areia"`, `"Brita"` e `"Cascalho/Saibro"`, preenchidas com os nomes reais vistos na Tarefa 1 (exemplos: `Areia` ⊇ {AREIA, AREIA QUARTZOSA}; `Brita` ⊇ {GRANITO, GNAISSE, BASALTO});
  - `expandir(selecao: list[str], grupos: dict[str, list[str]]) -> set[str]`, em que um item `"grupo:Brita"` vira os nomes do grupo e qualquer outro item é tratado como nome exato;
  - `nomes_sem_grupo(todos: set[str], grupos) -> set[str]`.

- [ ] **Passo 1:** escrever os testes:
  - `expandir(["grupo:Brita","AREIA"], GRUPOS_PADRAO)` contém `"GNAISSE"` e `"AREIA"`;
  - `expandir(["grupo:Inexistente"], {}) == set()`;
  - `nomes_sem_grupo({"AREIA","OURO"}, GRUPOS_PADRAO) == {"OURO"}`.
- [ ] **Passo 2:** rodar os testes e conferir que falham. Implementar. Rodar de novo e conferir PASS. Commit: `"grupos de substâncias"`.

### Tarefa 4: Carga da base (zips → `anm.duckdb`)

**Arquivos:**
- Criar: `prospec/anm/carga.py`
- Criar: `tests/conftest.py`, com a fixture `zips_exemplo(tmp_path)`. Ela gera zips mínimos com o mesmo layout real registrado na Tarefa 1: 5 processos, incluindo um com dois polígonos, um sem dados no SCM, um com arrendatário e um sem CPF/CNPJ.
- Testes: `tests/test_carga.py`

**Interfaces:**
- Consome: `colunas.py`, `classificar`, `ultima_publicacao_dou` e `normalizar_processo`.
- Produz:
  - `construir_base(sigmine_zip: Path, scm_zip: Path, destino: Path, hoje: date) -> RelatorioCarga`;
  - `@dataclass RelatorioCarga(n_processos: int, avisos: list[str])`;
  - `class FormatoANMError(Exception)`.
- Tabela `processos`, uma linha por processo:
  - `processo TEXT PK`, `fase`, `area_ha DOUBLE`, `uf`, `municipios TEXT` (separados por `"; "`), `substancias TEXT`, `usos TEXT`;
  - `titular`, `titular_doc`, `arrendatario`, `arrendatario_doc`;
  - `selo`, `vencimento DATE`, `vencimento_texto`, `dou_data DATE`;
  - `geom_wkb BLOB` (WGS84, polígonos unidos), `minx`, `miny`, `maxx`, `maxy`.
- Tabelas de detalhe:
  - `titulos(processo, numero, descricao, tipo, situacao, data_publicacao, vencimento_texto)`;
  - `eventos(processo, data, descricao, eh_dou BOOLEAN)`;
  - `proc_substancias(processo, substancia, uso)`.
- Tabela `meta(chave, valor)`, com `data_base` e os nomes de substâncias que não estão em nenhum grupo.

- [ ] **Passo 1:** escrever os testes:
  - `test_carga_um_registro_por_processo`: o processo com dois polígonos vira 1 linha, com a área unida;
  - `test_carga_campos_derivados`: confere `selo`, `vencimento_texto`, `dou_data`, `titular_doc` e `arrendatario` com os valores esperados da fixture;
  - `test_sem_cpf_vira_nao_informado`: `titular_doc == "não informado"`;
  - `test_processo_sem_scm_vira_sem_titulo`: `selo == "Sem título"`, e `avisos` menciona a contagem;
  - `test_coluna_faltando_levanta_formato_error`: uma fixture sem a coluna de vencimento faz a carga levantar `FormatoANMError`, com o nome da coluna na mensagem.
- [ ] **Passo 2:** rodar os testes e conferir que falham.
- [ ] **Passo 3:** implementar. Ler o shapefile com pyogrio, reprojetar para EPSG:4326 se necessário, agrupar os polígonos por processo e montar as tabelas no DuckDB. Validar as colunas exigidas **antes** de carregar qualquer coisa.
- [ ] **Passo 4:** rodar os testes e conferir PASS. Rodar também uma vez com os zips reais da Tarefa 1 e anotar o tempo e o número de processos em `anm-dados-reais.md`. Commit: `"carga da base ANM"`.

### Tarefa 5: Atualização diária, troca segura e agendador

**Arquivos:**
- Criar: `prospec/anm/download.py`
- Criar: `prospec/atualizar.py`
- Criar: `prospec/agendador.py`
- Testes: `tests/test_atualizar.py`, `tests/test_agendador.py`

**Interfaces:**
- Consome: `construir_base`, `Config`, e `recalcular_fotos(cfg, hoje)` da Tarefa 7, injetada como parâmetro para não criar dependência circular.
- Produz:
  - `baixar(url: str, destino: Path, timeout: float = 600) -> Path`, que levanta `DownloadError`;
  - `atualizar(cfg: Config, hoje: date | None = None, baixar_fn=baixar, pos_carga=None) -> RelatorioAtualizacao`;
  - `@dataclass RelatorioAtualizacao(ok: bool, data_base: datetime | None, erro: str | None, avisos: list[str])`;
  - `ler_status(cfg) -> dict`, que lê `data_dir/status.json` com as chaves `ultima_ok`, `ultima_tentativa`, `erro` e `avisos`;
  - `precisa_atualizar(cfg, agora: datetime) -> bool`, verdadeiro quando `ultima_ok` está ausente ou tem mais de 24 horas;
  - linha de comando `python -m prospec.atualizar [--se-desatualizado]`;
  - `comando_schtasks(horario: str, pythonw: Path, projeto: Path) -> list[str]`;
  - `registrar_tarefa(cfg: Config) -> None`.
- Fluxo da atualização:
  1. baixar para `data_dir/staging/`;
  2. montar `anm.new.duckdb` com `construir_base`;
  3. substituir `anm.duckdb` com `os.replace`;
  4. chamar `pos_carga`;
  5. gravar `status.json`.

- [ ] **Passo 1:** escrever os testes:
  - `test_falha_no_download_mantem_base_antiga`: `baixar_fn` levanta `DownloadError`. O arquivo `anm.duckdb` continua com o mesmo conteúdo, `status.erro` fica preenchido e `ultima_ok` não muda;
  - `test_formato_invalido_mantem_base_antiga`: o mesmo, usando a fixture sem coluna;
  - `test_sucesso_troca_base`;
  - `test_precisa_atualizar`: 25 horas → `True`, 2 horas → `False`, sem status → `True`;
  - `test_comando_schtasks`: a lista contém `"/SC","DAILY","/ST","07:00","/TN","ProspeccaoANM-Atualizar","/F"`, e o `/TR` termina com `-m prospec.atualizar`.
- [ ] **Passo 2:** rodar os testes e conferir que falham. Implementar. Rodar de novo e conferir PASS.
- [ ] **Passo 3:** rodar `python -m prospec.atualizar` de verdade e conferir que `status.json` tem `ultima_ok`. Commit: `"atualização diária e agendador"`.

### Tarefa 6: Busca, filtros e raio

**Arquivos:**
- Criar: `prospec/busca/filtros.py`, `prospec/busca/geo.py`, `prospec/busca/servico.py`
- Testes: `tests/test_geo.py`, `tests/test_busca.py`

**Interfaces:**
- Consome: as tabelas da Tarefa 4 e `expandir`.
- Produz:
  - `@dataclass Filtros`, com os campos:
    - `fases: list[str] = []`;
    - `selos: list[str] = ["Válido","Sem vencimento"]`;
    - `vence_em_dias: int | None = None`;
    - `substancias: list[str] = []`, aceitando itens `"grupo:X"` e nomes exatos;
    - `usos: list[str] = []`;
    - `ufs: list[str] = []`;
    - `municipios: list[str] = []`;
    - `area_min: float | None`;
    - `area_max: float | None`;
    - `texto: str | None`, que busca em processo, titular, arrendatário e nos dois documentos;
    - `dou: str = "tanto_faz"`, com os valores possíveis `"tanto_faz"`, `"com"` e `"sem"`.
  - Os dois dataclasses têm `to_dict()` e `from_dict()`.
  - `@dataclass Obra(lat: float, lon: float, raio_km: float)`. O `raio_km` é validado e precisa estar entre 0 e 150; fora disso, levanta `ValueError`.
  - `distancia_km(lat: float, lon: float, geom) -> float`. Usa a projeção AEQD centrada em (lat, lon), calcula a distância até a geometria e devolve 0 se o ponto estiver dentro.
  - `bbox_graus(lat, lon, raio_km) -> tuple[float, float, float, float]`, com margem de segurança, usada como pré-filtro no SQL.
  - `@dataclass Linha`, com os campos das colunas do spec §2 mais `distancia_km: float | None`.
  - `pesquisar(con, filtros: Filtros, obra: Obra | None, grupos: dict, hoje: date) -> list[Linha]`. Com obra, ordena por distância e depois por processo; sem obra, ordena por processo.
  - `geometrias(con, processos: list[str]) -> dict[str, BaseGeometry]`.
  - `detalhes(con, processo: str) -> dict`, com as chaves `titulos`, `eventos`, `substancias`, `pessoas` e `municipios`.

- [ ] **Passo 1:** escrever os testes em `tests/test_geo.py`:
  - `test_ponto_dentro_distancia_zero`;
  - `test_distancia_conhecida`: um quadrado cuja borda está a 0,1° de longitude no equador dá 11,13 km ± 0,05;
  - `test_raio_zero_so_contem`;
  - `test_raio_toca_borda_entra`.
- [ ] **Passo 2:** escrever os testes em `tests/test_busca.py`, usando a base montada a partir da fixture:
  - `test_varias_fases_juntas`: Concessão de Lavra + Licenciamento devolve os dois;
  - `test_filtro_padrao_exclui_vencido_e_sem_titulo`;
  - `test_vence_em_90_dias`;
  - `test_grupo_brita_acha_gnaisse`;
  - `test_texto_acha_cnpj_do_arrendatario`;
  - `test_dou_sem`;
  - `test_obra_ordena_por_distancia_e_preenche_distancia`;
  - `test_sem_obra_distancia_none`;
  - `test_raio_fora_da_faixa_erro`: 151 levanta `ValueError`.
- [ ] **Passo 3:** rodar os testes e conferir que falham. Implementar com SQL parametrizado no DuckDB para os filtros e com shapely para o raio exato. Rodar de novo e conferir PASS. Commit: `"busca com filtros e raio"`.

### Tarefa 7: Buscas salvas, histórico e mudanças

**Arquivos:**
- Criar: `prospec/salvas/store.py`, `prospec/salvas/mudancas.py`
- Testes: `tests/test_salvas.py`, `tests/test_mudancas.py`

**Interfaces:**
- Consome: `pesquisar`, `Filtros`, `Obra` e `GRUPOS_PADRAO`.
- Produz:
  - `Store(path: Path)`, sobre SQLite em `data_dir/app.sqlite`, com os métodos:
    - `criar_busca(nome: str, filtros: Filtros, obra: Obra | None) -> int`;
    - `listar_buscas() -> list[BuscaSalva]`;
    - `obter_busca(id) -> BuscaSalva`;
    - `atualizar_busca(id, nome, filtros, obra)`;
    - `excluir_busca(id)`;
    - `gravar_foto(busca_id, data: date, linhas: list[FotoLinha])`;
    - `ultimas_duas_fotos(busca_id) -> tuple[list[FotoLinha] | None, list[FotoLinha] | None]`;
    - `limpar_fotos(antes_de: date)`;
    - `carregar_grupos() -> dict`, que devolve `GRUPOS_PADRAO` se não houver grupos salvos;
    - `salvar_grupos(dict)`.
  - `@dataclass FotoLinha(processo, fase, selo, vencimento_texto, dou_data)`.
  - `@dataclass Mudancas(novos: set[str], fase_mudou: set[str], venceram: set[str], nova_dou: set[str], sairam: set[str])`.
  - `comparar(anterior: list[FotoLinha] | None, atual: list[FotoLinha]) -> Mudancas`. Sem foto anterior, todos os conjuntos ficam vazios.
  - `recalcular_fotos(cfg: Config, hoje: date) -> None`. Grava uma foto por busca salva e limpa as fotos com mais de 90 dias. É passada como `pos_carga` em `atualizar`.

- [ ] **Passo 1:** escrever os testes:
  - `test_comparar_categorias`, com um caso para cada categoria:
    - um processo novo vai para `novos`;
    - um que mudou de fase vai para `fase_mudou`;
    - um que passou de `Válido` para `Vencido` vai para `venceram`;
    - um com `dou_data` mais recente vai para `nova_dou`;
    - um que sumiu vai para `sairam`;
  - `test_ja_vencido_antes_nao_conta_como_venceu`;
  - `test_primeira_foto_sem_mudancas`;
  - `test_roundtrip_busca_com_obra`;
  - `test_limpar_fotos_90_dias`;
  - `test_grupos_padrao_quando_vazio`.
- [ ] **Passo 2:** rodar os testes e conferir que falham. Implementar. Rodar de novo e conferir PASS. Ligar `recalcular_fotos` como `pos_carga` no `__main__` de `atualizar.py`. Commit: `"buscas salvas e mudanças"`.

### Tarefa 8: Exportar Excel e KMZ

**Arquivos:**
- Criar: `prospec/exportar/excel.py`, `prospec/exportar/kmz.py`
- Testes: `tests/test_exportar.py`

**Interfaces:**
- Consome: `Linha`, `Obra` e `geometrias`.
- Produz:
  - `COLUNAS_EXCEL`, nesta ordem exata: `["Processo","Fase atual","Validade","Vencimento","Publicação D.O.U.","Substância","Tipo de uso","Área (ha)","Titular","CPF/CNPJ","Arrendatário","Arrendatário CPF/CNPJ","Município","UF","Distância da obra (km)"]`. A última coluna só entra quando há obra.
  - `gerar_excel(linhas: list[Linha], com_distancia: bool) -> bytes`.
  - `gerar_kmz(linhas: list[Linha], geoms: dict[str, BaseGeometry], obra: Obra | None) -> bytes`.

- [ ] **Passo 1:** escrever os testes:
  - `test_excel_cabecalho_e_linhas`: abrir o arquivo com openpyxl e conferir:
    - o cabeçalho é igual a `COLUNAS_EXCEL[:-1]` quando não há obra;
    - a célula de área é numérica;
    - o selo está como texto;
    - a primeira linha está congelada e o autofiltro está ativo;
  - `test_kmz_tem_poligonos_e_obra`: descompactar `doc.kml` e conferir:
    - há N `Placemark` de polígono;
    - com obra, há também o placemark `"Obra"`, o círculo do raio e o texto `"Distância da obra: 12,4 km"` na descrição;
  - `test_kmz_cor_por_selo`: verde para `Válido`, amarelo para `Sem vencimento`, vermelho para `Vencido` e cinza para `Sem título`.
- [ ] **Passo 2:** rodar os testes e conferir que falham. Implementar. Rodar de novo e conferir PASS. Commit: `"exportar Excel e KMZ"`.

### Tarefa 9: API web

**Arquivos:**
- Criar: `prospec/web/app.py`
- Testes: `tests/test_api.py`, usando o TestClient com a base de exemplo

**Interfaces:**
- Produz `create_app(cfg: Config) -> FastAPI`, com estas rotas, todas JSON salvo onde indicado:

| Rota | Função |
|---|---|
| `GET /` | serve o `static/index.html` |
| `GET /api/status` | dados de `status.json`, mais `proxima` e `atualizando: bool` |
| `GET /api/opcoes` | fases, nomes de substâncias, grupos, usos, UFs, municípios por UF e `substancias_sem_grupo` |
| `POST /api/pesquisar` | recebe `{filtros, obra, busca_id?, pagina, por_pagina}` e devolve `{total, linhas, mudancas?}`. Com `busca_id`, `mudancas` vem das duas últimas fotos, como listas. |
| `POST /api/geojson` | recebe `{filtros, obra}` e devolve uma FeatureCollection. As properties do balão são `processo, selo, fase, substancias, area_ha, titular, titular_doc, arrendatario, arrendatario_doc`, **sem distância**. |
| `GET /api/processo?p=831204/2019` | detalhes do processo |
| `POST /api/exportar/excel` e `POST /api/exportar/kmz` | recebem `{filtros, obra, processos: list[str] \| null}`. Com `null`, exportam **todos** os resultados da busca. Devolvem o arquivo como download, com `Content-Disposition` e nome do tipo `prospeccao-2026-12-13.xlsx`. |
| `GET/POST/PUT/DELETE /api/buscas` | CRUD das buscas salvas |
| `GET/PUT /api/config` | horário. O `PUT` chama `registrar_tarefa`. |
| `GET/PUT /api/grupos` | grupos de substâncias |
| `POST /api/atualizar` | dispara a atualização numa thread |
| `GET /api/geocodificar?q=` | repassa a consulta ao Nominatim, com User-Agent `ProspeccaoANM-local`, e devolve `[{nome, lat, lon}]` |

- Ao iniciar, se `precisa_atualizar` for verdadeiro, a atualização roda numa thread.

- [ ] **Passo 1:** escrever os testes:
  - `test_pesquisar_paginado_total`;
  - `test_exportar_todos_quando_processos_null`: o total da busca de exemplo é maior que `por_pagina`, e o Excel tem `total` linhas;
  - `test_geojson_popup_sem_distancia`: nenhuma property contém `"dist"`;
  - `test_processo_com_barra`;
  - `test_put_config_chama_registrar_tarefa` (com `registrar_tarefa` simulado por monkeypatch);
  - `test_status_com_erro`.
- [ ] **Passo 2:** rodar os testes e conferir que falham. Implementar. Rodar de novo e conferir PASS. Commit: `"API web"`.

### Tarefa 10: Tela de Pesquisa

**Arquivos:**
- Criar: `prospec/web/static/index.html`, `app.js`, `style.css`
- Criar: `Iniciar.bat`, que ativa o venv, roda `uvicorn` na porta da config e abre o navegador

**Interfaces:**
- Consome a API da Tarefa 9. O layout, as cores e os textos seguem `esboco-telas-v2.html`, aba "Pesquisa".

- [ ] **Passo 1:** montar o cabeçalho com as três abas e o texto "Base ANM atualizada em dd/mm/aaaa às hh:mm · próxima: …". Se `status.erro` estiver preenchido, mostrar uma faixa vermelha com o erro e a data da última base boa.
- [ ] **Passo 2:** montar a barra de filtros à esquerda:
  - fases, validade (4 selos mais "Vence em até 90 dias"), substâncias com grupos e nomes exatos, tipo de uso, UF e municípios: todos com múltipla seleção;
  - área mínima e máxima;
  - texto livre;
  - D.O.U.
- [ ] **Passo 3:** montar a tabela com as colunas, na ordem do spec §2:
  - todas as colunas ordenáveis e paginação;
  - caixa no cabeçalho que marca as linhas visíveis;
  - botão "Selecionar todos (N)", que marca o modo "todos" e faz a exportação enviar `processos: null`;
  - contador de selecionados.
- [ ] **Passo 4:** ligar os botões "Exportar Excel", "KMZ dos selecionados" e "Ver no mapa", além do KMZ por linha. Clicar no número do processo abre o painel de detalhes, com títulos, eventos (os de D.O.U. destacados), substâncias, pessoas e municípios.
- [ ] **Passo 5:** quando a busca vem de uma busca salva, mostrar a faixa amarela "Desde ontem nesta busca", com as etiquetas por categoria, as linhas destacadas e o filtro "mostrar só as mudanças".
- [ ] **Passo 6:** verificar com `Iniciar.bat` e a base real:
  - pesquisar Concessão de Lavra + Licenciamento em MG com o grupo Areia;
  - exportar o Excel e abrir o arquivo;
  - baixar o KMZ e abrir no Google Earth.

  Commit: `"tela de pesquisa"`.

### Tarefa 11: Tela do Mapa / Raio da obra

**Arquivos:**
- Modificar: `app.js`, `style.css`, `index.html`

- [ ] **Passo 1:** montar o mapa Leaflet com OpenStreetMap e com o satélite da Esri (`World_Imagery`), e um seletor de camadas para alternar entre os dois.
- [ ] **Passo 2:** permitir definir o local da obra de três formas:
  - campo de endereço, que usa `/api/geocodificar`;
  - coordenadas coladas no formato `"-19.92, -43.94"`;
  - clique no mapa ou arraste do marcador.

  Acrescentar a régua de raio de 0 a 150 km, que redesenha o círculo e refaz a busca com atraso de cerca de 400 ms.
- [ ] **Passo 3:** desenhar os polígonos de `/api/geojson`, com cor por selo. Ao clicar, abrir o balão com processo, selo, fase, substância, área, titular, CPF/CNPJ e o arrendatário, quando houver, mais os links "KMZ" e "detalhes". O balão **não** mostra distância.
- [ ] **Passo 4:** montar a lista lateral ordenada por distância e os botões Excel, KMZ e "Salvar busca". Os filtros são os mesmos da aba Pesquisa, compartilhados no estado do JavaScript.
- [ ] **Passo 5:** verificar com a obra em Belo Horizonte e raio de 80 km:
  - arrastar o marcador e conferir que a lista muda;
  - conferir que o raio de 0 km funciona;
  - conferir que, com milhares de polígonos, a página continua fluida. Se não continuar, desenhar só os polígonos do resultado filtrado e usar renderização em canvas (`preferCanvas`).

  Commit: `"mapa com raio da obra"`.

### Tarefa 12: Buscas salvas, configurações e verificação final

**Arquivos:**
- Modificar: `app.js`, `index.html`

- [ ] **Passo 1:** montar a aba "Buscas salvas": a lista mostra nome, número de processos, as etiquetas de mudança, a obra e a data da atualização. Cada busca tem as ações abrir, renomear e excluir. "Salvar busca" funciona tanto na Pesquisa quanto no Mapa.
- [ ] **Passo 2:** montar a tela de Configurações:
  - horário da atualização diária, que ao salvar registra a tarefa no Windows;
  - botão "Atualizar agora";
  - editor dos grupos de substâncias, com o aviso de nomes da ANM sem grupo.
- [ ] **Passo 3:** fazer a verificação de ponta a ponta:
  1. rodar `Instalar.bat` numa pasta limpa;
  2. abrir o `Iniciar.bat`;
  3. salvar 2 buscas;
  4. rodar `python -m prospec.atualizar`;
  5. confirmar que a faixa de mudanças aparece. Para simular uma mudança, editar uma foto antiga no SQLite;
  6. desligar a internet e rodar a atualização, para confirmar que aparece a faixa vermelha e que a base antiga continua funcionando;
  7. conferir em `schtasks /Query /TN ProspeccaoANM-Atualizar` que a tarefa foi criada.
- [ ] **Passo 4:** rodar `$PY -m pytest` e conferir que tudo passa. Commit: `"buscas salvas, configurações e verificação final"`.
