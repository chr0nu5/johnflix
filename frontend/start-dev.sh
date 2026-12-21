#!/bin/bash
echo "Installing dependencies..."
npm install

echo ""
echo "Starting development server..."
echo "Frontend will be available at: http://localhost:5173"
echo "API proxy configured to: http://localhost:8000"
echo ""
npm run dev
