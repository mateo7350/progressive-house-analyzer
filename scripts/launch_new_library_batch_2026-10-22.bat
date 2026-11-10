@echo off
setlocal
set ROOT=C:\progressive-house-analyzer
set PS1=%ROOT%\scripts\run_new_library_batch_2026-10-22.ps1
set PIDFILE=%ROOT%\scripts\batch_run_2026-10-22.pid
set OUTLOG=%ROOT%\scripts\batch_run_2026-10-22.stdout.log
set ERRLOG=%ROOT%\scripts\batch_run_2026-10-22.stderr.log
set LAUNCHERR=%ROOT%\scripts\batch_run_2026-10-22.launch_error.log
powershell -NoProfile -ExecutionPolicy Bypass -Command "try { $p = Start-Process -FilePath 'powershell.exe' -ArgumentList '-NoProfile','-ExecutionPolicy','Bypass','-File','%PS1%' -WindowStyle Hidden -PassThru -RedirectStandardOutput '%OUTLOG%' -RedirectStandardError '%ERRLOG%'; $p.Id | Out-File -FilePath '%PIDFILE%' -Encoding ascii } catch { $_ | Out-String | Out-File -FilePath '%LAUNCHERR%' -Encoding utf8 }"
exit
