#!/bin/bash
# Starts the dashboard at http://localhost:8501 (local only). Stop with Ctrl+C.
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT" && exec .venv/bin/streamlit run stock_research/app.py --server.address 127.0.0.1 --browser.gatherUsageStats false
