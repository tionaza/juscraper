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
echo Abrindo o ANDAR 2 (captacao pelo Instagram) no navegador. Deixe esta janela aberta.
echo O andar nao entra no Instagram: ele escreve, voce aprova, copia e posta.
%PY% painel.py --andar 2 %*
pause
