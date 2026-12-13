# Dados reais da ANM — o que foi verificado (13/12/2026)

Arquivos baixados em 13/12/2026 e inspecionados com `scripts/inspecionar_anm.py`:

| Zip | Tamanho | Data interna dos arquivos |
|---|---|---|
| `SIGMINE/PROCESSOS_MINERARIOS/BRASIL.zip` | 129.324.783 bytes | 12/12/2026 ~23h |
| `SCM/microdados/microdados-scm.zip` | 182.106.183 bytes | 13/12/2026 04h00–04h49 |

Os nomes de arquivos e colunas estão em `prospec/anm/colunas.py`; este documento traz as evidências e
tudo o que é preciso para montar fixtures de teste sem os arquivos reais.
**Nenhum nome de pessoa nem CPF/CNPJ real aparece aqui**: os exemplos de pessoas são inventados.

---

## 1. SIGMINE — `BRASIL.zip`

### 1.1 Arquivos

Todos na raiz do zip (sem subpastas): `BRASIL.shp`, `.shx`, `.dbf`, `.prj`, `.cpg`, `.sbn`, `.sbx`,
`.shp.xml`, `BRASIL.PROCESSO.atx`, `BRASIL.DSProcesso.atx`. Ler `BRASIL.shp`.

### 1.2 Formato

- **CRS:** `EPSG:4674` (SIRGAS 2000, graus). O `.prj` é ESRI:
  `GEOGCS["GCS_SIRGAS_2000",DATUM["D_SIRGAS_2000",SPHEROID["GRS_1980",6378137.0,298.257222101]],...]`
  seguido de um `VERTCS["WGS_1984_Geoid",...]`.
- **Codificação dos atributos:** UTF-8 (`BRASIL.cpg` contém `UTF-8`; o pyogrio detecta UTF-8).
- **Geometria:** "Measured 3D Polygon" (Z sempre 0, mais M). O pyogrio avisa e lê como `Polygon Z`.
  Tipos lidos: 271.541 `Polygon` e 418 `MultiPolygon`. **499 geometrias inválidas** (usar
  `shapely.make_valid`) e nenhuma vazia. Descartar o Z (`shapely.force_2d`).
- **Extensão:** x de −73,80 a 0,11; y de −44,14 a 4,74 (alguns polígonos fora do continente, no mar).
- **Linhas:** 271.959 polígonos, **262.666 processos distintos**. 4.012 processos têm mais de um polígono
  (até 126). Nesses, `ULT_EVENTO`, `NOME`, `SUBS`, `USO` e `UF` são iguais em todas as linhas. `AREA_HA`
  e `ID` variam. `FASE` varia em 168 processos. **A carga deve unir os polígonos por `DSProcesso`.**

### 1.3 Campos (nome exato, tipo no pyogrio, exemplo)

| Campo | Tipo | Exemplo | Observação |
|---|---|---|---|
| `PROCESSO` | str | `1341/1935` | número sem ponto e sem zeros à esquerda = formato canônico |
| `NUMERO` | int32 | `1341` | |
| `ANO` | int32 | `1935` | |
| `AREA_HA` | float64 | `263.38` | área do polígono (2 casas); 258.611 de 258.613 processos de 1 polígono batem com `Processo.QTAreaHA` |
| `ID` | str | `{7EF5CF2A-17B4-4541-9818-E26717F79CE3}` | GUID do polígono; **não é único** |
| `FASE` | str | `CONCESSÃO DE LAVRA` | MAIÚSCULAS |
| `ULT_EVENTO` | str | `418 - CONC LAV/RAL ANO BASE APRESENTADO EM 11/04/2019` | `<IDEvento> - <DSEvento> EM dd/mm/aaaa` (271.914 de 271.959 seguem o padrão) |
| `NOME` | str | (titular — dado pessoal) | |
| `SUBS` | str | `AREIA` | **só uma substância** por processo; as demais estão no SCM |
| `USO` | str | `Construção civil` | igual a `TipoUsoSubstancia.DSTipoUsoSubstancia` |
| `UF` | str | `MG` | |
| `DSProcesso` | str | `001.341/1935` | mesmo formato do SCM; **chave de ligação** |

Nenhum campo tem nulo. Valor de "sem dado": `DADO NÃO CADASTRADO` (em `FASE` 56, `SUBS` 10.544,
`USO` 10.544, `UF` 10.502). `SUBS` tem 326 valores; 324 existem em `Substancia.NMSubstancia`
(os outros dois são `DADO NÃO CADASTRADO` e `ÁGUA MINERAL ALC. TER. CALCI.`).

