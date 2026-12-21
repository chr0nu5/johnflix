# Operação da Lume

## Instalação e atualização

O modo `make demo PYTHON=python3.13` roda em loopback, com SQLite temporário e sinal de teste produzido pelo FFmpeg. Use Python 3.13, Node 22, npm, Make e FFmpeg com libx264. Nunca restaure um dump real para distribuir exemplos.

Na instalação persistente, gere chaves de alta entropia no cofre do servidor. Preencha `.env` e `backend/.env` em arquivos privados com permissão 0600. Configure o mesmo banco e usuário em `DATABASE_URL` e nas variáveis do PostgreSQL. Codifique caracteres especiais da senha na URL. Configure `SECRET_KEY`, os hosts, as origens, o storage e o CDN. Defina uma senha inicial exclusiva para o administrador. Remova as credenciais de bootstrap da configuração depois de criar a conta. Em produção use HTTPS e desative DEBUG.

1. Registre as versões atuais da API, web, beat e workers, as variáveis e o estado da fila. Aguarde o término de uma conversão ativa antes de trocar os workers.
2. Faça backup consistente do PostgreSQL, do estado do scanner, dos volumes e das configurações. Restaure em um ambiente isolado e compare contagens por biblioteca. Preserve a mesma chave de assinatura para manter os logins.
3. Rode `python manage.py showmigrations` e `python manage.py migrate --plan`. A migração `agent.0003` registra uso mensal. A `core.0024` adiciona histórico do Estúdio, diário, salas, índice de falas, recibos e medições. As duas criam tabelas. A instalação também aplica eventuais migrações anteriores pendentes. Confira o plano antes de avançar.
4. Rode `python manage.py migrate --noinput` uma vez com a nova imagem. O entrypoint da API também executa as migrações na inicialização. Mantenha a API e os workers na mesma versão. Não há novo serviço obrigatório. A sobreposição da Astra exige configuração do host.
5. Valide a API e os dois modos de biblioteca, os workers e o agendador. Confira o [roteiro de aceite](validation.md). Se precisar reverter, retorne as imagens anteriores preservando as tabelas novas. Evite reverter as migrações de criação após gravar dados. Restaure o backup apenas com um plano de reconciliação de alterações posteriores.

## Astra no servidor

Crie um arquivo privado fora do checkout e dos diretórios de conversão. Use uma linha por configuração, sem aspas, com a chave real inserida somente pelo cofre do servidor.

```dotenv
AGENT_API_KEY=
AGENT_MODEL=gpt-6-luna
AGENT_MONTHLY_USD=5
```

O arquivo deve ser legível pelo usuário da API e ficar em um diretório de acesso restrito. Informe o caminho absoluto no host Docker por `ASTRA_CONFIG_PATH`. Para Compose use `docker compose -f docker-compose.yml -f docker-compose.astra.yml config --quiet` e aplique essa combinação em uma implantação aprovada. No Portainer, replique o bind somente leitura e `AGENT_CONFIG_FILE=/run/secrets/astra.env` no serviço da API. O arquivo tem precedência sobre as variáveis homônimas e usa o endpoint oficial. O webhook de atualização das imagens não configura esse bind.

Sem o arquivo, `AGENT_API_KEY` explicitamente vazio desativa a conversa remota. Se omitido, uma configuração legada pode herdar `OPENAI_API_KEY` ou `OPENAI_KEY`. Servidores compatíveis usam `AGENT_BASE_URL` e precisam de uma tarifa conhecida ou de `AGENT_RATES` explícita. Em desenvolvimento local, DEBUG e `AGENT_DEV_SSH` permitem uma ponte SSH para uma conta de confiança com o arquivo privado em `~/.config/johnflix/astra.env`. Essa ponte é exclusiva do Luna e exige host conhecido. Nunca exponha essa API de desenvolvimento à rede.

### Limites e custos

