from fastapi import APIRouter, Request, Form, Query, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from datetime import datetime, timedelta
from ..database import get_current_admin
from ..admin_services import (
    AdminService, UserService, ContentService, ReportService,
    AnnouncementService, ConfigService, LogService, StatsService
)
from ..logger import logger, ActionLogger
from ..security import IPSecurity

router = APIRouter(prefix="/admin", tags=["admin"])
templates = Jinja2Templates(directory="templates/admin")


def require_admin(request: Request):
    admin = get_current_admin(request)
    if not admin:
        raise HTTPException(status_code=302, headers={"Location": "/admin/login"})
    return admin


@router.get("/login", response_class=HTMLResponse)
async def admin_login_page(request: Request):
    return templates.TemplateResponse("login.html", {"request": request})


@router.post("/login")
async def admin_login(request: Request, username: str = Form(...), password: str = Form(...)):
    client_ip = IPSecurity.get_client_ip(request)
    
    admin = AdminService.authenticate(username, password)
    
    if not admin:
        ActionLogger.security(None, client_ip, "Admin login failed", {"username": username})
        return templates.TemplateResponse("login.html", {
            "request": request,
            "error": "Invalid username or password"
        })
    
    ActionLogger.login(admin["id"], f"Admin:{username}", client_ip, success=True)
    
    response = RedirectResponse(url="/admin", status_code=302)
    response.set_cookie(key="admin_id", value=str(admin["id"]), httponly=True, max_age=86400)
    return response


@router.get("/logout")
async def admin_logout(request: Request):
    admin = get_current_admin(request)
    client_ip = IPSecurity.get_client_ip(request)
    
    if admin:
        ActionLogger.logout(admin["id"], f"Admin:{admin['username']}", client_ip)
    
    response = RedirectResponse(url="/admin/login", status_code=302)
    response.delete_cookie("admin_id")
    return response


@router.get("/", response_class=HTMLResponse)
async def admin_dashboard(request: Request):
    admin = require_admin(request)
    stats = StatsService.get_dashboard_stats()
    
    return templates.TemplateResponse("dashboard.html", {
        "request": request,
        "admin": admin,
        "stats": stats
    })


@router.get("/users", response_class=HTMLResponse)
async def admin_users(
    request: Request,
    page: int = Query(1, ge=1),
    search: str = Query(""),
    status: str = Query("")
):
    admin = require_admin(request)
    result = UserService.get_users(page=page, search=search, status=status)
    stats = StatsService.get_dashboard_stats()
    
    return templates.TemplateResponse("users.html", {
        "request": request,
        "admin": admin,
        "users": result["users"],
        "page": result["page"],
        "total_pages": result["total_pages"],
        "total": result["total"],
        "search": search,
        "status": status,
        "stats": stats
    })


@router.get("/users/{user_id}", response_class=HTMLResponse)
async def admin_user_detail(request: Request, user_id: int):
    admin = require_admin(request)
    user = UserService.get_user_detail(user_id)
    stats = StatsService.get_dashboard_stats()
    
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    return templates.TemplateResponse("user_detail.html", {
        "request": request,
        "admin": admin,
        "user": user,
        "stats": stats
    })


@router.post("/users/{user_id}/ban")
async def admin_ban_user(
    request: Request,
    user_id: int,
    reason: str = Form(...),
    ban_type: str = Form(default="temporary"),
    duration_days: int = Form(default=None)
):
    admin = require_admin(request)
    client_ip = IPSecurity.get_client_ip(request)
    
    with UserService._get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT username FROM users WHERE id = ?", (user_id,))
        target_user = cursor.fetchone()
    
    target_username = target_user["username"] if target_user else f"User#{user_id}"
    
    UserService.ban_user(user_id, admin["id"], reason, ban_type, duration_days)
    LogService.log_action(admin["id"], "ban_user", "user", user_id, reason, client_ip)
    
    duration_str = f"{duration_days} days" if ban_type == "temporary" else "Permanent"
    ActionLogger.ban_user(
        admin["id"], admin["username"], client_ip,
        user_id, target_username, reason, duration_str
    )
    
    return RedirectResponse(url=f"/admin/users/{user_id}", status_code=302)


