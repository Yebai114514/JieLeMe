from fastapi import APIRouter, Request, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from datetime import datetime
from ..database import get_db, get_current_user, get_user_level
from ..core_services import CheckinService
from ..notification_service import NotificationService
from ..social_service import MessageService
from ..logger import logger, ActionLogger
from ..security import IPSecurity

router = APIRouter()
templates = Jinja2Templates(directory="templates")


def get_active_announcements():
    with get_db() as conn:
        cursor = conn.cursor()
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cursor.execute('''
            SELECT * FROM announcements 
            WHERE is_active = 1 
            AND (start_time IS NULL OR start_time <= ?)
            AND (end_time IS NULL OR end_time >= ?)
            ORDER BY created_at DESC
            LIMIT 5
        ''', (now, now))
        return [dict(row) for row in cursor.fetchall()]


@router.get("/", response_class=HTMLResponse)
async def index(request: Request):
    user_id = request.cookies.get("user_id")
    user = None
    record = None
    recent_checkins = []
    stats = None
    level_info = None
    today_signin = None
    announcements = get_active_announcements()
    unread_count = 0
    unread_messages = 0
    
    if user_id:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM users WHERE id = ?", (user_id,))
            user = cursor.fetchone()
            
            if user:
                user = dict(user)
                level, level_name = get_user_level(user["exp"])
                level_info = {"level": level, "name": level_name}
                
                cursor.execute("SELECT * FROM records WHERE user_id = ?", (user_id,))
                record = cursor.fetchone()
                
                cursor.execute('''
                    SELECT * FROM checkins WHERE user_id = ? ORDER BY checkin_date DESC LIMIT 30
                ''', (user_id,))
                recent_checkins = cursor.fetchall()
                
                cursor.execute('''
                    SELECT COUNT(*) as total_days,
                           AVG(CASE WHEN mood = 'great' THEN 5 WHEN mood = 'good' THEN 4 
                               WHEN mood = 'normal' THEN 3 WHEN mood = 'bad' THEN 2 ELSE 1 END) as avg_mood
                    FROM checkins WHERE user_id = ?
                ''', (user_id,))
                stats_row = cursor.fetchone()
                stats = {
                    "total_days": stats_row["total_days"] if stats_row else 0,
                    "best_streak": record["max_days"] if record else 0,
                    "avg_mood": stats_row["avg_mood"] if stats_row else 0
                }
                
                today = datetime.now().strftime("%Y-%m-%d")
                cursor.execute("SELECT * FROM signins WHERE user_id = ? AND signin_date = ?", (user_id, today))
                today_signin = cursor.fetchone()
                
                unread_count = NotificationService.get_unread_count(int(user_id))
                unread_messages = MessageService.get_unread_count(int(user_id))
    
    return templates.TemplateResponse("index.html", {
        "request": request,
        "user": user,
        "record": record,
        "recent_checkins": recent_checkins,
        "stats": stats,
        "today": datetime.now().strftime("%Y-%m-%d"),
        "level_info": level_info,
        "today_signin": today_signin,
        "announcements": announcements,
        "unread_count": unread_count,
        "unread_messages": unread_messages
    })


@router.post("/checkin")
async def checkin(request: Request, note: str = Form(default=""), mood: str = Form(default="good")):
    user_id = request.cookies.get("user_id")
    client_ip = IPSecurity.get_client_ip(request)
    
    if not user_id:
        raise HTTPException(status_code=401, detail="Please login first")
    
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT username FROM users WHERE id = ?", (user_id,))
        user = cursor.fetchone()
        username = user["username"] if user else "Unknown"
    
    result = CheckinService.checkin(int(user_id), note, mood)
    
    if result.get("success"):
        ActionLogger.checkin(int(user_id), username, client_ip, note, mood)
    
    return RedirectResponse(url="/", status_code=302)


@router.get("/api/calendar")
async def get_calendar(request: Request, year: int = None, month: int = None):
    user_id = request.cookies.get("user_id")
    if not user_id:
        raise HTTPException(status_code=401, detail="Please login first")
    
    if not year or not month:
        now = datetime.now()
        year = now.year
        month = now.month
    
    with get_db() as conn:
        cursor = conn.cursor()
        
        start_date = f"{year}-{month:02d}-01"
        if month == 12:
            end_date = f"{year + 1}-01-01"
        else:
            end_date = f"{year}-{month + 1:02d}-01"
        
        cursor.execute('''
            SELECT checkin_date, mood, note FROM checkins 
            WHERE user_id = ? AND checkin_date >= ? AND checkin_date < ?
            ORDER BY checkin_date
        ''', (user_id, start_date, end_date))
        
        checkins = {row["checkin_date"]: {"mood": row["mood"], "note": row["note"]} for row in cursor.fetchall()}
    
    return JSONResponse(content=checkins)


@router.post("/signin")
async def daily_signin(request: Request):
    user_id = request.cookies.get("user_id")
    client_ip = IPSecurity.get_client_ip(request)
    
    if not user_id:
        raise HTTPException(status_code=401, detail="Please login first")
    
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT username FROM users WHERE id = ?", (user_id,))
        user = cursor.fetchone()
        username = user["username"] if user else "Unknown"
    
    result = CheckinService.signin(int(user_id))
    
    if not result.get("success"):
        return JSONResponse(content=result, status_code=400)
    
    ActionLogger.signin(
        int(user_id), username, client_ip,
        result["reward"], result["exp_reward"], result["streak_days"]
    )
    
    return JSONResponse(content=result)


@router.post("/emergency")
async def emergency_relief(request: Request, reason: str = Form(default="")):
    user_id = request.cookies.get("user_id")
    client_ip = IPSecurity.get_client_ip(request)
    
    if not user_id:
        raise HTTPException(status_code=401, detail="Please login first")
    
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT username FROM users WHERE id = ?", (user_id,))
        user = cursor.fetchone()
        username = user["username"] if user else "Unknown"
    
    result = CheckinService.emergency_relief(int(user_id), reason)
    
    if result.get("success"):
        ActionLogger.emergency(int(user_id), username, client_ip, reason)
    
    return JSONResponse(content=result)
