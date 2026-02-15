from fastapi import APIRouter, Request, Form, HTTPException, Query
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from typing import Optional
from ..database import get_current_user, get_db, get_user_level
from ..social_service import FollowService, MessageService, SocialHelper
from ..notification_service import NotificationService
from ..logger import logger

router = APIRouter()
templates = Jinja2Templates(directory="templates")


def require_user(request: Request) -> dict:
    user = get_current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="请先登录")
    return user


@router.get("/messages", response_class=HTMLResponse)
async def messages_page(request: Request):
    user = get_current_user(request)
    if not user:
        return RedirectResponse(url="/login", status_code=302)
    
    conversations_data = MessageService.get_conversations(user["id"])
    unread_messages = MessageService.get_unread_count(user["id"])
    unread_notifications = NotificationService.get_unread_count(user["id"])
    level, level_name = get_user_level(user["exp"])
    level_info = {"level": level, "name": level_name}
    
    return templates.TemplateResponse("messages.html", {
        "request": request,
        "user": user,
        "conversations": conversations_data["conversations"],
        "total_conversations": conversations_data["total"],
        "page": conversations_data["page"],
        "total_pages": conversations_data["total_pages"],
        "unread_messages": unread_messages,
        "unread_notifications": unread_notifications,
        "conversation": None,
        "other_user": None,
        "messages": [],
        "is_following": False,
        "level_info": level_info,
    })


@router.get("/messages/{conversation_id}", response_class=HTMLResponse)
async def conversation_page(request: Request, conversation_id: int):
    user = get_current_user(request)
    if not user:
        return RedirectResponse(url="/login", status_code=302)
    
    conv_info = MessageService.get_conversation_info(conversation_id, user["id"])
    if not conv_info:
        raise HTTPException(status_code=404, detail="会话不存在")
    
    messages = MessageService.get_messages(conversation_id, user["id"])
    MessageService.mark_conversation_read(conversation_id, user["id"])
    
    conversations_data = MessageService.get_conversations(user["id"])
    unread_messages = MessageService.get_unread_count(user["id"])
    unread_notifications = NotificationService.get_unread_count(user["id"])
    level, level_name = get_user_level(user["exp"])
    level_info = {"level": level, "name": level_name}
    
    is_following = FollowService.is_following(user["id"], conv_info["other_user_id"])
    
    return templates.TemplateResponse("messages.html", {
        "request": request,
        "user": user,
        "conversation": conv_info,
        "other_user": None,
        "messages": messages,
        "conversations": conversations_data["conversations"],
        "unread_messages": unread_messages,
        "unread_notifications": unread_notifications,
        "is_following": is_following,
        "level_info": level_info,
    })


@router.get("/messages/user/{user_id}", response_class=HTMLResponse)
async def start_conversation(request: Request, user_id: int):
    user = get_current_user(request)
    if not user:
        return RedirectResponse(url="/login", status_code=302)
    
    if user["id"] == user_id:
        raise HTTPException(status_code=400, detail="不能给自己发消息")
    
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id, username, avatar, level FROM users WHERE id = ?", (user_id,))
        other_user = cursor.fetchone()
        
        if not other_user:
            raise HTTPException(status_code=404, detail="用户不存在")
        
        other_user = dict(other_user)
    
    conversation_id = SocialHelper.get_conversation_with_user(user["id"], user_id)
    
    if conversation_id:
        return RedirectResponse(url=f"/messages/{conversation_id}", status_code=302)
    
    conversations_data = MessageService.get_conversations(user["id"])
    unread_messages = MessageService.get_unread_count(user["id"])
    unread_notifications = NotificationService.get_unread_count(user["id"])
    level, level_name = get_user_level(user["exp"])
    level_info = {"level": level, "name": level_name}
    
    is_following = FollowService.is_following(user["id"], user_id)
    
    return templates.TemplateResponse("messages.html", {
        "request": request,
        "user": user,
        "conversation": None,
        "other_user": other_user,
        "messages": [],
        "conversations": conversations_data["conversations"],
        "unread_messages": unread_messages,
        "unread_notifications": unread_notifications,
        "is_following": is_following,
        "level_info": level_info,
    })


@router.post("/api/messages/send")
async def send_message(
    request: Request,
    receiver_id: int = Form(...),
    content: str = Form(...)
):
    user = require_user(request)
    
    message_id, msg = MessageService.send_message(user["id"], receiver_id, content)
    
    if message_id:
        return JSONResponse(content={"success": True, "message_id": message_id, "msg": msg})
    else:
        return JSONResponse(content={"success": False, "msg": msg})


