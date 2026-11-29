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
if exist leads.xlsx (set ENTRADA=leads.xlsx) else if exist leads.txt (set ENTRADA=leads.txt) else (
  echo Nenhuma lista encontrada: abrindo a DEMONSTRACAO com nomes ficticios.
  echo Para a busca real, coloque leads.txt ou leads.xlsx nesta pasta.
  %PY% painel.py --demo %*
  pause
  exit /b 0
)
echo O painel vai abrir no navegador. Deixe esta janela aberta enquanto a busca roda.
%PY% painel.py %ENTRADA% %*
pause
