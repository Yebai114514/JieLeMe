from typing import Any, Optional
from datetime import datetime, timedelta
from collections import OrderedDict
from threading import Lock
from .config import settings
from .logger import logger


class LRUCache:
    def __init__(self, max_size: int = 1000, ttl: int = 300):
        self.max_size = max_size
        self.ttl = ttl
        self._cache: OrderedDict = OrderedDict()
        self._timestamps: dict = {}
        self._lock = Lock()
        
    def get(self, key: str) -> Optional[Any]:
        with self._lock:
            if key not in self._cache:
                return None
            
            if self._is_expired(key):
                self._remove(key)
                return None
            
            self._cache.move_to_end(key)
            return self._cache[key]
    
    def set(self, key: str, value: Any, ttl: Optional[int] = None) -> None:
        with self._lock:
            if key in self._cache:
                self._remove(key)
            
            while len(self._cache) >= self.max_size:
                self._cache.popitem(last=False)
                oldest_key = next(iter(self._timestamps))
                del self._timestamps[oldest_key]
            
            self._cache[key] = value
            self._timestamps[key] = {
                'created_at': datetime.now(),
                'ttl': ttl or self.ttl
            }
    
    def delete(self, key: str) -> None:
        with self._lock:
            self._remove(key)
    
    def clear(self) -> None:
        with self._lock:
            self._cache.clear()
            self._timestamps.clear()
    
    def _is_expired(self, key: str) -> bool:
        if key not in self._timestamps:
            return True
        
        info = self._timestamps[key]
        elapsed = (datetime.now() - info['created_at']).total_seconds()
        return elapsed > info['ttl']
    
    def _remove(self, key: str) -> None:
        if key in self._cache:
            del self._cache[key]
        if key in self._timestamps:
            del self._timestamps[key]
    
    def get_stats(self) -> dict:
        with self._lock:
            return {
                'size': len(self._cache),
                'max_size': self.max_size,
                'ttl': self.ttl
            }


cache = LRUCache(
    max_size=settings.CACHE_MAX_SIZE,
    ttl=settings.CACHE_TTL
) if settings.CACHE_ENABLED else None


def cache_key(*args, **kwargs) -> str:
    parts = [str(arg) for arg in args]
    parts.extend(f"{k}={v}" for k, v in sorted(kwargs.items()))
    return ":".join(parts)


def cached(prefix: str, ttl: Optional[int] = None):
    def decorator(func):
        def wrapper(*args, **kwargs):
            if not settings.CACHE_ENABLED or cache is None:
                return func(*args, **kwargs)
            
            key = f"{prefix}:{cache_key(*args, **kwargs)}"
            
            result = cache.get(key)
            if result is not None:
                logger.debug(f"Cache hit for key: {key}")
                return result
            
            result = func(*args, **kwargs)
            cache.set(key, result, ttl)
            logger.debug(f"Cache set for key: {key}")
            return result
        
        return wrapper
    return decorator
