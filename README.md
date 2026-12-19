# Prospecção ANM

Aplicativo web local para encontrar fornecedores de areia, brita e cascalho perto de uma obra, a partir dos
[dados abertos da ANM](https://dadosabertos.anm.gov.br/) (Agência Nacional de Mineração).

![Tela de pesquisa com filtros e resultados](docs/tela-pesquisa.png)

<sub>Captura com dados fictícios. Projeto independente, sem vínculo com a ANM.</sub>

## O problema

A consulta oficial de processos permite escolher só uma fase por vez, não mostra de forma direta se o título
está válido ou vencido e não exporta o resultado. Este app junta a base completa em um painel com filtros
combináveis.

## O que ele faz

- Filtros combinados por fase, validade, substância, tipo de uso, UF, município, área e titular.
- Selo de validade calculado a partir dos títulos de cada processo. Na dúvida, nunca mostra "Válido".
- Mapa com raio de até 150 km a partir da obra e distância até a borda de cada área.
- Buscas salvas que mostram o que mudou desde a última atualização.
- Exportação para Excel e para KMZ (Google Earth).
- Atualização diária automática pelo Agendador de Tarefas do Windows.

## Tecnologias

| Parte | Ferramentas |
|---|---|
| API | Python 3.12, FastAPI, Uvicorn |
| Dados | DuckDB (base da ANM), SQLite (buscas salvas) |
| Geoprocessamento | GeoPandas, pyogrio, Shapely, pyproj |
| Interface | HTML, CSS e JavaScript (módulos ES, sem etapa de build), Leaflet |
| Exportação | openpyxl, simplekml |
| Testes | pytest |

## Desafios técnicos

- **Dados de origem irregulares:** arquivos em Windows-1252 com bytes inválidos, geometrias inválidas e
  processos com vários polígonos. O que foi verificado está em [docs/dados-anm.md](docs/dados-anm.md).
- **Volume:** cerca de 270 mil polígonos e 300 MB de download por atualização.
- **Atualização segura:** a base nova só substitui a anterior depois de montada e conferida. Se algo falhar,
  o app continua com a última base boa e avisa na tela.

## Como rodar (Windows)

Requer Python 3.12.

1. Execute `Instalar.bat`. Ele cria o ambiente, instala as dependências e agenda a atualização diária.
2. Execute `Iniciar.bat`. O app abre em `http://127.0.0.1:8765/`.

Na primeira execução ele baixa a base da ANM, o que leva alguns minutos. O manual completo está em
[LEIAME.md](LEIAME.md).

## Testes

```powershell
C:\ProspeccaoANM\venv\Scripts\python.exe -m pytest
```

Os testes usam arquivos fictícios no mesmo formato dos da ANM e não precisam baixar a base.

## Documentação

- [Design do app](docs/design.md): objetivos, regra de validade e alternativas consideradas.
- [Ordem das colunas](docs/design-ordem-colunas.md)
- [Dados reais da ANM](docs/dados-anm.md)

## Licença

[MIT](LICENSE)
