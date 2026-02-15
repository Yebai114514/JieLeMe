from fastapi import APIRouter, Request, Form, Query, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from ..database import get_current_user, get_user_level, get_db
from ..core_services import UserService
from ..notification_service import NotificationService
from ..social_service import SocialHelper, MessageService
from ..logger import logger, ActionLogger
from ..security import IPSecurity

router = APIRouter()
templates = Jinja2Templates(directory="templates")


@router.get("/profile", response_class=HTMLResponse)
async def profile(request: Request):
    user = get_current_user(request)
    if not user:
        return RedirectResponse(url="/login", status_code=302)
    
    stats = UserService.get_user_stats(user["id"])
    level, level_name = get_user_level(user["exp"])
    level_info = {"level": level, "name": level_name}
    unread_count = NotificationService.get_unread_count(user["id"])
    unread_messages = MessageService.get_unread_count(user["id"])
    social_info = SocialHelper.get_user_social_info(user["id"])
    
    return templates.TemplateResponse("profile.html", {
        "request": request,
        "user": user,
        "profile_user": user,
        "record": stats["record"],
        "post_count": stats["post_count"],
        "comment_count": stats["comment_count"],
        "max_streak": stats["max_streak"],
        "level_info": level_info,
        "unread_count": unread_count,
        "unread_messages": unread_messages,
        "social_info": social_info,
        "is_self": True
    })


@router.get("/profile/{user_id}", response_class=HTMLResponse)
async def view_profile(request: Request, user_id: int):
    current_user = get_current_user(request)
    
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id, username, avatar, bio, level, exp, currency FROM users WHERE id = ?",
            (user_id,)
        )
        profile_user = cursor.fetchone()
        
        if not profile_user:
            raise HTTPException(status_code=404, detail="用户不存在")
        
        profile_user = dict(profile_user)
    
    if current_user and current_user["id"] == user_id:
        return RedirectResponse(url="/profile", status_code=302)
    
    stats = UserService.get_user_stats(user_id)
    level, level_name = get_user_level(profile_user["exp"])
    level_info = {"level": level, "name": level_name}
    
    unread_count = 0
    unread_messages = 0
    if current_user:
        unread_count = NotificationService.get_unread_count(current_user["id"])
        unread_messages = MessageService.get_unread_count(current_user["id"])
    
    social_info = SocialHelper.get_user_social_info(
        user_id, 
        current_user["id"] if current_user else None
    )
    
    return templates.TemplateResponse("profile.html", {
        "request": request,
        "user": current_user,
        "profile_user": profile_user,
        "record": stats["record"],
        "post_count": stats["post_count"],
        "comment_count": stats["comment_count"],
        "max_streak": stats["max_streak"],
        "level_info": level_info,
        "unread_count": unread_count,
        "unread_messages": unread_messages,
        "social_info": social_info,
        "is_self": False
    })


@router.post("/profile/update")
async def update_profile(
    request: Request,
    bio: str = Form(default=""),
    signature: str = Form(default="")
):
    user = get_current_user(request)
    client_ip = IPSecurity.get_client_ip(request)
    
    if not user:
        return JSONResponse(content={"error": "Please login first"}, status_code=401)
    
    with UserService._get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE users SET bio = ?, signature = ? WHERE id = ?",
            (bio, signature, user["id"])
        )
        conn.commit()
    
    ActionLogger.profile_update(
        user["id"], user["username"], client_ip,
        {"bio": bio[:50], "signature": signature[:50]}
    )
    
    return JSONResponse(content={"success": True})


@router.post("/profile/avatar")
async def update_avatar(request: Request):
    user = get_current_user(request)
    client_ip = IPSecurity.get_client_ip(request)
    
    if not user:
        return JSONResponse(content={"error": "Please login first"}, status_code=401)
    
    form = await request.form()
    avatar = form.get("avatar")
    
    if not avatar:
        return JSONResponse(content={"error": "Please select an avatar file"}, status_code=400)
    
    import os
    import uuid
    from pathlib import Path
    
    upload_dir = Path("static/uploads/avatars")
    upload_dir.mkdir(parents=True, exist_ok=True)
    
    file_ext = os.path.splitext(avatar.filename)[1]
    filename = f"{user['id']}_{uuid.uuid4().hex[:8]}{file_ext}"
    file_path = upload_dir / filename
    
    with open(file_path, "wb") as f:
        content = await avatar.read()
        f.write(content)
    
    avatar_url = f"/static/uploads/avatars/{filename}"
    
    with UserService._get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE users SET avatar = ? WHERE id = ?",
            (avatar_url, user["id"])
        )
        conn.commit()
    
    ActionLogger.avatar_update(user["id"], user["username"], client_ip, filename)
    
    return JSONResponse(content={"success": True, "avatar_url": avatar_url})


@router.post("/profile/password")
async def change_password(
    request: Request,
    old_password: str = Form(...),
    new_password: str = Form(...)
):
    user = get_current_user(request)
    client_ip = IPSecurity.get_client_ip(request)
    
    if not user:
        return JSONResponse(content={"error": "Please login first"}, status_code=401)
    
    from ..core_services import UserService
    from ..security import verify_password
    
    with UserService._get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT password FROM users WHERE id = ?", (user["id"],))
        result = cursor.fetchone()
        
        if not result or not verify_password(old_password, result["password"]):
            return JSONResponse(content={"error": "Incorrect old password"}, status_code=400)
        
        from ..security import hash_password
        cursor.execute(
            "UPDATE users SET password = ? WHERE id = ?",
            (hash_password(new_password), user["id"])
        )
        conn.commit()
    
    ActionLogger.password_change(user["id"], user["username"], client_ip)
    
    return JSONResponse(content={"success": True})
