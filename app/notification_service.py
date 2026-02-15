from typing import Optional, Dict, Any, List, Tuple
from datetime import datetime, timedelta
from .database import get_db
from .cache import cache
from .logger import logger
from .websocket_manager import manager
import asyncio


class NotificationType:
    LIKE_POST = "like_post"
    LIKE_COMMENT = "like_comment"
    COMMENT_POST = "comment_post"
    REPLY_COMMENT = "reply_comment"
    SYSTEM = "system"
    ACHIEVEMENT = "achievement"
    LEVEL_UP = "level_up"
    BAN = "ban"
    ANNOUNCEMENT = "announcement"


class NotificationService:
    @staticmethod
    def create_notification(
        user_id: int,
        notification_type: str,
        title: str,
        content: str,
        sender_id: int = None,
        target_type: str = None,
        target_id: int = None
    ) -> int:
        with get_db() as conn:
            cursor = conn.cursor()
            is_mysql = hasattr(conn, 'get_host_info')
            
            if is_mysql:
                cursor.execute('''
                    INSERT INTO notifications 
                    (user_id, type, title, content, sender_id, target_type, target_id)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                ''', (user_id, notification_type, title, content, sender_id, target_type, target_id))
            else:
                cursor.execute('''
                    INSERT INTO notifications 
                    (user_id, type, title, content, sender_id, target_type, target_id)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                ''', (user_id, notification_type, title, content, sender_id, target_type, target_id))
            
            notification_id = cursor.lastrowid
            conn.commit()
            
            if cache:
                cache.delete(f"unread_count:{user_id}")
            
            # 发送WebSocket通知更新
            asyncio.create_task(manager.send_notification_update(user_id))
            
            logger.debug(f"Notification created for user {user_id}: {notification_type}")
            return notification_id
    
    @staticmethod
    def get_notifications(user_id: int, page: int = 1, per_page: int = 20) -> Dict[str, Any]:
        offset = (page - 1) * per_page
        
        with get_db() as conn:
            cursor = conn.cursor()
            is_mysql = hasattr(conn, 'get_host_info')
            
            if is_mysql:
                cursor.execute("SELECT COUNT(*) as count FROM notifications WHERE user_id = %s", (user_id,))
            else:
                cursor.execute("SELECT COUNT(*) as count FROM notifications WHERE user_id = ?", (user_id,))
            total = cursor.fetchone()["count"]
            
            if is_mysql:
                cursor.execute('''
                    SELECT n.*, u.username as sender_name
                    FROM notifications n
                    LEFT JOIN users u ON n.sender_id = u.id
                    WHERE n.user_id = %s
                    ORDER BY n.created_at DESC
                    LIMIT %s OFFSET %s
                ''', (user_id, per_page, offset))
            else:
                cursor.execute('''
                    SELECT n.*, u.username as sender_name
                    FROM notifications n
                    LEFT JOIN users u ON n.sender_id = u.id
                    WHERE n.user_id = ?
                    ORDER BY n.created_at DESC
                    LIMIT ? OFFSET ?
                ''', (user_id, per_page, offset))
            
            notifications = [dict(row) for row in cursor.fetchall()]
            
            return {
                "notifications": notifications,
                "total": total,
                "page": page,
                "per_page": per_page,
                "total_pages": (total + per_page - 1) // per_page
            }
    
    @staticmethod
    def get_unread_count(user_id: int) -> int:
        cache_key = f"unread_count:{user_id}"
        if cache:
            cached = cache.get(cache_key)
            if cached is not None:
                return cached
        
        with get_db() as conn:
            cursor = conn.cursor()
            is_mysql = hasattr(conn, 'get_host_info')
            
            if is_mysql:
                cursor.execute(
                    "SELECT COUNT(*) as count FROM notifications WHERE user_id = %s AND is_read = 0",
                    (user_id,)
                )
            else:
                cursor.execute(
                    "SELECT COUNT(*) as count FROM notifications WHERE user_id = ? AND is_read = 0",
                    (user_id,)
                )
            
            count = cursor.fetchone()["count"]
            
            if cache:
                cache.set(cache_key, count, ttl=60)
            
            return count
    
    @staticmethod
    def mark_as_read(notification_id: int, user_id: int) -> bool:
        with get_db() as conn:
            cursor = conn.cursor()
            is_mysql = hasattr(conn, 'get_host_info')
            
            if is_mysql:
                cursor.execute(
                    "UPDATE notifications SET is_read = 1 WHERE id = %s AND user_id = %s",
                    (notification_id, user_id)
                )
            else:
                cursor.execute(
                    "UPDATE notifications SET is_read = 1 WHERE id = ? AND user_id = ?",
                    (notification_id, user_id)
                )
            
            conn.commit()
            
            if cache:
                cache.delete(f"unread_count:{user_id}")
            
            return cursor.rowcount > 0
    
    @staticmethod
    def mark_all_as_read(user_id: int) -> int:
        with get_db() as conn:
            cursor = conn.cursor()
            is_mysql = hasattr(conn, 'get_host_info')
            
            if is_mysql:
                cursor.execute(
                    "UPDATE notifications SET is_read = 1 WHERE user_id = %s AND is_read = 0",
                    (user_id,)
                )
            else:
                cursor.execute(
                    "UPDATE notifications SET is_read = 1 WHERE user_id = ? AND is_read = 0",
                    (user_id,)
                )
            
            affected = cursor.rowcount
            conn.commit()
            
            if cache:
                cache.delete(f"unread_count:{user_id}")
            
            return affected
    
    @staticmethod
    def delete_notification(notification_id: int, user_id: int) -> bool:
        with get_db() as conn:
            cursor = conn.cursor()
            is_mysql = hasattr(conn, 'get_host_info')
            
            if is_mysql:
                cursor.execute(
                    "DELETE FROM notifications WHERE id = %s AND user_id = %s",
                    (notification_id, user_id)
                )
            else:
                cursor.execute(
                    "DELETE FROM notifications WHERE id = ? AND user_id = ?",
                    (notification_id, user_id)
                )
            
            conn.commit()
            return cursor.rowcount > 0
    
    @staticmethod
    def delete_all_read(user_id: int) -> int:
        with get_db() as conn:
            cursor = conn.cursor()
            is_mysql = hasattr(conn, 'get_host_info')
            
            if is_mysql:
                cursor.execute(
                    "DELETE FROM notifications WHERE user_id = %s AND is_read = 1",
                    (user_id,)
                )
            else:
                cursor.execute(
                    "DELETE FROM notifications WHERE user_id = ? AND is_read = 1",
                    (user_id,)
                )
            
            affected = cursor.rowcount
            conn.commit()
            return affected


