from typing import Optional, Dict, Any, List
from datetime import datetime, timedelta
from .database import get_db, hash_password, verify_password, get_user_level, get_user_streak_days
from .cache import cached, cache
from .logger import logger
from .security import password_hasher


class UserService:
    @staticmethod
    def authenticate(username: str, password: str) -> Optional[Dict[str, Any]]:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM users WHERE username = ?",
                (username,)
            )
            user = cursor.fetchone()
            
            if not user:
                return None
            
            stored_password = user["password"]
            
            if password_hasher.is_bcrypt_hash(stored_password):
                if not password_hasher.verify_password(password, stored_password):
                    return None
            else:
                if not password_hasher.verify_password_sha256(password, stored_password):
                    return None
                
                new_hashed = password_hasher.hash_password(password)
                cursor.execute(
                    "UPDATE users SET password = ? WHERE id = ?",
                    (new_hashed, user["id"])
                )
                conn.commit()
                logger.info(f"Upgraded password hash for user: {username}")
            
            cursor.execute(
                "UPDATE users SET last_login = ? WHERE id = ?",
                (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), user["id"])
            )
            conn.commit()
            
            return dict(user)
    
    @staticmethod
    def create_user(username: str, password: str) -> Optional[int]:
        with get_db() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute(
                    "INSERT INTO users (username, password, currency) VALUES (?, ?, ?)",
                    (username, hash_password(password), 0)
                )
                user_id = cursor.lastrowid
                
                cursor.execute(
                    "INSERT INTO records (user_id, start_date, current_days, max_days) VALUES (?, ?, 0, 0)",
                    (user_id, datetime.now().strftime("%Y-%m-%d"))
                )
                
                conn.commit()
                logger.info(f"User created: {username}")
                return user_id
            except Exception as e:
                logger.error(f"Failed to create user: {e}")
                return None
    
    @staticmethod
    def get_user_stats(user_id: int) -> Dict[str, Any]:
        cache_key = f"user_stats:{user_id}"
        if cache:
            cached_stats = cache.get(cache_key)
            if cached_stats:
                return cached_stats
        
        with get_db() as conn:
            cursor = conn.cursor()
            
            cursor.execute("SELECT * FROM records WHERE user_id = ?", (user_id,))
            record = cursor.fetchone()
            
            cursor.execute('SELECT COUNT(*) as post_count FROM posts WHERE user_id = ?', (user_id,))
            post_count = cursor.fetchone()["post_count"]
            
            cursor.execute('SELECT COUNT(*) as comment_count FROM comments WHERE user_id = ?', (user_id,))
            comment_count = cursor.fetchone()["comment_count"]
            
            cursor.execute('SELECT MAX(streak_days) as max_streak FROM signins WHERE user_id = ?', (user_id,))
            max_streak = cursor.fetchone()["max_streak"]
            
            stats = {
                "record": dict(record) if record else None,
                "post_count": post_count,
                "comment_count": comment_count,
                "max_streak": max_streak
            }
            
            if cache:
                cache.set(cache_key, stats, ttl=60)
            
            return stats


