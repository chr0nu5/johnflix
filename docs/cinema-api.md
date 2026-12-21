# Contratos da nova temporada

Use JWT de acesso em `Authorization: Bearer <access>`. Envie `hidden=true` na query de leitura ou no corpo JSON das mutações para o modo oculto de um superusuário. A sala de dupla e o envio à TV operam no catálogo público. O histórico, o diário e o índice são consultados no escopo ativo.

| Método e caminho | Entrada e resultado |
| --- | --- |
| GET /discovery/session/ | `q`, `clock` em minutos locais desde meia-noite, `minutes`, `kind`, `exclude`, `audio`, `language`, `saved`, `unseen`. Retorna a intenção e até três obras. |
| GET /discovery/network/ | `hash` e `lens` opcional entre credit, genre, period e contrast. |
| POST /cinema/programme/ | `recipe`, `offset` para alternar o principal e `intro` para alternar a abertura. Retorna items, total em segundos, options, openings e recipe validada. |
| GET /cinema/channel/ | `mood` opcional. Retorna até cinco filmes e posição atual em segundos. |
| GET /cinema/scenes/ | `q` de ao menos três caracteres, ou `hash` e `until` em segundos. A retomada se limita ao progresso gravado e aos 90 segundos anteriores. |
| GET, POST /cinema/diary/ | GET aceita `year` e `key`. POST recebe `category` entre note, recipe, ticket, later e taste. Um ingresso guarda receita e hashes. `remove=true` remove uma entrada da própria conta. O resumo anual considera o último progresso atualizado no ano. |
| POST /cinema/room/ | `action=duo` cria a sala. A outra conta usa join. Cada participante envia vote uma vez com hashes. poll retorna a interseção após os dois votos. close encerra. Para TV use tv, send, poll e accept na mesma conta. O código vale por dez minutos. |
| POST /cinema/quality/ | hash, client, surface, startup_ms, played_ms, stalled_ms e failed. Retorna 204. A tabela não guarda o ID da conta. |
| GET /studio/operations/ | Contagens, entrada, últimos recibos, estimativa mensal da Astra e medições dos últimos sete dias. |
| GET, POST /studio/catalog/{kind}/ | Lista com `q`, `issue`, `sort`, `page` e `parent`. Criação com fields e parent para tipos sem vídeo. |
| GET, POST /studio/catalog/{kind}/{hash}/ | Retorna schema, fields, relations, version e history. Envie version com fields ou restore com o ID da revisão. Conflitos retornam 409. |
| POST /studio/catalog/{kind}/batch/ | field, target e de 1 a 25 hashes para adicionar vínculos em transação. |
| POST /studio/catalog/{kind}/{hash}/verify/ | Verifica armazenamento de filme ou episódio sem alterar o objeto. |

Os tipos aceitos são movie, library, series, season, episode, genre, tag, gallery e playlist. O Estúdio gerencia playlists públicas. As listas pessoais ficam nas contas dos titulares.

## Receita portátil v1

```json
{
  "version": 1,
  "title": "Depois da chuva.",
  "note": "Encontros e luzes da cidade.",
  "author": "Cineclube",
  "minutes": 120,
  "opening": "short",
  "mood": "love",
  "exclude": ["fear"],
  "required": "",
  "unseen": false
}
```

A web aceita um arquivo JSON de até 8 KB. Campos desconhecidos ou incompatíveis são rejeitados. O texto livre é exibido e pode ser exportado. Evite inserir dados pessoais na curadoria. A receita não copia arquivos, links de mídia, votos ou identificadores do servidor. Os valores de opening são short, episode para o piloto ou none. A duração vai de 5 a 360 minutos e inclui o tempo restante das retomadas. O campo required é o título exato do filme principal. A abertura é opcional se o par não couber. O mesmo programa pode resultar em filmes diferentes em outra instalação.

O orçamento de tempo considera duração do vídeo a 1× no instante em que a seleção é calculada. Pausas, espera, velocidade e alterações de relógio não são descontadas. As condições de áudio dependem de faixas cadastradas. Sem avisos verificados, pedidos explícitos de ausência de violência retornam uma seleção vazia.
