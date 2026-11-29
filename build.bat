@echo off
REM Builds dist\Mownload\Mownload.exe  (needs: pip install -r requirements.txt pyinstaller)
cd /d "%~dp0"
set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not exist "%PY%" set "PY=python"

REM make sure the icon and the bundled ffmpeg exist
if not exist "assets\mownload.ico" "%PY%" make_icon.py
if not exist "bin\ffmpeg.exe" "%PY%" -c "import engine"

"%PY%" -m PyInstaller --noconfirm --clean --windowed --name Mownload ^
  --icon "%~dp0assets\mownload.ico" ^
  --add-data "%~dp0assets\mownload.ico;assets" ^
  --add-data "%~dp0assets\mownload.png;assets" ^
  --add-data "%~dp0bin\ffmpeg.exe;bin" ^
  --collect-data customtkinter --collect-submodules yt_dlp --collect-all yt_dlp_ejs ^
  --workpath build --specpath build ^
  app.py
echo.
echo Done: dist\Mownload\Mownload.exe
pause