class CheckinService:
    @staticmethod
    def checkin(user_id: int, note: str = "", mood: str = "good") -> Dict[str, Any]:
        today = datetime.now().strftime("%Y-%m-%d")
        
        with get_db() as conn:
            cursor = conn.cursor()
            
            cursor.execute(
                "SELECT * FROM checkins WHERE user_id = ? AND checkin_date = ?",
                (user_id, today)
            )
            existing = cursor.fetchone()
            
            result = {"success": False, "message": ""}
            
            if existing:
                if existing["mood"] != "broken":
                    cursor.execute(
                        "UPDATE checkins SET note = ?, mood = ? WHERE user_id = ? AND checkin_date = ?",
                        (note, mood, user_id, today)
                    )
                    result = {"success": True, "message": "打卡更新成功"}
            else:
                cursor.execute(
                    "INSERT INTO checkins (user_id, checkin_date, note, mood) VALUES (?, ?, ?, ?)",
                    (user_id, today, note, mood)
                )
                
                cursor.execute("SELECT * FROM records WHERE user_id = ?", (user_id,))
                record = cursor.fetchone()
                
                if record:
                    last_checkin = record["last_checkin"]
                    current_days = record["current_days"]
                    
                    if last_checkin:
                        last_date = datetime.strptime(last_checkin, "%Y-%m-%d")
                        today_date = datetime.now()
                        diff = (today_date - last_date).days
                        
                        if diff == 1:
                            current_days += 1
                        elif diff > 1:
                            current_days = 1
                    else:
                        current_days = 1
                    
                    max_days = max(record["max_days"], current_days)
                    
                    cursor.execute('''
                        UPDATE records 
                        SET last_checkin = ?, current_days = ?, max_days = ?, total_checkins = total_checkins + 1
                        WHERE user_id = ?
                    ''', (today, current_days, max_days, user_id))
                    
                    cursor.execute("UPDATE users SET exp = exp + 5 WHERE id = ?", (user_id,))
                
                result = {"success": True, "message": "打卡成功", "current_days": current_days if record else 1}
            
            conn.commit()
            
            if cache:
                cache.delete(f"user_stats:{user_id}")
            
            logger.info(f"User {user_id} checked in")
            return result
    
    @staticmethod
    def emergency_relief(user_id: int, reason: str = "") -> Dict[str, Any]:
        today = datetime.now().strftime("%Y-%m-%d")
        
        with get_db() as conn:
            cursor = conn.cursor()
            
            note = "紧急止损 - 破戒记录"
            if reason:
                note += f" - 原因：{reason}"
            
            cursor.execute(
                "INSERT OR REPLACE INTO checkins (user_id, checkin_date, mood, note) VALUES (?, ?, 'broken', ?)",
                (user_id, today, note)
            )
            
            cursor.execute("UPDATE records SET current_days = 0 WHERE user_id = ?", (user_id,))
            
            conn.commit()
            
            if cache:
                cache.delete(f"user_stats:{user_id}")
            
            logger.info(f"User {user_id} emergency relief: {reason}")
            return {"success": True, "message": "已重置连续天数，调整心态重新开始！"}
    
    @staticmethod
    def signin(user_id: int) -> Dict[str, Any]:
        today = datetime.now().strftime("%Y-%m-%d")
        
        with get_db() as conn:
            cursor = conn.cursor()
            
            cursor.execute("SELECT * FROM signins WHERE user_id = ? AND signin_date = ?", (user_id, today))
            existing = cursor.fetchone()
            
            if existing:
                return {"success": False, "error": "今日已签到"}
            
            yesterday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
            cursor.execute("SELECT * FROM signins WHERE user_id = ? AND signin_date = ?", (user_id, yesterday))
            yesterday_signin = cursor.fetchone()
            
            streak_days = 1
            if yesterday_signin:
                streak_days = yesterday_signin["streak_days"] + 1
            
            currency_reward = 10
            exp_reward = 20
            
            cursor.execute(
                "INSERT INTO signins (user_id, signin_date, streak_days, reward) VALUES (?, ?, ?, ?)",
                (user_id, today, streak_days, currency_reward)
            )
            
            cursor.execute(
                "UPDATE users SET currency = currency + ?, exp = exp + ? WHERE id = ?",
                (currency_reward, exp_reward, user_id)
            )
            
            conn.commit()
            
            if cache:
                cache.delete(f"user_stats:{user_id}")
            
            logger.info(f"User {user_id} signed in, streak: {streak_days}")
            return {"success": True, "reward": currency_reward, "exp_reward": exp_reward, "streak_days": streak_days}


