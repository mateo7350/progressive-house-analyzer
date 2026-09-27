@echo off
rem Inicia la app de Progressive House Analyzer (servidor local + navegador).
rem Cerrar esta ventana apaga la app. No abre ni escribe Rekordbox: eso solo pasa con el boton "Escribir en Rekordbox".
setlocal
title Progressive House Analyzer
cd /d "%~dp0frontend"

set "NPM=npm"
where npm >nul 2>nul
if errorlevel 1 (
  if exist "%~dp0.tools\node-v24.20.0-win-x64\npm.cmd" (
    set "NPM=%~dp0.tools\node-v24.20.0-win-x64\npm.cmd"
  ) else (
    echo No encuentro Node.js ni la carpeta .tools. Pedi ayuda para prepararlo.
    pause
    exit /b 1
  )
)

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