Valores de `FASE` (polígonos): AUTORIZAÇÃO DE PESQUISA 114.466; REQUERIMENTO DE PESQUISA 25.778;
REQUERIMENTO DE LAVRA 22.056; LICENCIAMENTO 21.861; DISPONIBILIDADE 21.075; REQUERIMENTO DE LAVRA
GARIMPEIRA 18.680; CONCESSÃO DE LAVRA 15.686; REQUERIMENTO DE LICENCIAMENTO 10.066; APTO PARA
DISPONIBILIDADE 8.070; DIREITO DE REQUERER A LAVRA 4.370; REGISTRO DE EXTRAÇÃO 4.018; LAVRA GARIMPEIRA
3.280; REQUERIMENTO DE REGISTRO DE EXTRAÇÃO 2.472; DADO NÃO CADASTRADO 56; RECONHECIMENTO GEOLÓGICO 25.

`FASE` do SIGMINE = `FaseProcesso.DSFaseProcesso` em maiúsculas, exceto `DISPONIBILIDADE`: cerca de
5.900 polígonos aparecem como DISPONIBILIDADE no SIGMINE e com outra fase no SCM (Autorização de
Pesquisa 2.211, Requerimento de Lavra Garimpeira 2.033, Apto para Disponibilidade 765, ...).

---

## 2. Cadastro Mineiro — `microdados-scm.zip`

### 2.1 Formato dos arquivos (todos)

- 28 arquivos `.txt`, todos na raiz do zip.
- **Codificação: Windows-1252 (cp1252), sem BOM.** Exemplo: `Concessão` = bytes `43 6F 6E 63 65 73 73 E3 6F`.
  Há bytes 0x80–0x9F: `0x96` (travessão) em `Evento.txt`; `0x93`, `0x94`, `0x96` em `ProcessoEvento.txt`;
  e em `Pessoa.txt` também `0x81` e `0x90`, que **não existem no cp1252**. Decodificar com cp1252 e um
  tratador de erro que mantenha esses bytes como latin-1: **usar `colunas.decodificar_scm(bytes)`**
  (`bytes.decode("cp1252")` sozinho levanta `UnicodeDecodeError` em `Pessoa.txt`). Pode ser aplicada a
  blocos do arquivo (1 byte por caractere). `scripts/inspecionar_anm.py` usa essa função.
  O `read_csv(..., encoding='latin-1')` do DuckDB 2.0.1 **recusa** esses arquivos
  ("File is not latin-1 encoded"); transcodificar para UTF-8 em Python antes de carregar.
- **Delimitador:** `;`. **Sem aspas**: nenhum campo vem entre aspas; `"` aparece literal em 2 linhas de
  `Municipio.txt` (ex.: `Área Operacional "Lagoa Mirim"`). Ler com `quote=''` e `escape=''`
  (`colunas.SCM_ASPAS = ""`, `colunas.SCM_ESCAPE = ""`).
  Todas as linhas de todos os arquivos têm o mesmo número de `;` do cabeçalho (verificado linha a linha).
- **Fim de linha:** CRLF (`\r\n`) em todas as linhas. Cabeçalho na primeira linha.
- **Vazio = nulo** (`;;`). Não há marcador como `NULL`.
- **Datas:** `aaaa-mm-dd` (ex.: `2016-03-08`). Exceção: `Processo.DTProtocolo` e `Processo.DTPrioridade`
  vêm como `aaaa-mm-dd hh:mm:ss` (sempre `00:00:00`).
- **Decimal:** vírgula. Só `Processo.QTAreaHA` (ex.: `1749,74`, `0,00`); nenhum valor tem ponto.
- **IDs:** inteiros em texto (`99`, `9999`, `1100015`).

### 2.2 Tabelas, colunas e linhas

