#!/bin/bash

echo "🚀 JohnFlix Frontend - Iniciando setup..."
echo ""

# Verificar se node está instalado
if ! command -v node &> /dev/null; then
    echo "❌ Node.js não está instalado!"
    echo "📦 Instale o Node.js em: https://nodejs.org/"
    exit 1
fi

echo "✅ Node.js $(node -v) detectado"
echo "✅ npm $(npm -v) detectado"
echo ""

# Verificar se está no diretório correto
if [ ! -f "package.json" ]; then
    echo "❌ Arquivo package.json não encontrado!"
    echo "📁 Execute este script dentro do diretório /frontend"
    exit 1
fi

# Verificar imagem de fundo
if [ ! -f "public/img/bg.jpg" ]; then
    echo "⚠️  Imagem de fundo não encontrada em public/img/bg.jpg"
    echo "🖼️  Por favor, adicione uma imagem de fundo antes de continuar"
    exit 1
fi

echo "✅ Imagem de fundo encontrada"
echo ""

# Instalar dependências
echo "📦 Instalando dependências..."
npm install

if [ $? -ne 0 ]; then
    echo "❌ Erro ao instalar dependências"
    exit 1
fi

echo ""
echo "✅ Dependências instaladas com sucesso!"
echo ""
echo "🎬 Tudo pronto! Para iniciar o servidor de desenvolvimento:"
echo ""
echo "   npm run dev"
echo ""
echo "📱 O frontend estará disponível em: http://localhost:5173"
echo "🔌 API proxy configurado para: http://localhost:8000"
echo ""
echo "🔐 Credenciais de teste:"
echo "   Admin: john / odNkaB!Em3X*X7dTW-sv84EKNJcM77Eh"
echo "   User:  john_guest / .Lg96.QfKsvvCxreECPAacQXMEK*Jobi"
echo ""
echo "🎉 Divirta-se desenvolvendo!"
