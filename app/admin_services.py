from typing import Optional, Dict, Any, List
from datetime import datetime, timedelta
import json
from .database import get_db, hash_password
from .cache import cache
from .logger import logger
from .security import password_hasher


class AdminService:
    @staticmethod
    def authenticate(username: str, password: str) -> Optional[Dict[str, Any]]:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM admins WHERE username = ?",
                (username,)
            )
            admin = cursor.fetchone()
            
            if not admin:
                return None
            
            stored_password = admin["password"]
            
            if password_hasher.is_bcrypt_hash(stored_password):
                if not password_hasher.verify_password(password, stored_password):
                    return None
            else:
                if not password_hasher.verify_password_sha256(password, stored_password):
                    return None
                
                new_hashed = password_hasher.hash_password(password)
                cursor.execute(
                    "UPDATE admins SET password = ? WHERE id = ?",
                    (new_hashed, admin["id"])
                )
                conn.commit()
                logger.info(f"Upgraded password hash for admin: {username}")
            
            cursor.execute(
                "UPDATE admins SET last_login = ? WHERE id = ?",
                (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), admin["id"])
            )
            conn.commit()
            return dict(admin)
    
    @staticmethod
    def create_admin(username: str, password: str, role: str = "admin", permissions: str = "") -> Optional[int]:
        with get_db() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute(
                    "INSERT INTO admins (username, password, role, permissions) VALUES (?, ?, ?, ?)",
                    (username, hash_password(password), role, permissions)
                )
                conn.commit()
                logger.info(f"Admin created: {username}")
                return cursor.lastrowid
            except Exception as e:
                logger.error(f"Failed to create admin: {e}")
                return None
    
    @staticmethod
    def get_all_admins() -> List[Dict[str, Any]]:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id, username, role, permissions, last_login, created_at FROM admins ORDER BY created_at DESC")
            return [dict(row) for row in cursor.fetchall()]
    
    @staticmethod
    def update_admin(admin_id: int, **kwargs) -> bool:
        allowed_fields = ["username", "password", "role", "permissions"]
        updates = {k: v for k, v in kwargs.items() if k in allowed_fields}
        
        if not updates:
            return False
        
        if "password" in updates:
            updates["password"] = hash_password(updates["password"])
        
        set_clause = ", ".join(f"{k} = ?" for k in updates.keys())
        values = list(updates.values()) + [admin_id]
        
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(f"UPDATE admins SET {set_clause} WHERE id = ?", values)
            conn.commit()
            return True
    
    @staticmethod
    def delete_admin(admin_id: int) -> bool:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT role FROM admins WHERE id = ?", (admin_id,))
            admin = cursor.fetchone()
            
            if admin and admin["role"] == "super_admin":
                cursor.execute("SELECT COUNT(*) as count FROM admins WHERE role = 'super_admin'")
                if cursor.fetchone()["count"] <= 1:
                    return False
            
            cursor.execute("DELETE FROM admins WHERE id = ?", (admin_id,))
            conn.commit()
            return True


