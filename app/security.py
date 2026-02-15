import bcrypt
import secrets
import time
import hashlib
import hmac
from typing import Optional, Tuple
from datetime import datetime, timedelta
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from .config import settings
from .logger import logger


class PasswordHasher:
    _instance = None
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance
    
    def __init__(self):
        if self._initialized:
            return
        self._initialized = True
        self._rounds = 12
    
    def hash_password(self, password: str) -> str:
        salt = bcrypt.gensalt(rounds=self._rounds)
        hashed = bcrypt.hashpw(password.encode('utf-8'), salt)
        return hashed.decode('utf-8')
    
    def hash_password_sha256(self, password: str) -> str:
        return hashlib.sha256(password.encode()).hexdigest()
    
    def verify_password(self, password: str, hashed: str) -> bool:
        try:
            return bcrypt.checkpw(password.encode('utf-8'), hashed.encode('utf-8'))
        except Exception as e:
            logger.error(f"Password verification error: {e}")
            return False
    
    def verify_password_sha256(self, password: str, hashed: str) -> bool:
        try:
            return self.hash_password_sha256(password) == hashed
        except Exception as e:
            logger.error(f"SHA256 password verification error: {e}")
            return False
    
    def is_bcrypt_hash(self, hashed: str) -> bool:
        return hashed.startswith('$2b$')
    
    def needs_rehash(self, hashed: str) -> bool:
        try:
            return not hashed.startswith('$2b$')
        except:
            return True


password_hasher = PasswordHasher()


class CSRFProtection:
    _instance = None
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance
    
    def __init__(self):
        if self._initialized:
            return
        self._initialized = True
        self._secret_key = settings.SECRET_KEY
        self._serializer = URLSafeTimedSerializer(self._secret_key, salt='csrf')
        self._token_expiry = 3600
        self._tokens_cache = {}
    
    def generate_token(self, session_id: str = None) -> str:
        if session_id is None:
            session_id = secrets.token_hex(16)
        
        timestamp = int(time.time())
        data = f"{session_id}:{timestamp}"
        token = self._serializer.dumps(data)
        
        return token
    
    def validate_token(self, token: str, session_id: str = None, max_age: int = None) -> bool:
        if not token:
            return False
        
        max_age = max_age or self._token_expiry
        
        try:
            data = self._serializer.loads(token, max_age=max_age)
            
            if session_id:
                parts = data.split(':')
                if len(parts) >= 1:
                    token_session = parts[0]
                    if token_session != session_id:
                        return False
            
            return True
        except (BadSignature, SignatureExpired) as e:
            logger.warning(f"CSRF token validation failed: {e}")
            return False
    
    def get_token_expiry(self) -> int:
        return self._token_expiry


csrf_protection = CSRFProtection()


class SessionManager:
    _instance = None
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance
    
    def __init__(self):
        if self._initialized:
            return
        self._initialized = True
        self._secret_key = settings.SECRET_KEY
        self._serializer = URLSafeTimedSerializer(self._secret_key, salt='session')
        self._session_expiry = 86400 * 30
        self._sessions = {}
    
    def create_session(self, user_id: int, user_agent: str = '', ip: str = '') -> str:
        timestamp = int(time.time())
        session_data = {
            'user_id': user_id,
            'user_agent': user_agent[:200],
            'ip': ip,
            'created_at': timestamp,
            'expires_at': timestamp + self._session_expiry
        }
        
        session_token = self._serializer.dumps(session_data)
        
        self._sessions[session_token] = session_data
        
        return session_token
    
    def validate_session(self, session_token: str) -> Optional[dict]:
        if not session_token:
            return None
        
        try:
            session_data = self._serializer.loads(session_token, max_age=self._session_expiry)
            
            if session_data.get('expires_at', 0) < int(time.time()):
                self.invalidate_session(session_token)
                return None
            
            return session_data
        except (BadSignature, SignatureExpired) as e:
            logger.warning(f"Session validation failed: {e}")
            return None
    
    def invalidate_session(self, session_token: str) -> bool:
        if session_token in self._sessions:
            del self._sessions[session_token]
            return True
        return False
    
    def refresh_session(self, session_token: str) -> Optional[str]:
        session_data = self.validate_session(session_token)
        if not session_data:
            return None
        
        self.invalidate_session(session_token)
        
        return self.create_session(
            session_data['user_id'],
            session_data.get('user_agent', ''),
            session_data.get('ip', '')
        )


