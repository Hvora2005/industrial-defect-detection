@echo off
setlocal
cd /d "%~dp0"

if not exist "venv\Scripts\python.exe" (
    echo Project virtual environment not found at venv\Scripts\python.exe.
    echo Create it and install requirements first. See README.md.
    pause
    exit /b 1
)

echo Detecting the current network IP and creating a matching HTTPS certificate...
"venv\Scripts\python.exe" "backend\generate_cert.py"
if errorlevel 1 (
    echo Certificate generation failed.
    pause
    exit /b 1
)

echo.
echo Find this computer's current IPv4 address with ipconfig.
echo On a device on the same Wi-Fi, open https://YOUR-IP:8000
echo Keep this window open while using the app. Press Ctrl+C to stop.
echo.
cd /d "%~dp0backend"
"..\venv\Scripts\python.exe" -m uvicorn main:app --host 0.0.0.0 --port 8000 --ssl-keyfile certs\key.pem --ssl-certfile certs\cert.pem
pause
