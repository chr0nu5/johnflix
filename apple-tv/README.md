# JohnFLIX para Apple TV

Primeira versão do Lume em SwiftUI e AVKit, com interface em português. O aplicativo usa a API Django do JohnFLIX. As alterações de progresso, preferências e listas são gravadas na conta do servidor escolhido.

## Executar

1. Abra `JohnFLIX.xcodeproj` no Xcode 16 ou superior com um runtime de tvOS 17 ou superior. A versão validada foi o Xcode 27.1 com tvOS 27.0.
2. Escolha o esquema compartilhado `JohnFLIX`, um simulador de Apple TV 4K e execute com ⌘R.
3. No simulador Debug, a API inicial é `http://127.0.0.1:8126`. Para mudar, informe a origem HTTPS da API na tela de login. No aparelho real, preencha o servidor HTTPS antes de entrar. Cada servidor usa seu próprio item no Keychain.
4. No Xcode 27, abra o Device Hub e use os botões do controle virtual, abaixo da imagem. As setas movem o foco, **Select** confirma e **Back** volta. **Play/Pause** em uma capa abre diretamente o player. Ao selecionar a capa, a ficha aparece antes de assistir.

As credenciais JWT ficam no Keychain, separadas por servidor. O simulador Debug aceita uma sessão de desenvolvimento via variável de ambiente `JF_LOCAL_SESSION` somente para o servidor de loopback. Não salve tokens no esquema, no projeto ou no repositório.

## Receber a sessão da web

No Perfil, selecione **Receber da Matinê**. Na mesma conta, abra a Matinê na web e digite o código na opção Apple TV do ingresso. Confira os títulos na TV e confirme. O código expira em dez minutos e a confirmação consome o convite. Uma sessão programada termina após o último ato. Fora dela, a série continua com o próximo episódio automático.

## O que testar

- Compare a home com o site usando a mesma conta e o mesmo servidor. Confira o destaque, as miniaturas, a fila de retomada, as bibliotecas, as fileiras mistas, as coleções e os atalhos de humor.
- Aguarde alguns segundos sobre o destaque. A prévia tenta tocar uma janela de doze segundos ao redor de dois terços do vídeo. A capa permanece visível enquanto o AVPlayer carrega. O som começa desligado. Reduzir Movimento desliga as prévias.
- Abra um filme, assista por alguns segundos, volte para a ficha e confira a retomada no site. O player usa os controles de sistema e envia progresso à API durante a reprodução e ao sair.
- Selecione um anime, alterne temporadas e abra um episódio. Avance até faltarem 25 segundos. O cartão do próximo episódio aparece nos últimos 20 segundos e a contagem acompanha os 10 segundos finais do vídeo. Pausar congela a contagem e voltar para antes do aviso oculta o cartão.
- **Assistir agora** pula para o próximo episódio. **Cancelar** deixa o vídeo atual terminar e impede o avanço nessa reprodução. Sem intervenção, o app segue o `next_episode` retornado pela API, inclusive entre temporadas, e encerra a reprodução no fim da série. Filmes continuam sem avanço automático.
- Em Explorar, selecione uma conexão para recentralizar a rede ou o centro para abrir a ficha.
- Teste o tempo e os filtros do Astra. A busca e a descoberta usam os serviços existentes. A conversa generativa e o processamento de legendas por IA ficam na web nesta versão.

## Validação

A versão e o número do build vêm de [Version.xcconfig](Version.xcconfig), compartilhado com Android TV. Confira o [processo de release das TVs](../docs/tv-release.md).

Na pasta `apple-tv`, execute os testes locais de contrato e compile para o simulador.

```sh
./check.sh
xcodebuild -project JohnFLIX.xcodeproj -scheme JohnFLIX -configuration Debug -destination 'generic/platform=tvOS Simulator' build
```

O teste usa dados sintéticos para conferir a composição da home, o progresso em dois formatos, a paginação, a indicação do próximo episódio, a contagem e as legendas. O app não inclui catálogo de exemplo. As imagens de ambiente e as fontes são as do Lume web. As licenças das fontes acompanham as versões TTF em `JohnFLIX/Artwork`.

## Limites desta versão

O player requer mídias compatíveis com AVPlayer. Faixas nativas do stream são gerenciadas pelo sistema. Há suporte básico a uma legenda avulsa WebVTT, incluindo o deslocamento de tempo da API. Faixas de áudio avulsas, ajuste manual de sincronia, miniaturas personalizadas da linha do tempo, administração e biblioteca privada ainda não têm paridade com a web. A distribuição em aparelhos físicos exige configurar a assinatura da equipe.
