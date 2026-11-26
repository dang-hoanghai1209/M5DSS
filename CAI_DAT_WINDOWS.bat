@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" py -3.12 -m venv .venv
if not exist ".venv\Scripts\python.exe" (
 echo Can Python 3.12. Neu dung Anaconda, lam theo README.
 pause
 exit /b 1
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
 echo Cai dat that bai. Kiem tra log tren.
 pause
 exit /b 1
)
echo Cai dat thanh cong. Mo CHAY_APP_WINDOWS.bat.
pause