@router.get("/api/messages/{conversation_id}")
async def get_messages(
    request: Request,
    conversation_id: int,
    before_id: Optional[int] = None,
    limit: int = 50
):
    user = require_user(request)
    
    messages = MessageService.get_messages(conversation_id, user["id"], before_id, limit)
    
    return JSONResponse(content={"success": True, "messages": messages})


@router.post("/api/messages/{conversation_id}/read")
async def mark_conversation_read(request: Request, conversation_id: int):
    user = require_user(request)
    
    affected = MessageService.mark_conversation_read(conversation_id, user["id"])
    
    return JSONResponse(content={"success": True, "marked_read": affected})


@router.delete("/api/messages/{message_id}")
async def delete_message(request: Request, message_id: int):
    user = require_user(request)
    
    success = MessageService.delete_message(message_id, user["id"])
    
    return JSONResponse(content={"success": success})


@router.delete("/api/conversations/{conversation_id}")
async def delete_conversation(request: Request, conversation_id: int):
    user = require_user(request)
    
    success = MessageService.delete_conversation(conversation_id, user["id"])
    
    return JSONResponse(content={"success": success})


@router.get("/api/messages/unread-count")
async def get_unread_message_count(request: Request):
    user = get_current_user(request)
    if not user:
        return JSONResponse(content={"count": 0})
    
    count = MessageService.get_unread_count(user["id"])
    return JSONResponse(content={"count": count})


@router.post("/api/follow/{user_id}")
async def follow_user(request: Request, user_id: int):
    user = require_user(request)
    
    success, msg = FollowService.follow(user["id"], user_id)
    
    return JSONResponse(content={"success": success, "msg": msg})


@router.delete("/api/follow/{user_id}")
async def unfollow_user(request: Request, user_id: int):
    user = require_user(request)
    
    success, msg = FollowService.unfollow(user["id"], user_id)
    
    return JSONResponse(content={"success": success, "msg": msg})


@router.get("/api/users/{user_id}/social")
async def get_user_social(request: Request, user_id: int):
    current_user = get_current_user(request)
    current_user_id = current_user["id"] if current_user else None
    
    info = SocialHelper.get_user_social_info(user_id, current_user_id)
    
    return JSONResponse(content={"success": True, **info})


@router.get("/api/users/search")
async def search_users(request: Request, q: str = "", limit: int = 10):
    current_user = get_current_user(request)
    current_user_id = current_user["id"] if current_user else None
    
    users = SocialHelper.search_users(q, current_user_id, limit)
    
    return JSONResponse(content={"success": True, "users": users})


@router.get("/following/{user_id}", response_class=HTMLResponse)
async def following_page(request: Request, user_id: int, page: int = Query(1, ge=1)):
    user = get_current_user(request)
    
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id, username, avatar, bio, level FROM users WHERE id = ?", (user_id,))
        profile_user = cursor.fetchone()
        
        if not profile_user:
            raise HTTPException(status_code=404, detail="用户不存在")
        
        profile_user = dict(profile_user)
    
    following_data = FollowService.get_following_list(user_id, page)
    social_info = SocialHelper.get_user_social_info(user_id, user["id"] if user else None)
    
    unread_notifications = NotificationService.get_unread_count(user["id"]) if user else 0
    unread_messages = MessageService.get_unread_count(user["id"]) if user else 0
    
    return templates.TemplateResponse("follow_list.html", {
        "request": request,
        "user": user,
        "profile_user": profile_user,
        "users": following_data["users"],
        "total": following_data["total"],
        "page": following_data["page"],
        "total_pages": following_data["total_pages"],
        "social_info": social_info,
        "list_type": "following",
        "unread_notifications": unread_notifications,
        "unread_messages": unread_messages,
    })


@router.get("/followers/{user_id}", response_class=HTMLResponse)
async def followers_page(request: Request, user_id: int, page: int = Query(1, ge=1)):
    user = get_current_user(request)
    
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id, username, avatar, bio, level FROM users WHERE id = ?", (user_id,))
        profile_user = cursor.fetchone()
        
        if not profile_user:
            raise HTTPException(status_code=404, detail="用户不存在")
        
        profile_user = dict(profile_user)
    
    followers_data = FollowService.get_follower_list(user_id, page)
    social_info = SocialHelper.get_user_social_info(user_id, user["id"] if user else None)
    
    unread_notifications = NotificationService.get_unread_count(user["id"]) if user else 0
    unread_messages = MessageService.get_unread_count(user["id"]) if user else 0
    
    return templates.TemplateResponse("follow_list.html", {
        "request": request,
        "user": user,
        "profile_user": profile_user,
        "users": followers_data["users"],
        "total": followers_data["total"],
        "page": followers_data["page"],
        "total_pages": followers_data["total_pages"],
        "social_info": social_info,
        "list_type": "followers",
        "unread_notifications": unread_notifications,
        "unread_messages": unread_messages,
    })
