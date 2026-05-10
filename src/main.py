"""
API 中转站 — 入口
"""

import logging
import sys

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.responses import JSONResponse, RedirectResponse

from src.config import config
from src.models import init_db
from src.middleware import dispatch_middleware
from src.admin import router as admin_router
from src.router import relay_request

# ── 日志 ──
logging.basicConfig(
    stream=sys.stdout,
    level=getattr(logging, config.log_level.upper(), logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

# ── App ──
app = FastAPI(title="API Relay", version="1.0.0")
app.state.config = config

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# 认证 & 限流中间件
app.middleware("http")(dispatch_middleware)

# 注册管理路由
app.include_router(admin_router)

# ── Web 管理后台 ──
static_dir = Path(__file__).parent / "static"
app.mount("/admin/static", StaticFiles(directory=str(static_dir)), name="admin_static")


@app.get("/admin")
@app.get("/admin/")
def admin_page():
    return RedirectResponse(url="/admin/static/index.html")


@app.get("/admin/stats")
def admin_stats(request: Request):
    """Dashboard 统计数据"""
    from src.models import Channel, Token, Log, get_session
    session = get_session()
    try:
        channels = session.query(Channel).count()
        tokens = session.query(Token).count()
        total_logs = session.query(Log).count()
        active_channels = session.query(Channel).filter(Channel.status == True).all()
        models = set()
        for ch in active_channels:
            for m in (ch.models or "").split(","):
                m = m.strip()
                if m:
                    models.add(m)
        return {
            "channels": channels,
            "tokens": tokens,
            "total_logs": total_logs,
            "models": sorted(models),
        }
    finally:
        session.close()


# ── 启动事件 ──
@app.on_event("startup")
def on_startup():
    init_db()
    logger.info("Database initialized at %s", config.db_path)
    logger.info("Server starting on %s:%s", config.host, config.port)


# ── 健康检查 ──
@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/")
def root():
    return {
        "service": "API Relay",
        "version": "1.0.0",
        "endpoints": {
            "relay": {
                "POST /v1/chat/completions": "Chat completion",
                "GET /v1/models": "List models",
            },
            "admin": {
                "POST /admin/channel": "Create channel",
                "GET /admin/channels": "List channels",
                "PUT /admin/channel/{id}": "Update channel",
                "DELETE /admin/channel/{id}": "Delete channel",
                "POST /admin/token": "Create token",
                "GET /admin/tokens": "List tokens",
                "PUT /admin/token/{id}": "Update token",
                "DELETE /admin/token/{id}": "Delete token",
                "GET /admin/logs": "Query logs",
            },
        },
    }


# ── 模型列表 ──
@app.get("/v1/models")
def list_models(request: Request):
    from src.models import Channel, get_session
    session = get_session()
    try:
        channels = session.query(Channel).filter(Channel.status == True).all()
        models = set()
        for ch in channels:
            for m in (ch.models or "").split(","):
                m = m.strip()
                if m:
                    models.add(m)
        return {
            "object": "list",
            "data": [{"id": m, "object": "model"} for m in sorted(models)],
        }
    finally:
        session.close()


# ── 聊天补全（中继） ──
@app.post("/v1/chat/completions")
async def chat_completions(request: Request):
    body = await request.json()
    return await relay_request(request, body)


# ── 全局异常处理 ──
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled error: %s", exc)
    return JSONResponse(
        status_code=500,
        content={"error": {"message": str(exc), "type": "internal_error"}},
    )


# ── 直接运行 ──
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("src.main:app", host=config.host, port=config.port, reload=True)
