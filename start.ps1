Set-Location $PSScriptRoot
Write-Host "Starting Hidden Clause Finder at http://localhost:8501 (Ctrl+C to stop)"
Start-Job { Start-Sleep 4; Start-Process "http://localhost:8501" } | Out-Null
.\.venv\Scripts\python.exe -m streamlit run app.py
