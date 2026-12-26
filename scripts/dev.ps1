# Ambiente de desenvolvimento local no Windows (cria venv, instala, migra, carrega demo e abre o painel)
param(
    [switch]$Demo,
    [int]$Port = 8501
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path "venv\Scripts\python.exe")) {
    Write-Host "Criando ambiente virtual..." -ForegroundColor Cyan
    python -m venv venv
}

Write-Host "Instalando dependências..." -ForegroundColor Cyan
& venv\Scripts\pip.exe install -e ".[dev]"

$env:RADAR_DB_PATH = "data\radar.db"

Write-Host "Aplicando migrações no banco $env:RADAR_DB_PATH ..." -ForegroundColor Cyan
& venv\Scripts\radar.exe db upgrade

if ($Demo) {
    Write-Host "Carregando anúncios fictícios de demonstração..." -ForegroundColor Cyan
    & venv\Scripts\radar.exe demo
}

Write-Host "Iniciando dashboard em http://localhost:$Port ..." -ForegroundColor Green
& venv\Scripts\radar.exe dashboard --port $Port
