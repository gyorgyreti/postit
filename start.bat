@echo off
rem Post-it inditasa konzolablak nelkul. Elso inditaskor telepiti a PySide6-ot.
cd /d "%~dp0"
set "PY="
where py >nul 2>nul && set "PY=py"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY goto nopython

%PY% -c "import PySide6" >nul 2>nul
if errorlevel 1 (
  echo PySide6 telepitese, ez csak az elso alkalommal kell...
  %PY% -m pip install --user PySide6
  if errorlevel 1 goto pipfail
)

set "PYW=pythonw"
where pyw >nul 2>nul && set "PYW=pyw"
start "" %PYW% "%~dp0postit_server.py"
exit /b 0

:nopython
echo Nem talalhato Python. Telepitsd: https://www.python.org/downloads/
echo A telepitoben pipald be: "Add python.exe to PATH"
pause
exit /b 1

:pipfail
echo A PySide6 telepitese nem sikerult. Probald kezzel:  py -m pip install PySide6
pause
exit /b 1