class PostService:
    @staticmethod
    def get_posts(category: str = "all", sort: str = "latest", limit: int = 50) -> List[Dict[str, Any]]:
        cache_key = f"posts:{category}:{sort}"
        if cache:
            cached_posts = cache.get(cache_key)
            if cached_posts:
                return cached_posts
        
        with get_db() as conn:
            cursor = conn.cursor()
            
            if category == "all":
                query = '''
                    SELECT p.*, u.username, u.level, u.exp,
                           (SELECT COUNT(*) FROM comments WHERE post_id = p.id) as comment_count,
                           (SELECT COUNT(*) FROM likes WHERE target_type = 'post' AND target_id = p.id) as like_count
                    FROM posts p
                    LEFT JOIN users u ON p.user_id = u.id
                    WHERE 1=1
                '''
                params = []
            else:
                query = '''
                    SELECT p.*, u.username, u.level, u.exp,
                           (SELECT COUNT(*) FROM comments WHERE post_id = p.id) as comment_count,
                           (SELECT COUNT(*) FROM likes WHERE target_type = 'post' AND target_id = p.id) as like_count
                    FROM posts p
                    LEFT JOIN users u ON p.user_id = u.id
                    WHERE p.category = ?
                '''
                params = [category]
            
            if sort == "latest":
                query += " ORDER BY p.created_at DESC"
            elif sort == "popular":
                query += " ORDER BY like_count DESC, p.created_at DESC"
            
            query += f" LIMIT {limit}"
            
            cursor.execute(query, params)
            raw_posts = cursor.fetchall()
            
            posts = []
            for post in raw_posts:
                post_dict = dict(post)
                _, level_name = get_user_level(post_dict["exp"]) if post_dict["exp"] is not None else (1, "炼气期")
                post_dict["level_name"] = level_name
                
                if not post_dict["is_anonymous"]:
                    post_dict["streak_days"] = get_user_streak_days(post_dict["user_id"], cursor)
                else:
                    post_dict["streak_days"] = 0
                
                posts.append(post_dict)
            
            if cache:
                cache.set(cache_key, posts, ttl=60)
            
            return posts
    
    @staticmethod
    def get_post(post_id: int, user_id: Optional[int] = None) -> Optional[Dict[str, Any]]:
        with get_db() as conn:
            cursor = conn.cursor()
            
            cursor.execute("UPDATE posts SET views = views + 1 WHERE id = ?", (post_id,))
            
            cursor.execute('''
                SELECT p.*, u.username, u.id as user_id, u.level, u.exp,
                       (SELECT COUNT(*) FROM likes WHERE target_type = 'post' AND target_id = p.id) as like_count
                FROM posts p
                LEFT JOIN users u ON p.user_id = u.id
                WHERE p.id = ?
            ''', (post_id,))
            post = cursor.fetchone()
            
            if not post:
                return None
            
            post_dict = dict(post)
            _, level_name = get_user_level(post_dict["exp"]) if post_dict["exp"] is not None else (1, "炼气期")
            post_dict["level_name"] = level_name
            
            if not post_dict["is_anonymous"]:
                post_dict["streak_days"] = get_user_streak_days(post_dict["user_id"], cursor)
            else:
                post_dict["streak_days"] = 0
            
            if user_id:
                cursor.execute(
                    "SELECT * FROM likes WHERE user_id = ? AND target_type = 'post' AND target_id = ?",
                    (user_id, post_id)
                )
                post_dict["liked"] = cursor.fetchone() is not None
            else:
                post_dict["liked"] = False
            
            conn.commit()
            return post_dict
    
    @staticmethod
    def create_post(user_id: int, title: str, content: str, category: str, is_anonymous: bool) -> int:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO posts (user_id, title, content, category, is_anonymous) VALUES (?, ?, ?, ?, ?)",
                (user_id, title, content, category, 1 if is_anonymous else 0)
            )
            conn.commit()
            post_id = cursor.lastrowid
            
            if cache:
                cache.delete(f"posts:{category}:latest")
                cache.delete(f"posts:all:latest")
            
            logger.info(f"Post created: {post_id} by user {user_id}")
            return post_id
    
    @staticmethod
    def get_like_count(target_type: str, target_id: int) -> int:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT COUNT(*) as count FROM likes WHERE target_type = ? AND target_id = ?",
                (target_type, target_id)
            )
            return cursor.fetchone()["count"]
    
    @staticmethod
    def toggle_like(user_id: int, target_type: str, target_id: int) -> Dict[str, Any]:
        with get_db() as conn:
            cursor = conn.cursor()
            
            cursor.execute(
                "SELECT * FROM likes WHERE user_id = ? AND target_type = ? AND target_id = ?",
                (user_id, target_type, target_id)
            )
            existing = cursor.fetchone()
            
            if existing:
                cursor.execute(
                    "DELETE FROM likes WHERE user_id = ? AND target_type = ? AND target_id = ?",
                    (user_id, target_type, target_id)
                )
                liked = False
            else:
                cursor.execute(
                    "INSERT INTO likes (user_id, target_type, target_id) VALUES (?, ?, ?)",
                    (user_id, target_type, target_id)
                )
                liked = True
                
                cursor.execute(
                    "UPDATE users SET currency = currency + 3, exp = exp + 5 WHERE id = ?",
                    (user_id,)
                )
            
            cursor.execute(
                "SELECT COUNT(*) as count FROM likes WHERE target_type = ? AND target_id = ?",
                (target_type, target_id)
            )
            count = cursor.fetchone()["count"]
            
            conn.commit()
            
            return {"liked": liked, "count": count}
