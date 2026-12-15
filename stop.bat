@echo off
rem Leallitja az osszes futo Post-it peldanyt (ha veletlenul tobb is fut).
powershell -NoProfile -Command ^
  "$n=0; for($i=0;$i -lt 10;$i++){ try { Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8765/api/shutdown' -ContentType 'application/json' -Body '{}' -TimeoutSec 2 | Out-Null; $n++; Start-Sleep -Milliseconds 700 } catch { break } }; Write-Host ('Leallitva: ' + $n + ' peldany')"
timeout /t 2 >nul
