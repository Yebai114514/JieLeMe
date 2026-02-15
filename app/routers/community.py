from fastapi import APIRouter, Request, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from ..database import get_db, get_current_user, get_user_level, get_user_streak_days
from ..core_services import PostService
from ..notification_service import NotificationHelper, NotificationService
from ..social_service import MessageService
from ..websocket_manager import manager
from ..logger import logger, ActionLogger
from ..security import IPSecurity
import asyncio

router = APIRouter()
templates = Jinja2Templates(directory="templates")


@router.get("/community", response_class=HTMLResponse)
async def community(request: Request, category: str = "all", sort: str = "latest"):
    user = get_current_user(request)
    posts = PostService.get_posts(category, sort)
    unread_count = 0
    unread_messages = 0
    level_info = None
    
    if user:
        unread_count = NotificationService.get_unread_count(user["id"])
        unread_messages = MessageService.get_unread_count(user["id"])
        level, level_name = get_user_level(user["exp"])
        level_info = {"level": level, "name": level_name}
    
    return templates.TemplateResponse("community.html", {
        "request": request,
        "user": user,
        "posts": posts,
        "category": category,
        "sort": sort,
        "unread_count": unread_count,
        "unread_messages": unread_messages,
        "level_info": level_info
    })


@router.get("/post/new", response_class=HTMLResponse)
async def new_post_page(request: Request, category: str = "self_discipline"):
    user = get_current_user(request)
    if not user:
        return RedirectResponse(url="/login", status_code=302)
    
    unread_count = NotificationService.get_unread_count(user["id"])
    unread_messages = MessageService.get_unread_count(user["id"])
    
    return templates.TemplateResponse("new_post.html", {
        "request": request,
        "user": user,
        "category": category,
        "unread_count": unread_count,
        "unread_messages": unread_messages
    })


@router.post("/post/new")
async def create_post(
    request: Request,
    title: str = Form(...),
    content: str = Form(...),
    category: str = Form(default="self_discipline"),
    is_anonymous: bool = Form(default=False)
):
    user = get_current_user(request)
    client_ip = IPSecurity.get_client_ip(request)
    
    if not user:
        return RedirectResponse(url="/login", status_code=302)
    
    post_id = PostService.create_post(user["id"], title, content, category, is_anonymous)
    
    ActionLogger.post_create(
        user["id"], user["username"], client_ip,
        post_id, title, category
    )
    
    return RedirectResponse(url=f"/post/{post_id}", status_code=302)


@router.get("/post/{post_id}", response_class=HTMLResponse)
async def view_post(request: Request, post_id: int):
    user = get_current_user(request)
    user_id = user["id"] if user else None
    unread_count = 0
    unread_messages = 0
    
    if user:
        unread_count = NotificationService.get_unread_count(user["id"])
        unread_messages = MessageService.get_unread_count(user["id"])
    
    post = PostService.get_post(post_id, user_id)
    
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")
    
    with get_db() as conn:
        cursor = conn.cursor()
        
        if user_id:
            cursor.execute('''
                SELECT c.*, u.username, u.id as user_id,
                       (SELECT COUNT(*) FROM likes WHERE target_type = 'comment' AND target_id = c.id) as like_count,
                       (SELECT 1 FROM likes WHERE target_type = 'comment' AND target_id = c.id AND user_id = ?) as liked
                FROM comments c
                LEFT JOIN users u ON c.user_id = u.id
                WHERE c.post_id = ?
                ORDER BY c.created_at ASC
            ''', (user_id, post_id))
        else:
            cursor.execute('''
                SELECT c.*, u.username, u.id as user_id,
                       (SELECT COUNT(*) FROM likes WHERE target_type = 'comment' AND target_id = c.id) as like_count,
                       0 as liked
                FROM comments c
                LEFT JOIN users u ON c.user_id = u.id
                WHERE c.post_id = ?
                ORDER BY c.created_at ASC
            ''', (post_id,))
        
        all_comments = cursor.fetchall()
        
        comments_map = {}
        root_comments = []
        for comment in all_comments:
            comment_dict = dict(comment)
            comment_dict["liked"] = bool(comment_dict["liked"])
            comments_map[comment_dict["id"]] = comment_dict
            comments_map[comment_dict["id"]]["replies"] = []
        
        for comment in all_comments:
            if comment["parent_id"]:
                if comment["parent_id"] in comments_map:
                    comments_map[comment["parent_id"]]["replies"].append(comments_map[comment["id"]])
            else:
                root_comments.append(comments_map[comment["id"]])
    
    return templates.TemplateResponse("post_detail.html", {
        "request": request,
        "user": user,
        "post": post,
        "comments": root_comments,
        "liked": post.get("liked", False),
        "unread_count": unread_count,
        "unread_messages": unread_messages
    })


