from fastapi import APIRouter, Request, Query, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from ..database import get_current_user, get_user_level
from ..notification_service import NotificationService
from ..social_service import MessageService
from ..logger import logger, ActionLogger
from ..security import IPSecurity

router = APIRouter()
templates = Jinja2Templates(directory="templates")


@router.get("/notifications", response_class=HTMLResponse)
async def notifications_page(request: Request, page: int = Query(1, ge=1)):
    user = get_current_user(request)
    if not user:
        return RedirectResponse(url="/login", status_code=302)
    
    result = NotificationService.get_notifications(user["id"], page=page, per_page=20)
    unread_count = NotificationService.get_unread_count(user["id"])
    unread_messages = MessageService.get_unread_count(user["id"])
    level, level_name = get_user_level(user["exp"])
    level_info = {"level": level, "name": level_name}
    
    return templates.TemplateResponse("notifications.html", {
        "request": request,
        "user": user,
        "notifications": result["notifications"],
        "page": result["page"],
        "total_pages": result["total_pages"],
        "total": result["total"],
        "unread_count": unread_count,
        "unread_messages": unread_messages,
        "level_info": level_info
    })


@router.get("/api/notifications")
async def get_notifications(request: Request, page: int = Query(1, ge=1)):
    user = get_current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Please login first")
    
    result = NotificationService.get_notifications(user["id"], page=page, per_page=10)
    return JSONResponse(content=result)


@router.get("/api/notifications/unread-count")
async def get_unread_count(request: Request):
    user = get_current_user(request)
    if not user:
        return JSONResponse(content={"count": 0})
    
    count = NotificationService.get_unread_count(user["id"])
    return JSONResponse(content={"count": count})


@router.post("/api/notifications/{notification_id}/read")
async def mark_notification_read(request: Request, notification_id: int):
    user = get_current_user(request)
    client_ip = IPSecurity.get_client_ip(request)
    
    if not user:
        raise HTTPException(status_code=401, detail="Please login first")
    
    success = NotificationService.mark_as_read(notification_id, user["id"])
    
    if success:
        ActionLogger.notification_read(user["id"], user["username"], client_ip, notification_id)
    
    return JSONResponse(content={"success": success})


@router.post("/api/notifications/read-all")
async def mark_all_notifications_read(request: Request):
    user = get_current_user(request)
    client_ip = IPSecurity.get_client_ip(request)
    
    if not user:
        raise HTTPException(status_code=401, detail="Please login first")
    
    count = NotificationService.mark_all_as_read(user["id"])
    
    if count > 0:
        ActionLogger.notification_clear_all(user["id"], user["username"], client_ip, count)
    
    return JSONResponse(content={"success": True, "count": count})


@router.delete("/api/notifications/clear-read")
async def clear_read_notifications(request: Request):
    user = get_current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Please login first")
    
    count = NotificationService.delete_all_read(user["id"])
    return JSONResponse(content={"success": True, "count": count})


@router.delete("/api/notifications/{notification_id}")
async def delete_notification(request: Request, notification_id: int):
    user = get_current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Please login first")
    
    success = NotificationService.delete_notification(notification_id, user["id"])
    return JSONResponse(content={"success": success})
