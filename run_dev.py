"""Dev launcher: patches redis to use fakeredis so the auth service's
token-revocation store works without a real Redis server.

The auth service fails closed when it cannot reach Redis for token
revocation checks. In development we substitute fakeredis (in-memory)
so the platform is fully functional without a Redis deployment.
"""
import sys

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