@router.post("/post/{post_id}/comment")
async def add_comment(
    request: Request,
    post_id: int,
    content: str = Form(...),
    parent_id: int = Form(default=None),
    is_anonymous: bool = Form(default=False)
):
    user = get_current_user(request)
    client_ip = IPSecurity.get_client_ip(request)
    
    if not user:
        return RedirectResponse(url="/login", status_code=302)
    
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO comments (post_id, user_id, parent_id, content, is_anonymous) VALUES (?, ?, ?, ?, ?)",
            (post_id, user["id"], parent_id, content, 1 if is_anonymous else 0)
        )
        comment_id = cursor.lastrowid
        
        cursor.execute(
            "UPDATE users SET currency = currency + 5, exp = exp + 10 WHERE id = ?",
            (user["id"],)
        )
        
        cursor.execute("SELECT currency, exp FROM users WHERE id = ?", (user["id"],))
        user_data = cursor.fetchone()
        
        # 获取评论信息用于WebSocket推送
        cursor.execute('''
            SELECT c.*, u.username, u.avatar, u.level
            FROM comments c
            LEFT JOIN users u ON c.user_id = u.id
            WHERE c.id = ?
        ''', (comment_id,))
        new_comment = cursor.fetchone()
        
        conn.commit()
        
        ActionLogger.comment_create(
            user["id"], user["username"], client_ip,
            comment_id, post_id, content, is_anonymous, parent_id
        )
        
        ActionLogger.currency_change(
            user["id"], user["username"], client_ip,
            5, "Comment posted", user_data["currency"]
        )
        
        ActionLogger.exp_change(
            user["id"], user["username"], client_ip,
            10, "Comment posted", user_data["exp"]
        )
        
        cursor.execute("SELECT user_id, title FROM posts WHERE id = ?", (post_id,))
        post = cursor.fetchone()
        
        if post and not is_anonymous:
            sender_name = user["username"]
            
            if parent_id:
                cursor.execute("SELECT user_id FROM comments WHERE id = ?", (parent_id,))
                parent_comment = cursor.fetchone()
                
                if parent_comment and parent_comment["user_id"] != user["id"]:
                    NotificationHelper.notify_reply_comment(
                        comment_author_id=parent_comment["user_id"],
                        sender_id=user["id"],
                        sender_name=sender_name,
                        post_id=post_id,
                        reply_content=content
                    )
            else:
                if post["user_id"] != user["id"]:
                    NotificationHelper.notify_comment_post(
                        post_author_id=post["user_id"],
                        sender_id=user["id"],
                        sender_name=sender_name,
                        post_id=post_id,
                        post_title=post["title"],
                        comment_content=content
                    )
    
    # 发送WebSocket更新
    if new_comment:
        comment_data = dict(new_comment)
        comment_data["liked"] = False
        comment_data["like_count"] = 0
        comment_data["replies"] = []
        
        asyncio.create_task(manager.send_post_update(
            post_id=post_id,
            update_type="comment",
            data={
                "comment": comment_data,
                "parent_id": parent_id,
                "user_id": user["id"]
            }
        ))

    return RedirectResponse(url=f"/post/{post_id}", status_code=302)