| Arquivo | Linhas | Colunas (ordem real) |
|---|---|---|
| `Processo.txt` | 974.479 | `DSProcesso;NRProcesso;NRAnoProcesso;BTAtivo;NRNUP;IDTipoRequerimento;IDFaseProcesso;IDUnidadeAdministrativaRegional;IDUnidadeProtocolizadora;DTProtocolo;DTPrioridade;QTAreaHA` |
| `ProcessoTitulo.txt` | 682.317 | `DSProcesso;NRTitulo;IDDocumentoLegal;IDTipoDocumentoLegal;IDSituacaoDocumentoLegal;DTPublicacao;DTVencimento` |
| `ProcessoEvento.txt` | 9.668.510 (1,1 GB) | `DSProcesso;IDEvento;DTEvento;OBEvento;DSPublicacaoDOU` |
| `ProcessoPessoa.txt` | 2.301.112 | `DSProcesso;IDPessoa;IDTipoRelacao;IDTipoResponsabilidadeTecnica;IDTipoRepresentacaoLegal;DTPrazoArrendamento;DTInicioVigencia;DTFimVigencia` |
| `ProcessoSubstancia.txt` | 1.175.067 | `DSProcesso;IDSubstancia;IDTipoUsoSubstancia;IDMotivoEncerramentoSubstancia;DTInicioVigencia;DTFimVigencia` |
| `ProcessoMunicipio.txt` | 1.144.223 | `DSProcesso;IDMunicipio` |
| `ProcessoAssociacao.txt` | 72.983 | `DSProcesso;DSProcessoAssociado;IDTipoAssociacao;DTAssociacao;DTDesassociacao;OBAssociacao` |
| `ProcessoDocumentacao.txt` | 3.433.598 | `DSProcesso;IDTipoDocumento;DTProtocolo` |
| `ProcessoPropriedadeSolo.txt` | 497.670 | `DSProcesso;IDCondicaoPropriedadeSolo` |
| `Pessoa.txt` | 411.923 | `IDPessoa;NRCPFCNPJ;TPPessoa;NMPessoa` |
| `Evento.txt` | 2.930 | `IDEvento;DSEvento` |
| `Substancia.txt` | 862 | `IDSubstancia;NMSubstancia` |
| `Municipio.txt` | 5.631 | `IDMunicipio;NMMunicipio;SGUF` |
| `SituacaoDocumentoLegal.txt` | 13 | `IDSituacaoDocumentoLegal;DSSituacaoDocumentoLegal` |
| `TipoDocumentoLegal.txt` | 12 | `IDTipoDocumentoLegal;DSTipoDocumentoLegal` |
| `DocumentoLegal.txt` | 80 | `IDDocumentoLegal;DSDocumentoLegal` |
| `FaseProcesso.txt` | 19 | `IDFaseProcesso;DSFaseProcesso` |
| `TipoRelacao.txt` | 13 | `IDTipoRelacao;DSTipoRelacao` |
| `TipoUsoSubstancia.txt` | 26 | `IDTipoUsoSubstancia;DSTipoUsoSubstancia` |
| `TipoRequerimento.txt` | 33 | `IDTipoRequerimento;DSTipoRequerimento` |
| `UnidadeAdministrativaRegional.txt` | 64 | `IDUnidadeAdministrativaRegional;DSUnidadeAdministrativaRegional` |
| `UnidadeProtocolizadora.txt` | 81 | `IDUnidadeProtocolizadora;DSUnidadeProtocolizadora` |
| `TipoAssociacao.txt` | 11 | `IDTipoAssociacao;DSTipoAssociacao` |
| `TipoDocumento.txt` | 61 | `IDTipoDocumento;DSTipoDocumento` |
| `TipoRepresentacaoLegal.txt` | 4 | `IDTipoRepresentacaoLegal;DSTipoRepresentacaoLegal` |
| `TipoResponsabilidadeTecnica.txt` | 6 | `IDTipoResponsabilidadeTecnica;DSTipoResponsabilidadeTecnica` |
| `CondicaoPropriedadeSolo.txt` | 8 | `IDCondicaoPropriedadeSolo;DSCondicaoPropriedadeSolo` |
| `MotivoEncerramentoSubstancia.txt` | 3 | `IDMotivoEncerramentoSubstancia;DSMotivoEncerramentoSubstancia` |

### 2.3 Chaves de ligação

| De | Para | Observação |
|---|---|---|
| `Processo*.DSProcesso` | `Processo.DSProcesso` | único em `Processo` (974.479 distintos) |
| SIGMINE `DSProcesso` | `Processo.DSProcesso` | 262.625 de 262.666 processos do SIGMINE existem no SCM; 259.774 têm `BTAtivo='S'` e 2.851 `'N'` |
| `ProcessoTitulo.IDSituacaoDocumentoLegal` | `SituacaoDocumentoLegal.IDSituacaoDocumentoLegal` | **ID**; a descrição está na tabela de domínio |
| `ProcessoTitulo.IDTipoDocumentoLegal` | `TipoDocumentoLegal` | tipo do título (Alvará, Portaria...) |
| `ProcessoTitulo.IDDocumentoLegal` | `DocumentoLegal` | descrição do título; 146 títulos com ID 501 sem descrição |
| `ProcessoEvento.IDEvento` | `Evento.IDEvento` | **a descrição do evento (`DSEvento`) só existe em `Evento.txt`**; nenhum órfão |
| `ProcessoPessoa.IDPessoa` | `Pessoa.IDPessoa` | único em `Pessoa`; nenhum órfão |
| `ProcessoPessoa.IDTipoRelacao` | `TipoRelacao.IDTipoRelacao` | |
| `ProcessoSubstancia.IDSubstancia` | `Substancia.IDSubstancia` | 2 linhas órfãs |
| `ProcessoSubstancia.IDTipoUsoSubstancia` | `TipoUsoSubstancia` | |
| `ProcessoMunicipio.IDMunicipio` | `Municipio.IDMunicipio` | código IBGE de 7 dígitos |
| `Processo.IDFaseProcesso` | `FaseProcesso.IDFaseProcesso` | IDs 97, 98, 99 existem com descrição vazia |

`Processo.BTAtivo`: `S` 261.875, `N` 712.603, vazio 1. Há 2.101 processos `S` que não estão no SIGMINE
(e 2.851 do SIGMINE com `N`). O universo do app é o SIGMINE (`BRASIL.zip`, só ativos).

### 2.4 Linhas de exemplo (SINTÉTICAS)

