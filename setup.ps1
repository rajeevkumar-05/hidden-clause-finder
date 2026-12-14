# One-step setup for Windows:  powershell -ExecutionPolicy Bypass -File setup.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
Write-Host "1/4 Creating Python environment..."
$sysPy = $null
foreach ($c in @("py", "python")) {
    $cmd = Get-Command $c -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source -notlike "*WindowsApps*") { $sysPy = $c; break }
}
if (-not $sysPy) {
    Write-Host "   Python 3.10+ was not found. Install it from https://www.python.org/downloads/"
    Write-Host "   (or run: winget install Python.Python.3.12), open a new terminal, then run setup.ps1 again."
    exit 1
}
if (-not (Test-Path .venv)) { & $sysPy -m venv .venv }
if (-not (Test-Path .\.venv\Scripts\python.exe)) { Write-Host "   Could not create .venv"; exit 1 }
$py = ".\.venv\Scripts\python.exe"
Write-Host "2/4 Installing dependencies (relate-db, streamlit, pypdf)..."
& $py -m pip install --upgrade pip -q
& $py -m pip install -r requirements.txt -q
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
Write-Host "3/4 Downloading the local model (one time, about 2.5-5 GB)..."
$model = & $py -c "import os; from trapgraph.extract import load_dotenv; from trapgraph.preflight import total_ram_gb, recommended_model; load_dotenv(); print(os.environ.get('TRAPGRAPH_OLLAMA_MODEL') or recommended_model(total_ram_gb()))"
if ((Get-Command ollama -ErrorAction SilentlyContinue) -and $model) { ollama pull $model }
else { Write-Host "   Skipped: install Ollama from https://ollama.com, then run: ollama pull $model" }
Write-Host "4/4 Checking everything..."
& $py -m trapgraph check
Write-Host "`nStart the app with:  powershell -ExecutionPolicy Bypass -File start.ps1"
