import sqlite3
from contextlib import contextmanager, asynccontextmanager
from typing import Generator, Optional, Any, Dict, AsyncGenerator
from datetime import datetime, timedelta
from queue import Queue
from threading import Lock
import asyncio
from fastapi import Request
from .config import settings
from .logger import logger
from .security import password_hasher


class DatabaseConnectionPool:
    def __init__(self, db_path: str, pool_size: int = 20):
        self.db_path = db_path
        self.pool_size = pool_size
        self._pool: Queue = Queue(maxsize=pool_size)
        self._lock = Lock()
        self._initialized = False
        
    def _create_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA cache_size=10000")
        conn.execute("PRAGMA temp_store=MEMORY")
        conn.execute("PRAGMA mmap_size=268435456")
        conn.execute("PRAGMA page_size=4096")
        return conn
    
    def initialize(self):
        with self._lock:
            if not self._initialized:
                for _ in range(self.pool_size):
                    conn = self._create_connection()
                    self._pool.put(conn)
                self._initialized = True
                logger.info(f"Database connection pool initialized with {self.pool_size} connections")
    
    @contextmanager
    def get_connection(self) -> Generator[sqlite3.Connection, None, None]:
        if not self._initialized:
            self.initialize()
        
        conn = self._pool.get()
        try:
            yield conn
        except Exception as e:
            conn.rollback()
            logger.error(f"Database error: {e}")
            raise
        finally:
            self._pool.put(conn)
    
    def close_all(self):
        with self._lock:
            while not self._pool.empty():
                conn = self._pool.get()
                conn.close()
            self._initialized = False
            logger.info("All database connections closed")


db_pool = DatabaseConnectionPool(settings.DB_PATH, settings.DB_POOL_SIZE)


def get_db() -> Generator[sqlite3.Connection, None, None]:
    return db_pool.get_connection()


def hash_password(password: str) -> str:
    return password_hasher.hash_password(password)


def verify_password(password: str, hashed: str) -> bool:
    return password_hasher.verify_password(password, hashed)


def get_current_user(request: Request) -> Optional[Dict[str, Any]]:
    user_id = request.cookies.get("user_id")
    if not user_id:
        return None
    
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM users WHERE id = ?", (user_id,))
        user = cursor.fetchone()
        return dict(user) if user else None