Processos (`999.0xx/20xx`), pessoas (`990000xx`), números de título e textos livres abaixo são
**inventados**; o formato (colunas, separador, datas, vazios) é o real. Os IDs de domínio
(`IDEvento`, `IDDocumentoLegal`, `IDSituacaoDocumentoLegal`, `IDTipoRelacao`, `IDSubstancia`...) são os
reais, porque a carga depende deles.

```
Processo.txt
DSProcesso;NRProcesso;NRAnoProcesso;BTAtivo;NRNUP;IDTipoRequerimento;IDFaseProcesso;IDUnidadeAdministrativaRegional;IDUnidadeProtocolizadora;DTProtocolo;DTPrioridade;QTAreaHA
999.001/2010;999001;2010;S;27203.999001/2010-00;5;7;3;27203;2010-05-10 00:00:00;2010-05-10 00:00:00;48,90
999.002/2019;999002;2019;S;27203.999002/2019-00;1;2;3;27203;2019-02-01 00:00:00;2019-02-01 00:00:00;1000,00

ProcessoTitulo.txt
DSProcesso;NRTitulo;IDDocumentoLegal;IDTipoDocumentoLegal;IDSituacaoDocumentoLegal;DTPublicacao;DTVencimento
999.001/2010;99001;914;3;3;2023-05-05;2029-10-14
999.001/2010;99001;701;3;1;2011-12-13;2012-01-29
999.001/2010;99001;701;3;3;2012-04-26;2020-02-10
999.002/2019;99002;322;1;1;2020-09-23;2022-09-23
999.002/2019;99002;2481;1;11;2021-10-01;2023-10-01
  (atos sucessivos do mesmo título repetem NRTitulo; o arquivo NÃO vem ordenado por data.
   701/914 = LCMN LICENCIAMENTO, 322 = APU2 ALVARÁ 02 ANOS, 2481 = VENCIMENTO ALTERADO COVID;
   tipo 3 = Registro de Licença, 1 = Alvará de Pesquisa; situação 1 Outorgado, 3 Prorrogado,
   11 Prorrogado - Covid 19. Concessão de lavra: IDDocumentoLegal 401, tipo 4, DTVencimento vazio.)

ProcessoEvento.txt
DSProcesso;IDEvento;DTEvento;OBEvento;DSPublicacaoDOU
999.002/2019;700;2016-03-08;;
999.002/2019;136;2016-03-08;Juntada 99999-000001/2016 - 13 do processo 999.002/2019 - SOLICITA AGILIZAÇÃO;
999.001/2010;1740;2016-03-08;Relação Relação SEÇÃO 1 - DESPACHOS - 38/2016 - Superintendência / MT - Despachos do Superintendente;Determina cumprimento de exigência- RAL RETIFICADOR/Prazo 30 dias 999.001/2010-MINERADORA EXEMPLO LTDA-OF. N°1/2016-Sup
999.002/2019;323;2019-09-23;;

ProcessoPessoa.txt
DSProcesso;IDPessoa;IDTipoRelacao;IDTipoResponsabilidadeTecnica;IDTipoRepresentacaoLegal;DTPrazoArrendamento;DTInicioVigencia;DTFimVigencia
999.001/2010;99000001;1;0;;;2010-05-10;
999.001/2010;99000002;2;0;;2030-12-31;2021-01-15;
999.001/2010;99000003;9;0;;;2010-05-10;
999.002/2019;99000002;1;0;;;2019-02-01;

Pessoa.txt
IDPessoa;NRCPFCNPJ;TPPessoa;NMPessoa
99000001;12345678000199;J;MINERADORA EXEMPLO LTDA
99000002;***456789**;F;FULANO DE TAL
99000003;***987654**;F;BELTRANO GEOLOGO

ProcessoSubstancia.txt
DSProcesso;IDSubstancia;IDTipoUsoSubstancia;IDMotivoEncerramentoSubstancia;DTInicioVigencia;DTFimVigencia
999.001/2010;200200;1;;2010-05-10;
999.002/2019;706100;9;;2019-02-01;

ProcessoMunicipio.txt
DSProcesso;IDMunicipio
999.001/2010;3106200

Evento.txt / SituacaoDocumentoLegal.txt / TipoRelacao.txt / Substancia.txt (linhas reais de domínio)
IDEvento;DSEvento
136;REQ PESQ/DOCUMENTO DIVERSO PROTOC
323;AUT PESQ/ALVARÁ DE PESQUISA 03 ANOS PUBL
700;REQ LICEN/REQUERIMENTO LICENCIAMENTO PROTOC
1740;PLG/RAL RETIFICADOR EXIGÊNCIA DE APRESENTAÇÃO PUBL
IDSituacaoDocumentoLegal;DSSituacaoDocumentoLegal
1;Outorgado
IDTipoRelacao;DSTipoRelacao
1;Titular\Requerente
2;Arrendatário
IDSubstancia;NMSubstancia
200200;AREIA
706100;GRANITO
IDMunicipio;NMMunicipio;SGUF
3106200;BELO HORIZONTE;MG
```