session_manager = SessionManager()


class SecurityHeaders:
    @staticmethod
    def get_security_headers() -> dict:
        return {
            'X-Content-Type-Options': 'nosniff',
            'X-Frame-Options': 'DENY',
            'X-XSS-Protection': '1; mode=block',
            'Strict-Transport-Security': 'max-age=31536000; includeSubDomains',
            'Content-Security-Policy': "default-src 'self'; script-src 'self' 'unsafe-inline' 'unsafe-eval' https://cdnjs.cloudflare.com; style-src 'self' 'unsafe-inline' https://cdnjs.cloudflare.com; font-src 'self' https://cdnjs.cloudflare.com; img-src 'self' data: https:; connect-src 'self'",
            'Referrer-Policy': 'strict-origin-when-cross-origin',
            'Permissions-Policy': 'geolocation=(), microphone=(), camera=()'
        }
    
    @staticmethod
    def get_cors_headers() -> dict:
        return {
            'Access-Control-Allow-Origin': '*',
            'Access-Control-Allow-Methods': 'GET, POST, PUT, DELETE, OPTIONS',
            'Access-Control-Allow-Headers': 'Content-Type, Authorization, X-CSRF-Token',
            'Access-Control-Max-Age': '86400'
        }


class RateLimitStore:
    _instance = None
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance
    
    def __init__(self):
        if self._initialized:
            return
        self._initialized = True
        self._store = {}
        self._cleanup_interval = 3600
        self._last_cleanup = time.time()
    
    def _cleanup(self):
        current_time = time.time()
        if current_time - self._last_cleanup > self._cleanup_interval:
            self._store = {
                k: v for k, v in self._store.items()
                if current_time - v.get('last_access', 0) < 3600
            }
            self._last_cleanup = current_time
    
    def increment(self, key: str, window: int = 60) -> int:
        self._cleanup()
        
        current_time = time.time()
        
        if key not in self._store:
            self._store[key] = {
                'count': 1,
                'window_start': current_time,
                'last_access': current_time
            }
            return 1
        
        entry = self._store[key]
        
        if current_time - entry['window_start'] > window:
            entry['count'] = 1
            entry['window_start'] = current_time
        else:
            entry['count'] += 1
        
        entry['last_access'] = current_time
        
        return entry['count']
    
    def get_count(self, key: str, window: int = 60) -> int:
        self._cleanup()
        
        if key not in self._store:
            return 0
        
        entry = self._store[key]
        current_time = time.time()
        
        if current_time - entry['window_start'] > window:
            return 0
        
        return entry['count']
    
    def reset(self, key: str) -> bool:
        if key in self._store:
            del self._store[key]
            return True
        return False


rate_limit_store = RateLimitStore()


class InputSanitizer:
    @staticmethod
    def sanitize_string(value: str, max_length: int = None) -> str:
        if not value:
            return ''
        
        sanitized = value.strip()
        
        if max_length:
            sanitized = sanitized[:max_length]
        
        return sanitized
    
    @staticmethod
    def sanitize_html(value: str) -> str:
        if not value:
            return ''
        
        dangerous_tags = ['<script', '</script', '<iframe', '</iframe', 'javascript:', 'onerror=', 'onload=']
        
        sanitized = value.lower()
        for tag in dangerous_tags:
            if tag in sanitized:
                return ''
        
        return value
    
    @staticmethod
    def sanitize_sql(value: str) -> str:
        if not value:
            return ''
        
        sql_keywords = ['DROP', 'DELETE', 'INSERT', 'UPDATE', 'SELECT', 'UNION', '--', ';']
        
        sanitized = value.upper()
        for keyword in sql_keywords:
            if keyword in sanitized:
                return ''
        
        return value