def get_current_admin(request: Request) -> Optional[Dict[str, Any]]:
    admin_id = request.cookies.get("admin_id")
    if not admin_id:
        return None
    
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM admins WHERE id = ?", (admin_id,))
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
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL,
                avatar TEXT DEFAULT '',
                bio TEXT DEFAULT '',
                level INTEGER DEFAULT 1,
                exp INTEGER DEFAULT 0,
                currency INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                last_login TIMESTAMP,
                login_attempts INTEGER DEFAULT 0,
                locked_until TIMESTAMP
            )
        ''')
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                start_date DATE NOT NULL,
                last_checkin DATE,
                max_days INTEGER DEFAULT 0,
                current_days INTEGER DEFAULT 0,
                total_checkins INTEGER DEFAULT 0,
                FOREIGN KEY (user_id) REFERENCES users (id)
            )
        ''')
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS checkins (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                checkin_date DATE NOT NULL,
                note TEXT,
                mood TEXT DEFAULT 'good',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (id),
                UNIQUE(user_id, checkin_date)
            )
        ''')
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS posts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                category TEXT DEFAULT 'self_discipline',
                views INTEGER DEFAULT 0,
                is_anonymous INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (id)
            )
        ''')
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS comments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                post_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                parent_id INTEGER DEFAULT NULL,
                content TEXT NOT NULL,
                is_anonymous INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (post_id) REFERENCES posts (id),
                FOREIGN KEY (user_id) REFERENCES users (id),
                FOREIGN KEY (parent_id) REFERENCES comments (id)
            )
        ''')
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS likes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                target_type TEXT NOT NULL,
                target_id INTEGER NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (id),
                UNIQUE(user_id, target_type, target_id)
            )
        ''')
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS signins (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                signin_date DATE NOT NULL,
                streak_days INTEGER DEFAULT 1,
                reward INTEGER DEFAULT 5,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (id),
                UNIQUE(user_id, signin_date)
            )
        ''')
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS admins (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL,
                role TEXT DEFAULT 'admin',
                permissions TEXT DEFAULT '',
                last_login TIMESTAMP,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS system_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                admin_id INTEGER,
                action TEXT NOT NULL,
                target_type TEXT,
                target_id INTEGER,
                details TEXT,
                ip_address TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (admin_id) REFERENCES admins (id)
            )
        ''')
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                reporter_id INTEGER NOT NULL,
                target_type TEXT NOT NULL,
                target_id INTEGER NOT NULL,
                reason TEXT NOT NULL,
                status TEXT DEFAULT 'pending',
                handled_by INTEGER,
                handled_at TIMESTAMP,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (reporter_id) REFERENCES users (id),
                FOREIGN KEY (handled_by) REFERENCES admins (id)
            )
        ''')
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS bans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                admin_id INTEGER NOT NULL,
                reason TEXT NOT NULL,
                ban_type TEXT DEFAULT 'temporary',
                end_time TIMESTAMP,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (id),
                FOREIGN KEY (admin_id) REFERENCES admins (id)
            )
        ''')
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS announcements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                admin_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                is_active INTEGER DEFAULT 1,
                start_time TIMESTAMP,
                end_time TIMESTAMP,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (admin_id) REFERENCES admins (id)
            )
        ''')
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS system_config (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                config_key TEXT UNIQUE NOT NULL,
                config_value TEXT,
                description TEXT,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                type TEXT NOT NULL,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                sender_id INTEGER,
                target_type TEXT,
                target_id INTEGER,
                is_read INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (id),
                FOREIGN KEY (sender_id) REFERENCES users (id)
            )
        ''')
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS csrf_tokens (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                token TEXT UNIQUE NOT NULL,
                session_id TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                expires_at TIMESTAMP NOT NULL
            )
        ''')
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS login_attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ip_address TEXT NOT NULL,
                username TEXT,
                success INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS follows (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                follower_id INTEGER NOT NULL,
                following_id INTEGER NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (follower_id) REFERENCES users (id),
                FOREIGN KEY (following_id) REFERENCES users (id),
                UNIQUE(follower_id, following_id)
            )
        ''')
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user1_id INTEGER NOT NULL,
                user2_id INTEGER NOT NULL,
                last_message_id INTEGER,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user1_id) REFERENCES users (id),
                FOREIGN KEY (user2_id) REFERENCES users (id),
                FOREIGN KEY (last_message_id) REFERENCES messages (id),
                UNIQUE(user1_id, user2_id)
            )
        ''')
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id INTEGER NOT NULL,
                sender_id INTEGER NOT NULL,
                receiver_id INTEGER NOT NULL,
                content TEXT NOT NULL,
                is_read INTEGER DEFAULT 0,
                read_at TIMESTAMP,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (conversation_id) REFERENCES conversations (id),
                FOREIGN KEY (sender_id) REFERENCES users (id),
                FOREIGN KEY (receiver_id) REFERENCES users (id)
            )
        ''')
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS message_deletions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                message_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                deleted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (message_id) REFERENCES messages (id),
                FOREIGN KEY (user_id) REFERENCES users (id),
                UNIQUE(message_id, user_id)
            )
        ''')
        
        cursor.execute("PRAGMA table_info(users)")
        columns = [col[1] for col in cursor.fetchall()]
        
        migrations = [
            ('currency', "ALTER TABLE users ADD COLUMN currency INTEGER DEFAULT 0"),
            ('exp', "ALTER TABLE users ADD COLUMN exp INTEGER DEFAULT 0"),
            ('level', "ALTER TABLE users ADD COLUMN level INTEGER DEFAULT 1"),
            ('last_login', "ALTER TABLE users ADD COLUMN last_login TIMESTAMP"),
            ('login_attempts', "ALTER TABLE users ADD COLUMN login_attempts INTEGER DEFAULT 0"),
            ('locked_until', "ALTER TABLE users ADD COLUMN locked_until TIMESTAMP"),
        ]
        
        for col_name, sql in migrations:
            if col_name not in columns:
                try:
                    cursor.execute(sql)
                    logger.info(f"Applied migration: added {col_name} column")
                except sqlite3.OperationalError:
                    pass
        
        cursor.execute("PRAGMA table_info(posts)")
        posts_columns = [col[1] for col in cursor.fetchall()]
        
        posts_migrations = [
            ('updated_at', "ALTER TABLE posts ADD COLUMN updated_at TIMESTAMP"),
        ]
        
        for col_name, sql in posts_migrations:
            if col_name not in posts_columns:
                try:
                    cursor.execute(sql)
                    logger.info(f"Applied migration: added posts.{col_name} column")
                except sqlite3.OperationalError:
                    pass
        
        cursor.execute("PRAGMA table_info(notifications)")
        notif_columns = [col[1] for col in cursor.fetchall()]
        
        notif_migrations = [
            ('target_type', "ALTER TABLE notifications ADD COLUMN target_type TEXT"),
            ('target_id', "ALTER TABLE notifications ADD COLUMN target_id INTEGER"),
            ('sender_id', "ALTER TABLE notifications ADD COLUMN sender_id INTEGER"),
        ]
        
        for col_name, sql in notif_migrations:
            if col_name not in notif_columns:
                try:
                    cursor.execute(sql)
                    logger.info(f"Applied migration: added notifications.{col_name} column")
                except sqlite3.OperationalError:
                    pass
        
        indexes = [
            ("idx_posts_created", "posts(created_at DESC)"),
            ("idx_posts_category", "posts(category)"),
            ("idx_posts_user", "posts(user_id)"),
            ("idx_posts_views", "posts(views DESC)"),
            ("idx_checkins_user_date", "checkins(user_id, checkin_date)"),
            ("idx_signins_user_date", "signins(user_id, signin_date)"),
            ("idx_system_logs_created", "system_logs(created_at DESC)"),
            ("idx_reports_status", "reports(status)"),
            ("idx_bans_user", "bans(user_id)"),
            ("idx_notifications_user", "notifications(user_id, created_at DESC)"),
            ("idx_notifications_unread", "notifications(user_id, is_read)"),
            ("idx_comments_post", "comments(post_id)"),
            ("idx_comments_user", "comments(user_id)"),
            ("idx_likes_target", "likes(target_type, target_id)"),
            ("idx_likes_user", "likes(user_id)"),
            ("idx_login_attempts_ip", "login_attempts(ip_address, created_at)"),
            ("idx_csrf_tokens_token", "csrf_tokens(token)"),
            ("idx_csrf_tokens_expires", "csrf_tokens(expires_at)"),
            ("idx_users_username", "users(username)"),
            ("idx_bans_user_active", "bans(user_id, end_time)"),
            ("idx_follows_follower", "follows(follower_id)"),
            ("idx_follows_following", "follows(following_id)"),
            ("idx_follows_created", "follows(created_at DESC)"),
            ("idx_conversations_users", "conversations(user1_id, user2_id)"),
            ("idx_conversations_updated", "conversations(updated_at DESC)"),
            ("idx_messages_conversation", "messages(conversation_id, created_at DESC)"),
            ("idx_messages_sender", "messages(sender_id)"),
            ("idx_messages_receiver", "messages(receiver_id)"),
            ("idx_messages_unread", "messages(receiver_id, is_read)"),
            ("idx_message_deletions_user", "message_deletions(user_id)"),
        ]
        
        for idx_name, idx_sql in indexes:
            try:
                cursor.execute(f"CREATE INDEX IF NOT EXISTS {idx_name} ON {idx_sql}")
            except sqlite3.OperationalError as e:
                logger.warning(f"Failed to create index {idx_name}: {e}")
        
        cursor.execute("SELECT COUNT(*) as count FROM admins")
        if cursor.fetchone()["count"] == 0:
            cursor.execute(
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
            cursor.execute("SELECT COUNT(*) as count FROM system_config WHERE config_key = ?", (key,))
            if cursor.fetchone()["count"] == 0:
                cursor.execute(
                    "INSERT INTO system_config (config_key, config_value, description) VALUES (?, ?, ?)",
                    (key, value, desc)
                )
        
        conn.commit()
        logger.info("Database initialized successfully")
