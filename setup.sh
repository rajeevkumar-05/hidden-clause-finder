#!/usr/bin/env bash
# One-step setup for macOS / Linux:  bash setup.sh
set -e
cd "$(dirname "$0")"
echo "1/4 Creating Python environment..."
[ -d .venv ] || python3 -m venv .venv
PY=.venv/bin/python
echo "2/4 Installing dependencies (relate-db, streamlit, pypdf)..."
$PY -m pip install --upgrade pip -q
$PY -m pip install -r requirements.txt -q
[ -f .env ] || cp .env.example .env
echo "3/4 Downloading the local model (one time, about 2.5-5 GB)..."
MODEL=$($PY -c "import os; from trapgraph.extract import load_dotenv; from trapgraph.preflight import total_ram_gb, recommended_model; load_dotenv(); print(os.environ.get('TRAPGRAPH_OLLAMA_MODEL') or recommended_model(total_ram_gb()))")
if command -v ollama >/dev/null && [ -n "$MODEL" ]; then ollama pull "$MODEL"
else echo "   Skipped: install Ollama from https://ollama.com, then run: ollama pull $MODEL"; fi
echo "4/4 Checking everything..."
$PY -m trapgraph check
echo; echo "Start the app with:  bash start.sh"
