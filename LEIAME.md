# Prospecção ANM

Aplicativo local para pesquisar processos minerários da ANM, com selo de validade, mapa com o raio da obra,
buscas salvas que mostram o que mudou e exportação para Excel e KMZ. Ele roda só neste PC e abre no navegador.

## Instalar (uma vez em cada PC)

1. Instale o Python 3.12. No PowerShell: `winget install Python.Python.3.12`
2. Dê dois cliques em `Instalar.bat`. Ele cria o ambiente Python em `C:\ProspeccaoANM\venv`, instala as
   dependências nas versões testadas (arquivo `constraints.txt`), o que leva alguns minutos e precisa de
   internet, e agenda a atualização diária da base às 07:00 (tarefa `ProspeccaoANM-Atualizar` do Agendador de
   Tarefas do Windows). Se o agendamento falhar, o `Instalar.bat` só avisa; dá para agendar depois pelo app.

## Abrir o app

- Dê dois cliques em `Iniciar.bat`. O navegador abre em `http://127.0.0.1:8765/`.
- Deixe a janela preta aberta enquanto usa o app. Fechar essa janela fecha o app.
- Se o app já estiver aberto, o `Iniciar.bat` só abre o navegador de novo.
- Na primeira vez, o app baixa a base da ANM, cerca de 300 MB, e isso leva alguns minutos.

## Atualização da base

- O `Instalar.bat` cria a tarefa `ProspeccaoANM-Atualizar` no Agendador de Tarefas do Windows, que atualiza a
  base todo dia às 07:00. Para mudar o horário, na tela **⚙ Configurações** escolha outro e clique em
  **Salvar horário** (isso também recria a tarefa, se ela tiver sido apagada).
- Se a tarefa não existir, o app não mostra a "próxima" atualização e avisa numa faixa amarela como criá-la.
- Se o PC estiver desligado no horário, a tarefa roda assim que ele for ligado, inclusive na bateria.
- O app aberto também confere a base ao abrir e de hora em hora: se a última atualização boa tiver mais de
  24 horas, ele atualiza sozinho. Com a base mais velha que 30 horas, uma faixa amarela avisa.
- O botão **Atualizar agora**, na mesma tela, baixa a base na hora. Os downloads têm um prazo total de
  60 minutos; passou disso, a atualização falha e a base anterior continua valendo.
- Uma página deixada aberta de um dia para o outro refaz a pesquisa na virada do dia (os selos de validade
  dependem da data).
- Também dá para atualizar pelo PowerShell, na pasta do projeto:
  `C:\ProspeccaoANM\venv\Scripts\python.exe -m prospec.atualizar`
- Se a atualização falhar (sem internet, arquivo da ANM com problema), o app continua usando a base anterior e
  mostra uma faixa vermelha com o erro e a data da última base boa.
- A faixa amarela também avisa quando a ANM usa uma situação de título que o app não conhece (com o número de
  processos afetados, que aparecem como "Sem título" quando ela é a do título mais recente) e quando a base foi
  atualizada mas o recálculo das buscas salvas falhou. Os demais avisos ficam em **⚙ Configurações**,
  separados por assunto.
- Para instalar sem criar a tarefa (por exemplo, num PC de testes), defina `PROSPEC_SEM_TAREFA=1` antes de
  rodar o `Instalar.bat`. Para criar a tarefa depois pelo PowerShell, na pasta do projeto:
  `C:\ProspeccaoANM\venv\Scripts\python.exe -m prospec.agendador`

## Onde ficam os dados

Tudo fica em `C:\ProspeccaoANM\dados`, fora do OneDrive:

| Arquivo | O que é |
|---|---|
| `anm.duckdb` | base da ANM montada na última atualização (cerca de 400 MB) |
| `app.sqlite` | suas buscas salvas, o histórico de 90 dias delas e os grupos de substâncias |
| `config.json` | horário da atualização e porta do app (`porta`, padrão 8765) |
| `status.json` e `atualizar.log` | resultado e registro das atualizações |

Para usar outras pastas, defina as variáveis de ambiente `PROSPEC_DATA_DIR` (dados) e `PROSPEC_VENV`
(ambiente Python) antes de rodar os `.bat`.

## Copiar para outro PC

1. Copie a pasta do projeto (esta pasta) para o outro PC.
2. Lá, instale o Python 3.12 e rode o `Instalar.bat`.
3. Para levar as buscas salvas e os grupos, copie o arquivo `C:\ProspeccaoANM\dados\app.sqlite` para a mesma
   pasta no outro PC. A base da ANM não precisa ir junto, porque o app baixa uma nova.
4. O `Instalar.bat` já cria a tarefa diária nesse PC (às 07:00, ou no horário do `config.json` se ele foi
   copiado). Para outro horário, use **⚙ Configurações** > **Salvar horário**.

Se mudar a pasta do projeto de lugar no mesmo PC, rode o `Instalar.bat` de novo (ele recria a tarefa), porque
o ambiente Python e a tarefa diária guardam o caminho da pasta.
