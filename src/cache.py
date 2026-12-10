import json
import logging

import fakeredis

logger = logging.getLogger(__name__)

TTL_SECONDS = 90


class DataCache:
    def __init__(self):
        self.client = fakeredis.FakeRedis(decode_responses=True)

    def make_key(self, endpoint, params):
        """Key = endpoint + every parameter that affects the result.

        Lists are sorted and empty/None values dropped so equivalent requests
        share one key (category=[Tea, Coffee] == [Coffee, Tea]).
        """
        clean = {}
        for name, value in params.items():
            if value is None or value == []:
                continue
            clean[name] = sorted(value) if isinstance(value, (list, tuple)) else value
        return f"data:{endpoint}:{json.dumps(clean, sort_keys=True)}"

    def get(self, endpoint, params):
        """Return the cached response (dict or list), or None on a miss."""
        key = self.make_key(endpoint, params)
        value = self.client.get(key)
        if value is None:
            logger.debug(f"Cache MISS: {key}")
            return None
        logger.debug(f"Cache HIT: {key}")
        return json.loads(value)

    def set(self, endpoint, params, response):
        """Cache a JSON-serializable response for TTL_SECONDS."""
        key = self.make_key(endpoint, params)
        self.client.set(key, json.dumps(response), ex=TTL_SECONDS)
        logger.debug(f"Cached result: {key}")

    def invalidate(self):
        """Clear every cached response (called after the data changes)."""
        self.client.flushdb()
        logger.debug("Invalidated cache")