- A interface web trata pedidos simples de duração, exclusões, atalhos e retrocesso localmente. A conversa externa recebe perguntas mais abertas, um conjunto reduzido de ferramentas e até dez mensagens anteriores. O uso do provedor é opcional. O modo oculto não oferece a conversa externa.
- O custo estimado contabiliza cada chamada, inclusive uma segunda chamada após o uso de ferramenta. A reserva é atômica por banco e mês UTC. O padrão é US$ 5 e 540 tokens máximos de saída por chamada. A ausência do relatório de uso mantém a cobrança conservadora da reserva. Inspecione reservas pendentes após falha de worker. Uma cota no provedor dá proteção adicional, especialmente quando várias instalações compartilham a mesma chave.
- `AGENT_RATES` contém três valores em dólares por milhão de tokens, na ordem entrada conservadora, leitura de cache e saída. O padrão do Luna é `0.125,0.01,0.50`, incluindo margem para escrita de cache. Confira a [tabela do modelo](https://developers.openai.com/api/docs/models/gpt-6-luna) ao atualizar. A tela Operação apresenta estimativas locais. Faturamento real, transcrições, storage e tráfego são separados.
- `AI_SUBTITLE_GENERATION_ENABLED` controla a geração paga com credencial separada. Minutos concluídos no mês representam a duração das faixas de IA disponíveis. Reprocessamentos, trechos parciais e faturas reais podem diferir.

## Catálogo e importações

Antes de atualizar um servidor existente, confira os identificadores das bibliotecas de séries e anime e grave-os em `CONTENT_HASH_TVSHOWS` e `CONTENT_HASH_ANIME` no ambiente privado. Removemos os identificadores da instalação original do código. Se ficarem em branco, novas séries usam as bibliotecas públicas TV Shows e Animes, criadas se necessário. Um identificador configurado que não exista interrompe a importação da série. Nenhuma biblioteca existente é renomeada ou apagada.

O Estúdio em `/studio` exige superusuário. Edite fichas, vincule gêneros, tags e listas públicas e navegue de biblioteca para série, temporada e episódio. Em um conflito HTTP 409, recarregue a versão antes de editar. A restauração cria uma nova revisão. Filmes e episódios entram pelo importador. A conferência manual do storage lê metadados do MP4 ou a estrutura HLS legada. Não apaga nem envia objetos. A tela de operação mostra a configuração da varredura e recibos novos. Confirme também beat, fila e workers para saber se a importação está viva.

O exemplo mantém entradas e deixa a varredura desligada. Em uma caixa de entrada descartável, use `MEDIA_CONSUME_INPUTS=true` e `MEDIA_PIPELINE_AUTOSCAN_ENABLED=true` após conferir `MEDIA_PIPELINE_SOURCES`, diretório temporário, idade mínima, estabilidade e volume de estado persistente. Instalações antigas sem a primeira variável continuam consumindo entradas confirmadas. A política de um MP4 na resolução de origem permanece. Duplicatas só são removidas com confirmação. Nunca use uma pasta de originais como caixa descartável. HLS em múltiplos tamanhos é uma ferramenta manual legada.

## Falas e retenção

`python manage.py index_dialogue --limit 100` lê faixas locais concluídas. Com `--cdn` também lê VTTs públicos existentes da origem HTTPS configurada. Use `--hash ID` para uma obra ou `--refresh` para substituir o índice de faixas já processadas. A indexação é manual, dispensa transcrição e não acessa a biblioteca oculta. Reindexe após trocar legendas. Arquivos inválidos são pulados preservando o índice anterior. Os registros permanecem no banco. A consulta confirma a visibilidade e a referência da faixa atual.

Salas duram dez minutos e são limpas ao criar novas salas. Mensagens, recibos, falas, histórico, diário e amostras persistem no banco. Defina retenção e backups compatíveis com a sua instalação. Escolhas em dupla são computadas pelo servidor e só a interseção é divulgada ao par. As métricas da web usam tempo efetivo de reprodução e espera. O tvOS usa o log de acesso do AVPlayer quando disponível. O tempo de espera detalhado depende do cliente.

## Integração contínua

Para Samsung e LG, atualize a API junto com os aplicativos. Preserve os cabeçalhos `Origin`, `Authorization` e `X-Johnflix-TV` no proxy e encaminhe OPTIONS ao Django. Os aplicativos empacotados usam HTTPS e tokens sem cookies. O middleware de TV atende somente as rotas de espectador previstas. Mantenha a lista de origens da web restrita. Confira a reprodução, as requisições parciais de mídia e o acesso às legendas no aparelho. Essa atualização dispensa migração de banco.

A distribuição das TVs segue o [guia de release](tv-release.md). O repositório público pode executar os testes e os builds sem os segredos de produção. Prefira manter a implantação em um ambiente privado separado.

`checks.yml` executa testes, build e análise do pacote. `release.yml` usa o resultado para publicar imagens quando há credenciais do Docker Hub. Configure os segredos `DOC_HUB_USR`, `DOC_HUB_PWD`, `API_URL` e, para implantações automáticas, `PORTAINER_WEBHOOK`. A variável opcional `DOCKER_IMAGE_REPOSITORY` define o repositório das imagens. O padrão é o proprietário do projeto seguido de `/base`. O build web recebe a origem pública da API. Jamais use essa variável para transportar segredos.