@router.post("/users/{user_id}/unban")
async def admin_unban_user(request: Request, user_id: int):
    admin = require_admin(request)
    client_ip = IPSecurity.get_client_ip(request)
    
    with UserService._get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT username FROM users WHERE id = ?", (user_id,))
        target_user = cursor.fetchone()
    
    target_username = target_user["username"] if target_user else f"User#{user_id}"
    
    UserService.unban_user(user_id)
    LogService.log_action(admin["id"], "unban_user", "user", user_id, None, client_ip)
    
    ActionLogger.admin_action(
        admin["id"], admin["username"], client_ip,
        "Unban user", target_username
    )
    
    return RedirectResponse(url=f"/admin/users/{user_id}", status_code=302)


@router.post("/users/{user_id}/currency")
async def admin_update_currency(request: Request, user_id: int, amount: int = Form(...)):
    admin = require_admin(request)
    client_ip = IPSecurity.get_client_ip(request)
    
    with UserService._get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT username, currency FROM users WHERE id = ?", (user_id,))
        target_user = cursor.fetchone()
    
    target_username = target_user["username"] if target_user else f"User#{user_id}"
    old_balance = target_user["currency"] if target_user else 0
    
    UserService.update_user_currency(user_id, amount)
    LogService.log_action(admin["id"], "update_currency", "user", user_id, f"amount: {amount}", client_ip)
    
    ActionLogger.admin_action(
        admin["id"], admin["username"], client_ip,
        "Adjust currency", target_username,
        {"amount": amount, "old_balance": old_balance, "new_balance": old_balance + amount}
    )
    
    return RedirectResponse(url=f"/admin/users/{user_id}", status_code=302)


@router.post("/users/{user_id}/delete")
async def admin_delete_user(request: Request, user_id: int):
    admin = require_admin(request)
    client_ip = IPSecurity.get_client_ip(request)
    
    with UserService._get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT username FROM users WHERE id = ?", (user_id,))
        target_user = cursor.fetchone()
    
    target_username = target_user["username"] if target_user else f"User#{user_id}"
    
    UserService.delete_user(user_id)
    LogService.log_action(admin["id"], "delete_user", "user", user_id, None, client_ip)
    
    ActionLogger.admin_action(
        admin["id"], admin["username"], client_ip,
        "Delete user", target_username
    )
    
    return RedirectResponse(url="/admin/users", status_code=302)


@router.get("/posts", response_class=HTMLResponse)
async def admin_posts(
    request: Request,
    page: int = Query(1, ge=1),
    category: str = Query("")
):
    admin = require_admin(request)
    result = ContentService.get_posts(page=page, category=category)
    stats = StatsService.get_dashboard_stats()
    
    return templates.TemplateResponse("posts.html", {
        "request": request,
        "admin": admin,
        "posts": result["posts"],
        "page": result["page"],
        "total_pages": result["total_pages"],
        "total": result["total"],
        "category": category,
        "stats": stats
    })


@router.post("/posts/{post_id}/delete")
async def admin_delete_post(request: Request, post_id: int):
    admin = require_admin(request)
    client_ip = IPSecurity.get_client_ip(request)
    
    with ContentService._get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT title, user_id FROM posts WHERE id = ?", (post_id,))
        post = cursor.fetchone()
    
    post_title = post["title"][:30] if post else f"Post#{post_id}"
    
    ContentService.delete_post(post_id)
    LogService.log_action(admin["id"], "delete_post", "post", post_id, None, client_ip)
    
    ActionLogger.admin_action(
        admin["id"], admin["username"], client_ip,
        "Delete post", post_title
    )
    
    return RedirectResponse(url="/admin/posts", status_code=302)


@router.get("/comments", response_class=HTMLResponse)
async def admin_comments(request: Request, page: int = Query(1, ge=1)):
    admin = require_admin(request)
    result = ContentService.get_comments(page=page)
    stats = StatsService.get_dashboard_stats()
    
    return templates.TemplateResponse("comments.html", {
        "request": request,
        "admin": admin,
        "comments": result["comments"],
        "page": result["page"],
        "total_pages": result["total_pages"],
        "total": result["total"],
        "stats": stats
    })


