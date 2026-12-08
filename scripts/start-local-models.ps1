<#
.SYNOPSIS
    Start Node-AI-V2 local GGUF serving on Windows (RTX 3060 12 GB tuned).
.EXAMPLE
    .\scripts\start-local-models.ps1 -Mode swap
    .\scripts\start-local-models.ps1 -Mode single -Model lfm25-8b
    .\scripts\start-local-models.ps1 -Mode single -Model llama31-8b -Port 8090
#>
param(
    [ValidateSet("swap", "single")]
    [string]$Mode = "swap",

    [ValidateSet("lfm25-8b", "llama31-8b", "qwen25-1m", "qwen25-1m-ultra", "gemma4-e4b", "qwen35-router")]
    [string]$Model = "lfm25-8b",

    [int]$Port = 8090,
    [string]$ModelsDir = $(if ($env:NLKE_MODELS_DIR) { $env:NLKE_MODELS_DIR } else { "D:\RAG-pipeline\models" })
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$SwapConfig = Join-Path $ProjectRoot "llama-swap.yaml"

function Find-Binary([string]$Name, [string]$EnvVar) {
    $envPath = [Environment]::GetEnvironmentVariable($EnvVar)
    if ($envPath -and (Test-Path $envPath)) { return $envPath }
    $cmd = Get-Command $Name -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    return $null
}

if ($Mode -eq "swap") {
    $swapBin = Find-Binary "llama-swap" "LLAMA_SWAP_BIN"
    if (-not $swapBin) {
        Write-Host "llama-swap not found on PATH (or LLAMA_SWAP_BIN)." -ForegroundColor Yellow
        Write-Host "Install llama-swap + llama.cpp CUDA builds, or run a single model / LM Studio and set:" -ForegroundColor Cyan
        Write-Host "  `$env:NODE_AI_LOCAL_URL = 'http://127.0.0.1:$Port'"
        exit 1
    }
    Write-Host "Starting llama-swap on http://127.0.0.1:$Port using $SwapConfig ..." -ForegroundColor Green
    & $swapBin --config $SwapConfig --listen "127.0.0.1:$Port"
    exit $LASTEXITCODE
}

$serverBin = Find-Binary "llama-server" "LLAMA_SERVER_BIN"
if (-not $serverBin) {
    Write-Host "llama-server not found on PATH (or LLAMA_SERVER_BIN)." -ForegroundColor Yellow
    Write-Host "Download llama.cpp Windows CUDA binaries and add to PATH, or set `$env:LLAMA_SERVER_BIN." -ForegroundColor Cyan
    exit 1
}

$Specs = @{
    "qwen35-router"   = @{ File = "Qwen3.5-4B-UD-Q4_K_XL.gguf";                             Args = @("-c","8192","-np","2","-b","1024","-ub","1024","-ngl","99","--flash-attn","on","--reasoning-budget","0") }
    "gemma4-e4b"      = @{ File = "models2\gemma-4-E4B-it-UD-Q4_K_XL.gguf";                 Args = @("-c","16384","-np","2","-b","1024","-ub","1024","-ngl","99","--flash-attn","on") }
    "lfm25-8b"        = @{ File = "LFM2.5-8B-A1B-Q8_0.gguf";                                Args = @("-c","16384","-np","1","-b","1024","-ub","1024","-ngl","99","--flash-attn","on","-ctk","q8_0","-ctv","q8_0") }
    "llama31-8b"      = @{ File = "Meta-Llama-3.1-8B-Instruct-Q8_0.gguf";                   Args = @("-c","16384","-np","1","-b","1024","-ub","1024","-ngl","99","--flash-attn","on","--jinja","-ctk","q8_0","-ctv","q8_0") }
    "qwen25-1m"       = @{ File = "qwen2.5-7b-instruct\Qwen2.5-7B-Instruct-1M-Q8_0.gguf";   Args = @("-c","65536","-np","1","-b","2048","-ub","2048","-ngl","99","--flash-attn","on","-ctk","q4_0","-ctv","q4_0") }
    "qwen25-1m-ultra" = @{ File = "qwen2.5-7b-instruct\Qwen2.5-7B-Instruct-1M-Q8_0.gguf";   Args = @("-c","262144","-np","1","-b","2048","-ub","2048","-ngl","20","--flash-attn","on","-ctk","q4_0","-ctv","q4_0") }
}

$spec = $Specs[$Model]
$modelPath = Join-Path $ModelsDir $spec.File
if (-not (Test-Path $modelPath)) {
    Write-Host "Model file not found: $modelPath" -ForegroundColor Red
    exit 1
}

Write-Host "Starting llama-server ($Model) on http://127.0.0.1:$Port ..." -ForegroundColor Green
& $serverBin --model $modelPath --alias $Model --host 127.0.0.1 --port $Port @($spec.Args)
exit $LASTEXITCODE
