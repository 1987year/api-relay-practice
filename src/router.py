"""
中继路由 — 模型匹配 → 负载均衡 → 适配转发 → 计费日志。
"""

import json
import time
import logging
import httpx
from fastapi import Request, HTTPException
from starlette.responses import StreamingResponse

from src.models import Channel, Log, SessionLocal
from src.adaptors import get_adaptor

logger = logging.getLogger(__name__)

# 简单加权轮询
_channel_cursor: dict[str, int] = {}


def _select_channel(channels: list[Channel]) -> Channel:
    """根据权重轮询选择一个渠道。"""
    if not channels:
        raise HTTPException(status_code=503, detail="No available channels")
    if len(channels) == 1:
        return channels[0]

    total_weight = sum(c.weight for c in channels)
    key = str([c.id for c in channels])
    cursor = _channel_cursor.get(key, 0) % total_weight

    cumulative = 0
    for c in channels:
        cumulative += c.weight
        if cursor < cumulative:
            _channel_cursor[key] = cursor + 1
            return c

    _channel_cursor[key] = 0
    return channels[0]


def _match_channels(session, model: str, token_group: str) -> list[Channel]:
    """查询匹配模型和用户分组的渠道。"""
    channels = session.query(Channel).filter(Channel.status == True).all()
    matched = []
    for ch in channels:
        ch_models = [m.strip() for m in (ch.models or "").split(",") if m.strip()]
        if not ch_models or model in ch_models:
            if ch.group == "default" or ch.group == token_group:
                matched.append(ch)
    return matched


def _log_usage(session, token_id, channel_id, model,
               prompt_tokens, completion_tokens, ip, success):
    total = prompt_tokens + completion_tokens
    log = Log(
        token_id=token_id,
        channel_id=channel_id,
        model=model,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total,
        amount=round(total * 0.0001, 6),  # 简单计价
        ip=ip,
        success=success,
    )
    session.add(log)

    # 扣减额度
    if success and prompt_tokens + completion_tokens > 0:
        token = session.query(type(token_id).__class__).filter_by(id=token_id).first()
        if hasattr(token, 'used'):
            token.used = (token.used or 0) + total * 0.0001

    session.commit()


async def relay_request(request: Request, body: dict):
    """统一转发入口。"""
    model = body.get("model", "")
    is_stream = body.get("stream", False)
    token = request.state.token
    client_ip = request.client.host

    if not model:
        raise HTTPException(status_code=400, detail="Missing model in request body")

    session = SessionLocal()
    try:
        channels = _match_channels(session, model, token.group)
        if not channels:
            raise HTTPException(
                status_code=404,
                detail=f"No available channel for model '{model}'",
            )

        channel = _select_channel(channels)
        adaptor = get_adaptor(channel.type)

        # 转换请求体
        converted_body, url_suffix = adaptor.convert_request(body)

        # 发往上游
        headers = adaptor.get_headers(channel.api_key)
        url = f"{channel.base_url.rstrip('/')}{url_suffix}"

        logger.info("relay %s -> %s | model=%s channel=%s stream=%s",
                    token.id, channel.name, model, channel.id, is_stream)

        client = httpx.AsyncClient(timeout=httpx.Timeout(300.0, connect=30.0))

        if is_stream:
            return await _handle_stream(
                client, adaptor, url, headers, converted_body,
                model, session, token.id, channel.id, client_ip,
            )
        else:
            return await _handle_non_stream(
                client, adaptor, url, headers, converted_body,
                model, session, token.id, channel.id, client_ip,
            )
    except HTTPException:
        session.close()
        raise
    except Exception as e:
        session.close()
        logger.exception("relay error")
        raise HTTPException(status_code=502, detail=str(e))


async def _handle_stream(client, adaptor, url, headers, body,
                         model, session, token_id, channel_id, ip):
    prompt_tokens = completion_tokens = 0

    async def generate():
        nonlocal prompt_tokens, completion_tokens
        success = True
        try:
            async with client.stream("POST", url, json=body, headers=headers) as resp:
                if resp.status_code != 200:
                    error_body = await resp.aread()
                    yield error_body
                    success = False
                    return

                async for chunk in adaptor.convert_stream(resp.aiter_bytes(), model):
                    yield chunk
                    # 尝试从 OpenAI 流式响应中提取 usage
                    try:
                        raw = chunk.decode() if isinstance(chunk, bytes) else chunk
                        for line in raw.split("\n"):
                            if line.startswith("data: ") and line != "data: [DONE]":
                                data = json.loads(line[6:])
                                usage = data.get("usage") or data.get("message", {}).get("usage", {})
                                if usage:
                                    prompt_tokens = usage.get("prompt_tokens", 0) or prompt_tokens
                                    completion_tokens = usage.get("completion_tokens", 0) or completion_tokens
                    except Exception:
                        pass
        except Exception:
            success = False
            logger.exception("stream relay error")
        finally:
            _log_usage(session, token_id, channel_id, model,
                       prompt_tokens, completion_tokens, ip, success)
            session.close()
            await client.aclose()

    return StreamingResponse(generate(), media_type="text/event-stream")


async def _handle_non_stream(client, adaptor, url, headers, body,
                              model, session, token_id, channel_id, ip):
    try:
        resp = await client.post(url, json=body, headers=headers)
        resp_data = resp.json() if resp.text else {}

        if resp.status_code != 200:
            _log_usage(session, token_id, channel_id, model, 0, 0, ip, False)
            raise HTTPException(
                status_code=resp.status_code,
                detail=resp_data.get("error", {}).get("message", resp.text[:500]),
            )

        openai_resp = adaptor.convert_response(resp_data, model)
        usage = openai_resp.get("usage", {})
        pt = usage.get("prompt_tokens", 0)
        ct = usage.get("completion_tokens", 0)
        _log_usage(session, token_id, channel_id, model, pt, ct, ip, True)
        return openai_resp
    finally:
        session.close()
        await client.aclose()
