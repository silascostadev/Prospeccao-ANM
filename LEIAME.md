# Prospecção ANM

Aplicativo local para pesquisar processos minerários da ANM, com selo de validade, mapa com o raio da obra,
buscas salvas que mostram o que mudou e exportação para Excel e KMZ. Ele roda só neste PC e abre no navegador.

## Instalar (uma vez em cada PC)

1. Instale o Python 3.12. No PowerShell: `winget install Python.Python.3.12`
2. Dê dois cliques em `Instalar.bat`. Ele cria o ambiente Python em `C:\ProspeccaoANM\venv` e instala as
   dependências, o que leva alguns minutos e precisa de internet.

## Abrir o app

- Dê dois cliques em `Iniciar.bat`. O navegador abre em `http://127.0.0.1:8765/`.
- Deixe a janela preta aberta enquanto usa o app. Fechar essa janela fecha o app.
- Se o app já estiver aberto, o `Iniciar.bat` só abre o navegador de novo.
- Na primeira vez, o app baixa a base da ANM, cerca de 300 MB, e isso leva alguns minutos.

## Atualização da base

- Na tela **⚙ Configurações**, escolha o horário da atualização diária (padrão 07:00) e clique em
  **Salvar horário**. Isso cria a tarefa `ProspeccaoANM-Atualizar` no Agendador de Tarefas do Windows.
  Faça isso uma vez em cada PC, porque a tarefa só existe depois de salvar.
- Se o PC estiver desligado no horário, o app atualiza ao abrir, quando a base tiver mais de 24 horas.
- O botão **Atualizar agora**, na mesma tela, baixa a base na hora.
- Também dá para atualizar pelo PowerShell, na pasta do projeto:
  `C:\ProspeccaoANM\venv\Scripts\python.exe -m prospec.atualizar`
- Se a atualização falhar (sem internet, arquivo da ANM com problema), o app continua usando a base anterior e
  mostra uma faixa vermelha com o erro e a data da última base boa.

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
4. Abra o `Iniciar.bat` e, em **⚙ Configurações**, salve o horário para criar a tarefa diária nesse PC.

Se mudar a pasta do projeto de lugar no mesmo PC, rode o `Instalar.bat` de novo e salve o horário outra vez,
porque o ambiente Python e a tarefa diária guardam o caminho da pasta.
