@echo off
chcp 65001 >nul
cd /d "%~dp0"
where py >nul 2>nul && (set PY=py) || (set PY=python)
%PY% --version >nul 2>nul || (
  echo Python nao encontrado. Instale em https://www.python.org/downloads/ marcando "Add python.exe to PATH".
  pause
  exit /b 1
)
%PY% -m pip install --quiet --disable-pip-version-check -r requirements.txt
if not exist leads.txt if not exist leads.xlsx (
  echo Coloque a lista em leads.txt ou leads.xlsx nesta pasta, um lead por linha.
  pause
  exit /b 1
)
if exist leads.xlsx (set ENTRADA=leads.xlsx) else (set ENTRADA=leads.txt)
%PY% leads_djen.py %ENTRADA% %*
pause