class UserService:
    @staticmethod
    def get_users(page: int = 1, per_page: int = 20, search: str = "", status: str = "") -> Dict[str, Any]:
        offset = (page - 1) * per_page
        
        with get_db() as conn:
            cursor = conn.cursor()
            
            where_clauses = []
            params = []
            
            if search:
                where_clauses.append("username LIKE ?")
                params.append(f"%{search}%")
            
            if status == "banned":
                where_clauses.append("EXISTS (SELECT 1 FROM bans WHERE bans.user_id = users.id AND (end_time IS NULL OR end_time > ?))")
                params.append(datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
            
            where_sql = " AND ".join(where_clauses) if where_clauses else "1=1"
            
            cursor.execute(f"SELECT COUNT(*) as count FROM users WHERE {where_sql}", params)
            total = cursor.fetchone()["count"]
            
            query = f'''
                SELECT u.*, 
                       (SELECT COUNT(*) FROM posts WHERE user_id = u.id) as post_count,
                       (SELECT COUNT(*) FROM comments WHERE user_id = u.id) as comment_count,
                       EXISTS (SELECT 1 FROM bans WHERE bans.user_id = u.id AND (end_time IS NULL OR end_time > ?)) as is_banned
                FROM users u
                WHERE {where_sql}
                ORDER BY u.created_at DESC
                LIMIT ? OFFSET ?
            '''
            params.extend([datetime.now().strftime("%Y-%m-%d %H:%M:%S"), per_page, offset])
            
            cursor.execute(query, params)
            users = [dict(row) for row in cursor.fetchall()]
            
            return {
                "users": users,
                "total": total,
                "page": page,
                "per_page": per_page,
                "total_pages": (total + per_page - 1) // per_page
            }
    
    @staticmethod
    def get_user_detail(user_id: int) -> Optional[Dict[str, Any]]:
        with get_db() as conn:
            cursor = conn.cursor()
            
            cursor.execute("SELECT * FROM users WHERE id = ?", (user_id,))
            user = cursor.fetchone()
            if not user:
                return None
            
            user_dict = dict(user)
            
            cursor.execute("SELECT * FROM records WHERE user_id = ?", (user_id,))
            user_dict["record"] = cursor.fetchone()
            
            cursor.execute("SELECT COUNT(*) as count FROM posts WHERE user_id = ?", (user_id,))
            user_dict["post_count"] = cursor.fetchone()["count"]
            
            cursor.execute("SELECT COUNT(*) as count FROM comments WHERE user_id = ?", (user_id,))
            user_dict["comment_count"] = cursor.fetchone()["count"]
            
            cursor.execute("SELECT COUNT(*) as count FROM checkins WHERE user_id = ?", (user_id,))
            user_dict["checkin_count"] = cursor.fetchone()["count"]
            
            cursor.execute('''
                SELECT * FROM bans WHERE user_id = ? AND (end_time IS NULL OR end_time > ?)
                ORDER BY created_at DESC LIMIT 1
            ''', (user_id, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
            user_dict["active_ban"] = cursor.fetchone()
            
            return user_dict
    
    @staticmethod
    def ban_user(user_id: int, admin_id: int, reason: str, ban_type: str = "temporary", duration_days: int = None) -> bool:
        with get_db() as conn:
            cursor = conn.cursor()
            
            end_time = None
            if ban_type == "temporary" and duration_days:
                end_time = (datetime.now() + timedelta(days=duration_days)).strftime("%Y-%m-%d %H:%M:%S")
            
            cursor.execute('''
                INSERT INTO bans (user_id, admin_id, reason, ban_type, end_time)
                VALUES (?, ?, ?, ?, ?)
            ''', (user_id, admin_id, reason, ban_type, end_time))
            
            conn.commit()
            logger.info(f"User {user_id} banned by admin {admin_id}: {reason}")
            return True
    
    @staticmethod
    def unban_user(user_id: int) -> bool:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE bans SET end_time = ? 
                WHERE user_id = ? AND (end_time IS NULL OR end_time > ?)
            ''', (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), user_id, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
            conn.commit()
            logger.info(f"User {user_id} unbanned")
            return True
    
    @staticmethod
    def update_user_currency(user_id: int, amount: int) -> bool:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE users SET currency = currency + ? WHERE id = ?",
                (amount, user_id)
            )
            conn.commit()
            return True
    
    @staticmethod
    def delete_user(user_id: int) -> bool:
        with get_db() as conn:
            cursor = conn.cursor()
            
            cursor.execute("DELETE FROM likes WHERE user_id = ?", (user_id,))
            cursor.execute("DELETE FROM comments WHERE user_id = ?", (user_id,))
            cursor.execute("DELETE FROM posts WHERE user_id = ?", (user_id,))
            cursor.execute("DELETE FROM checkins WHERE user_id = ?", (user_id,))
            cursor.execute("DELETE FROM signins WHERE user_id = ?", (user_id,))
            cursor.execute("DELETE FROM records WHERE user_id = ?", (user_id,))
            cursor.execute("DELETE FROM bans WHERE user_id = ?", (user_id,))
            cursor.execute("DELETE FROM reports WHERE reporter_id = ?", (user_id,))
            cursor.execute("DELETE FROM users WHERE id = ?", (user_id,))
            
            conn.commit()
            logger.info(f"User {user_id} deleted")
            return True


class ContentService:
    @staticmethod
    def get_posts(page: int = 1, per_page: int = 20, category: str = "", status: str = "") -> Dict[str, Any]:
        offset = (page - 1) * per_page
        
        with get_db() as conn:
            cursor = conn.cursor()
            
            where_clauses = []
            params = []
            
            if category:
                where_clauses.append("p.category = ?")
                params.append(category)
            
            where_sql = " AND ".join(where_clauses) if where_clauses else "1=1"
            
            cursor.execute(f"SELECT COUNT(*) as count FROM posts p WHERE {where_sql}", params)
            total = cursor.fetchone()["count"]
            
            query = f'''
                SELECT p.*, u.username,
                       (SELECT COUNT(*) FROM comments WHERE post_id = p.id) as comment_count,
                       (SELECT COUNT(*) FROM likes WHERE target_type = 'post' AND target_id = p.id) as like_count
                FROM posts p
                LEFT JOIN users u ON p.user_id = u.id
                WHERE {where_sql}
                ORDER BY p.created_at DESC
                LIMIT ? OFFSET ?
            '''
            params.extend([per_page, offset])
            
            cursor.execute(query, params)
            posts = [dict(row) for row in cursor.fetchall()]
            
            return {
                "posts": posts,
                "total": total,
                "page": page,
                "per_page": per_page,
                "total_pages": (total + per_page - 1) // per_page
            }
    
    @staticmethod
    def delete_post(post_id: int) -> bool:
        with get_db() as conn:
            cursor = conn.cursor()
            
            cursor.execute("DELETE FROM likes WHERE target_type = 'post' AND target_id = ?", (post_id,))
            cursor.execute("DELETE FROM comments WHERE post_id = ?", (post_id,))
            cursor.execute("DELETE FROM posts WHERE id = ?", (post_id,))
            
            conn.commit()
            logger.info(f"Post {post_id} deleted")
            return True
    
    @staticmethod
    def get_comments(page: int = 1, per_page: int = 20) -> Dict[str, Any]:
        offset = (page - 1) * per_page
        
        with get_db() as conn:
            cursor = conn.cursor()
            
            cursor.execute("SELECT COUNT(*) as count FROM comments")
            total = cursor.fetchone()["count"]
            
            cursor.execute('''
                SELECT c.*, u.username, p.title as post_title
                FROM comments c
                LEFT JOIN users u ON c.user_id = u.id
                LEFT JOIN posts p ON c.post_id = p.id
                ORDER BY c.created_at DESC
                LIMIT ? OFFSET ?
            ''', (per_page, offset))
            
            comments = [dict(row) for row in cursor.fetchall()]
            
            return {
                "comments": comments,
                "total": total,
                "page": page,
                "per_page": per_page,
                "total_pages": (total + per_page - 1) // per_page
            }
    
    @staticmethod
    def delete_comment(comment_id: int) -> bool:
        with get_db() as conn:
            cursor = conn.cursor()
            
            cursor.execute("DELETE FROM likes WHERE target_type = 'comment' AND target_id = ?", (comment_id,))
            cursor.execute("DELETE FROM comments WHERE id = ?", (comment_id,))
            
            conn.commit()
            logger.info(f"Comment {comment_id} deleted")
            return True


class ReportService:
    @staticmethod
    def get_reports(page: int = 1, per_page: int = 20, status: str = "") -> Dict[str, Any]:
        offset = (page - 1) * per_page
        
        with get_db() as conn:
            cursor = conn.cursor()
            
            where_sql = "r.status = ?" if status else "1=1"
            params = [status] if status else []
            
            cursor.execute(f"SELECT COUNT(*) as count FROM reports r WHERE {where_sql}", params)
            total = cursor.fetchone()["count"]
            
            query = f'''
                SELECT r.*, u.username as reporter_name, a.username as handler_name
                FROM reports r
                LEFT JOIN users u ON r.reporter_id = u.id
                LEFT JOIN admins a ON r.handled_by = a.id
                WHERE {where_sql}
                ORDER BY r.created_at DESC
                LIMIT ? OFFSET ?
            '''
            params.extend([per_page, offset])
            
            cursor.execute(query, params)
            reports = [dict(row) for row in cursor.fetchall()]
            
            return {
                "reports": reports,
                "total": total,
                "page": page,
                "per_page": per_page,
                "total_pages": (total + per_page - 1) // per_page
            }
    
    @staticmethod
    def handle_report(report_id: int, admin_id: int, action: str) -> bool:
        with get_db() as conn:
            cursor = conn.cursor()
            
            cursor.execute(
                "UPDATE reports SET status = ?, handled_by = ?, handled_at = ? WHERE id = ?",
                (action, admin_id, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), report_id)
            )
            
            conn.commit()
            logger.info(f"Report {report_id} handled: {action}")
            return True


class AnnouncementService:
    @staticmethod
    def get_announcements(active_only: bool = False) -> List[Dict[str, Any]]:
        with get_db() as conn:
            cursor = conn.cursor()
            
            where_sql = "is_active = 1" if active_only else "1=1"
            cursor.execute(f'''
                SELECT a.*, ad.username as admin_name
                FROM announcements a
                LEFT JOIN admins ad ON a.admin_id = ad.id
                WHERE {where_sql}
                ORDER BY a.created_at DESC
            ''')
            
            return [dict(row) for row in cursor.fetchall()]
    
    @staticmethod
    def create_announcement(admin_id: int, title: str, content: str, start_time: str = None, end_time: str = None) -> int:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO announcements (admin_id, title, content, start_time, end_time)
                VALUES (?, ?, ?, ?, ?)
            ''', (admin_id, title, content, start_time, end_time))
            conn.commit()
            logger.info(f"Announcement created: {title}")
            return cursor.lastrowid
    
    @staticmethod
    def update_announcement(announcement_id: int, **kwargs) -> bool:
        allowed_fields = ["title", "content", "is_active", "start_time", "end_time"]
        updates = {k: v for k, v in kwargs.items() if k in allowed_fields}
        
        if not updates:
            return False
        
        set_clause = ", ".join(f"{k} = ?" for k in updates.keys())
        values = list(updates.values()) + [announcement_id]
        
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(f"UPDATE announcements SET {set_clause} WHERE id = ?", values)
            conn.commit()
            return True
    
    @staticmethod
    def delete_announcement(announcement_id: int) -> bool:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM announcements WHERE id = ?", (announcement_id,))
            conn.commit()
            return True


class ConfigService:
    @staticmethod
    def get_all_configs() -> List[Dict[str, Any]]:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM system_config ORDER BY config_key")
            return [dict(row) for row in cursor.fetchall()]
    
    @staticmethod
    def get_config(key: str) -> Optional[str]:
        if cache:
            cached = cache.get(f"config:{key}")
            if cached:
                return cached
        
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT config_value FROM system_config WHERE config_key = ?", (key,))
            result = cursor.fetchone()
            
            if result:
                if cache:
                    cache.set(f"config:{key}", result["config_value"])
                return result["config_value"]
            return None
    
    @staticmethod
    def set_config(key: str, value: str) -> bool:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE system_config SET config_value = ?, updated_at = ? 
                WHERE config_key = ?
            ''', (value, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), key))
            conn.commit()
            
            if cache:
                cache.delete(f"config:{key}")
            
            return True


class LogService:
    @staticmethod
    def log_action(admin_id: int, action: str, target_type: str = None, target_id: int = None, details: str = None, ip_address: str = None):
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO system_logs (admin_id, action, target_type, target_id, details, ip_address)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (admin_id, action, target_type, target_id, details, ip_address))
            conn.commit()
    
    @staticmethod
    def get_logs(page: int = 1, per_page: int = 50, admin_id: int = None, action: str = None) -> Dict[str, Any]:
        offset = (page - 1) * per_page
        
        with get_db() as conn:
            cursor = conn.cursor()
            
            where_clauses = []
            params = []
            
            if admin_id:
                where_clauses.append("l.admin_id = ?")
                params.append(admin_id)
            
            if action:
                where_clauses.append("l.action LIKE ?")
                params.append(f"%{action}%")
            
            where_sql = " AND ".join(where_clauses) if where_clauses else "1=1"
            
            cursor.execute(f"SELECT COUNT(*) as count FROM system_logs l WHERE {where_sql}", params)
            total = cursor.fetchone()["count"]
            
            query = f'''
                SELECT l.*, a.username as admin_name
                FROM system_logs l
                LEFT JOIN admins a ON l.admin_id = a.id
                WHERE {where_sql}
                ORDER BY l.created_at DESC
                LIMIT ? OFFSET ?
            '''
            params.extend([per_page, offset])
            
            cursor.execute(query, params)
            logs = [dict(row) for row in cursor.fetchall()]
            
            return {
                "logs": logs,
                "total": total,
                "page": page,
                "per_page": per_page,
                "total_pages": (total + per_page - 1) // per_page
            }


class StatsService:
    @staticmethod
    def get_dashboard_stats() -> Dict[str, Any]:
        cache_key = "dashboard_stats"
        if cache:
            cached = cache.get(cache_key)
            if cached:
                return cached
        
        with get_db() as conn:
            cursor = conn.cursor()
            
            today = datetime.now().strftime("%Y-%m-%d")
            yesterday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
            week_ago = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")
            
            cursor.execute("SELECT COUNT(*) as count FROM users")
            total_users = cursor.fetchone()["count"]
            
            cursor.execute("SELECT COUNT(*) as count FROM users WHERE DATE(created_at) = ?", (today,))
            today_users = cursor.fetchone()["count"]
            
            cursor.execute("SELECT COUNT(*) as count FROM posts")
            total_posts = cursor.fetchone()["count"]
            
            cursor.execute("SELECT COUNT(*) as count FROM posts WHERE DATE(created_at) = ?", (today,))
            today_posts = cursor.fetchone()["count"]
            
            cursor.execute("SELECT COUNT(*) as count FROM comments")
            total_comments = cursor.fetchone()["count"]
            
            cursor.execute("SELECT COUNT(*) as count FROM checkins WHERE checkin_date = ?", (today,))
            today_checkins = cursor.fetchone()["count"]
            
            cursor.execute("SELECT COUNT(*) as count FROM signins WHERE signin_date = ?", (today,))
            today_signins = cursor.fetchone()["count"]
            
            cursor.execute("SELECT COUNT(*) as count FROM reports WHERE status = 'pending'")
            pending_reports = cursor.fetchone()["count"]
            
            cursor.execute("SELECT COUNT(*) as count FROM bans WHERE end_time IS NULL OR end_time > ?", 
                          (datetime.now().strftime("%Y-%m-%d %H:%M:%S"),))
            banned_users = cursor.fetchone()["count"]
            
            cursor.execute('''
                SELECT DATE(created_at) as date, COUNT(*) as count 
                FROM users 
                WHERE created_at >= ?
                GROUP BY DATE(created_at)
                ORDER BY date
            ''', (week_ago,))
            user_growth = [dict(row) for row in cursor.fetchall()]
            
            cursor.execute('''
                SELECT DATE(created_at) as date, COUNT(*) as count 
                FROM posts 
                WHERE created_at >= ?
                GROUP BY DATE(created_at)
                ORDER BY date
            ''', (week_ago,))
            post_growth = [dict(row) for row in cursor.fetchall()]
            
            cursor.execute('''
                SELECT category, COUNT(*) as count 
                FROM posts 
                GROUP BY category
            ''')
            post_categories = [dict(row) for row in cursor.fetchall()]
            
            stats = {
                "total_users": total_users,
                "today_users": today_users,
                "total_posts": total_posts,
                "today_posts": today_posts,
                "total_comments": total_comments,
                "today_checkins": today_checkins,
                "today_signins": today_signins,
                "pending_reports": pending_reports,
                "banned_users": banned_users,
                "user_growth": user_growth,
                "post_growth": post_growth,
                "post_categories": post_categories
            }
            
            if cache:
                cache.set(cache_key, stats, ttl=60)
            
            return stats
