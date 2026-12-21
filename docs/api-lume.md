# JohnFLIX Lume

## Contrato da experiência

As rotas usam a autenticação JWT existente. A visibilidade segue o modo da sessão, inclusive em temporadas e episódios. O cliente envia `hidden` nas consultas e no corpo das alterações de preferências. A troca de modo continua restrita ao superusuário. Nenhuma das rotas abaixo exige um modelo generativo.

| Requisição | Resultado |
| --- | --- |
| `GET /home/feed/` | Destaque, recomendações, retomada de filmes e episódios, listas, cobertura e faixas editoriais. A interface intercala esses dados com os das bibliotecas. |
| `GET /discovery/libraries/` | Retorna `libraries` com nome, hash, capa, contagem e até sete títulos por biblioteca. Com `?library=<hash>`, retorna até 18 títulos da biblioteca escolhida. A prévia usa o primeiro episódio reproduzível visível. |
| `GET /contents/<hash>/media/all/` | Lista paginada com ordenação, duração total visível, número de temporadas e episódio para prévia. A contagem e a duração usam consultas em lote. |
| `GET /movies/?search=...&ordering=relevance` | Prioriza título exato, início de título, trecho do título e, por fim, sinopse. Aceita `genre`, `tag` e paginação. Os demais critérios de ordenação continuam disponíveis. |
| `GET /discovery/network/?hash=<hash>` | Centro e até oito vizinhos, cada um com `affinity` e `connections`. O hash pode identificar filme, série ou episódio. Para episódios, o centro é a série. Sem hash, a seleção começa por um filme com muitas avaliações. |
| `GET /screening/<hash>/` | Ficha de filme ou episódio, mídia, metadados, progresso, marcador, favorito, voto e URL opcional da folha de miniaturas. A consulta não contabiliza uma reprodução. |
| `POST /screening/<hash>/` | Atualização parcial de `favorite` (booleano) e/ou `rating` (-1, 0 ou 1). Uma preferência por conta e título. Zero desfaz o voto. |
| `GET /favorites/?page=1` | Favoritos do usuário ordenados pela última alteração, com 24 itens por página. |
| `GET /watchlist/?type=episode` | Filtra a lista por `movie`, `media` ou `episode`. Omitir o filtro preserva a seleção completa. |

O modo Explorar usa uma projeção em perspectiva. O servidor cruza gêneros, pessoas ou tags, época, idioma, biblioteca e preferências de filmes. A pontuação é uma ordem de afinidade, sem interpretação probabilística. Cópias do mesmo título, tipo e ano ocupam uma posição na rede. As versões continuam no catálogo. O modo Cartas segue disponível em `/explore?view=deck`.

A recomendação personalizada recebe os votos sobre filmes e as afinidades de gênero e tags das séries avaliadas por episódio. O peso por série tem um limite para que uma maratona não domine o perfil. Favoritos, lista e playlists são independentes. A playlist de um episódio recebe a série, de acordo com o contrato existente.

## Outras rotas da refatoração

- `GET /discovery/session/` seleciona títulos com filtros como tempo, idioma e histórico. `POST /discovery/save-selection/` salva a seleção na lista.
- `GET /studio/` e `GET /studio/movies/<hash>/` atendem o painel administrativo. `POST /studio/movies/<hash>/` edita ou restaura metadados por versão. `POST /studio/movies/<hash>/preview/` consulta enriquecimento opcional quando configurado. Títulos privados ficam fora da consulta externa.
- As rotas de legendas de filmes e episódios permitem aproveitar faixas existentes. Os parâmetros de ambiente `AI_SUBTITLE_GENERATION_ENABLED` e `AI_SUBTITLE_MAX_MINUTES` controlam a geração externa.

## Migração e operação

Aplicar as migrações do Django no backend antes de servir o novo cliente. Conferir o plano e manter o backup habitual do banco antes de uma atualização em produção.

```sh
python manage.py migrate --plan
python manage.py migrate
```

A migração `0022_screening` acrescenta campos opcionais a filmes e episódios e cria a tabela de preferências. Não altera os caminhos das mídias nem exige reimportar títulos. Reverter a migração removeria as preferências gravadas. Para um retorno temporário à interface anterior, mantenha o esquema aditivo.

A prévia das vitrines e da ficha começa silenciosa, com até 12 segundos em torno de dois terços da duração. Os cartões são sempre silenciosos. A reprodução automática respeita redução de movimento e economia de dados quando o navegador informa essas preferências. A fila automática e o retorno do modo flutuante preservam a reprodução em andamento.

O importador usa FFmpeg e Pillow para montar um JPEG de 1040 × 468 pixels. As 20 células de 208 × 117 pixels aparecem em ordem temporal em cinco colunas e quatro linhas. Cada amostra fica no centro do respectivo intervalo. O player carrega o JPEG uma única vez e escolhe a célula localmente. A hora sob o cursor continua exata. A imagem é uma aproximação.

Sem JPEG, o navegador mantém até 20 amostras em memória por reprodução. Em MP4, antecipa as amostras gradualmente e prioriza a região apontada. Em HLS, carrega sob demanda para reduzir o consumo de segmentos. A primeira imagem depende da rede, do formato, do suporte do navegador e da disponibilidade do servidor de mídia.

Para preparar um título antigo, use o arquivo local correspondente à mesma montagem do filme ou episódio. A segunda execução abaixo envia apenas a folha ao armazenamento configurado e vincula a chave ao título. O comando pula títulos que já têm miniaturas.

```sh
python manage.py build_storyboard --hash HASH --source /caminho/video.mp4 --dry-run
python manage.py build_storyboard --hash HASH --source /caminho/video.mp4
```

A conversão manual de MP4 para HLS também aproveita a cópia local durante a conversão para gerar uma folha ausente. A migração do banco não agenda processamento do acervo.

## Arquivos legados

Algumas mídias antigas podem ter sufixo MP4 e conter vídeo Flash. Após uma falha nativa, o player consulta o tipo da resposta para identificar `video/x-flv`. Para esses casos, a geração isolada de miniaturas não resolve a reprodução. A conversão para HLS é manual e pode consumir CPU, tráfego e armazenamento. A simulação abaixo identifica o alvo sem transferir o vídeo nem publicar arquivos.

```sh
python manage.py transcode_hls --hash HASH --dry-run
```

Omitir `--dry-run` inicia a conversão. O comando existente grava os derivados em novas chaves do armazenamento e atualiza a referência da mídia após gerar a playlist principal. O arquivo original permanece no armazenamento. Guarde a chave anterior para uma eventual restauração.
