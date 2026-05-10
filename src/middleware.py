import time
from fastapi import Request, HTTPException
from starlette.responses import JSONResponse

from src.models import Token, get_session

rate_limit_store: dict[str, list[float]] = {}


async def dispatch_middleware(request: Request, call_next):
    path = request.url.path

    # 健康检查 & 静态文件放行
    if path in ["/", "/health"] or path.startswith("/admin/static/") or path == "/admin/" or path == "/admin":
        return await call_next(request)

    # Admin 接口：校验 admin_key
    if path.startswith("/admin"):
        admin_key = request.headers.get("Authorization", "").replace("Bearer ", "")
        config = request.app.state.config
        if admin_key != config.admin_key:
            return JSONResponse(
                status_code=401,
                content={"error": {"message": "Invalid admin key", "type": "auth_error"}},
            )
        return await call_next(request)

    # 转发接口：校验 API Key
    api_key = request.headers.get("Authorization", "").replace("Bearer ", "")
    if not api_key:
        return JSONResponse(
            status_code=401,
            content={"error": {"message": "Missing API key", "type": "auth_error"}},
        )

    session = get_session()
    try:
        token = session.query(Token).filter(Token.key == api_key, Token.status == True).first()
        if not token:
            return JSONResponse(
                status_code=401,
                content={"error": {"message": "Invalid API key", "type": "auth_error"}},
            )
        if token.quota > 0 and token.used >= token.quota:
            return JSONResponse(
                status_code=429,
                content={"error": {"message": "Quota exceeded", "type": "quota_exceeded"}},
            )
        request.state.token = token
    finally:
        session.close()

    # Rate limit
    client_ip = request.client.host
    now = time.time()
    config = request.app.state.config
    window = config.rate_window

    if client_ip not in rate_limit_store:
        rate_limit_store[client_ip] = []
    rate_limit_store[client_ip] = [t for t in rate_limit_store[client_ip] if now - t < window]

    if len(rate_limit_store[client_ip]) >= config.rate_limit:
        return JSONResponse(
            status_code=429,
            content={"error": {"message": "Rate limit exceeded", "type": "rate_limit"}},
        )

    rate_limit_store[client_ip].append(now)
    return await call_next(request)