---

## 3. Verificações do spec §7

### (a) Datas dos títulos e "Indeterminado"

- Publicação: `ProcessoTitulo.DTPublicacao` — sempre preenchida, `aaaa-mm-dd`, de 1934-05-29 a 2026-12-11.
- Vencimento: `ProcessoTitulo.DTVencimento` — `aaaa-mm-dd` (502.982) ou vazio (179.335), de 1942-09-27 a
  2100-12-31. **A data de vencimento existe.**
- **"Indeterminado" não aparece em lugar nenhum** de `ProcessoTitulo` (0 ocorrências de `indetermin`
  em qualquer coluna) nem nas tabelas de domínio. Vencimento indeterminado aparece como **campo vazio**:
  todas as 22.029 Portarias de Lavra (Concessão de Lavra) e os Manifestos de Mina têm `DTVencimento` vazio.
  Também não há data-sentinela: só 4 vencimentos depois de 2075 (2089 ×2, 2093, 2100); os dois ≥ 2090
  são Licenciamento `Prorrogado`. A regra de `Válido` para "Indeterminado" fica só como proteção (texto nunca visto).
- Títulos por processo: 1 (425.167 processos), 2 (85.787), 3 (16.856), até dezenas.

### (b) Publicação no D.O.U.

- `ProcessoEvento.DSPublicacaoDOU`: texto do despacho publicado no D.O.U. (ex.: `Determina cumprimento de
  exigência...`, `O DIRETOR-GERAL...`, `Outorga o...`). Preenchido em 1.289.010 linhas, **só a partir de
  2008** (0 linhas em 2000–2007). `OBEvento` dessas linhas costuma começar com `Relação ... SEÇÃO 1 - DESPACHOS`.
- `Evento.DSEvento`: o sufixo/palavra **`PUBL`** marca evento de publicação (1.773 dos 2.930 eventos).
  Ex.: `AUT PESQ/ALVARÁ DE PESQUISA 03 ANOS PUBL`, `REQ LICEN/EXIGÊNCIA PUBL - PRAZO 30 DIAS`.
  Não casam (de propósito) os eventos `... APÓS A PUBLICAÇÃO:`, `... PUBLICADO EM:` (10 eventos), que
  não são publicações.
- **Regra (`DOU_REGRA`), confirmada pelo usuário em 13/12/2026:** um evento é publicação no D.O.U. quando
  `DSPublicacaoDOU` não está vazio **ou** `Evento.DSEvento` casa com a regex `\bPUBL\b`.
  A data da publicação é `ProcessoEvento.DTEvento` (no SIGMINE: `... PUBL EM 31/07/2025`).

| `\bPUBL\b` em DSEvento | DSPublicacaoDOU preenchido | Linhas (todos os processos) |
|---|---|---|
| sim | sim | 1.288.737 |
| sim | não | 2.158.230 (inclui tudo antes de 2008) |
| não | sim | 273 (ex.: `LICEN/INTERDIÇÃO DA LAVRA APLICADA`, `CONC LAV/IMISSÃO DE POSSE REALIZADA`) |
| não | não | 6.221.270 |

  Processos com `BTAtivo='S'`: 1.103.807 eventos de publicação, em 232.847 dos 261.861 processos com evento.
- `DTEvento` sempre `aaaa-mm-dd`; 7 linhas com data futura (2027, 2028, 2031) — erro da fonte.

### (c) Formato do número do processo

- SCM: `DSProcesso` = `999.999/9999` em 100% das linhas de todas as tabelas `Processo*`
  (ex.: `831.204/2019`, `000.002/1959`). Bate sempre com `lpad(NRProcesso,6,'0')/NRAnoProcesso`.
- SIGMINE: `DSProcesso` no mesmo formato (100%) e `PROCESSO` = número sem ponto e sem zeros à esquerda
  (`1341/1935`), também 100%.
- Canônico do app: `normalizar_processo("001.341/1935") == "1341/1935"`, igual ao `PROCESSO` do SIGMINE
  em todas as 271.959 linhas; aplicado aos 974.479 `DSProcesso` do SCM continua único.

### (d) Situação do título, TipoRelacao e CPF/CNPJ

**SituacaoDocumentoLegal** — cada linha de `ProcessoTitulo` é um ato publicado; a situação diz que ato é.
Uma prorrogação, renovação ou prorrogação Covid é uma nova linha com o vencimento novo (ex.: alvará
`Outorgado` vence 2022-09-23; linha seguinte `VENCIMENTO ALVARÁ ALTERADO RESOLUÇÃO 76/2021 - COVID`,
`Prorrogado - Covid 19`, vence 2023-10-01). Atos negativos (caducidade, nulidade) também são linhas novas
(`CADU CONCESSÃO CADUCADA/DECAÍDA/REVOGADA`, `ANUL ALVARÁ DE PESQUISA DECLARADO NULO`).

Classificação **confirmada pelo usuário em 13/12/2026**:

