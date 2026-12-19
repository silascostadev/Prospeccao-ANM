# Ordem das colunas arrastável (design curto)

## Intenção
Na tabela da aba Pesquisa, mudar uma coluna de lugar arrastando o cabeçalho, como no Excel. A ideia é
deixar lado a lado as colunas mais usadas na prospecção. A ordem fica guardada e a planilha exportada
sai na mesma ordem da tela.

## Objetivos
- Segurar e arrastar um cabeçalho muda a coluna de posição. Uma linha vertical mostra onde ela vai cair.
- Um clique simples no cabeçalho continua ordenando as linhas, como hoje.
- A caixa de seleção (à esquerda) e o botão KMZ (à direita) ficam fixos nas pontas.
- A ordem continua ao fechar e abrir o programa, ao trocar de navegador ou de porta e, no futuro, no
  executável.
- A exportação Excel segue a ordem da tela.
- Há um jeito de voltar à ordem original.

## Fora do escopo
- Esconder colunas ou mudar a largura delas.
- Ordem diferente para cada busca salva (a ordem é uma só para o programa todo).
- KMZ e mapa, que não têm colunas.

## Abordagens
- **A) Ordem no `config.json` (escolhida pelo usuário).** Sobrevive à troca de porta e de navegador e
  ao futuro executável. Mexe no servidor e na tela.
- B) Ordem na memória do navegador (localStorage). Mais simples, mas a ordem se perde ao trocar a porta
  (o endereço muda), ao limpar os dados do navegador ou ao virar executável.

## Como fica
- **Identificação das colunas:** a chave de ordenação que cada coluna já tem (`processo`, `fase`,
  `selo`, `vencimento`, `dou_data`, `substancias`, `usos`, `area_ha`, `titular`, `titular_doc`,
  `arrendatario`, `municipios`, `uf`, `distancia_km`).
- **Gravação:** um novo campo `colunas` (lista de chaves) em `Config` e no `config.json`. Hoje
  `save_config` grava só o horário e a porta; ele passa a gravar também `colunas`, para que salvar o
  horário não apague a ordem. Rotas próprias: `GET /api/colunas` e `PUT /api/colunas`. A rota
  `PUT /api/config` não serve, porque ela reagenda a tarefa do Windows.
- **Ordem que chega incompleta ou estranha:** chaves desconhecidas e repetidas são descartadas. Chaves
  que faltam entram na posição em que estão na ordem padrão, para que uma coluna nova não suma nem vá
  parar no fim. Uma lista vazia ou ausente vale a ordem padrão. A mesma regra vale no servidor (ao ler,
  ao gravar e ao exportar) e na tela.
- **Distância da obra:** tem posição na ordem mesmo quando não há obra; nesse caso fica só escondida,
  como hoje.
- **Arrastar:** usa o recurso nativo do navegador (`draggable` no `<th>`). Ao soltar, a tela redesenha
  na hora e grava em segundo plano. Se a gravação falhar, aparece um aviso e a ordem fica só até
  recarregar a página.
- **Voltar ao padrão:** um link discreto "Ordem original das colunas" perto da tabela. Ele só aparece
  quando a ordem é diferente da padrão.
- **Excel:** `ExportarIn` ganha `colunas: list[str] | None`. A tela manda a ordem atual; `gerar_excel`
  monta cabeçalho, larguras, formatos e valores nessa ordem. Sem `colunas`, sai a ordem padrão.

## Fica a critério de quem constrói
O visual da linha de inserção e do cabeçalho durante o arrasto (seguindo o `style.css`), o texto do
aviso de falha e os nomes internos das funções.
