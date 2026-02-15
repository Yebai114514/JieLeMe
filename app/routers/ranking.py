from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from ..database import get_db, get_current_user, get_user_level
from ..notification_service import NotificationService
from ..social_service import MessageService
from ..logger import logger

router = APIRouter()
templates = Jinja2Templates(directory="templates")


@router.get("/ranking", response_class=HTMLResponse)
async def ranking(request: Request):
    user = get_current_user(request)
    unread_count = 0
    unread_messages = 0
    level_info = None
    
    if user:
        unread_count = NotificationService.get_unread_count(user["id"])
        unread_messages = MessageService.get_unread_count(user["id"])
        level, level_name = get_user_level(user["exp"])
        level_info = {"level": level, "name": level_name}
    
    with get_db() as conn:
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT u.username, r.current_days, r.max_days, r.total_checkins, r.start_date, u.currency
            FROM users u
            JOIN records r ON u.id = r.user_id
            ORDER BY r.current_days DESC
            LIMIT 50
        ''')
        rankings = cursor.fetchall()
    
    return templates.TemplateResponse("ranking.html", {
        "request": request,
        "user": user,
        "rankings": rankings,
        "unread_count": unread_count,
        "unread_messages": unread_messages,
        "level_info": level_info
    })
