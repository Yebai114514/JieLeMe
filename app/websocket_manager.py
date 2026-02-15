from typing import Dict, Set
import asyncio
import json
from .logger import logger


class ConnectionManager:
    def __init__(self):
        # user_id -> set of websocket connections
        self.active_connections: Dict[int, set] = {}
        # websocket -> user_id
        self.connection_to_user: Dict = {}
    
    async def connect(self, websocket, user_id: int):
        if user_id not in self.active_connections:
            self.active_connections[user_id] = set()
        
        self.active_connections[user_id].add(websocket)
        self.connection_to_user[websocket] = user_id
        
        logger.info(f"WebSocket connected for user {user_id}")
    
    def disconnect(self, websocket):
        if websocket in self.connection_to_user:
            user_id = self.connection_to_user[websocket]
            if user_id in self.active_connections:
                self.active_connections[user_id].discard(websocket)
                if not self.active_connections[user_id]:
                    del self.active_connections[user_id]
            del self.connection_to_user[websocket]
            logger.info(f"WebSocket disconnected for user {user_id}")
    
    async def send_personal_message(self, message: dict, user_id: int):
        if user_id in self.active_connections:
            disconnected = set()
            for connection in self.active_connections[user_id]:
                try:
                    await connection.send_json(message)
                except Exception as e:
                    logger.error(f"Error sending message to user {user_id}: {e}")
                    disconnected.add(connection)
            
            for conn in disconnected:
                self.disconnect(conn)
            
            return len(self.active_connections[user_id]) > 0
        return False
    
    async def broadcast(self, message: dict, exclude_users: set = None):
        if exclude_users is None:
            exclude_users = set()
        
        disconnected = set()
        for user_id, connections in self.active_connections.items():
            if user_id in exclude_users:
                continue
            
            for connection in connections:
                try:
                    await connection.send_json(message)
                except Exception as e:
                    logger.error(f"Error broadcasting to user {user_id}: {e}")
                    disconnected.add(connection)
        
        for conn in disconnected:
            self.disconnect(conn)
    
    async def send_notification_update(self, user_id: int):
        """发送通知更新消息"""
        from .notification_service import NotificationService
        unread_count = NotificationService.get_unread_count(user_id)
        
        message = {
            "type": "notification_update",
            "unread_count": unread_count
        }
        
        await self.send_personal_message(message, user_id)
    
    async def send_post_update(self, post_id: int, update_type: str, data: dict):
        """发送帖子更新消息"""
        message = {
            "type": "post_update",
            "post_id": post_id,
            "update_type": update_type,
            "data": data
        }
        
        # 广播给所有连接的用户
        await self.broadcast(message)


manager = ConnectionManager()