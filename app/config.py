import os
import secrets
from typing import Optional
from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    APP_NAME: str = "戒了吗"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = False
    
    DB_PATH: str = "jieleme.db"
    DB_POOL_SIZE: int = 20
    DB_MAX_OVERFLOW: int = 10
    
    CACHE_ENABLED: bool = True
    CACHE_TTL: int = 300
    CACHE_MAX_SIZE: int = 1000
    
    LOG_LEVEL: str = "INFO"
    LOG_FORMAT: str = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
    
    SECRET_KEY: str = secrets.token_urlsafe(32)
    SESSION_SECRET: str = secrets.token_urlsafe(32)
    SESSION_MAX_AGE: int = 86400 * 30
    
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_REQUESTS: int = 100
    RATE_LIMIT_PERIOD: int = 60
    
    CSRF_ENABLED: bool = True
    CSRF_TOKEN_EXPIRY: int = 3600
    
    HTTPS_ENABLED: bool = False
    SSL_CERT_PATH: str = ""
    SSL_KEY_PATH: str = ""
    
    SECURE_COOKIES: bool = True
    COOKIE_SAMESITE: str = "lax"
    
    PASSWORD_MIN_LENGTH: int = 6
    PASSWORD_MAX_LENGTH: int = 128
    PASSWORD_BCRYPT_ROUNDS: int = 12
    
    MAX_LOGIN_ATTEMPTS: int = 5
    LOGIN_LOCKOUT_DURATION: int = 900
    
    API_KEY_HEADER: str = "X-API-Key"
    
    @property
    def is_production(self) -> bool:
        return not self.DEBUG
    
    @property
    def cookie_secure(self) -> bool:
        return self.HTTPS_ENABLED or self.is_production
    
    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


@lru_cache()
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
