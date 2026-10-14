@echo off
rem NUEVO arranque de Progressive House Analyzer: usa el SERVIDOR PROPIO (frontend/dist-server/server/phaServer.js)
rem en vez de Vite, con el Node v24 portatil de PHA (.tools) y el Node de Windows como respaldo. Mismo puerto 5173
rem que iniciar_pha.bat, para no perder lo que el navegador ya tiene guardado para esa direccion.
rem No reemplaza a iniciar_pha.bat ni a iniciar_pha_vite.bat (quedan como estaban, de respaldo).
rem Cerrar esta ventana apaga la app. No abre ni escribe Rekordbox: eso solo pasa con el boton "Escribir en Rekordbox".
setlocal
title Progressive House Analyzer (servidor propio)
cd /d "%~dp0frontend"

set "PHA_PORT=5173"
set "PORTABLE_NODE=%~dp0.tools\node-v24.20.0-win-x64\node.exe"

rem --- Elegir Node: primero el propio de PHA, despues el de Windows como respaldo ---
set "NODE_EXE="
if exist "%PORTABLE_NODE%" set "NODE_EXE=%PORTABLE_NODE%"
if not defined NODE_EXE (
  for /f "delims=" %%P in ('where node.exe 2^>nul') do if not defined NODE_EXE set "NODE_EXE=%%P"
)
if not defined NODE_EXE (
  echo No encuentro Node.js. Lo busque en:
  echo   - %PORTABLE_NODE% ^(el Node propio de PHA^)
  echo   - el PATH de Windows ^(comando: where node.exe^)
  echo Pedi ayuda para instalar o reparar Node.js.
  pause
  exit /b 1
)
echo Usando Node: "%NODE_EXE%"
"%NODE_EXE%" --version

rem --- npm se llama con su RUTA COMPLETA (mismo motivo que iniciar_pha.bat: con call "npm" a secas, npm.cmd busca
rem     sus archivos en la carpeta actual en vez de en la suya, y falla con "Cannot find module ...npm-cli.js"). ---
set "NPM="
for /f "delims=" %%P in ('where npm.cmd 2^>nul') do if not defined NPM set "NPM=%%P"
if not defined NPM if exist "%~dp0.tools\node-v24.20.0-win-x64\npm.cmd" set "NPM=%~dp0.tools\node-v24.20.0-win-x64\npm.cmd"
if not defined NPM (
  echo No encuentro npm ^(viene con Node.js^). Lo busque en:
  echo   - el PATH de Windows ^(comando: where npm.cmd^)
  echo   - %~dp0.tools\node-v24.20.0-win-x64\npm.cmd
  echo Pedi ayuda para instalar o reparar Node.js.
  pause
  exit /b 1
)

if not exist "node_modules" (
  echo Falta la carpeta frontend\node_modules. Pedi ayuda para prepararla.
  pause
  exit /b 1
)

rem --- ¿El codigo cambio desde el ultimo empaquetado? Si el paquete no existe, o cualquier archivo fuente es mas
rem     nuevo que lo ya compilado, recompila sola antes de arrancar - nunca sirve una version vieja sin avisar. ---
echo Verificando si el paquete esta al dia...
rem IMPORTANTE: un nombre de archivo suelto (sin ".\" adelante) combinado con -Recurse hace que PowerShell lo trate
rem como un PATRON de busqueda recursivo, no como "ese archivo en esta carpeta" - "app.html" tambien encontraria
rem dist\app.html, y "package.json" tambien dist-server\package.json, ensuciando la comparacion. Por eso las
rem carpetas (recursivas) y los archivos sueltos (Get-Item, sin Recurse) se miden por separado.
powershell -NoProfile -Command ^
  "$ErrorActionPreference = 'Stop';" ^
  "$srcDirs = @('src','devserver','server') | Where-Object { Test-Path $_ -PathType Container };" ^
  "$srcFiles = @('app.html','vite.config.ts','package.json','tsconfig.app.json','tsconfig.json','tsconfig.node.json','tsconfig.server.json') | Where-Object { Test-Path $_ -PathType Leaf };" ^
  "$dirTimes = Get-ChildItem -Path $srcDirs -Recurse -File -ErrorAction SilentlyContinue | Select-Object -ExpandProperty LastWriteTimeUtc;" ^
  "$fileTimes = $srcFiles | ForEach-Object { (Get-Item $_).LastWriteTimeUtc };" ^
  "$newestSrc = ($dirTimes + $fileTimes | Measure-Object -Maximum).Maximum;" ^
  "$serverBuilt = Get-Item 'dist-server\server\phaServer.js' -ErrorAction SilentlyContinue;" ^
  "$appBuilt = Get-Item 'dist\app.html' -ErrorAction SilentlyContinue;" ^
  "if (-not $serverBuilt -or -not $appBuilt) { exit 1 };" ^
  "if ($newestSrc -gt $serverBuilt.LastWriteTimeUtc -or $newestSrc -gt $appBuilt.LastWriteTimeUtc) { exit 1 } else { exit 0 }"
if errorlevel 1 (
  echo El codigo cambio desde el ultimo empaquetado ^(o todavia no se empaqueto^): compilando ahora...
  call "%NPM%" run build
  if errorlevel 1 (
    echo.
    echo No se pudo compilar. Revisa el error de arriba y pedi ayuda si hace falta.
    pause
    exit /b 1
  )
  echo Compilado.
) else (
  echo El paquete ya esta al dia, no hace falta compilar.
)

echo Iniciando la app ^(servidor propio^) en http://localhost:%PHA_PORT%/app.html ...
echo ^(Se abre el navegador solo. Para apagar la app, cerra esta ventana.^)
start "" /min cmd /c "timeout /t 3 /nobreak >nul & start "" http://localhost:%PHA_PORT%/app.html"
"%NODE_EXE%" dist-server\server\phaServer.js --port %PHA_PORT%
if errorlevel 1 (
  echo.
  echo La app no pudo iniciar. Si dice que el puerto %PHA_PORT% esta ocupado, cerra la otra ventana de la app y volve a probar.
)
pause
