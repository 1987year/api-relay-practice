"""
管理 API — 渠道 & 令牌的 CRUD。
"""

import secrets
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from src.models import Channel, Token, Log, get_session

router = APIRouter(prefix="/admin")


# -------- 渠道管理 --------

class ChannelCreate(BaseModel):
    name: str = ""
    type: str
    base_url: str
    api_key: str
    models: str = ""
    weight: int = 1
    group: str = "default"


class ChannelUpdate(BaseModel):
    name: str | None = None
    type: str | None = None
    base_url: str | None = None
    api_key: str | None = None
    models: str | None = None
    weight: int | None = None
    status: bool | None = None
    group: str | None = None


@router.post("/channel")
def create_channel(data: ChannelCreate):
    session = get_session()
    try:
        ch = Channel(
            name=data.name, type=data.type, base_url=data.base_url.rstrip("/"),
            api_key=data.api_key, models=data.models,
            weight=data.weight, group=data.group,
        )
        session.add(ch)
        session.commit()
        return {"success": True, "id": ch.id}
    finally:
        session.close()


@router.get("/channels")
def list_channels():
    session = get_session()
    try:
        channels = session.query(Channel).all()
        return {"success": True, "data": [c.to_dict() for c in channels]}
    finally:
        session.close()


@router.put("/channel/{channel_id}")
def update_channel(channel_id: int, data: ChannelUpdate):
    session = get_session()
    try:
        ch = session.query(Channel).get(channel_id)
        if not ch:
            raise HTTPException(status_code=404, detail="Channel not found")
        update_data = data.model_dump(exclude_unset=True)
        for k, v in update_data.items():
            if v is not None:
                setattr(ch, k, v)
        session.commit()
        return {"success": True}
    finally:
        session.close()


@router.delete("/channel/{channel_id}")
def delete_channel(channel_id: int):
    session = get_session()
    try:
        ch = session.query(Channel).get(channel_id)
        if not ch:
            raise HTTPException(status_code=404, detail="Channel not found")
        session.delete(ch)
        session.commit()
        return {"success": True}
    finally:
        session.close()


# -------- 令牌管理 --------

class TokenCreate(BaseModel):
    name: str = ""
    quota: float = 0
    group: str = "default"


class TokenUpdate(BaseModel):
    name: str | None = None
    quota: float | None = None
    status: bool | None = None
    group: str | None = None


def _generate_key() -> str:
    return "sk-" + secrets.token_hex(24)


@router.post("/token")
def create_token(data: TokenCreate):
    session = get_session()
    try:
        tk = Token(
            key=_generate_key(),
            name=data.name,
            quota=data.quota,
            group=data.group,
        )
        session.add(tk)
        session.commit()
        # 返回完整 key（仅创建时可见）
        info = tk.to_dict()
        info["key"] = tk.key
        return {"success": True, "data": info}
    finally:
        session.close()


@router.get("/tokens")
def list_tokens():
    session = get_session()
    try:
        tokens = session.query(Token).all()
        return {"success": True, "data": [t.to_dict() for t in tokens]}
    finally:
        session.close()


@router.put("/token/{token_id}")
def update_token(token_id: int, data: TokenUpdate):
    session = get_session()
    try:
        tk = session.query(Token).get(token_id)
        if not tk:
            raise HTTPException(status_code=404, detail="Token not found")
        update_data = data.model_dump(exclude_unset=True)
        for k, v in update_data.items():
            if v is not None:
                setattr(tk, k, v)
        session.commit()
        return {"success": True}
    finally:
        session.close()


@router.delete("/token/{token_id}")
def delete_token(token_id: int):
    session = get_session()
    try:
        tk = session.query(Token).get(token_id)
        if not tk:
            raise HTTPException(status_code=404, detail="Token not found")
        session.delete(tk)
        session.commit()
        return {"success": True}
    finally:
        session.close()


# -------- 日志查询 --------

@router.get("/logs")
def list_logs(page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=200)):
    session = get_session()
    try:
        total = session.query(Log).count()
        logs = (
            session.query(Log)
            .order_by(Log.created_at.desc())
            .offset((page - 1) * size)
            .limit(size)
            .all()
        )
        return {
            "success": True,
            "data": [l.to_dict() for l in logs],
            "total": total,
            "page": page,
            "size": size,
        }
    finally:
        session.close()
