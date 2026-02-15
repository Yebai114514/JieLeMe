from fastapi import APIRouter, Request, Form
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
import json
from ..database import get_current_user
from ..core_services import UserService
from ..services.auth_service import auth_service
from ..logger import logger, ActionLogger
from ..security import IPSecurity

router = APIRouter()
templates = Jinja2Templates(directory="templates")


@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    return templates.TemplateResponse("login.html", {"request": request})


@router.post("/login")
async def login(request: Request, username: str = Form(...), password: str = Form(...), mouse_trajectory: str = Form(default="[]"), verification_passed: str = Form(default="false"), client_data: str = Form(default="{}")):
    client_ip = IPSecurity.get_client_ip(request)
    
    if verification_passed != "true":
        ActionLogger.security(None, client_ip, "Verification not passed", {"username": username, "reason": "captcha_not_completed"})
        return templates.TemplateResponse("login.html", {
            "request": request,
            "error": "Please complete the verification first"
        })
    
    try:
        mouse_data = json.loads(mouse_trajectory)
    except json.JSONDecodeError:
        mouse_data = []
    
    try:
        client_data_dict = json.loads(client_data)
    except json.JSONDecodeError:
        client_data_dict = {}
    
    is_human, human_score, verification_info = auth_service.verify_human(request, mouse_data, client_data_dict)
    
    if not is_human:
        ActionLogger.security(None, client_ip, "Bot detected", {"username": username, "human_score": human_score})
        return templates.TemplateResponse("login.html", {
            "request": request,
            "error": "Verification failed, please try again"
        })
    
    user = UserService.authenticate(username, password)
    
    if not user:
        ActionLogger.login(None, username, client_ip, success=False)
        return templates.TemplateResponse("login.html", {
            "request": request,
            "error": "Invalid username or password"
        })
    
    ActionLogger.login(user["id"], username, client_ip, success=True)
    response = RedirectResponse(url="/", status_code=302)
    response.set_cookie(key="user_id", value=str(user["id"]), httponly=True, max_age=86400 * 30)
    return response


@router.get("/register", response_class=HTMLResponse)
async def register_page(request: Request):
    return templates.TemplateResponse("register.html", {"request": request})


@router.post("/register")
async def register(request: Request, username: str = Form(...), password: str = Form(...), confirm_password: str = Form(...), mouse_trajectory: str = Form(default="[]"), verification_passed: str = Form(default="false"), client_data: str = Form(default="{}")):
    client_ip = IPSecurity.get_client_ip(request)
    
    if verification_passed != "true":
        ActionLogger.security(None, client_ip, "Verification not passed", {"username": username, "reason": "captcha_not_completed"})
        return templates.TemplateResponse("register.html", {
            "request": request,
            "error": "Please complete the verification first"
        })
    
    try:
        mouse_data = json.loads(mouse_trajectory)
    except json.JSONDecodeError:
        mouse_data = []
    
    try:
        client_data_dict = json.loads(client_data)
    except json.JSONDecodeError:
        client_data_dict = {}
    
    is_human, human_score, verification_info = auth_service.verify_human(request, mouse_data, client_data_dict)
    
    if not is_human:
        ActionLogger.security(None, client_ip, "Bot detected", {"username": username, "human_score": human_score})
        return templates.TemplateResponse("register.html", {
            "request": request,
            "error": "Verification failed, please try again"
        })
    
    if password != confirm_password:
        return templates.TemplateResponse("register.html", {
            "request": request,
            "error": "Passwords do not match"
        })
    
    if len(username) < 2 or len(username) > 20:
        return templates.TemplateResponse("register.html", {
            "request": request,
            "error": "Username must be 2-20 characters"
        })
    
    if len(password) < 6:
        return templates.TemplateResponse("register.html", {
            "request": request,
            "error": "Password must be at least 6 characters"
        })
    
    user_id = UserService.create_user(username, password)
    
    if not user_id:
        return templates.TemplateResponse("register.html", {
            "request": request,
            "error": "Username already exists"
        })
    
    ActionLogger.register(user_id, username, client_ip)
    response = RedirectResponse(url="/", status_code=302)
    response.set_cookie(key="user_id", value=str(user_id), httponly=True, max_age=86400 * 30)
    return response


@router.get("/logout")
async def logout(request: Request):
    user = get_current_user(request)
    client_ip = IPSecurity.get_client_ip(request)
    
    if user:
        ActionLogger.logout(user["id"], user["username"], client_ip)
    
    response = RedirectResponse(url="/", status_code=302)
    response.delete_cookie("user_id")
    return response
