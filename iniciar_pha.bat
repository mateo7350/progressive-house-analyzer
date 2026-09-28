@echo off
rem Inicia la app de Progressive House Analyzer (servidor local + navegador).
rem Cerrar esta ventana apaga la app. No abre ni escribe Rekordbox: eso solo pasa con el boton "Escribir en Rekordbox".
setlocal
title Progressive House Analyzer
cd /d "%~dp0frontend"

rem npm se llama con su RUTA COMPLETA: con call "npm" (entre comillas y sin ruta), cmd hace que el npm.cmd
rem busque sus archivos en la carpeta actual (frontend) en vez de en la suya, y falla con "Cannot find module ...npm-cli.js".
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
for %%D in ("%NPM%") do set "NODE_DIR=%%~dpD"
if not exist "%NODE_DIR%node.exe" (
  where node >nul 2>nul || (
    echo No encuentro Node.js ^(node.exe^). Lo busque junto a npm en "%NODE_DIR%" y en el PATH de Windows.
    echo Pedi ayuda para instalar o reparar Node.js.
    pause
    exit /b 1
  )
)
call "%NPM%" --version >nul 2>nul
if errorlevel 1 (
  echo Encontre npm en "%NPM%", pero no funciona ^(fallo "npm --version"^).
  echo Probablemente la instalacion de Node.js esta danada. Pedi ayuda con este mensaje.
  pause
  exit /b 1
)
echo Usando npm: %NPM%

if not exist "node_modules" (
  echo Falta la carpeta frontend\node_modules. Pedi ayuda para prepararla.
  pause
  exit /b 1
)

echo Iniciando la app en http://localhost:5173/app.html ...
echo (Se abre el navegador solo. Para apagar la app, cerra esta ventana.)
start "" /min cmd /c "timeout /t 5 /nobreak >nul & start "" http://localhost:5173/app.html"
call "%NPM%" run dev -- --port 5173 --strictPort
if errorlevel 1 (
  echo.
  echo La app no pudo iniciar. Si dice que el puerto 5173 esta ocupado, cerra la otra ventana de la app y volve a probar.
)
pause