| ID | Situação (texto exato) | Títulos | de proc. ativos | com venc. | venc. ≥ hoje | Classificação |
|---|---|---|---|---|---|---|
| 1 | `Outorgado` | 388.489 | 188.850 | 373.943 | 32.266 | em vigor |
| 99 | `Concedido (anterior à carga)` | 172.246 | 18.035 | 24.150 | 45 | em vigor |
| 3 | `Prorrogado` | 59.251 | 42.091 | 58.585 | 9.818 | em vigor |
| 11 | `Prorrogado - Covid 19` | 37.520 | 35.306 | 37.518 | 11 | em vigor |
| 2 | `Renovado` | 17.604 | 5.855 | 7.879 | 471 | em vigor |
| 4 | `Retificado` | 4.825 | 2.070 | 392 | 59 | em vigor |
| 6 | `Caduco/decaído/revogado` | 1.752 | 253 | 16 | 0 | fora de vigor |
| 7 | `Cancelado` | 426 | 414 | 423 | 4 | fora de vigor |
| 5 | `Nulo` | 195 | 44 | 73 | 0 | fora de vigor |
| 9 | `Suspenso` | 3 | 3 | 0 | 0 | fora de vigor |
| 10 | `Suspensão encerrada` | 3 | 3 | 0 | 0 | fora de vigor (na dúvida) |
| 12 | `Reconstituído` | 2 | 2 | 2 | 1 | fora de vigor (na dúvida) |
| 8 | `Cassado` | 1 | 1 | 1 | 0 | fora de vigor |

**TipoRelacao** (`ProcessoPessoa.IDTipoRelacao` → `TipoRelacao.DSTipoRelacao`):

| ID | Descrição (texto exato) | Linhas | sem `DTFimVigencia` | Papel no app |
|---|---|---|---|---|
| 1 | `Titular\Requerente` (barra invertida literal) | 1.033.659 | 954.597 | **titular** |
| 2 | `Arrendatário` | 1.932 | 1.094 | **arrendatário** |
| 3 | `Responsável Técnico Memorial Descritivo` | 520.307 | 520.171 | — |
| 9 | `Responsável Técnico` | 391.208 | 390.901 | — |
| 4 | `Representante Legal` | 353.498 | 353.366 | — |
| 11 | `Primeiro Adquirente` | 404 | 326 | — |
| 10 | `Cessionário` | 104 | 104 | — |

IDs 5–8, 12, 13 existem no domínio mas não são usados. Vigência: `DTFimVigencia` vazio (ou futuro: 2
titulares e 56 arrendatários) = vigente. Processos ativos com titular vigente: 250.841 com 1, 13 com 2.
11.021 ativos não têm titular vigente; 10.955 deles estão em Disponibilidade (sem nenhuma pessoa).
Datas de `ProcessoPessoa` em `aaaa-mm-dd`.

**CPF/CNPJ** (`Pessoa.NRCPFCNPJ`, sempre preenchido):
- `TPPessoa='J'` (121.587): CNPJ completo, 14 dígitos sem pontuação (ex. inventado `12345678000199`).
- `TPPessoa='F'` (290.336): **CPF mascarado pela própria ANM**, 11 caracteres no formato `***999999**`
  (3 asteriscos, 6 dígitos do meio, 2 asteriscos). O CPF completo não vem nos dados abertos.

---

## 4. Outros domínios (valores com contagem)

**FaseProcesso** (`Processo.IDFaseProcesso`; total / `BTAtivo='S'`): 2 Autorização de Pesquisa
300.628 / 115.520; 1 Requerimento de Pesquisa 237.472 / 20.560; 8 Disponibilidade 212.956 / 14.522;
5 Requerimento de Lavra Garimpeira 67.948 / 19.437; 7 Licenciamento 53.249 / 21.799; 3 Requerimento de
Lavra 23.364 / 21.879; 13 Requerimento de Licenciamento 19.474 / 9.175; 4 Concessão de Lavra 19.160 /
16.300; 15 Apto para Disponibilidade 8.541 / 8.477; 98 (vazio) 6.552 / 0; 6 Lavra Garimpeira 6.206 /
3.262; 99 (vazio) 5.023 / 25; 12 Registro de Extração 4.827 / 4.025; 14 Direito de Requerer a Lavra
4.700 / 4.425; 11 Requerimento de Registro de Extração 3.873 / 2.444; 9 Manifesto de Mina 339 / 0;
97 (vazio) 125 / 0; 0 Reconhecimento Geológico 42 / 25. (ID 10 Manifesto de Jazida não é usado.)