class IPSecurity:
    @staticmethod
    def is_private_ip(ip: str) -> bool:
        private_ranges = [
            '10.',
            '172.16.', '172.17.', '172.18.', '172.19.', '172.20.', '172.21.', '172.22.', '172.23.',
            '172.24.', '172.25.', '172.26.', '172.27.', '172.28.', '172.29.', '172.30.', '172.31.',
            '192.168.',
            '127.',
            '169.254.',
            '::1',
            'fc00:', 'fd00:',
            'fe80:'
        ]
        
        for private_range in private_ranges:
            if ip.startswith(private_range):
                return True
        
        return False
    
    @staticmethod
    def get_client_ip(request) -> str:
        forwarded_for = request.headers.get('X-Forwarded-For')
        if forwarded_for:
            ips = [ip.strip() for ip in forwarded_for.split(',')]
            for ip in ips:
                if not IPSecurity.is_private_ip(ip):
                    return ip
        
        real_ip = request.headers.get('X-Real-IP')
        if real_ip:
            return real_ip
        
        if request.client:
            return request.client.host
        
        return 'unknown'
    
    @staticmethod
    def is_suspicious_ip(ip: str) -> bool:
        suspicious_patterns = [
            '192.168.1.1',
            '10.0.0.1',
        ]
        
        return ip in suspicious_patterns


class IPFilter:
    _instance = None
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance
    
    def __init__(self):
        if self._initialized:
            return
        self._initialized = True
        self._blacklist = set()
        self._whitelist = set()
        self._load_lists()
    
    def _load_lists(self):
        # 这里可以从数据库或配置文件加载黑白名单
        # 暂时使用硬编码的示例
        self._whitelist.add('127.0.0.1')
        self._whitelist.add('::1')
    
    def add_to_blacklist(self, ip: str) -> bool:
        if ip in self._whitelist:
            return False
        self._blacklist.add(ip)
        return True
    
    def remove_from_blacklist(self, ip: str) -> bool:
        if ip in self._blacklist:
            self._blacklist.remove(ip)
            return True
        return False
    
    def add_to_whitelist(self, ip: str) -> bool:
        if ip in self._blacklist:
            self._blacklist.remove(ip)
        self._whitelist.add(ip)
        return True
    
    def remove_from_whitelist(self, ip: str) -> bool:
        if ip in self._whitelist:
            self._whitelist.remove(ip)
            return True
        return False
    
    def is_blacklisted(self, ip: str) -> bool:
        return ip in self._blacklist
    
    def is_whitelisted(self, ip: str) -> bool:
        return ip in self._whitelist
    
    def get_blacklist(self) -> list:
        return list(self._blacklist)
    
    def get_whitelist(self) -> list:
        return list(self._whitelist)


ip_filter = IPFilter()


class TokenGenerator:
    @staticmethod
    def generate_secure_token(length: int = 32) -> str:
        return secrets.token_hex(length)
    
    @staticmethod
    def generate_api_key() -> str:
        prefix = 'sk'
        random_part = secrets.token_urlsafe(32)
        return f"{prefix}_{random_part}"
    
    @staticmethod
    def generate_verification_code(length: int = 6) -> str:
        return ''.join([str(secrets.randbelow(10)) for _ in range(length)])
    
    @staticmethod
    def hash_token(token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()
    
    @staticmethod
    def verify_token_hash(token: str, hashed: str) -> bool:
        return hmac.compare_digest(TokenGenerator.hash_token(token), hashed)
