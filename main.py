import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.responses import JSONResponse

from app.config import settings
from app.database import init_db, db_pool
from app.logger import logger
from app.middleware import (
    PerformanceMiddleware,
    RateLimitMiddleware,
    ErrorHandlingMiddleware,
    LoggingMiddleware,
    BanCheckMiddleware,
    SecurityHeadersMiddleware,
    RequestValidationMiddleware,
    LoginAttemptMiddleware
)
from app.routers import auth, index, community, profile, ranking, admin, notifications, social


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info(f"Starting {settings.APP_NAME} v{settings.APP_VERSION}")
    init_db()
    yield
    db_pool.close_all()
    logger.info("Application shutdown complete")


app = FastAPI(
    title=settings.APP_NAME,
    description="打卡记录网站",
    version=settings.APP_VERSION,
    lifespan=lifespan
)

app.add_middleware(ErrorHandlingMiddleware)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(RequestValidationMiddleware)
app.add_middleware(PerformanceMiddleware)
app.add_middleware(BanCheckMiddleware)
app.add_middleware(LoginAttemptMiddleware)

if settings.RATE_LIMIT_ENABLED:
    app.add_middleware(RateLimitMiddleware)

if settings.DEBUG:
    app.add_middleware(LoggingMiddleware)

app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")

app.include_router(auth.router)
app.include_router(index.router)
app.include_router(community.router)
app.include_router(profile.router)
app.include_router(ranking.router)
app.include_router(admin.router)
app.include_router(notifications.router)
app.include_router(social.router)


@app.exception_handler(404)
async def not_found_handler(request, exc):
    return JSONResponse(
        status_code=404,
        content={"error": "页面不存在"}
    )


@app.exception_handler(500)
async def internal_error_handler(request, exc):
    logger.exception(f"Internal error: {exc}")
    return JSONResponse(
        status_code=500,
        content={"error": "服务器内部错误"}
    )


@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "version": settings.APP_VERSION,
        "debug": settings.DEBUG
    }


from app.websocket_manager import manager
from fastapi import WebSocket, WebSocketDisconnect


@app.websocket("/ws/messages")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    
    # 验证用户身份
    cookie_header = websocket.headers.get("cookie")
    if not cookie_header:
        await websocket.close(code=1008, reason="Unauthorized")
        return
    
    # 解析cookie获取user_id
    import re
    user_id_match = re.search(r"user_id=([^;]+)", cookie_header)
    if not user_id_match:
        await websocket.close(code=1008, reason="Unauthorized")
        return
    
    user_id = int(user_id_match.group(1))
    
    # 连接到管理器
    await manager.connect(websocket, user_id)
    
    try:
        while True:
            # 接收消息（可以用于心跳检测等）
            data = await websocket.receive_json()
            if data.get("type") == "ping":
                await websocket.send_json({"type": "pong"})
    except WebSocketDisconnect:
        manager.disconnect(websocket)
    except Exception as e:
        import traceback
        traceback.print_exc()
        manager.disconnect(websocket)


if __name__ == "__main__":
    import uvicorn
    
    ssl_config = {}
    if settings.HTTPS_ENABLED and settings.SSL_CERT_PATH and settings.SSL_KEY_PATH:
        ssl_config = {
            "ssl_keyfile": settings.SSL_KEY_PATH,
            "ssl_certfile": settings.SSL_CERT_PATH
        }
    
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=settings.DEBUG,
        workers=1,
        log_level="info",
        **ssl_config
    )
