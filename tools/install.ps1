# EngTools - instalacao e atualizacao
#
# O que este script faz:
#   1. Baixa a versao mais recente do EngTools do GitHub (ou usa uma pasta ja baixada, -SourceDir).
#   2. Copia a extensao para %APPDATA%\EngTools (sem precisar de Git nem de administrador).
#   3. Registra essa pasta no pyRevit, que passa a mostrar a aba EngTools no Revit.
#
# Usado pelo install.bat (primeira instalacao) e pelo botao Atualizar (dentro do Revit).
# As mensagens ficam sem acento de proposito: o Windows PowerShell 5.1 nem sempre le acentos corretamente.

param(
    [string]$SourceDir = ""
)

$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$RepoZip = "https://github.com/aldrinjr14/engtools/archive/refs/heads/main.zip"
$InstallRoot = Join-Path $env:APPDATA "EngTools"
$TempDir = Join-Path $env:TEMP "engtools-download"

function Get-Source {
    # Baixa o .zip do repositorio e devolve a pasta extraida (engtools-main).
    if (Test-Path $TempDir) { Remove-Item $TempDir -Recurse -Force }
    New-Item -ItemType Directory -Path $TempDir | Out-Null
    $zip = Join-Path $TempDir "engtools.zip"
    Write-Host "Baixando EngTools do GitHub..."
    Invoke-WebRequest -Uri $RepoZip -OutFile $zip -UseBasicParsing
    Expand-Archive -Path $zip -DestinationPath $TempDir -Force
    return (Join-Path $TempDir "engtools-main")
}

function Find-PyRevitCli {
    # Procura o pyrevit.exe no PATH e nos locais de instalacao mais comuns.
    $cmd = Get-Command pyrevit -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $candidatos = @(
        (Join-Path $env:APPDATA "pyRevit-Master\bin\pyrevit.exe"),
        (Join-Path $env:ProgramFiles "pyRevit-Master\bin\pyrevit.exe"),
        (Join-Path $env:ProgramFiles "pyRevit CLI\pyrevit.exe"),
        (Join-Path $env:ProgramData "pyRevit-Master\bin\pyrevit.exe")
    )
    foreach ($c in $candidatos) {
        if (Test-Path $c) { return $c }
    }
    return $null
}

# 1. Origem dos arquivos
if ($SourceDir -eq "") { $SourceDir = Get-Source }
if (-not (Test-Path (Join-Path $SourceDir "EngTools.extension"))) {
    throw "Pasta de origem invalida: $SourceDir"
}

# 2. Copia para a pasta de instalacao.
# Apaga apenas o que o EngTools instala; nada mais em %APPDATA%\EngTools e tocado.
New-Item -ItemType Directory -Path $InstallRoot -Force | Out-Null
foreach ($item in @("EngTools.extension", "tools", "VERSION", "README.md")) {
    $destino = Join-Path $InstallRoot $item
    if (Test-Path $destino) { Remove-Item $destino -Recurse -Force }
    $origem = Join-Path $SourceDir $item
    if (Test-Path $origem) { Copy-Item $origem $destino -Recurse -Force }
}
$versao = (Get-Content (Join-Path $InstallRoot "VERSION") -Raw).Trim()
Write-Host "Arquivos copiados para $InstallRoot (versao $versao)."

# 3. Registro no pyRevit
$cli = Find-PyRevitCli
if ($cli) {
    $caminhos = & $cli extensions paths 2>&1 | Out-String
    if ($caminhos -notlike "*$InstallRoot*") {
        & $cli extensions paths add "$InstallRoot"
        Write-Host "Pasta registrada no pyRevit."
    } else {
        Write-Host "Pasta ja estava registrada no pyRevit."
    }
} else {
    Write-Host ""
    Write-Host "ATENCAO: nao encontrei o pyrevit.exe para registrar a extensao automaticamente."
    Write-Host "Faca uma vez, no Revit: aba pyRevit > Settings > Custom Extension Directories > adicionar:"
    Write-Host "    $InstallRoot"
    Write-Host "Depois clique em Save Settings and Reload."
}

# Limpa o download temporario
if (Test-Path $TempDir) { Remove-Item $TempDir -Recurse -Force -ErrorAction SilentlyContinue }

Write-Host ""
Write-Host "EngTools $versao pronto."
