#!/bin/bash
set -e

echo "========================================="
echo "   AutoArchitect Unified Setup"
echo "========================================="

# Ensure our local .env exists
if [ ! -f ".env" ]; then
    echo "Creating a default .env file for AutoArchitect..."
    cat <<ENVEOF > .env
# OpenRouter Configuration
OPENROUTER_API_KEY=your_openrouter_key_here
OPENROUTER_MODEL=deepseek/deepseek-v4-flash-0731
ENVEOF
    echo "⚠️ PLEASE EDIT the .env file to add your actual OPENROUTER_API_KEY, then run this script again!"
    exit 1
fi

echo "Building and starting unified compose stack..."
docker compose up -d --build

echo ""
echo "========================================="
echo "🎉 Setup Complete!"
echo "AutoArchitect is now running at: http://localhost:8000"
echo "Open-Tavily API is running at: http://localhost:3000"
echo "========================================="
