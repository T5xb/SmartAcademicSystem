@echo off
rem Starts Rushd (chatbot + schedule pages) and opens it in the browser.
rem Keep this window open while using the chat; close it to stop the server.
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo [!] .venv is missing. Run:  python -m uv sync
  pause
  exit /b 1
)

if not exist "backend\.env" (
  echo [!] backend\.env is missing: the server needs it for the database and the chatbot keys.
  echo     Copy backend\.env.example to backend\.env and fill in the team's values.
  pause
  exit /b 1
)

rem Embeddings need Ollama (bge-m3). Start it if it isn't running yet.
curl -s http://127.0.0.1:11434/api/version >nul 2>&1
if errorlevel 1 (
  echo Starting Ollama...
  start "" "%LOCALAPPDATA%\Programs\Ollama\ollama app.exe"
  timeout /t 5 /nobreak >nul
)

echo Starting Rushd on http://localhost:8000 ...
".venv\Scripts\python.exe" main.py --open %*
pause