class NotificationHelper:
    @staticmethod
    def notify_like_post(post_author_id: int, sender_id: int, sender_name: str, post_id: int, post_title: str):
        if post_author_id == sender_id:
            return
        
        NotificationService.create_notification(
            user_id=post_author_id,
            notification_type=NotificationType.LIKE_POST,
            title="收到新的点赞",
            content=f"{sender_name} 赞了你的帖子「{post_title[:20]}{'...' if len(post_title) > 20 else ''}」",
            sender_id=sender_id,
            target_type="post",
            target_id=post_id
        )
    
    @staticmethod
    def notify_like_comment(comment_author_id: int, sender_id: int, sender_name: str, comment_id: int, post_id: int):
        if comment_author_id == sender_id:
            return
        
        NotificationService.create_notification(
            user_id=comment_author_id,
            notification_type=NotificationType.LIKE_COMMENT,
            title="评论被点赞",
            content=f"{sender_name} 赞了你的评论",
            sender_id=sender_id,
            target_type="comment",
            target_id=comment_id
        )
    
    @staticmethod
    def notify_comment_post(post_author_id: int, sender_id: int, sender_name: str, post_id: int, post_title: str, comment_content: str):
        if post_author_id == sender_id:
            return
        
        NotificationService.create_notification(
            user_id=post_author_id,
            notification_type=NotificationType.COMMENT_POST,
            title="帖子有新评论",
            content=f"{sender_name} 评论了「{post_title[:15]}{'...' if len(post_title) > 15 else ''}」: {comment_content[:30]}{'...' if len(comment_content) > 30 else ''}",
            sender_id=sender_id,
            target_type="post",
            target_id=post_id
        )
    
    @staticmethod
    def notify_reply_comment(comment_author_id: int, sender_id: int, sender_name: str, post_id: int, reply_content: str):
        if comment_author_id == sender_id:
            return
        
        NotificationService.create_notification(
            user_id=comment_author_id,
            notification_type=NotificationType.REPLY_COMMENT,
            title="收到回复",
            content=f"{sender_name} 回复了你: {reply_content[:40]}{'...' if len(reply_content) > 40 else ''}",
            sender_id=sender_id,
            target_type="post",
            target_id=post_id
        )
    
    @staticmethod
    def notify_level_up(user_id: int, new_level: int, level_name: str):
        NotificationService.create_notification(
            user_id=user_id,
            notification_type=NotificationType.LEVEL_UP,
            title="等级提升",
            content=f"恭喜你升到 {level_name}（等级 {new_level}）！继续加油！",
            target_type="user",
            target_id=user_id
        )
    
    @staticmethod
    def notify_achievement(user_id: int, achievement_name: str, achievement_desc: str):
        NotificationService.create_notification(
            user_id=user_id,
            notification_type=NotificationType.ACHIEVEMENT,
            title=f"解锁成就: {achievement_name}",
            content=achievement_desc,
            target_type="user",
            target_id=user_id
        )
    
    @staticmethod
    def notify_system(user_id: int, title: str, content: str):
        NotificationService.create_notification(
            user_id=user_id,
            notification_type=NotificationType.SYSTEM,
            title=title,
            content=content
        )
    
    @staticmethod
    def notify_all_users(title: str, content: str):
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id FROM users")
            users = cursor.fetchall()
            
            for user in users:
                NotificationService.create_notification(
                    user_id=user["id"],
                    notification_type=NotificationType.ANNOUNCEMENT,
                    title=title,
                    content=content
                )
            
            logger.info(f"Broadcast notification sent to {len(users)} users")
