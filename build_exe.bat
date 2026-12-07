@echo off
chcp 65001 >nul
title PC Monitor X - EXE Builder
cd /d "%~dp0"

echo ========================================
echo        PC Monitor X - Build EXE
echo ========================================
echo.

python -m pip install --upgrade pip
if errorlevel 1 goto error

python -m pip install -r requirements.txt pyinstaller
if errorlevel 1 goto error

python -m PyInstaller --noconfirm --clean --onefile --windowed --name PC-Monitor-X --collect-all PySide6 --hidden-import psutil main.py
if errorlevel 1 goto error

echo.
echo ГОТОВО! EXE находится здесь:
echo %CD%\dist\PC-Monitor-X.exe
echo.
pause
exit /b 0

:error
echo.
echo Не удалось собрать EXE. Проверьте установленный Python и подключение к интернету.
pause
exit /b 1
