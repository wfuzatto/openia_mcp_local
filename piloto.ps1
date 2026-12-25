[CmdletBinding()]
param(
    [ValidateSet("Iniciar", "Estado", "Testar")]
    [string]$Acao = "Estado",
    [string]$Mensagem = "Calcule 31 + 16. Responda somente com o numero."
)
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
if (!(Test-Path -LiteralPath (Join-Path $root "bridge\__main__.py"))) {
    $root = Join-Path $PSScriptRoot "..\work\openia_mcp_local"
}
$python = Join-Path $root ".venv\Scripts\python.exe"
if (!(Test-Path -LiteralPath $python)) {
    throw "Instale as dependencias na pasta do projeto conforme o README."
}
Push-Location -LiteralPath $root
try {
    if ($Acao -eq "Iniciar") {
        if (!(Get-Command codex.exe -ErrorAction SilentlyContinue)) {
            $package = Get-AppxPackage -Name OpenAI.Codex | Select-Object -First 1
            if ($package) {
                $folder = Join-Path $package.InstallLocation "app\resources"
                if (Test-Path -LiteralPath (Join-Path $folder "codex.exe")) {
                    $env:PATH = "$folder;$env:PATH"
                }
            }
        }
        Write-Host "API local em 127.0.0.1:18741. Para encerrar, use Ctrl+C."
        & $python -m bridge
        if ($LASTEXITCODE -ne 0) { throw "Verifique a porta e o login do Codex." }
    } elseif ($Acao -eq "Testar") {
        & $python client.py -- $Mensagem
        if ($LASTEXITCODE -ne 0) { throw "Consulte o estado da API ou o ID acima." }
    } else {
        $token = (Get-Content -Raw -LiteralPath ".runtime\client.token").Trim()
        $headers = @{Authorization = "Bearer $token"}
        Invoke-RestMethod -Uri "http://127.0.0.1:18741/health" -Headers $headers -MaximumRedirection 0 -TimeoutSec 5 | ConvertTo-Json
    }
} finally {
    Pop-Location
}
