@echo off
rem EngTools - instalador
rem Baixa a versao mais recente do GitHub e registra a extensao no pyRevit.
rem Nao precisa de Git nem de administrador. Pode rodar de novo para reinstalar.
setlocal
set "TMP_DIR=%TEMP%\engtools-download"
set "REPO_ZIP=https://github.com/aldrinjr14/engtools/archive/refs/heads/main.zip"

echo ============================================
echo   EngTools - instalacao
echo ============================================
echo.
echo Baixando a versao mais recente...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; if (Test-Path '%TMP_DIR%') { Remove-Item '%TMP_DIR%' -Recurse -Force }; New-Item -ItemType Directory '%TMP_DIR%' | Out-Null; Invoke-WebRequest '%REPO_ZIP%' -OutFile '%TMP_DIR%\engtools.zip' -UseBasicParsing; Expand-Archive '%TMP_DIR%\engtools.zip' '%TMP_DIR%' -Force"
if errorlevel 1 goto erro

powershell -NoProfile -ExecutionPolicy Bypass -File "%TMP_DIR%\engtools-main\tools\install.ps1" -SourceDir "%TMP_DIR%\engtools-main"
if errorlevel 1 goto erro

echo.
echo Instalacao concluida. Abra o Revit (ou clique em Reload no pyRevit).
pause
exit /b 0

:erro
echo.
echo Falha na instalacao. Verifique a conexao com a internet e tente de novo.
pause
exit /b 1
