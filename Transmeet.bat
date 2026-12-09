@echo off
rem Transmeet on this PC.
rem   Double-click:          starts the server in its own window ("Transmeet server", which shows
rem                          its log), waits until the models are loaded, then opens the website.
rem                          If it is already running, it only opens the website.
rem   Transmeet.bat server   runs the server in this window (used by that window and by VS Code).
rem To stop Transmeet, close the "Transmeet server" window (or Ctrl+C in it).
cd /d "%~dp0"
if /i "%~1"=="server" goto server
title Transmeet
set "URL=http://localhost:8000"

netstat -ano | findstr /r /c:":8000 .*LISTENING" >nul || goto start
echo Transmeet is already running on this PC (in a "Transmeet server" window or in VS Code).
goto ready

:start
echo Starting the Transmeet server on this PC in a new window...
echo Loading the speech and translation models takes about a minute.
rem /k keeps the window open if the server stops, so an error stays readable
start "Transmeet server" cmd /k ""%~f0" server"

:ready
rem the translator loads last; wait for it so the first caption is not untranslated
set /a tries=0
:wait
curl -s -m 2 %URL%/api/health 2>nul | findstr /r /c:"translator.:true" >nul && goto open
set /a tries+=1
if %tries% geq 150 (
  echo Transmeet did not start within 5 minutes. Look at the "Transmeet server" window for the error.
  pause
  exit /b 1
)
ping -n 3 127.0.0.1 >nul
goto wait

:open
echo Transmeet is ready: %URL%
start "" %URL%
rem leave this message up for a moment, then close
ping -n 4 127.0.0.1 >nul
exit /b 0


rem ======================================================================== the server
:server
title Transmeet server
rem one copy only: a second one could not get port 8000 and would just waste GPU memory
netstat -ano | findstr /r /c:":8000 .*LISTENING" >nul && (
  echo Transmeet is already running at http://localhost:8000 - not starting a second copy.
  exit /b 0
)
rem speech and translation on the NVIDIA GPU; no model downloads at start
set "NV=C:\tm-venv\Lib\site-packages\nvidia"
set "PATH=%NV%\cublas\bin;%NV%\cudnn\bin;%PATH%"
set MODEL_DIR=C:\tm-models
set HTTPS=true
set CERT_DIR=C:\tm-models\cert
set WHISPER_DEVICE=cuda
set WHISPER_COMPUTE=int8_float16
set WHISPER_MODEL=large-v3
set WHISPER_MODEL_BY_LANG=en=large-v3,hi=digikar/vasista22-whisper-hindi-large-v2-ct2-int8
set BEAM_SIZE=5
rem latency: end a sentence after a 400 ms pause; live captions from 0.5 s of speech, every 0.6 s
set SILENCE_MS=400
set INTERIM_MS=600
set INTERIM_START_MS=500
rem translation: NLLB for sentences, LibreTranslate (CPU, this PC only) for short phrases
set MT_ENGINE=hybrid
set MT_MODEL=JustFrederik/nllb-200-distilled-1.3B-ct2-int8
set MT_BEAM=4
rem the 8 GB GPU cannot hold every model: once it overflows, Windows swaps GPU memory and
rem captions take 6+ s. NLLB (Spanish/French/German/Japanese sentences) runs on the CPU instead.
set MT_DEVICE=cpu
set MT_THREADS=8
set MT_INDIC_DEVICE=cuda
set LANGUAGES=en,hi,es,fr,de,ja
rem English <-> Hindi sentences: IndicTrans2 1B (AI4Bharat CT2 export; vocab checked against the official repos)
set MT_INDIC_EN=gaganmadan/IndicTrans2-preprint-ct2_int8
set MT_INDIC_TO_EN=AI-pro11/indictrans2-indic-en-ct2-int8
set LT_URL=http://127.0.0.1:5000
netstat -ano | findstr /r /c:":5000 .*LISTENING" >nul || start "LibreTranslate" /min C:\tm-venv\Scripts\libretranslate.exe --host 127.0.0.1 --port 5000 --load-only en,hi,es,fr,de,ja
set TTS_THREADS=4
set MAX_PEERS=6
set ASR_WORKERS=3
set STUN_URLS=
set HF_HUB_OFFLINE=1
set HF_HUB_DISABLE_TELEMETRY=1
C:\tm-venv\Scripts\python.exe -m app.serve
