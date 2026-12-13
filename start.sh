#!/usr/bin/env bash
cd "$(dirname "$0")"
echo "Starting Hidden Clause Finder at http://localhost:8501 (Ctrl+C to stop)"
( sleep 4; (xdg-open http://localhost:8501 || open http://localhost:8501) >/dev/null 2>&1 ) &
.venv/bin/python -m streamlit run app.py
