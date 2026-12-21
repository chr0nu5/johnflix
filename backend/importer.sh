#!/bin/bash
# Script para processar arquivos de mídia usando o media_pipeline
# Uso: ./process_media.sh [opções]

set -e

# Cores para output
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m' # No Color

# Função para exibir uso
usage() {
    echo -e "${GREEN}Johnflix Media Pipeline${NC}"
    echo ""
    echo "Uso: $0 [opções]"
    echo ""
    echo "Opções:"
    echo "  -s, --source DIR          Diretório com arquivos de mídia (padrão: /app/convert)"
    echo "  -i, --interactive         Modo interativo (escolha manual de metadados)"
    echo "  -n, --no-metadata         Pula enriquecimento com TMDB"
    echo "  -p, --pattern PATTERN     Padrão de arquivos (padrão: *)"
    echo "  -h, --help               Exibe esta ajuda"
    echo ""
    echo "Exemplos:"
    echo "  $0                                    # Processa todos os vídeos em /app/convert"
    echo "  $0 -i                                 # Modo interativo"
    echo "  $0 -s /path/to/videos                # Processa vídeos em pasta específica"
    echo "  $0 -n                                 # Processa sem buscar metadados do TMDB"
    echo "  $0 -s /path/to/videos -p '*.mp4'     # Processa apenas arquivos MP4"
    exit 1
}

# Valores padrão
SOURCE_DIR="/app/convert"
INTERACTIVE=""
SKIP_METADATA=""
PATTERN="*"

# Parse de argumentos
while [[ $# -gt 0 ]]; do
    case $1 in
        -s|--source)
            SOURCE_DIR="$2"
            shift 2
            ;;
        -i|--interactive)
            INTERACTIVE="--interactive"
            shift
            ;;
        -n|--no-metadata)
            SKIP_METADATA="--skip-metadata"
            shift
            ;;
        -p|--pattern)
            PATTERN="$2"
            shift 2
            ;;
        -h|--help)
            usage
            ;;
        *)
            echo -e "${RED}Opção desconhecida: $1${NC}"
            usage
            ;;
    esac
done

# Verificar se o diretório existe
if [ ! -d "$SOURCE_DIR" ]; then
    echo -e "${RED}✗ Erro: Diretório não encontrado: $SOURCE_DIR${NC}"
    exit 1
fi

# Contar arquivos
FILE_COUNT=$(find "$SOURCE_DIR" -maxdepth 1 -type f \( -iname "*.mp4" -o -iname "*.m4v" -o -iname "*.mkv" -o -iname "*.avi" -o -iname "*.mov" -o -iname "*.webm" \) | wc -l | tr -d ' ')

if [ "$FILE_COUNT" -eq 0 ]; then
    echo -e "${YELLOW}⚠ Nenhum arquivo de vídeo encontrado em: $SOURCE_DIR${NC}"
    echo -e "${YELLOW}Formatos suportados: mp4, m4v, mkv, avi, mov, webm${NC}"
    exit 0
fi

echo -e "${GREEN}================================${NC}"
echo -e "${GREEN}🎬 Johnflix Media Pipeline${NC}"
echo -e "${GREEN}================================${NC}"
echo ""
echo -e "📁 Diretório: ${YELLOW}$SOURCE_DIR${NC}"
echo -e "📊 Arquivos encontrados: ${YELLOW}$FILE_COUNT${NC}"
echo -e "🎯 Padrão: ${YELLOW}$PATTERN${NC}"

if [ -n "$INTERACTIVE" ]; then
    echo -e "💬 Modo: ${YELLOW}Interativo${NC}"
else
    echo -e "💬 Modo: ${YELLOW}Automático${NC}"
fi

if [ -n "$SKIP_METADATA" ]; then
    echo -e "📊 TMDB: ${YELLOW}Desabilitado${NC}"
else
    echo -e "📊 TMDB: ${YELLOW}Habilitado${NC}"
fi

echo ""
echo -e "${YELLOW}Pressione CTRL+C para cancelar ou aguarde 5 segundos para iniciar...${NC}"
sleep 5

# Executar o comando
echo ""
echo -e "${GREEN}Iniciando processamento...${NC}"
echo ""

# Construir o comando
CMD="python manage.py media_pipeline --source $SOURCE_DIR --pattern '$PATTERN' $INTERACTIVE $SKIP_METADATA"

# Executar
if docker-compose ps | grep -q "backend.*running"; then
    # Se estiver rodando no Docker
    docker-compose exec backend $CMD
else
    # Se estiver rodando localmente
    eval $CMD
fi

EXIT_CODE=$?

echo ""
if [ $EXIT_CODE -eq 0 ]; then
    echo -e "${GREEN}✓ Processamento concluído com sucesso!${NC}"
else
    echo -e "${RED}✗ Processamento falhou com código $EXIT_CODE${NC}"
fi

exit $EXIT_CODE