@router.post("/like")
async def toggle_like(request: Request, target_type: str = Form(...), target_id: int = Form(...)):
    user = get_current_user(request)
    client_ip = IPSecurity.get_client_ip(request)
    
    if not user:
        return JSONResponse(content={"error": "Please login first"}, status_code=401)
    
    result = PostService.toggle_like(user["id"], target_type, target_id)
    
    ActionLogger.like(
        user["id"], user["username"], client_ip,
        target_type, target_id, result.get("liked", False)
    )
    
    if result.get("liked"):
        with get_db() as conn:
            cursor = conn.cursor()
            
            cursor.execute("SELECT currency, exp FROM users WHERE id = ?", (user["id"],))
            user_data = cursor.fetchone()
            
            ActionLogger.currency_change(
                user["id"], user["username"], client_ip,
                3, "Like", user_data["currency"]
            )
            
            ActionLogger.exp_change(
                user["id"], user["username"], client_ip,
                5, "Like", user_data["exp"]
            )
            
            if target_type == "post":
                cursor.execute("SELECT user_id, title FROM posts WHERE id = ?", (target_id,))
                post = cursor.fetchone()
                
                if post and post["user_id"] != user["id"]:
                    NotificationHelper.notify_like_post(
                        post_author_id=post["user_id"],
                        sender_id=user["id"],
                        sender_name=user["username"],
                        post_id=target_id,
                        post_title=post["title"]
                    )
                
                # 发送WebSocket更新
                like_count = PostService.get_like_count("post", target_id)
                asyncio.create_task(manager.send_post_update(
                    post_id=target_id,
                    update_type="like",
                    data={
                        "target_type": "post",
                        "target_id": target_id,
                        "liked": True,
                        "like_count": like_count,
                        "user_id": user["id"]
                    }
                ))
            
            elif target_type == "comment":
                cursor.execute("SELECT user_id, post_id FROM comments WHERE id = ?", (target_id,))
                comment = cursor.fetchone()
                
                if comment and comment["user_id"] != user["id"]:
                    NotificationHelper.notify_like_comment(
                        comment_author_id=comment["user_id"],
                        sender_id=user["id"],
                        sender_name=user["username"],
                        comment_id=target_id,
                        post_id=comment["post_id"]
                    )
                
                # 发送WebSocket更新
                if comment:
                    like_count = PostService.get_like_count("comment", target_id)
                    asyncio.create_task(manager.send_post_update(
                        post_id=comment["post_id"],
                        update_type="like",
                        data={
                            "target_type": "comment",
                            "target_id": target_id,
                            "liked": True,
                            "like_count": like_count,
                            "user_id": user["id"]
                        }
                    ))
    else:
        # 取消点赞
        with get_db() as conn:
            cursor = conn.cursor()
            
            if target_type == "post":
                # 发送WebSocket更新
                like_count = PostService.get_like_count("post", target_id)
                asyncio.create_task(manager.send_post_update(
                    post_id=target_id,
                    update_type="like",
                    data={
                        "target_type": "post",
                        "target_id": target_id,
                        "liked": False,
                        "like_count": like_count,
                        "user_id": user["id"]
                    }
                ))
            
            elif target_type == "comment":
                cursor.execute("SELECT post_id FROM comments WHERE id = ?", (target_id,))
                comment = cursor.fetchone()
                
                if comment:
                    # 发送WebSocket更新
                    like_count = PostService.get_like_count("comment", target_id)
                    asyncio.create_task(manager.send_post_update(
                        post_id=comment["post_id"],
                        update_type="like",
                        data={
                            "target_type": "comment",
                            "target_id": target_id,
                            "liked": False,
                            "like_count": like_count,
                            "user_id": user["id"]
                        }
                    ))

    return JSONResponse(content=result)


@router.post("/report")
async def submit_report(
    request: Request,
    target_type: str = Form(...),
    target_id: int = Form(...),
    reason: str = Form(...)
):
    user = get_current_user(request)
    client_ip = IPSecurity.get_client_ip(request)
    
    if not user:
        return JSONResponse(content={"error": "Please login first"}, status_code=401)
    
    with get_db() as conn:
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT id FROM reports 
            WHERE reporter_id = ? AND target_type = ? AND target_id = ?
        ''', (user["id"], target_type, target_id))
        
        if cursor.fetchone():
            return JSONResponse(content={"error": "You have already reported this content"}, status_code=400)
        
        cursor.execute('''
            INSERT INTO reports (reporter_id, target_type, target_id, reason)
            VALUES (?, ?, ?, ?)
        ''', (user["id"], target_type, target_id, reason))
        conn.commit()
        
        ActionLogger._log(
            30, "REPORT",
            f"Report submitted: {target_type}#{target_id}: {reason[:50]}",
            user["id"], client_ip,
            {"target_type": target_type, "target_id": target_id, "reason": reason}
        )
    
    return JSONResponse(content={"success": True, "message": "Report submitted successfully"})
