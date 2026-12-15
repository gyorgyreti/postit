@echo off
rem Leallitja az osszes futo Post-it peldanyt (ha veletlenul tobb is fut). A program a 8765-os
rem portot hasznalja, de ha az foglalt, a kovetkezo szabadot (8766, 8767, ...): ezeket is vegignezi.
powershell -NoProfile -Command ^
  "$n=0; foreach($p in 8765..8784){ for($i=0;$i -lt 10;$i++){ try { $v = Invoke-RestMethod -Uri ('http://127.0.0.1:' + $p + '/api/version') -TimeoutSec 1; if(-not $v.version){ break }; Invoke-RestMethod -Method Post -Uri ('http://127.0.0.1:' + $p + '/api/shutdown') -ContentType 'application/json' -Body '{}' -TimeoutSec 2 | Out-Null; $n++; Start-Sleep -Milliseconds 700 } catch { break } } }; Write-Host ('Leallitva: ' + $n + ' peldany')"
timeout /t 2 >nul