@router.post("/comments/{comment_id}/delete")
async def admin_delete_comment(request: Request, comment_id: int):
    admin = require_admin(request)
    client_ip = IPSecurity.get_client_ip(request)
    
    with ContentService._get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT content, post_id FROM comments WHERE id = ?", (comment_id,))
        comment = cursor.fetchone()
    
    comment_preview = comment["content"][:30] if comment else f"Comment#{comment_id}"
    
    ContentService.delete_comment(comment_id)
    LogService.log_action(admin["id"], "delete_comment", "comment", comment_id, None, client_ip)
    
    ActionLogger.admin_action(
        admin["id"], admin["username"], client_ip,
        "Delete comment", comment_preview
    )
    
    return RedirectResponse(url="/admin/comments", status_code=302)


@router.get("/reports", response_class=HTMLResponse)
async def admin_reports(
    request: Request,
    page: int = Query(1, ge=1),
    status: str = Query("")
):
    admin = require_admin(request)
    result = ReportService.get_reports(page=page, status=status)
    stats = StatsService.get_dashboard_stats()
    
    return templates.TemplateResponse("reports.html", {
        "request": request,
        "admin": admin,
        "reports": result["reports"],
        "page": result["page"],
        "total_pages": result["total_pages"],
        "total": result["total"],
        "status": status,
        "stats": stats
    })


@router.post("/reports/{report_id}/handle")
async def admin_handle_report(
    request: Request,
    report_id: int,
    action: str = Form(...)
):
    admin = require_admin(request)
    client_ip = IPSecurity.get_client_ip(request)
    
    ReportService.handle_report(report_id, admin["id"], action)
    LogService.log_action(admin["id"], "handle_report", "report", report_id, f"action: {action}", client_ip)
    
    ActionLogger.admin_action(
        admin["id"], admin["username"], client_ip,
        "Handle report", f"Report#{report_id}",
        {"action": action}
    )
    
    return RedirectResponse(url="/admin/reports", status_code=302)


@router.get("/announcements", response_class=HTMLResponse)
async def admin_announcements(request: Request):
    admin = require_admin(request)
    announcements = AnnouncementService.get_announcements()
    stats = StatsService.get_dashboard_stats()
    
    return templates.TemplateResponse("announcements.html", {
        "request": request,
        "admin": admin,
        "announcements": announcements,
        "stats": stats
    })


@router.post("/announcements/create")
async def admin_create_announcement(
    request: Request,
    title: str = Form(...),
    content: str = Form(...),
    start_time: str = Form(default=None),
    end_time: str = Form(default=None)
):
    admin = require_admin(request)
    client_ip = IPSecurity.get_client_ip(request)
    
    AnnouncementService.create_announcement(admin["id"], title, content, start_time, end_time)
    LogService.log_action(admin["id"], "create_announcement", None, None, f"title: {title}", client_ip)
    
    ActionLogger.announcement(admin["id"], admin["username"], client_ip, title, "Created")
    
    return RedirectResponse(url="/admin/announcements", status_code=302)


@router.post("/announcements/{announcement_id}/toggle")
async def admin_toggle_announcement(request: Request, announcement_id: int):
    admin = require_admin(request)
    client_ip = IPSecurity.get_client_ip(request)
    
    from ..database import get_db
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT title, is_active FROM announcements WHERE id = ?", (announcement_id,))
        result = cursor.fetchone()
        if result:
            new_status = 0 if result["is_active"] else 1
            cursor.execute("UPDATE announcements SET is_active = ? WHERE id = ?", (new_status, announcement_id))
            conn.commit()
            
            ActionLogger.announcement(
                admin["id"], admin["username"], client_ip,
                result["title"], "Enabled" if new_status else "Disabled"
            )
    
    return RedirectResponse(url="/admin/announcements", status_code=302)


