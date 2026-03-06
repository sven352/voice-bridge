cd /home/wallau/Documents/Projects/voice-bridge
source .venv/bin/activate
uvicorn voice_bridge.main:app --host 0.0.0.0 --port 8000 --reload --log-level info 2>&1


cd /home/wallau/Documents/Projects/voice-bridge/client
npm run dev


