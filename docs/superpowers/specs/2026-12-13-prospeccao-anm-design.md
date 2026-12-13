# Prospecção ANM — Design do webapp

Data: 13/12/2026 · Status: aprovado pelo usuário em 13/12/2026
Esboço visual aprovado: `.superpowers/brainstorm/esboco-telas-v2.html`. O horário 06:00 que aparece no esboço é só ilustrativo; o padrão é o da §9.

> **Decisões que tomei por conta própria. Confira antes de aprovar:**
> 1. Cobertura do Brasil inteiro, **só processos ativos**. Processos inativos não entram.
> 2. Atualização às **07:00** pelo Agendador de Tarefas do Windows, com horário configurável. Se o PC estava desligado nesse horário, o app atualiza ao abrir.
> 3. Com vários títulos em vigor, o selo usa o **mais recente** pela data de publicação.
> 4. O raio inclui o processo se a área **toca** o círculo. A distância é medida até a **borda mais próxima** da área.
> 5. O histórico de mudanças fica guardado por **90 dias**.
> 6. Os dados ficam em `C:\ProspeccaoANM\dados`, fora do OneDrive.
> 7. A busca de endereço usa o OpenStreetMap, gratuito. Só o texto digitado sai do PC.
> 8. CPF/CNPJ ausente na base aparece como "não informado".

## 1. Intenção e o porquê

O usuário trabalha com prospecção de fornecedores de material para construção civil, como areia, brita e cascalho. Para cada obra, ele precisa achar rápido as áreas de mineração regularizadas mais próximas e saber quem é o titular, para negociar.

Hoje ele usa dois sites:

- **Consulta de processos da ANM.** Só permite escolher **uma** fase por vez, não mostra válido/vencido de forma direta e não exporta.
- **Jazida.com.** Tem mapa com raio, mas não aplica os filtros do jeito que ele precisa.

O app junta os dois num painel local, com:

- filtros combináveis (várias fases ao mesmo tempo);
- selo de validade;
- exportação para Excel;
- KMZ para o Google Earth;
- mapa com raio de 0 a 150 km a partir da obra;
- buscas salvas, que se atualizam sozinhas todo dia e mostram o que mudou.

## 2. Objetivos

1. **Pesquisa com filtros combináveis** (multi-seleção):
   - fase atual;
   - validade (Válido / Sem vencimento / Vencido / Sem título);
   - "vence em até 90 dias";
   - substâncias, em grupos ou nomes exatos (ver §3a);
   - tipo de uso;
   - UF e municípios;
   - área mínima/máxima em ha;
   - titular, CPF/CNPJ ou nº do processo (texto livre);
   - publicação no D.O.U. (tanto faz / com / sem).
2. **Colunas do resultado, nesta ordem:**
   - seleção;
   - Processo;
   - Fase atual;
   - Validade (selo);
   - Vencimento;
   - D.O.U. (Sim + data / Não);
   - Substância;
   - Tipo de uso;
   - Área (ha);
   - Titular;
   - CPF/CNPJ;
   - Arrendatário (CPF/CNPJ), quando houver (ver §3b);
   - Município;
   - UF;
   - Distância da obra (só quando há uma obra definida);
   - link KMZ.

   Todas as colunas permitem ordenar.
3. **Seleção:**
   - Uma caixa no cabeçalho marca as linhas visíveis.
   - O botão "Selecionar todos (N)" marca **todos** os resultados da busca, mesmo os que não estão na tela.
4. **Exportar Excel** (.xlsx), sob demanda (botão):
   - Leva as mesmas colunas da tabela, na mesma ordem, com o selo como texto.
   - Exporta os selecionados ou, se não houver seleção, todos os resultados.
   - Formatação: cabeçalho em negrito, autofiltro e primeira linha congelada.
5. **Exportar KMZ:**
   - Por linha, ou dos selecionados num único arquivo.
   - Cada área vai como polígono, com cor pelo selo e descrição com os dados do processo.
   - Se a busca tem obra, o KMZ inclui um marcador da obra, o círculo do raio e, na descrição de cada processo, a distância até a obra. Assim o Google Earth mostra a distância de cada um.
