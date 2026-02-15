import time
from typing import Callable
from datetime import datetime
from fastapi import Request, Response
from fastapi.responses import JSONResponse, HTMLResponse
from starlette.middleware.base import BaseHTTPMiddleware
from collections import defaultdict
from threading import Lock
from .config import settings
from .logger import logger, ActionLogger
from .security import csrf_protection, SecurityHeaders, rate_limit_store, IPSecurity


def check_user_banned(user_id: int) -> dict:
    from .database import get_db
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT * FROM bans 
            WHERE user_id = ? AND (end_time IS NULL OR end_time > ?)
            ORDER BY created_at DESC LIMIT 1
        ''', (user_id, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
        ban = cursor.fetchone()
        return dict(ban) if ban else None


class RateLimiter:
    def __init__(self, requests: int = 100, period: int = 60):
        self.requests = requests
        self.period = period
        self._clients: dict = defaultdict(list)
        self._lock = Lock()
    
    def is_allowed(self, client_id: str) -> bool:
        with self._lock:
            now = time.time()
            requests = self._clients[client_id]
            
            requests[:] = [t for t in requests if now - t < self.period]
            
            if len(requests) >= self.requests:
                return False
            
            requests.append(now)
            return True
    
    def get_remaining(self, client_id: str) -> int:
        with self._lock:
            now = time.time()
            requests = self._clients[client_id]
            requests[:] = [t for t in requests if now - t < self.period]
            return max(0, self.requests - len(requests))


rate_limiter = RateLimiter(
    requests=settings.RATE_LIMIT_REQUESTS,
    period=settings.RATE_LIMIT_PERIOD
) if settings.RATE_LIMIT_ENABLED else None


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        response = await call_next(request)
        
        security_headers = SecurityHeaders.get_security_headers()
        for header, value in security_headers.items():
            response.headers[header] = value
        
        return response


class PerformanceMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        start_time = time.time()
        
        response = await call_next(request)
        
        process_time = (time.time() - start_time) * 1000
        
        response.headers["X-Process-Time"] = f"{process_time:.2f}ms"
        
        if process_time > 1000:
            user_id = request.cookies.get("user_id")
            client_ip = IPSecurity.get_client_ip(request)
            ActionLogger.slow_request(
                user_id, client_ip,
                request.method, request.url.path, process_time
            )
        
        return response


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        if not settings.RATE_LIMIT_ENABLED or rate_limiter is None:
            return await call_next(request)
        
        client_id = IPSecurity.get_client_ip(request)
        
        if request.cookies.get("user_id"):
            client_id = f"user:{request.cookies.get('user_id')}"
        
        if not rate_limiter.is_allowed(client_id):
            ActionLogger.rate_limit(
                IPSecurity.get_client_ip(request),
                request.url.path,
                settings.RATE_LIMIT_REQUESTS
            )
            return JSONResponse(
                status_code=429,
                content={
                    "error": "Too many requests, please try again later",
                    "remaining": 0
                }
            )
        
        response = await call_next(request)
        response.headers["X-RateLimit-Remaining"] = str(
            rate_limiter.get_remaining(client_id)
        )
        
        return response





class CSRFMiddleware(BaseHTTPMiddleware):
    EXEMPT_PATHS = [
        "/api/",
        "/static/",
        "/health",
        "/login",
        "/register",
        "/logout",
    ]
    
    EXEMPT_METHODS = ["GET", "HEAD", "OPTIONS", "TRACE"]
    
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        if not settings.CSRF_ENABLED:
            return await call_next(request)
        
        if request.method in self.EXEMPT_METHODS:
            return await call_next(request)
        
        for exempt_path in self.EXEMPT_PATHS:
            if request.url.path.startswith(exempt_path):
                return await call_next(request)
        
        csrf_token = request.headers.get("X-CSRF-Token")
        
        if not csrf_token:
            form_data = None
            try:
                form_data = await request.form()
                csrf_token = form_data.get("csrf_token")
            except:
                pass
        
        if not csrf_token:
            user_id = request.cookies.get("user_id")
            client_ip = IPSecurity.get_client_ip(request)
            ActionLogger.security(
                user_id, client_ip, "CSRF validation failed",
                {"path": request.url.path, "method": request.method, "reason": "token_missing"}
            )
            return JSONResponse(
                status_code=403,
                content={"error": "CSRF token missing"}
            )
        
        session_id = request.cookies.get("session_id")
        
        if not csrf_protection.validate_token(csrf_token, session_id):
            user_id = request.cookies.get("user_id")
            client_ip = IPSecurity.get_client_ip(request)
            ActionLogger.security(
                user_id, client_ip, "CSRF validation failed",
                {"path": request.url.path, "method": request.method, "reason": "token_invalid"}
            )
            return JSONResponse(
                status_code=403,
                content={"error": "CSRF token invalid"}
            )
        
        return await call_next(request)


class BanCheckMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        user_id = request.cookies.get("user_id")
        
        if user_id:
            ban_info = check_user_banned(int(user_id))
            if ban_info:
                client_ip = IPSecurity.get_client_ip(request)
                ActionLogger.security(
                    user_id, client_ip, "Banned user access attempt",
                    {"ban_reason": ban_info.get("reason"), "ban_end": ban_info.get("end_time")}
                )
                response = JSONResponse(
                    status_code=403,
                    content={
                        "error": "Your account has been banned",
                        "reason": ban_info.get("reason", ""),
                        "end_time": ban_info.get("end_time", "")
                    }
                )
                response.delete_cookie("user_id")
                return response
        
        return await call_next(request)


class ErrorHandlingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        try:
            return await call_next(request)
        except Exception as e:
            user_id = request.cookies.get("user_id")
            client_ip = IPSecurity.get_client_ip(request)
            ActionLogger.error(
                user_id, client_ip,
                type(e).__name__, str(e),
                {"path": request.url.path, "method": request.method}
            )
            return JSONResponse(
                status_code=500,
                content={"error": "Internal server error"}
            )


class LoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        start_time = time.time()
        
        user_id = request.cookies.get("user_id")
        client_ip = IPSecurity.get_client_ip(request)
        user_agent = request.headers.get("user-agent", "unknown")
        
        ActionLogger.request(
            user_id, client_ip,
            request.method, request.url.path,
            0, 0, user_agent
        )
        
        response = await call_next(request)
        
        process_time = (time.time() - start_time) * 1000
        
        ActionLogger.request(
            user_id, client_ip,
            request.method, request.url.path,
            response.status_code, process_time, user_agent
        )
        
        return response


class IPWhitelistMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, whitelist: list = None, protected_paths: list = None):
        super().__init__(app)
        self.whitelist = whitelist or []
        self.protected_paths = protected_paths or ["/admin"]
    
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        if not self.whitelist:
            return await call_next(request)
        
        is_protected = any(
            request.url.path.startswith(path) for path in self.protected_paths
        )
        
        if not is_protected:
            return await call_next(request)
        
        client_ip = IPSecurity.get_client_ip(request)
        
        if client_ip not in self.whitelist:
            user_id = request.cookies.get("user_id")
            ActionLogger.security(
                user_id, client_ip, "IP whitelist blocked",
                {"path": request.url.path, "client_ip": client_ip}
            )
            return JSONResponse(
                status_code=403,
                content={"error": "Access denied"}
            )
        
        return await call_next(request)


class RequestValidationMiddleware(BaseHTTPMiddleware):
    MAX_CONTENT_LENGTH = 10 * 1024 * 1024
    
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        content_length = request.headers.get("content-length")
        
        if content_length:
            try:
                length = int(content_length)
                if length > self.MAX_CONTENT_LENGTH:
                    user_id = request.cookies.get("user_id")
                    client_ip = IPSecurity.get_client_ip(request)
                    ActionLogger.security(
                        user_id, client_ip, "Request body too large",
                        {"content_length": length, "max_allowed": self.MAX_CONTENT_LENGTH}
                    )
                    return JSONResponse(
                        status_code=413,
                        content={"error": "Request body too large"}
                    )
            except ValueError:
                pass
        
        return await call_next(request)


class CORSMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, allow_origins: list = None, allow_methods: list = None, allow_headers: list = None):
        super().__init__(app)
        self.allow_origins = allow_origins or ["*"]
        self.allow_methods = allow_methods or ["GET", "POST", "PUT", "DELETE", "OPTIONS"]
        self.allow_headers = allow_headers or ["Content-Type", "Authorization", "X-CSRF-Token"]
    
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        if request.method == "OPTIONS":
            response = JSONResponse(content={})
        else:
            response = await call_next(request)
        
        origin = request.headers.get("origin", "*")
        
        if "*" in self.allow_origins or origin in self.allow_origins:
            response.headers["Access-Control-Allow-Origin"] = origin if origin in self.allow_origins else "*"
        
        response.headers["Access-Control-Allow-Methods"] = ", ".join(self.allow_methods)
        response.headers["Access-Control-Allow-Headers"] = ", ".join(self.allow_headers)
        response.headers["Access-Control-Max-Age"] = "86400"
        
        return response





class LoginAttemptMiddleware(BaseHTTPMiddleware):
    MAX_ATTEMPTS = 5
    LOCKOUT_DURATION = 900
    
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        if request.url.path not in ["/login", "/register"] or request.method != "POST":
            return await call_next(request)
        
        client_ip = IPSecurity.get_client_ip(request)
        
        attempts = rate_limit_store.get_count(f"login_attempts:{client_ip}", window=self.LOCKOUT_DURATION)
        
        if attempts >= self.MAX_ATTEMPTS:
            ActionLogger.security(
                None, client_ip, "Account locked",
                {"attempts": attempts, "lockout_duration": self.LOCKOUT_DURATION}
            )
            return JSONResponse(
                status_code=429,
                content={
                    "error": "Too many login attempts, please try again later",
                    "retry_after": self.LOCKOUT_DURATION
                }
            )
        
        response = await call_next(request)
        
        if response.status_code == 200:
            rate_limit_store.reset(f"login_attempts:{client_ip}")
        else:
            rate_limit_store.increment(f"login_attempts:{client_ip}", window=self.LOCKOUT_DURATION)
            ActionLogger.security(
                None, client_ip, "Failed login attempt",
                {"attempts": attempts + 1, "path": request.url.path}
            )
        
        return response