**TipoUsoSubstancia** (`ProcessoSubstancia.IDTipoUsoSubstancia`): 99 Demais substâncias 483.760;
21 Industrial 315.374; 1 Construção civil 166.704; 7 Revestimento 63.296; 9 Brita 29.459; 13 Cerâmica
vermelha 24.510; 22 Gema 15.236; 10 Fertilizantes 14.064; 20 Engarrafamento 11.900; 5 Fabricação de
cimento 10.615; 4 Corretivo de solo 7.011; 8 Metalurgia 6.750; 6 Fabricação de cal 5.094; 14 Pedra de
talhe 4.204; 16 Pedra de coleção 4.167; 3 Ourivesaria 3.345; 18 Energético 2.741; 24 Insumo agrícola
2.624; 15 `Artesanato  mineral` (dois espaços) 2.394; 19 Balneoterapia 941; 17 Pedra decorativa 590;
23 Abrasivo 124; 11 Pigmento 67; 2 Fabricação de ligas 61; 12 Fabricação de vidro 26; 9999 Não informado 10.

**TipoDocumentoLegal** (títulos / com vencimento): 1 Alvará de Pesquisa 506.936 / 399.551; 3 Registro
de Licença 76.792 / 63.078; 99 `***` 56.921 / 23.568; 4 Portaria de Lavra 22.029 / 0; 2 Permissão de
Lavra Garimpeira 10.423 / 8.787; 11 Registro de Extração 8.014 / 7.993; 6 Manifesto de Mina 771 / 0;
7 Registro de Grupamento Mineiro 355 / 5; 5 Manifesto de Jazida 62 / 0; 8 Permissão de Reconhecimento
Geológico 12 / 0; 9 Decreto de Consórcio de Mineração 1 / 0; 10 Englobamento 1 / 0.

**ProcessoSubstancia:** `DTFimVigencia` preenchido em 13.994 linhas (substância encerrada);
`IDMotivoEncerramentoSubstancia` em 183.910. Datas `aaaa-mm-dd`.

---

## 5. Substâncias para os grupos (spec §3a)

`Substancia.NMSubstancia` tem **nomes repetidos com IDs diferentes** (ex.: `BASALTO` 701902 e 200400;
`QUARTZITO` 711700 e 200800; `CALCÁRIO DOLOMÍTICO`, `DOLOMITO`, `ARDÓSIA`, `PEDRA SABÃO`,
`CRISTAL DE ROCHA`). Os grupos devem casar por **nome**, não por ID.
Contagem: processos ativos com a substância vigente (SCM) / processos no SIGMINE com `SUBS` igual.

- **Areia:** AREIA 55.727 / 50.279; AREIA DE FUNDIÇÃO 224 / 179; AREIA QUARTZOSA 121 / 112;
  AREIA INDUSTRIAL 71 / 55; AREIA P/ VIDRO 58 / 45; AREIA COMUM 14 / 14; AREIA ALUVIONAR 7 / 7;
  AREIA LAVADA 3 / 3; AREIA IN NATURA 2 / 2; AREIA FLUVIAL 2 / 2. Sem processo ativo: AREIA P/ FILTROS,
  AREIA P/ JATEAMENTO, AREIA P/ PERFURAÇÃO, AREIA DE BARRANCO, AREIA SILICOSA, AREIA FINA.
  **AREIA MONAZÍTICA excluída do grupo** (decisão do coordenador: é areia mineral de terras raras, não
  material de construção).
- **Brita** (rochas usadas para brita): GRANITO 24.349 / 17.717; BASALTO 6.966+320 / 4.292;
  GNAISSE 3.826 / 2.561; DIABÁSIO 975 / 812; MIGMATITO 283 / 182; GABRO 202 / 132; CHARNOQUITO 167 / 142;
  DIORITO 117 / 106; GRANODIORITO 109 / 57; GRANITO P/ BRITA 70 / 64; BASALTO P/ BRITA 53 / 46;
  DIABÁSIO P/ BRITA 27 / 23; ANFIBOLITO 16 / 13; ANDESITO 15 / 10; TONALITO 17 / 11; MONZONITO 13 / 10;
  GNAISSE P/ BRITA 13 / 11; BRITA DE GRANITO 6 / 5; CALCÁRIO P/ BRITA 3 / 1; MIGMATITO P/ BRITA 3 / 3;
  DIORITO P/ BRITA 1 / 1. Nomes do grupo sem contagem nesta revisão: GRANODIORITO P/ BRITA,
  MONZONITO P/ BRITA, SIENITO P/ BRITA (existem em `Substancia.txt`). **Incluídos por decisão do usuário
  (13/12/2026)**, apesar de terem outros usos: QUARTZITO 10.211+199 / 6.999; CALCÁRIO 12.724 / 6.745;
  SIENITO 501 / 406. **GRANITO GNÁISSICO 2 / 2 incluído** por decisão do usuário (revisão posterior).
  Fora do grupo, por decisão do usuário: ANFIBOLITO, ANDESITO, TONALITO e MONZONITO (sem "P/ BRITA").
- **Cascalho/Saibro:** CASCALHO 19.496 / 8.908; SAIBRO 11.127 / 8.473; LATERITA 396 / 107; SEIXOS 96 / 46;
  SEIXOS ROLADOS 42 / 31; PEDREGULHO 6 / 1; CASCALHO SILICOSO 1 / 1. Fora do grupo (minério):
  CASCALHO DIAMANTÍFERO, CASCALHO AURÍFERO, CASCALHO ESTANÍFERO, LATERITA NIQUELÍFERA/FERRUGINOSA/ALUMINOSA.