6. **Mapa / Raio da obra:**
   - Mapa arrastável, com zoom e troca entre mapa e satélite.
   - Local da obra definido de três formas:
     - por endereço/cidade;
     - por coordenadas coladas;
     - clicando no mapa ou arrastando o marcador.
   - Régua de raio de 0 a 150 km.
   - Usa os mesmos filtros da Pesquisa.
   - Polígonos coloridos pelo selo.
   - Lista lateral ordenada pela distância.
   - Botões de Excel, KMZ e "Salvar busca".
7. **Balão ao clicar numa área do mapa:**
   - nº do processo e selo;
   - fase;
   - substância;
   - área (ha);
   - titular;
   - CPF/CNPJ;
   - links "KMZ" e "detalhes".

   O balão **não** mostra a distância (pedido do usuário).
8. **Detalhes do processo** (ao clicar no nº):
   - títulos (todos);
   - eventos, com destaque para as publicações no D.O.U.;
   - substâncias e usos;
   - pessoas/titulares;
   - municípios.
9. **Buscas salvas:**
   - Cada uma guarda nome, filtros e, opcionalmente, obra + raio.
   - São atualizadas todo dia num horário configurável.
10. **Aviso do que mudou desde a última atualização**, por busca salva:
    - Categorias: novos, mudaram de fase, venceram, nova publicação D.O.U. e saíram do resultado.
    - Aparece numa faixa no topo da busca, com as linhas destacadas e o filtro "mostrar só as mudanças".
    - A lista de buscas salvas mostra o resumo de cada uma.
11. **Indicador "Base ANM atualizada em …"** sempre visível, com a próxima atualização agendada.

## 3. Regra de validade (definida pelo usuário)

A informação vem da parte "Títulos" dos dados do processo: Número, Descrição, Tipo, Situação, Data de publicação e Data de vencimento.

| Selo | Condição |
|---|---|
| 🟢 **Válido** | Data de vencimento ≥ hoje, **ou** vencimento = "Indeterminado" |
| 🔴 **Vencido** | Data de vencimento < hoje |
| 🟡 **Sem vencimento** | Há título em vigor, mas o campo de vencimento está em branco. É o caso típico da Concessão de Lavra e de alguns Registros de Licença. |
| ⚪ **Sem título** | O processo não tem título em vigor. Por exemplo: Requerimento de Lavra, Requerimento de Licenciamento ou Autorização de Pesquisa sem título. |

- **Só contam títulos cuja Situação esteja em vigor.** Um título cancelado, anulado ou substituído nunca dá 🟢, mesmo com data de vencimento no futuro. *(Aprovado pelo usuário.)* O construtor deve listar os valores de SituacaoDocumentoLegal que existem na base e classificar cada um como "em vigor" ou "fora de vigor". Valores desconhecidos contam como fora de vigor, e a atualização registra um aviso.
- O selo ⚪ **fica fora** do filtro "Válido" por padrão. O usuário marca quando quiser ver requerimentos. *(Aprovado pelo usuário.)*

- Em todos os casos, uma coluna separada informa se **há publicação no D.O.U.** (Sim + data da mais recente / Não). Nos casos 🟡, o usuário lê a publicação para entender o andamento.
- O filtro "Válido" pré-marcado inclui 🟢 e 🟡. O usuário pode desmarcar o 🟡. *(Proposto por mim, aceito sem objeção.)*
- **Minha decisão:** quando o processo tem vários títulos em vigor, o selo usa o mais recente pela data de publicação. Os detalhes mostram todos os títulos.

## 3a. Substâncias em grupos (aprovado pelo usuário)

- O app vem com **grupos editáveis** de substâncias da ANM, para que a busca não perca fornecedores por diferença de nome. Exemplos:
  - **Areia**: AREIA, AREIA QUARTZOSA etc.;
  - **Brita**: GRANITO, GNAISSE, BASALTO e outras rochas para brita;
  - **Cascalho/Saibro**.
- O filtro aceita grupos **e** nomes exatos da ANM, misturados.
- O usuário edita os grupos numa tela simples de configuração, com a lista dos nomes que existem na base.
- Quando aparece na base um nome novo de substância que não está em nenhum grupo, o app mostra um aviso.