@router.post("/announcements/{announcement_id}/delete")
async def admin_delete_announcement(request: Request, announcement_id: int):
    admin = require_admin(request)
    client_ip = IPSecurity.get_client_ip(request)
    
    from ..database import get_db
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT title FROM announcements WHERE id = ?", (announcement_id,))
        result = cursor.fetchone()
        title = result["title"] if result else f"Announcement#{announcement_id}"
    
    AnnouncementService.delete_announcement(announcement_id)
    LogService.log_action(admin["id"], "delete_announcement", "announcement", announcement_id, None, client_ip)
    
    ActionLogger.announcement(admin["id"], admin["username"], client_ip, title, "Deleted")
    
    return RedirectResponse(url="/admin/announcements", status_code=302)


@router.get("/admins", response_class=HTMLResponse)
async def admin_admins(request: Request):
    admin = require_admin(request)
    
    if admin["role"] != "super_admin":
        raise HTTPException(status_code=403, detail="Permission denied")
    
    admins = AdminService.get_all_admins()
    stats = StatsService.get_dashboard_stats()
    
    return templates.TemplateResponse("admins.html", {
        "request": request,
        "admin": admin,
        "admins": admins,
        "stats": stats
    })


@router.post("/admins/create")
async def admin_create_admin(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    role: str = Form(default="admin")
):
    current_admin = require_admin(request)
    client_ip = IPSecurity.get_client_ip(request)
    
    if current_admin["role"] != "super_admin":
        raise HTTPException(status_code=403, detail="Permission denied")
    
    AdminService.create_admin(username, password, role)
    LogService.log_action(current_admin["id"], "create_admin", "admin", None, f"username: {username}", client_ip)
    
    ActionLogger.admin_action(
        current_admin["id"], current_admin["username"], client_ip,
        "Create admin", username,
        {"role": role}
    )
    
    return RedirectResponse(url="/admin/admins", status_code=302)


@router.post("/admins/{admin_id}/delete")
async def admin_delete_admin(request: Request, admin_id: int):
    current_admin = require_admin(request)
    client_ip = IPSecurity.get_client_ip(request)
    
    if current_admin["role"] != "super_admin":
        raise HTTPException(status_code=403, detail="Permission denied")
    
    from ..database import get_db
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT username FROM admins WHERE id = ?", (admin_id,))
        result = cursor.fetchone()
        target_name = result["username"] if result else f"Admin#{admin_id}"
    
    AdminService.delete_admin(admin_id)
    LogService.log_action(current_admin["id"], "delete_admin", "admin", admin_id, None, client_ip)
    
    ActionLogger.admin_action(
        current_admin["id"], current_admin["username"], client_ip,
        "Delete admin", target_name
    )
    
    return RedirectResponse(url="/admin/admins", status_code=302)


@router.get("/config", response_class=HTMLResponse)
async def admin_config(request: Request):
    admin = require_admin(request)
    configs = ConfigService.get_all_configs()
    stats = StatsService.get_dashboard_stats()
    
    return templates.TemplateResponse("config.html", {
        "request": request,
        "admin": admin,
        "configs": configs,
        "stats": stats
    })


@router.post("/config")
async def admin_update_config(request: Request):
    admin = require_admin(request)
    client_ip = IPSecurity.get_client_ip(request)
    
    form = await request.form()
    changes = {}
    
    for key, value in form.items():
        if key.startswith("config_"):
            config_key = key[7:]
            ConfigService.set_config(config_key, value)
            changes[config_key] = value
    
    LogService.log_action(admin["id"], "update_config", None, None, None, client_ip)
    
    ActionLogger.admin_action(
        admin["id"], admin["username"], client_ip,
        "Update config", "System config",
        {"changes": changes}
    )
    
    return RedirectResponse(url="/admin/config", status_code=302)


@router.get("/logs", response_class=HTMLResponse)
async def admin_logs(
    request: Request,
    page: int = Query(1, ge=1),
    action: str = Query("")
):
    admin = require_admin(request)
    result = LogService.get_logs(page=page, action=action)
    stats = StatsService.get_dashboard_stats()
    
    return templates.TemplateResponse("logs.html", {
        "request": request,
        "admin": admin,
        "logs": result["logs"],
        "page": result["page"],
        "total_pages": result["total_pages"],
        "total": result["total"],
        "action": action,
        "stats": stats
    })


@router.get("/api/stats")
async def admin_api_stats(request: Request):
    require_admin(request)
    stats = StatsService.get_dashboard_stats()
    return JSONResponse(content=stats)
