"""Dev launcher: patches redis to use fakeredis so the auth service's
token-revocation store works without a real Redis server.

Also sets OLLAMA_BASE_URL to the local Ollama-compatible server so the
AI gateway can use the local LLM instead of offline fallback.
"""
import os
import sys

# Point the AI gateway at the local Ollama-compatible server
os.environ["OLLAMA_BASE_URL"] = "http://localhost:11434"
os.environ["LLM_BACKEND"] = "ollama"
os.environ["LOCAL_MODEL_AUTOSTART"] = "true"
os.environ["LOCAL_MODEL_NAMES"] = "llama3"

# Patch redis module to use fakeredis before the app imports it
import fakeredis
import redis as _redis_module

# Replace the Redis client class with a fakeredis-backed one
class _FakeRedis(fakeredis.FakeRedis):
    def __init__(self, *args, **kwargs):
        kwargs.pop('host', None)
        kwargs.pop('port', None)
        kwargs.pop('db', None)
        kwargs.pop('password', None)
        kwargs.pop('decode_responses', None)
        super().__init__(decode_responses=kwargs.pop('decode_responses', True))

_redis_module.Redis = _FakeRedis
_redis_module.StrictRedis = _FakeRedis

# Now start the app
from app import app
import uvicorn

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
