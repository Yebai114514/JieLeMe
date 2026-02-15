import os
from typing import Generator, Optional, Any, Dict
from datetime import datetime, timedelta
import hashlib
from contextlib import contextmanager
from fastapi import Request
from .config import settings
from .logger import logger

try:
    import pymysql
    pymysql.install_as_MySQLdb()
    MYSQL_AVAILABLE = True
except ImportError:
    MYSQL_AVAILABLE = False

try:
    import sqlite3
    SQLITE_AVAILABLE = True
except ImportError:
    SQLITE_AVAILABLE = False


class DatabaseConfig:
    DB_TYPE = os.getenv("DB_TYPE", "sqlite")
    
    MYSQL_HOST = os.getenv("MYSQL_HOST", "localhost")
    MYSQL_PORT = int(os.getenv("MYSQL_PORT", "3306"))
    MYSQL_USER = os.getenv("MYSQL_USER", "root")
    MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD", "")
    MYSQL_DATABASE = os.getenv("MYSQL_DATABASE", "jieleme")
    MYSQL_CHARSET = os.getenv("MYSQL_CHARSET", "utf8mb4")
    
    SQLITE_PATH = os.getenv("SQLITE_PATH", "jieleme.db")


class DatabaseConnection:
    def __init__(self):
        self.db_type = DatabaseConfig.DB_TYPE
        self._pool = []
        self._pool_size = 10
        
    def _create_mysql_connection(self):
        if not MYSQL_AVAILABLE:
            raise ImportError("pymysql is not installed. Run: pip install pymysql")
        
        return pymysql.connect(
            host=DatabaseConfig.MYSQL_HOST,
            port=DatabaseConfig.MYSQL_PORT,
            user=DatabaseConfig.MYSQL_USER,
            password=DatabaseConfig.MYSQL_PASSWORD,
            database=DatabaseConfig.MYSQL_DATABASE,
            charset=DatabaseConfig.MYSQL_CHARSET,
            cursorclass=pymysql.cursors.DictCursor,
            autocommit=False
        )
    
    def _create_sqlite_connection(self):
        if not SQLITE_AVAILABLE:
            raise ImportError("sqlite3 is not available")
        
        conn = sqlite3.connect(DatabaseConfig.SQLITE_PATH, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA cache_size=10000")
        conn.execute("PRAGMA temp_store=MEMORY")
        return conn
    
    def get_connection(self):
        if self.db_type == "mysql":
            return self._create_mysql_connection()
        else:
            return self._create_sqlite_connection()
    
    @contextmanager
    def connection(self) -> Generator:
        conn = self.get_connection()
        try:
            yield conn
        except Exception as e:
            conn.rollback()
            logger.error(f"Database error: {e}")
            raise
        finally:
            conn.close()


db = DatabaseConnection()


def get_db() -> Generator:
    return db.connection()


def hash_password(password: str) -> str:
    salt = os.getenv("PASSWORD_SALT", "jieleme_salt_2024")
    return hashlib.sha256(f"{password}{salt}".encode()).hexdigest()


def get_current_user(request: Request) -> Optional[Dict[str, Any]]:
    user_id = request.cookies.get("user_id")
    if not user_id:
        return None
    
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM users WHERE id = %s" if db.db_type == "mysql" else "SELECT * FROM users WHERE id = ?", (user_id,))
        user = cursor.fetchone()
        return dict(user) if user else None


def get_current_admin(request: Request) -> Optional[Dict[str, Any]]:
    admin_id = request.cookies.get("admin_id")
    if not admin_id:
        return None
    
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM admins WHERE id = %s" if db.db_type == "mysql" else "SELECT * FROM admins WHERE id = ?", (admin_id,))
        admin = cursor.fetchone()
        return dict(admin) if admin else None


LEVELS = [
    (0, "炼气期"), (100, "筑基期"), (300, "金丹期"), (600, "元婴期"),
    (1000, "化神期"), (1500, "合体期"), (2100, "大乘期"), (3000, "渡劫期")
]


def get_user_level(exp: int) -> tuple:
    for i, (required_exp, level_name) in enumerate(LEVELS):
        if exp < required_exp:
            return (i, LEVELS[i-1][1]) if i > 0 else (1, LEVELS[0][1])
    return (len(LEVELS), LEVELS[-1][1])


def get_user_streak_days(user_id: int, cursor) -> int:
    if db.db_type == "mysql":
        cursor.execute('''
            SELECT streak_days FROM signins 
            WHERE user_id = %s 
            ORDER BY signin_date DESC 
            LIMIT 1
        ''', (user_id,))
    else:
        cursor.execute('''
            SELECT streak_days FROM signins 
            WHERE user_id = ? 
            ORDER BY signin_date DESC 
            LIMIT 1
        ''', (user_id,))
    result = cursor.fetchone()
    return result["streak_days"] if result else 0


def init_db():
    with get_db() as conn:
        cursor = conn.cursor()
        
        is_mysql = db.db_type == "mysql"
        
        auto_increment = "AUTO_INCREMENT" if is_mysql else "AUTOINCREMENT"
        timestamp_default = "DEFAULT CURRENT_TIMESTAMP" if is_mysql else "DEFAULT CURRENT_TIMESTAMP"
        text_type = "TEXT" if not is_mysql else "TEXT"
        int_type = "INTEGER" if not is_mysql else "INT"
        
        cursor.execute(f'''
            CREATE TABLE IF NOT EXISTS users (
                id {int_type} PRIMARY KEY {auto_increment},
                username VARCHAR(50) UNIQUE NOT NULL,
                password VARCHAR(255) NOT NULL,
                avatar VARCHAR(255) DEFAULT '',
                bio TEXT,
                level {int_type} DEFAULT 1,
                exp {int_type} DEFAULT 0,
                currency {int_type} DEFAULT 0,
                created_at TIMESTAMP {timestamp_default}
            )
        ''')
        
        cursor.execute(f'''
            CREATE TABLE IF NOT EXISTS records (
                id {int_type} PRIMARY KEY {auto_increment},
                user_id {int_type} NOT NULL,
                start_date DATE NOT NULL,
                last_checkin DATE,
                max_days {int_type} DEFAULT 0,
                current_days {int_type} DEFAULT 0,
                total_checkins {int_type} DEFAULT 0,
                FOREIGN KEY (user_id) REFERENCES users (id)
            )
        ''')
        
        cursor.execute(f'''
            CREATE TABLE IF NOT EXISTS checkins (
                id {int_type} PRIMARY KEY {auto_increment},
                user_id {int_type} NOT NULL,
                checkin_date DATE NOT NULL,
                note TEXT,
                mood VARCHAR(20) DEFAULT 'good',
                created_at TIMESTAMP {timestamp_default},
                FOREIGN KEY (user_id) REFERENCES users (id),
                UNIQUE(user_id, checkin_date)
            )
        ''')
        
        cursor.execute(f'''
            CREATE TABLE IF NOT EXISTS posts (
                id {int_type} PRIMARY KEY {auto_increment},
                user_id {int_type} NOT NULL,
                title VARCHAR(200) NOT NULL,
                content TEXT NOT NULL,
                category VARCHAR(50) DEFAULT 'self_discipline',
                views {int_type} DEFAULT 0,
                is_anonymous {int_type} DEFAULT 0,
                created_at TIMESTAMP {timestamp_default},
                FOREIGN KEY (user_id) REFERENCES users (id)
            )
        ''')
        
        cursor.execute(f'''
            CREATE TABLE IF NOT EXISTS comments (
                id {int_type} PRIMARY KEY {auto_increment},
                post_id {int_type} NOT NULL,
                user_id {int_type} NOT NULL,
                parent_id {int_type} DEFAULT NULL,
                content TEXT NOT NULL,
                is_anonymous {int_type} DEFAULT 0,
                created_at TIMESTAMP {timestamp_default},
                FOREIGN KEY (post_id) REFERENCES posts (id),
                FOREIGN KEY (user_id) REFERENCES users (id),
                FOREIGN KEY (parent_id) REFERENCES comments (id)
            )
        ''')
        
        cursor.execute(f'''
            CREATE TABLE IF NOT EXISTS likes (
                id {int_type} PRIMARY KEY {auto_increment},
                user_id {int_type} NOT NULL,
                target_type VARCHAR(20) NOT NULL,
                target_id {int_type} NOT NULL,
                created_at TIMESTAMP {timestamp_default},
                FOREIGN KEY (user_id) REFERENCES users (id),
                UNIQUE(user_id, target_type, target_id)
            )
        ''')
        
        cursor.execute(f'''
            CREATE TABLE IF NOT EXISTS signins (
                id {int_type} PRIMARY KEY {auto_increment},
                user_id {int_type} NOT NULL,
                signin_date DATE NOT NULL,
                streak_days {int_type} DEFAULT 1,
                reward {int_type} DEFAULT 5,
                created_at TIMESTAMP {timestamp_default},
                FOREIGN KEY (user_id) REFERENCES users (id),
                UNIQUE(user_id, signin_date)
            )
        ''')
        
        cursor.execute(f'''
            CREATE TABLE IF NOT EXISTS admins (
                id {int_type} PRIMARY KEY {auto_increment},
                username VARCHAR(50) UNIQUE NOT NULL,
                password VARCHAR(255) NOT NULL,
                role VARCHAR(20) DEFAULT 'admin',
                permissions TEXT,
                last_login TIMESTAMP NULL,
                created_at TIMESTAMP {timestamp_default}
            )
        ''')
        
        cursor.execute(f'''
            CREATE TABLE IF NOT EXISTS system_logs (
                id {int_type} PRIMARY KEY {auto_increment},
                admin_id {int_type},
                action VARCHAR(100) NOT NULL,
                target_type VARCHAR(50),
                target_id {int_type},
                details TEXT,
                ip_address VARCHAR(45),
                created_at TIMESTAMP {timestamp_default},
                FOREIGN KEY (admin_id) REFERENCES admins (id)
            )
        ''')
        
        cursor.execute(f'''
            CREATE TABLE IF NOT EXISTS reports (
                id {int_type} PRIMARY KEY {auto_increment},
                reporter_id {int_type} NOT NULL,
                target_type VARCHAR(20) NOT NULL,
                target_id {int_type} NOT NULL,
                reason TEXT NOT NULL,
                status VARCHAR(20) DEFAULT 'pending',
                handled_by {int_type},
                handled_at TIMESTAMP NULL,
                created_at TIMESTAMP {timestamp_default},
                FOREIGN KEY (reporter_id) REFERENCES users (id),
                FOREIGN KEY (handled_by) REFERENCES admins (id)
            )
        ''')
        
        cursor.execute(f'''
            CREATE TABLE IF NOT EXISTS bans (
                id {int_type} PRIMARY KEY {auto_increment},
                user_id {int_type} NOT NULL,
                admin_id {int_type} NOT NULL,
                reason TEXT NOT NULL,
                ban_type VARCHAR(20) DEFAULT 'temporary',
                end_time TIMESTAMP NULL,
                created_at TIMESTAMP {timestamp_default},
                FOREIGN KEY (user_id) REFERENCES users (id),
                FOREIGN KEY (admin_id) REFERENCES admins (id)
            )
        ''')
        
        cursor.execute(f'''
            CREATE TABLE IF NOT EXISTS announcements (
                id {int_type} PRIMARY KEY {auto_increment},
                admin_id {int_type} NOT NULL,
                title VARCHAR(200) NOT NULL,
                content TEXT NOT NULL,
                is_active {int_type} DEFAULT 1,
                start_time TIMESTAMP NULL,
                end_time TIMESTAMP NULL,
                created_at TIMESTAMP {timestamp_default},
                FOREIGN KEY (admin_id) REFERENCES admins (id)
            )
        ''')
        
        cursor.execute(f'''
            CREATE TABLE IF NOT EXISTS system_config (
                id {int_type} PRIMARY KEY {auto_increment},
                config_key VARCHAR(100) UNIQUE NOT NULL,
                config_value TEXT,
                description TEXT,
                updated_at TIMESTAMP {timestamp_default}
            )
        ''')
        
        if not is_mysql:
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_posts_created ON posts(created_at DESC)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_posts_category ON posts(category)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_checkins_user_date ON checkins(user_id, checkin_date)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_signins_user_date ON signins(user_id, signin_date)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_system_logs_created ON system_logs(created_at DESC)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_reports_status ON reports(status)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_bans_user ON bans(user_id)")
        
        cursor.execute("SELECT COUNT(*) as count FROM admins")
        if cursor.fetchone()["count"] == 0:
            cursor.execute(
                "INSERT INTO admins (username, password, role, permissions) VALUES (%s, %s, 'super_admin', 'all')" if is_mysql else
                "INSERT INTO admins (username, password, role, permissions) VALUES (?, ?, 'super_admin', 'all')",
                ("admin", hash_password("admin123"))
            )
            logger.info("Default admin account created: admin / admin123")
        
        default_configs = [
            ("site_name", "戒了吗", "网站名称"),
            ("site_description", "坚持每一天，遇见更好的自己", "网站描述"),
            ("enable_register", "true", "是否开放注册"),
            ("enable_post", "true", "是否开放发帖"),
            ("enable_comment", "true", "是否开放评论"),
            ("maintenance_mode", "false", "维护模式"),
            ("maintenance_message", "系统维护中，请稍后访问", "维护提示信息"),
        ]
        
        for key, value, desc in default_configs:
            cursor.execute("SELECT COUNT(*) as count FROM system_config WHERE config_key = %s" if is_mysql else "SELECT COUNT(*) as count FROM system_config WHERE config_key = ?", (key,))
            if cursor.fetchone()["count"] == 0:
                cursor.execute(
                    "INSERT INTO system_config (config_key, config_value, description) VALUES (%s, %s, %s)" if is_mysql else
                    "INSERT INTO system_config (config_key, config_value, description) VALUES (?, ?, ?)",
                    (key, value, desc)
                )
        
        conn.commit()
        logger.info(f"Database initialized successfully (type: {db.db_type})")
