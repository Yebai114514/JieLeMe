from typing import Optional, Dict, Any, List, Tuple
from datetime import datetime
import re
from .database import get_db
from .cache import cache
from .logger import logger
from .notification_service import NotificationService, NotificationType
from .websocket_manager import manager


class FollowService:
    @staticmethod
    def follow(follower_id: int, following_id: int) -> Tuple[bool, str]:
        if follower_id == following_id:
            return False, "不能关注自己"
        
        with get_db() as conn:
            cursor = conn.cursor()
            
            cursor.execute("SELECT id FROM users WHERE id = ?", (following_id,))
            if not cursor.fetchone():
                return False, "用户不存在"
            
            cursor.execute(
                "SELECT id FROM follows WHERE follower_id = ? AND following_id = ?",
                (follower_id, following_id)
            )
            if cursor.fetchone():
                return False, "已经关注了该用户"
            
            cursor.execute(
                "INSERT INTO follows (follower_id, following_id) VALUES (?, ?)",
                (follower_id, following_id)
            )
            conn.commit()
            
            FollowService._clear_follow_cache(follower_id, following_id)
            
            logger.info(f"User {follower_id} followed user {following_id}")
            return True, "关注成功"
    
    @staticmethod
    def unfollow(follower_id: int, following_id: int) -> Tuple[bool, str]:
        with get_db() as conn:
            cursor = conn.cursor()
            
            cursor.execute(
                "DELETE FROM follows WHERE follower_id = ? AND following_id = ?",
                (follower_id, following_id)
            )
            
            if cursor.rowcount == 0:
                return False, "未关注该用户"
            
            conn.commit()
            FollowService._clear_follow_cache(follower_id, following_id)
            
            logger.info(f"User {follower_id} unfollowed user {following_id}")
            return True, "取消关注成功"
    
    @staticmethod
    def is_following(follower_id: int, following_id: int) -> bool:
        cache_key = f"is_following:{follower_id}:{following_id}"
        if cache:
            cached = cache.get(cache_key)
            if cached is not None:
                return cached
        
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id FROM follows WHERE follower_id = ? AND following_id = ?",
                (follower_id, following_id)
            )
            result = cursor.fetchone() is not None
            
            if cache:
                cache.set(cache_key, result, ttl=300)
            
            return result
    
    @staticmethod
    def get_following_count(user_id: int) -> int:
        cache_key = f"following_count:{user_id}"
        if cache:
            cached = cache.get(cache_key)
            if cached is not None:
                return cached
        
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT COUNT(*) as count FROM follows WHERE follower_id = ?",
                (user_id,)
            )
            count = cursor.fetchone()["count"]
            
            if cache:
                cache.set(cache_key, count, ttl=300)
            
            return count
    
    @staticmethod
    def get_follower_count(user_id: int) -> int:
        cache_key = f"follower_count:{user_id}"
        if cache:
            cached = cache.get(cache_key)
            if cached is not None:
                return cached
        
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT COUNT(*) as count FROM follows WHERE following_id = ?",
                (user_id,)
            )
            count = cursor.fetchone()["count"]
            
            if cache:
                cache.set(cache_key, count, ttl=300)
            
            return count
    
    @staticmethod
    def get_following_list(user_id: int, page: int = 1, per_page: int = 20) -> Dict[str, Any]:
        offset = (page - 1) * per_page
        
        with get_db() as conn:
            cursor = conn.cursor()
            
            cursor.execute(
                "SELECT COUNT(*) as count FROM follows WHERE follower_id = ?",
                (user_id,)
            )
            total = cursor.fetchone()["count"]
            
            cursor.execute('''
                SELECT u.id, u.username, u.avatar, u.bio, u.level, f.created_at as followed_at
                FROM follows f
                JOIN users u ON f.following_id = u.id
                WHERE f.follower_id = ?
                ORDER BY f.created_at DESC
                LIMIT ? OFFSET ?
            ''', (user_id, per_page, offset))
            
            users = [dict(row) for row in cursor.fetchall()]
            
            return {
                "users": users,
                "total": total,
                "page": page,
                "per_page": per_page,
                "total_pages": (total + per_page - 1) // per_page if total > 0 else 0
            }
    
    @staticmethod
    def get_follower_list(user_id: int, page: int = 1, per_page: int = 20) -> Dict[str, Any]:
        offset = (page - 1) * per_page
        
        with get_db() as conn:
            cursor = conn.cursor()
            
            cursor.execute(
                "SELECT COUNT(*) as count FROM follows WHERE following_id = ?",
                (user_id,)
            )
            total = cursor.fetchone()["count"]
            
            cursor.execute('''
                SELECT u.id, u.username, u.avatar, u.bio, u.level, f.created_at as followed_at,
                       CASE WHEN f2.id IS NOT NULL THEN 1 ELSE 0 END as is_following_back
                FROM follows f
                JOIN users u ON f.follower_id = u.id
                LEFT JOIN follows f2 ON f2.follower_id = ? AND f2.following_id = u.id
                WHERE f.following_id = ?
                ORDER BY f.created_at DESC
                LIMIT ? OFFSET ?
            ''', (user_id, user_id, per_page, offset))
            
            users = [dict(row) for row in cursor.fetchall()]
            
            return {
                "users": users,
                "total": total,
                "page": page,
                "per_page": per_page,
                "total_pages": (total + per_page - 1) // per_page if total > 0 else 0
            }
    
    @staticmethod
    def get_mutual_follows(user_id: int, other_user_id: int) -> List[Dict[str, Any]]:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT u.id, u.username, u.avatar
                FROM users u
                WHERE u.id IN (
                    SELECT f1.following_id FROM follows f1
                    WHERE f1.follower_id = ?
                    INTERSECT
                    SELECT f2.following_id FROM follows f2
                    WHERE f2.follower_id = ?
                )
                LIMIT 10
            ''', (user_id, other_user_id))
            
            return [dict(row) for row in cursor.fetchall()]
    
    @staticmethod
    def _clear_follow_cache(follower_id: int, following_id: int):
        keys_to_delete = [
            f"is_following:{follower_id}:{following_id}",
            f"following_count:{follower_id}",
            f"follower_count:{following_id}",
        ]
        
        if cache:
            for key in keys_to_delete:
                cache.delete(key)


class MessageService:
    MAX_MESSAGE_LENGTH = 2000
    MESSAGES_PER_PAGE = 50
    
    @staticmethod
    def sanitize_content(content: str) -> str:
        content = content.strip()
        content = re.sub(r'<[^>]+>', '', content)
        content = content[:MessageService.MAX_MESSAGE_LENGTH]
        return content
    
    @staticmethod
    def get_or_create_conversation(user1_id: int, user2_id: int) -> int:
        if user1_id > user2_id:
            user1_id, user2_id = user2_id, user1_id
        
        with get_db() as conn:
            cursor = conn.cursor()
            
            cursor.execute(
                "SELECT id FROM conversations WHERE user1_id = ? AND user2_id = ?",
                (user1_id, user2_id)
            )
            conv = cursor.fetchone()
            
            if conv:
                return conv["id"]
            
            cursor.execute(
                "INSERT INTO conversations (user1_id, user2_id) VALUES (?, ?)",
                (user1_id, user2_id)
            )
            conn.commit()
            
            logger.info(f"Conversation created between users {user1_id} and {user2_id}")
            return cursor.lastrowid
    
    @staticmethod
    def send_message(
        sender_id: int,
        receiver_id: int,
        content: str
    ) -> Tuple[Optional[int], str]:
        if sender_id == receiver_id:
            return None, "不能给自己发送消息"
        
        content = MessageService.sanitize_content(content)
        if not content:
            return None, "消息内容不能为空"
        
        with get_db() as conn:
            cursor = conn.cursor()
            
            cursor.execute("SELECT id FROM users WHERE id = ?", (receiver_id,))
            if not cursor.fetchone():
                return None, "接收者不存在"
            
            conversation_id = MessageService.get_or_create_conversation(sender_id, receiver_id)
            
            cursor.execute('''
                INSERT INTO messages (conversation_id, sender_id, receiver_id, content)
                VALUES (?, ?, ?, ?)
            ''', (conversation_id, sender_id, receiver_id, content))
            
            message_id = cursor.lastrowid
            
            cursor.execute('''
                UPDATE conversations 
                SET last_message_id = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
            ''', (message_id, conversation_id))
            
            conn.commit()
            
            MessageService._clear_unread_cache(receiver_id)
            
            NotificationService.create_notification(
                user_id=receiver_id,
                notification_type=NotificationType.SYSTEM,
                title="新私信",
                content=f"你收到了一条新私信",
                sender_id=sender_id,
                target_type="message",
                target_id=message_id
            )
            
            # 通过WebSocket推送消息
            message_data = {
                "type": "new_message",
                "message": {
                    "id": message_id,
                    "conversation_id": conversation_id,
                    "sender_id": sender_id,
                    "receiver_id": receiver_id,
                    "content": content,
                    "is_read": 0,
                    "created_at": datetime.now().isoformat()
                }
            }
            import asyncio
            asyncio.create_task(manager.send_personal_message(message_data, receiver_id))
            
            logger.debug(f"Message {message_id} sent from {sender_id} to {receiver_id}")
            return message_id, "发送成功"
    
    @staticmethod
    def get_conversations(user_id: int, page: int = 1, per_page: int = 20) -> Dict[str, Any]:
        offset = (page - 1) * per_page
        
        with get_db() as conn:
            cursor = conn.cursor()
            
            cursor.execute('''
                SELECT COUNT(*) as count FROM conversations
                WHERE user1_id = ? OR user2_id = ?
            ''', (user_id, user_id))
            total = cursor.fetchone()["count"]
            
            cursor.execute('''
                SELECT 
                    c.id,
                    c.user1_id,
                    c.user2_id,
                    c.updated_at,
                    m.id as last_message_id,
                    m.content as last_message_content,
                    m.sender_id as last_sender_id,
                    m.created_at as last_message_time,
                    m.is_read as last_message_read,
                    CASE 
                        WHEN c.user1_id = ? THEN c.user2_id
                        ELSE c.user1_id
                    END as other_user_id,
                    u.username as other_username,
                    u.avatar as other_avatar,
                    u.level as other_level
                FROM conversations c
                LEFT JOIN messages m ON c.last_message_id = m.id
                LEFT JOIN users u ON (
                    CASE 
                        WHEN c.user1_id = ? THEN c.user2_id
                        ELSE c.user1_id
                    END
                ) = u.id
                WHERE c.user1_id = ? OR c.user2_id = ?
                ORDER BY c.updated_at DESC
                LIMIT ? OFFSET ?
            ''', (user_id, user_id, user_id, user_id, per_page, offset))
            
            conversations = []
            for row in cursor.fetchall():
                conv = dict(row)
                conv["unread_count"] = MessageService._get_conversation_unread(
                    conv["id"], user_id
                )
                conversations.append(conv)
            
            return {
                "conversations": conversations,
                "total": total,
                "page": page,
                "per_page": per_page,
                "total_pages": (total + per_page - 1) // per_page if total > 0 else 0
            }
    
    @staticmethod
    def _get_conversation_unread(conversation_id: int, user_id: int) -> int:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT COUNT(*) as count FROM messages
                WHERE conversation_id = ? AND receiver_id = ? AND is_read = 0
            ''', (conversation_id, user_id))
            return cursor.fetchone()["count"]
    
    @staticmethod
    def get_messages(
        conversation_id: int,
        user_id: int,
        before_id: int = None,
        limit: int = None
    ) -> List[Dict[str, Any]]:
        if limit is None:
            limit = MessageService.MESSAGES_PER_PAGE
        
        with get_db() as conn:
            cursor = conn.cursor()
            
            cursor.execute('''
                SELECT id FROM conversations
                WHERE id = ? AND (user1_id = ? OR user2_id = ?)
            ''', (conversation_id, user_id, user_id))
            
            if not cursor.fetchone():
                return []
            
            if before_id:
                cursor.execute('''
                    SELECT m.id, m.sender_id, m.receiver_id, m.content, 
                           m.is_read, m.read_at, m.created_at,
                           u.username as sender_name, u.avatar as sender_avatar
                    FROM messages m
                    JOIN users u ON m.sender_id = u.id
                    WHERE m.conversation_id = ? AND m.id < ?
                    AND m.id NOT IN (
                        SELECT message_id FROM message_deletions WHERE user_id = ?
                    )
                    ORDER BY m.id DESC
                    LIMIT ?
                ''', (conversation_id, before_id, user_id, limit))
            else:
                cursor.execute('''
                    SELECT m.id, m.sender_id, m.receiver_id, m.content,
                           m.is_read, m.read_at, m.created_at,
                           u.username as sender_name, u.avatar as sender_avatar
                    FROM messages m
                    JOIN users u ON m.sender_id = u.id
                    WHERE m.conversation_id = ?
                    AND m.id NOT IN (
                        SELECT message_id FROM message_deletions WHERE user_id = ?
                    )
                    ORDER BY m.id DESC
                    LIMIT ?
                ''', (conversation_id, user_id, limit))
            
            messages = [dict(row) for row in cursor.fetchall()]
            messages.reverse()
            
            return messages
    
    @staticmethod
    def mark_conversation_read(conversation_id: int, user_id: int) -> int:
        with get_db() as conn:
            cursor = conn.cursor()
            
            cursor.execute('''
                UPDATE messages
                SET is_read = 1, read_at = CURRENT_TIMESTAMP
                WHERE conversation_id = ? AND receiver_id = ? AND is_read = 0
            ''', (conversation_id, user_id))
            
            affected = cursor.rowcount
            conn.commit()
            
            MessageService._clear_unread_cache(user_id)
            
            return affected
    
    @staticmethod
    def get_unread_count(user_id: int) -> int:
        cache_key = f"unread_messages:{user_id}"
        if cache:
            cached = cache.get(cache_key)
            if cached is not None:
                return cached
        
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT COUNT(*) as count FROM messages
                WHERE receiver_id = ? AND is_read = 0
            ''', (user_id,))
            
            count = cursor.fetchone()["count"]
            
            if cache:
                cache.set(cache_key, count, ttl=60)
            
            return count
    
    @staticmethod
    def delete_message(message_id: int, user_id: int) -> bool:
        with get_db() as conn:
            cursor = conn.cursor()
            
            cursor.execute('''
                SELECT m.id, m.sender_id, m.receiver_id
                FROM messages m
                WHERE m.id = ?
            ''', (message_id,))
            
            message = cursor.fetchone()
            if not message:
                return False
            
            if message["sender_id"] != user_id and message["receiver_id"] != user_id:
                return False
            
            cursor.execute('''
                INSERT OR IGNORE INTO message_deletions (message_id, user_id)
                VALUES (?, ?)
            ''', (message_id, user_id))
            
            conn.commit()
            return True
    
    @staticmethod
    def delete_conversation(conversation_id: int, user_id: int) -> bool:
        with get_db() as conn:
            cursor = conn.cursor()
            
            cursor.execute('''
                SELECT id FROM conversations
                WHERE id = ? AND (user1_id = ? OR user2_id = ?)
            ''', (conversation_id, user_id, user_id))
            
            if not cursor.fetchone():
                return False
            
            cursor.execute('''
                INSERT INTO message_deletions (message_id, user_id)
                SELECT id, ? FROM messages WHERE conversation_id = ?
            ''', (user_id, conversation_id))
            
            conn.commit()
            
            MessageService._clear_unread_cache(user_id)
            
            return True
    
    @staticmethod
    def get_conversation_info(conversation_id: int, user_id: int) -> Optional[Dict[str, Any]]:
        with get_db() as conn:
            cursor = conn.cursor()
            
            cursor.execute('''
                SELECT 
                    c.*,
                    CASE 
                        WHEN c.user1_id = ? THEN c.user2_id
                        ELSE c.user1_id
                    END as other_user_id,
                    u.username as other_username,
                    u.avatar as other_avatar,
                    u.bio as other_bio,
                    u.level as other_level
                FROM conversations c
                JOIN users u ON (
                    CASE 
                        WHEN c.user1_id = ? THEN c.user2_id
                        ELSE c.user1_id
                    END
                ) = u.id
                WHERE c.id = ? AND (c.user1_id = ? OR c.user2_id = ?)
            ''', (user_id, user_id, conversation_id, user_id, user_id))
            
            result = cursor.fetchone()
            return dict(result) if result else None
    
    @staticmethod
    def _clear_unread_cache(user_id: int):
        if cache:
            cache.delete(f"unread_messages:{user_id}")


class SocialHelper:
    @staticmethod
    def get_user_social_info(user_id: int, current_user_id: int = None) -> Dict[str, Any]:
        info = {
            "following_count": FollowService.get_following_count(user_id),
            "follower_count": FollowService.get_follower_count(user_id),
            "is_following": False,
            "is_followed_by": False,
        }
        
        if current_user_id and current_user_id != user_id:
            info["is_following"] = FollowService.is_following(current_user_id, user_id)
            info["is_followed_by"] = FollowService.is_following(user_id, current_user_id)
        
        return info
    
    @staticmethod
    def get_conversation_with_user(current_user_id: int, other_user_id: int) -> Optional[int]:
        with get_db() as conn:
            cursor = conn.cursor()
            
            user1_id = min(current_user_id, other_user_id)
            user2_id = max(current_user_id, other_user_id)
            
            cursor.execute(
                "SELECT id FROM conversations WHERE user1_id = ? AND user2_id = ?",
                (user1_id, user2_id)
            )
            
            result = cursor.fetchone()
            return result["id"] if result else None
    
    @staticmethod
    def search_users(query: str, current_user_id: int = None, limit: int = 10) -> List[Dict[str, Any]]:
        if not query or len(query) < 1:
            return []
        
        query = query.strip()
        
        with get_db() as conn:
            cursor = conn.cursor()
            
            if current_user_id:
                cursor.execute('''
                    SELECT u.id, u.username, u.avatar, u.bio, u.level,
                           CASE WHEN f.id IS NOT NULL THEN 1 ELSE 0 END as is_following
                    FROM users u
                    LEFT JOIN follows f ON f.follower_id = ? AND f.following_id = u.id
                    WHERE u.id != ? AND u.username LIKE ?
                    ORDER BY u.level DESC, u.username
                    LIMIT ?
                ''', (current_user_id, current_user_id, f"%{query}%", limit))
            else:
                cursor.execute('''
                    SELECT id, username, avatar, bio, level, 0 as is_following
                    FROM users
                    WHERE username LIKE ?
                    ORDER BY level DESC, username
                    LIMIT ?
                ''', (f"%{query}%", limit))
            
            return [dict(row) for row in cursor.fetchall()]
