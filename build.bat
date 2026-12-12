@echo off
setlocal

echo ============================================
echo   Code Agent  --  Build Script
echo ============================================
echo.

echo [1/3] Installing dependencies...
pip install -r requirements.txt
if errorlevel 1 (
    echo.
    echo ERROR: pip install failed.
    goto :fail
)

echo.
echo [2/3] Building CodeAgent.exe (single-file, no console)...
pyinstaller ^
    --onefile ^
    --windowed ^
    --name CodeAgent ^
    --paths src ^
    --collect-all customtkinter ^
    --hidden-import customtkinter ^
    --hidden-import openai ^
    --hidden-import yaml ^
    --hidden-import tkinter ^
    --hidden-import tkinter.ttk ^
    --hidden-import tkinter.filedialog ^
    src/main.py
if errorlevel 1 (
    echo.
    echo ERROR: PyInstaller build failed.
    goto :fail
)

echo.
echo [3/3] Build complete!
echo.
echo   Executable : dist\CodeAgent.exe
echo   Double-click it to run -- no Python required.
echo.
goto :end

:fail
echo.
echo Build FAILED. See output above.
pause
exit /b 1

:end
pause