## 3b. Titular e arrendatário (aprovado pelo usuário)

- A coluna **Titular / CPF/CNPJ** mostra o titular do processo.
- Quando houver arrendatário, ele aparece na coluna **"Arrendatário (CPF/CNPJ)"**, na tabela e no Excel, ao lado do titular. Também aparece no balão do mapa e na descrição do KMZ.
- A busca por nome ou CPF/CNPJ procura no titular e no arrendatário.
- Se faltar o CPF/CNPJ de alguém nos dados abertos, o app mostra "não informado" e segue normalmente, sem travar. *(Minha decisão.)*

## 4. Não-objetivos

- Uso por várias pessoas, login, hospedagem na internet ou celular.
- Distância por estrada e rotas. A distância é **só em linha reta**.
- Navegar ou "raspar" as telas do site da ANM.
- Camadas extras do Jazida (SICAR, geologia, áreas protegidas, etc.).
- Excel gerado automaticamente na atualização. O Excel sai **só pelo botão**.
- Editar dados da ANM.

## 5. Anti-objetivos (falha mesmo que "funcione")

- **Mostrar 🟢 Válido para algo que não está válido.** Na dúvida, o selo é 🟡 ou um aviso, nunca 🟢.
- **Dados velhos em silêncio.** Se a atualização falhar, o app mostra isso em destaque, com a data da última base boa, e continua usando essa base.
- **Mudança de formato da ANM quebrando tudo em silêncio.** Se uma coluna ou arquivo esperado sumir, a atualização falha com uma mensagem clara e mantém a base anterior.
- **Deixar o PC lento ou o OneDrive sincronizando centenas de MB por dia.**

## 6. Restrições

- **Roda só neste PC, com Windows 11 e 14 GB de RAM, aberto no navegador** (`http://localhost:…`).
- Deve ser possível **copiar a pasta** para outro PC e rodar lá, depois de um passo simples de instalação.
- O PC **não tem** Python, Node, Git nem Docker. O usuário instala **só o Python**.
- **O código fica na pasta do projeto, dentro do OneDrive. Os dados ficam fora dele**, por padrão em `C:\ProspeccaoANM\dados`, com caminho configurável.
- **Internet:** necessária para a atualização diária, os mapas de fundo e a busca por endereço. As buscas e os filtros funcionam com a base local.
- Interface em português do Brasil, com datas no formato dd/mm/aaaa e números com vírgula decimal.

## 7. Fontes de dados (verificado em 13/12/2026)

Novo endereço: `https://dadosabertos.anm.gov.br/`. O antigo, `app.anm.gov.br/dadosabertos`, foi desativado em 30/06/2026.

- **SIGMINE — polígonos dos processos ativos**
  - Arquivo: `SIGMINE/PROCESSOS_MINERARIOS/BRASIL.zip`, um shapefile de cerca de 129 MB. Também há arquivos por UF, em .zip e .kmz.
  - Atualização: diária. Na listagem, os arquivos aparecem com horário por volta das 23h.
  - Campos esperados, a confirmar: processo, área em ha, fase, último evento, titular, substância, uso e UF.
- **Cadastro Mineiro — microdados**
  - Arquivo: `SCM/microdados/microdados-scm.zip`, com cerca de 182 MB. Os dados por fase em CSV ficam em `SCM/*.csv`.
  - Atualização: diária. Na listagem, os arquivos aparecem com horário por volta das 6h.
  - Tabelas, conforme o diagrama `mer-microdados-scm.pdf`:
    - Processo, com FaseProcesso, TipoRequerimento e UnidadeAdministrativaRegional;
    - **ProcessoTitulo**, com DocumentoLegal, TipoDocumentoLegal e SituacaoDocumentoLegal (títulos e vencimento);
    - **ProcessoEvento** + Evento (base para a publicação no D.O.U.);
    - ProcessoPessoa + Pessoa + TipoRelacao (titular e CPF/CNPJ);
    - ProcessoSubstancia + Substancia + TipoUsoSubstancia;
    - ProcessoMunicipio + Municipio;
    - ProcessoAssociacao, ProcessoDocumentacao e ProcessoPropriedadeSolo.
  - Chave de ligação entre as tabelas e com o SIGMINE: **DSProcesso**.