---

## 6. Pontos de atenção para a carga e o selo

1. **Ato negativo posterior.** Caducidade/nulidade vêm como título novo, não mudam a situação do título
   antigo. Ex.: processo com `CLAV CONCESSÃO DE LAVRA` (`Concedido (anterior à carga)`) e depois
   `CADU CONCESSÃO CADUCADA/DECAÍDA/REVOGADA` (`Caduco/decaído/revogado`). Só contando títulos em vigor, o
   selo usaria a concessão. Em 13/12/2026: 201 processos ativos têm como título mais recente um ato fora de
   vigor; em 1 deles há título em vigor anterior com vencimento ≥ hoje (daria `Válido` indevido).
   **Regra confirmada pelo usuário (13/12/2026), a implementar na Tarefa 2:** se o ato mais recente do
   processo (por `DTPublicacao`) está fora de vigor, o processo não tem título em vigor.
2. **Títulos em vigor sem vencimento que não são lavra.** Simulação com a classificação confirmada (título
   em vigor mais recente por `DTPublicacao`, processos ativos): Alvará de Pesquisa `Concedido (anterior à
   carga)` sem vencimento → `Sem vencimento` em 2.802 processos; `***`/`Renovado` sem vencimento em 443.
   Portarias de Lavra sem vencimento (10.946 + 3.373 + 1.143) são o caso esperado de `Sem vencimento`.
   71.534 processos ativos ficam `Sem título`.
3. Empates de `DTPublicacao` entre títulos do mesmo processo são possíveis; definir desempate na Tarefa 2.
4. SIGMINE: unir polígonos por `DSProcesso`, `make_valid` nas 499 inválidas, descartar Z.
5. `DSPublicacaoDOU` só existe a partir de 2008; antes disso a publicação depende só de `\bPUBL\b`.

---

## 7. Carga real (Tarefa 4, 13/12/2026)

`construir_base(BRASIL.zip, microdados-scm.zip, teste.duckdb, hoje=13/12/2026)` com os zips acima,
num PC Windows 11 de 14 GB:

- **Tempo:** 93 s (duas execuções). **Pico de memória do processo:** 1,9 GiB (working set; 2,1 GiB de commit).
  Espaço temporário ao lado do destino durante a carga: algumas centenas de MB (CSV UTF-8 filtrados).
- **Processos:** 262.666 (= processos distintos do SIGMINE). Arquivo final: 403 MB.
- **Avisos:** só `41 processo(s) do SIGMINE sem dados no Cadastro Mineiro (SCM): selo Sem título`.
  Nenhuma situação de título desconhecida, nenhuma data ilegível.
- **Selos:** Vencido 126.964 (48,3%); Sem título 71.328 (27,2%); Válido 42.160 (16,1%);
  Sem vencimento 22.214 (8,5%). Nenhum `Válido` com vencimento < hoje (o menor é 13/12/2026).
  - Concessão de Lavra (15.609): Sem vencimento 15.376, Sem título 209, Vencido 24.
  - Licenciamento (21.883): Vencido 9.875, Válido 8.650, Sem vencimento 3.214, Sem título 144.
  - Requerimento de Lavra (21.883): Vencido 16.486 (o título é o alvará de pesquisa já vencido),
    Sem título 3.228, Sem vencimento 2.153, Válido 16.
- **Tabelas:** titulos 294.384; eventos 3.873.749 (1.110.371 de D.O.U.); proc_substancias 362.608;
  proc_pessoas 635.211 (só relações vigentes); proc_municipios 318.862.
- **Correção 1 (vigência com início):** vigente = `DTInicioVigencia` vazio ou ≤ hoje **e** `DTFimVigencia`
  vazio ou ≥ hoje. Na base real isso tirou 2 relações ainda não iniciadas (ex.: 846412/2023, 833209/2007
  ficam com 1 titular); nenhuma substância tem início futuro. Nova execução: 90 s, mesmos selos.
- **Titular do SIGMINE para processo fora do SCM:** os 41 processos têm `NOME = DADO NÃO CADASTRADO`
  (38 também com `FASE` sem dado, 3 em DISPONIBILIDADE), então continuam sem titular.
- **Conferências:** geometrias 258.678 Polygon + 3.988 MultiPolygon, nenhuma inválida, nenhuma vazia;
  `area_ha` (soma dos polígonos) bate com `Processo.QTAreaHA` em 262.623 de 262.625 processos;
  11 processos com 2 titulares vigentes (13 antes da correção do início de vigência); 987 com arrendatário; 10.392 sem titular vigente; 10.393 sem UF;
  56 sem fase (FASE `DADO NÃO CADASTRADO` e fase sem descrição no SCM); maior `dou_data` 11/12/2026
  (2 eventos com data futura ignorados); 319 nomes de substância fora dos grupos padrão.
