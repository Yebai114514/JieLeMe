import logging
import sys
import json
from logging.handlers import RotatingFileHandler
from pathlib import Path
from datetime import datetime
from typing import Any, Optional
from functools import wraps
from .config import settings


LOG_DIR = Path("logs")
LOG_DIR.mkdir(exist_ok=True)


class DetailedFormatter(logging.Formatter):
    def format(self, record):
        record.timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        
        if not hasattr(record, 'user_id'):
            record.user_id = "System"
        if not hasattr(record, 'client_ip'):
            record.client_ip = "-"
        if not hasattr(record, 'action'):
            record.action = "-"
        
        if hasattr(record, 'extra_data') and record.extra_data:
            record.extra_str = json.dumps(record.extra_data, ensure_ascii=False, default=str)
        else:
            record.extra_str = ""
        
        return super().format(record)


DETAILED_LOG_FORMAT = (
    "[%(timestamp)s] [%(levelname)s] "
    "[User:%(user_id)s] [IP:%(client_ip)s] "
    "[Action:%(action)s] %(message)s "
    "%(extra_str)s"
)


def setup_logging() -> logging.Logger:
    logger = logging.getLogger("jieleme")
    logger.setLevel(getattr(logging, settings.LOG_LEVEL))
    
    formatter = DetailedFormatter(DETAILED_LOG_FORMAT)
    
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)
    
    file_handler = RotatingFileHandler(
        LOG_DIR / "app.log",
        maxBytes=10 * 1024 * 1024,
        backupCount=10,
        encoding="utf-8"
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
    
    error_handler = RotatingFileHandler(
        LOG_DIR / "error.log",
        maxBytes=10 * 1024 * 1024,
        backupCount=10,
        encoding="utf-8"
    )
    error_handler.setLevel(logging.ERROR)
    error_handler.setFormatter(formatter)
    logger.addHandler(error_handler)
    
    action_handler = RotatingFileHandler(
        LOG_DIR / "actions.log",
        maxBytes=20 * 1024 * 1024,
        backupCount=20,
        encoding="utf-8"
    )
    action_handler.setLevel(logging.INFO)
    action_handler.setFormatter(formatter)
    logger.addHandler(action_handler)
    
    return logger


logger = setup_logging()


class ActionLogger:
    @staticmethod
    def _log(level: int, action: str, message: str, 
             user_id: Any = None, client_ip: str = "Unknown",
             extra_data: dict = None):
        extra = {
            "user_id": str(user_id) if user_id else "Guest",
            "client_ip": client_ip,
            "action": action,
            "extra_data": extra_data or {}
        }
        logger.log(level, message, extra=extra)
    
    @staticmethod
    def login(user_id: int, username: str, client_ip: str, success: bool = True):
        ActionLogger._log(
            logging.INFO, "LOGIN", 
            f"User login {'succeeded' if success else 'failed'}",
            user_id, client_ip,
            {"username": username, "success": success}
        )
    
    @staticmethod
    def logout(user_id: int, username: str, client_ip: str):
        ActionLogger._log(
            logging.INFO, "LOGOUT",
            "User logged out",
            user_id, client_ip,
            {"username": username}
        )
    
    @staticmethod
    def register(user_id: int, username: str, client_ip: str):
        ActionLogger._log(
            logging.INFO, "REGISTER",
            "New user registered",
            user_id, client_ip,
            {"username": username}
        )
    
    @staticmethod
    def checkin(user_id: int, username: str, client_ip: str, 
                note: str = "", mood: str = ""):
        ActionLogger._log(
            logging.INFO, "CHECKIN",
            f"User checked in, mood: {mood}",
            user_id, client_ip,
            {"username": username, "mood": mood, "note": note[:100] if note else ""}
        )
    
    @staticmethod
    def signin(user_id: int, username: str, client_ip: str,
               reward: int, exp_reward: int, streak_days: int):
        ActionLogger._log(
            logging.INFO, "DAILY_SIGNIN",
            f"Daily signin succeeded, streak: {streak_days} days",
            user_id, client_ip,
            {"username": username, "reward": reward, "exp_reward": exp_reward, "streak_days": streak_days}
        )
    
    @staticmethod
    def emergency(user_id: int, username: str, client_ip: str, reason: str):
        ActionLogger._log(
            logging.WARNING, "EMERGENCY_RELIEF",
            "User triggered emergency relief",
            user_id, client_ip,
            {"username": username, "reason": reason}
        )
    
    @staticmethod
    def post_create(user_id: int, username: str, client_ip: str,
                    post_id: int, title: str, category: str):
        ActionLogger._log(
            logging.INFO, "POST_CREATE",
            f"New post created: {title[:50]}",
            user_id, client_ip,
            {"username": username, "post_id": post_id, "title": title, "category": category}
        )
    
    @staticmethod
    def post_delete(user_id: int, username: str, client_ip: str,
                    post_id: int, title: str):
        ActionLogger._log(
            logging.INFO, "POST_DELETE",
            f"Post deleted: {title[:50]}",
            user_id, client_ip,
            {"username": username, "post_id": post_id, "title": title}
        )
    
    @staticmethod
    def comment_create(user_id: int, username: str, client_ip: str,
                       comment_id: int, post_id: int, content: str, 
                       is_anonymous: bool = False, parent_id: int = None):
        ActionLogger._log(
            logging.INFO, "COMMENT_CREATE",
            f"Comment posted: {content[:50]}...",
            user_id, client_ip,
            {
                "username": username,
                "comment_id": comment_id,
                "post_id": post_id,
                "content": content[:100],
                "is_anonymous": is_anonymous,
                "parent_id": parent_id
            }
        )
    
    @staticmethod
    def like(user_id: int, username: str, client_ip: str,
             target_type: str, target_id: int, liked: bool):
        action = "LIKE" if liked else "UNLIKE"
        ActionLogger._log(
            logging.INFO, f"{action}_{target_type.upper()}",
            f"{action}: {target_type}#{target_id}",
            user_id, client_ip,
            {"username": username, "target_type": target_type, "target_id": target_id, "liked": liked}
        )
    
    @staticmethod
    def profile_update(user_id: int, username: str, client_ip: str,
                       changes: dict):
        ActionLogger._log(
            logging.INFO, "PROFILE_UPDATE",
            "User updated profile",
            user_id, client_ip,
            {"username": username, "changes": changes}
        )
    
    @staticmethod
    def avatar_update(user_id: int, username: str, client_ip: str,
                      filename: str):
        ActionLogger._log(
            logging.INFO, "AVATAR_UPDATE",
            "User updated avatar",
            user_id, client_ip,
            {"username": username, "filename": filename}
        )
    
    @staticmethod
    def password_change(user_id: int, username: str, client_ip: str):
        ActionLogger._log(
            logging.INFO, "PASSWORD_CHANGE",
            "User changed password",
            user_id, client_ip,
            {"username": username}
        )
    
    @staticmethod
    def notification_read(user_id: int, username: str, client_ip: str,
                          notification_id: int):
        ActionLogger._log(
            logging.DEBUG, "NOTIFICATION_READ",
            f"Notification read #{notification_id}",
            user_id, client_ip,
            {"username": username, "notification_id": notification_id}
        )
    
    @staticmethod
    def notification_clear_all(user_id: int, username: str, client_ip: str,
                               count: int):
        ActionLogger._log(
            logging.INFO, "NOTIFICATION_CLEAR_ALL",
            f"Cleared all notifications, count: {count}",
            user_id, client_ip,
            {"username": username, "count": count}
        )
    
    @staticmethod
    def admin_action(user_id: int, username: str, client_ip: str,
                     action: str, target: str, details: dict = None):
        ActionLogger._log(
            logging.WARNING, f"ADMIN_{action.upper()}",
            f"Admin action: {action} -> {target}",
            user_id, client_ip,
            {"username": username, "target": target, "details": details or {}}
        )
    
    @staticmethod
    def ban_user(admin_id: int, admin_name: str, client_ip: str,
                 target_user_id: int, target_username: str, 
                 reason: str, duration: str):
        ActionLogger._log(
            logging.WARNING, "USER_BAN",
            f"User banned: {target_username}",
            admin_id, client_ip,
            {
                "admin_name": admin_name,
                "target_user_id": target_user_id,
                "target_username": target_username,
                "reason": reason,
                "duration": duration
            }
        )
    
    @staticmethod
    def announcement(admin_id: int, admin_name: str, client_ip: str,
                     title: str, action: str):
        ActionLogger._log(
            logging.INFO, "ANNOUNCEMENT",
            f"Announcement {action}: {title[:30]}",
            admin_id, client_ip,
            {"admin_name": admin_name, "title": title, "action": action}
        )
    
    @staticmethod
    def error(user_id: Any, client_ip: str, error_type: str, 
              error_msg: str, details: dict = None):
        ActionLogger._log(
            logging.ERROR, "ERROR",
            f"{error_type}: {error_msg}",
            user_id, client_ip,
            details or {}
        )
    
    @staticmethod
    def request(user_id: Any, client_ip: str, method: str, 
                path: str, status_code: int, duration_ms: float,
                user_agent: str = ""):
        ActionLogger._log(
            logging.DEBUG, "REQUEST",
            f"{method} {path} -> {status_code} ({duration_ms:.2f}ms)",
            user_id, client_ip,
            {"method": method, "path": path, "status_code": status_code, 
             "duration_ms": duration_ms, "user_agent": user_agent[:100]}
        )
    
    @staticmethod
    def slow_request(user_id: Any, client_ip: str, method: str,
                     path: str, duration_ms: float):
        ActionLogger._log(
            logging.WARNING, "SLOW_REQUEST",
            f"{method} {path} took {duration_ms:.2f}ms",
            user_id, client_ip,
            {"method": method, "path": path, "duration_ms": duration_ms}
        )
    
    @staticmethod
    def security(user_id: Any, client_ip: str, event: str, details: dict = None):
        ActionLogger._log(
            logging.WARNING, "SECURITY",
            event,
            user_id, client_ip,
            details or {}
        )
    
    @staticmethod
    def rate_limit(client_ip: str, path: str, limit: int):
        ActionLogger._log(
            logging.WARNING, "RATE_LIMIT",
            "Request rate limited",
            None, client_ip,
            {"path": path, "limit": limit}
        )
    
    @staticmethod
    def currency_change(user_id: int, username: str, client_ip: str,
                        amount: int, reason: str, new_balance: int):
        ActionLogger._log(
            logging.INFO, "CURRENCY_CHANGE",
            f"Currency {'+' if amount >= 0 else ''}{amount}: {reason}",
            user_id, client_ip,
            {"username": username, "amount": amount, "reason": reason, "new_balance": new_balance}
        )
    
    @staticmethod
    def exp_change(user_id: int, username: str, client_ip: str,
                   amount: int, reason: str, new_exp: int):
        ActionLogger._log(
            logging.INFO, "EXP_CHANGE",
            f"Experience {'+' if amount >= 0 else ''}{amount}: {reason}",
            user_id, client_ip,
            {"username": username, "amount": amount, "reason": reason, "new_exp": new_exp}
        )
    
    @staticmethod
    def ddos_attempt(client_ip: str, request_count: int, ban_duration: int):
        ActionLogger._log(
            logging.WARNING, "DDoS_ATTEMPT",
            f"Potential DDoS attempt detected",
            None, client_ip,
            {"request_count": request_count, "ban_duration": ban_duration}
        )
    
    @staticmethod
    def ip_banned(client_ip: str, reason: str, ban_duration: int):
        ActionLogger._log(
            logging.WARNING, "IP_BANNED",
            f"IP banned for suspicious activity",
            None, client_ip,
            {"reason": reason, "ban_duration": ban_duration}
        )
    
    @staticmethod
    def bot_detected(client_ip: str, user_agent: str, action: str):
        ActionLogger._log(
            logging.WARNING, "BOT_DETECTED",
            f"Bot detected: {action}",
            None, client_ip,
            {"user_agent": user_agent[:100], "action": action}
        )
    
    @staticmethod
    def suspicious_activity(user_id: Any, client_ip: str, activity: str, details: dict = None):
        ActionLogger._log(
            logging.WARNING, "SUSPICIOUS_ACTIVITY",
            f"Suspicious activity detected: {activity}",
            user_id, client_ip,
            details or {}
        )
    
    @staticmethod
    def security_alert(level: str, message: str, client_ip: str, details: dict = None):
        log_level = logging.WARNING if level == "warning" else logging.ERROR
        ActionLogger._log(
            log_level, "SECURITY_ALERT",
            message,
            None, client_ip,
            details or {}
        )
    
    @staticmethod
    def monitoring(client_ip: str, metric: str, value: float, details: dict = None):
        ActionLogger._log(
            logging.INFO, "MONITORING",
            f"{metric}: {value}",
            None, client_ip,
            {"metric": metric, "value": value, **(details or {})}
        )