- **Verificações obrigatórias na primeira etapa da construção.** O diagrama só mostra as chaves, então é preciso baixar os arquivos e confirmar:
  - (a) os nomes reais das colunas de data de publicação e de vencimento dos títulos, e como "Indeterminado" aparece;
  - (b) como identificar uma publicação no D.O.U. nos eventos (descrição do evento, tipo, ou um campo próprio);
  - (c) o formato de DSProcesso nas duas bases (por exemplo, `831204/2019`);
  - (d) os valores existentes de SituacaoDocumentoLegal e de TipoRelacao, para identificar o titular e o arrendatário, e se o CPF/CNPJ vem nos dados.

  Se (a) ou (b) não existirem nos dados abertos, **parar e avisar o usuário** antes de seguir.

## 8. Abordagens consideradas

| | Abordagem | Prós | Contras |
|---|---|---|---|
| **A ✅** | **Python + banco local + mapa no navegador** | Ferramentas maduras para shapefile, geometria, KMZ e Excel. Uma só instalação. Poucas peças. | A carga inicial leva alguns minutos. |
| B | Node.js do começo ao fim | Um só idioma de programação. | Ferramentas geoespaciais menos maduras. Mais risco em raio, distância e KMZ. |
| C | PostGIS no Docker | Tecnologia de nível profissional, usada por sites como o Jazida. | Pesado para um único usuário no Windows. Mais peças para quebrar. Complica copiar a pasta para outro PC. |

Também foi descartado "raspar" as telas do site da ANM: é frágil, e os dados abertos já trazem tudo.

**Escolha do usuário: A (Python).**

## 9. Decisões de como construir

**Decididas com o usuário:**

- App local, só para ele, aberto no navegador.
- Abordagem A (Python).
- Distância em linha reta.
- Atualização diária mostrando o que mudou.
- Excel só pelo botão.
- O esboço v2 define o layout, as colunas e o balão do mapa.

**Minhas decisões, marcadas para revisão:**

- **Cobertura:** Brasil inteiro, só processos ativos (`BRASIL.zip`). Processos inativos não entram.
- **Atualização:**
  - Feita pelo Agendador de Tarefas do Windows, no horário configurado dentro do app. O padrão é 07:00, depois que as duas bases da ANM já foram geradas.
  - Se o PC estava desligado no horário, o app atualiza ao abrir, quando a base tem mais de 24 horas.
  - A base nova só substitui a antiga depois de baixada e validada por inteiro.
- **Mudanças:**
  - A cada atualização, cada busca salva grava uma "foto" do resultado: processo, fase, selo, vencimento e data da última publicação no D.O.U.
  - O aviso compara a foto atual com a anterior.
  - As fotos ficam guardadas por 90 dias.
- **Raio:**
  - Um processo entra se a área dele **toca** o círculo.
  - A distância é medida da obra até a **borda mais próxima** da área. É 0 km quando a obra está dentro da área.
  - Os cálculos usam uma projeção métrica adequada para o Brasil (por exemplo, SIRGAS 2000 / Policônica ou a distância geodésica).
- **Busca por endereço:** usa o serviço gratuito do OpenStreetMap (Nominatim). Só o texto digitado sai do PC.
- **Mapa de fundo:** OpenStreetMap, com satélite da Esri, as duas opções gratuitas.
- **Pesquisa sem obra:** a coluna Distância fica oculta.
- **Inicialização:**
  - `Instalar.bat` prepara o ambiente Python uma vez em cada PC.
  - `Iniciar.bat` sobe o servidor e abre o navegador.

## 10. O que fica para o construtor

- As bibliotecas exatas. Sugestão: FastAPI, DuckDB com extensão espacial ou GeoPandas, openpyxl e simplekml, com Leaflet no navegador, sem etapa de build.
- O formato do banco, a estrutura das pastas e a forma de desenhar milhares de polígonos no mapa com fluidez. Por exemplo, desenhar só o que está filtrado ou visível.
- Os testes automatizados. Os mais importantes cobrem a regra de validade, a comparação de mudanças, a distância e o raio, e a leitura dos arquivos da ANM.
