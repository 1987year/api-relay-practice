"""
适配器层 — 将 OpenAI 格式请求转换为各厂商格式，并将响应转回 OpenAI 格式。
"""

import json
import time
import uuid
from abc import ABC, abstractmethod
from typing import AsyncGenerator


# ------------------------------------------------
# SSE 解析器：将原始字节流转为完整事件
# ------------------------------------------------
class SSEScanner:
    def __init__(self):
        self._buffer = b""

    def feed(self, data: bytes) -> list[dict]:
        self._buffer += data
        events = []
        while True:
            idx = self._buffer.find(b"\n\n")
            if idx == -1:
                break
            raw = self._buffer[:idx].decode("utf-8", errors="replace")
            self._buffer = self._buffer[idx + 2:]
            event = self._parse(raw)
            if event:
                events.append(event)
        return events

    def _parse(self, raw: str) -> dict | None:
        event_type = ""
        data_str = ""
        for line in raw.split("\n"):
            line = line.strip()
            if line.startswith("event: "):
                event_type = line[7:]
            elif line.startswith("data: "):
                data_str = line[6:]
        if data_str:
            try:
                obj = json.loads(data_str)
                if event_type:
                    obj["_event"] = event_type
                return obj
            except json.JSONDecodeError:
                return None
        return None


# ------------------------------------------------
# 基础适配器接口
# ------------------------------------------------
class BaseAdaptor(ABC):
    @abstractmethod
    def convert_request(self, body: dict) -> tuple[dict, str]:
        """返回 (转换后的请求体, URL 路径后缀)"""
        ...

    @abstractmethod
    def convert_response(self, body: dict, model: str) -> dict:
        ...

    @abstractmethod
    async def convert_stream(
        self, stream: AsyncGenerator[bytes, None], model: str
    ) -> AsyncGenerator[bytes, None]:
        ...
        yield b""

    def get_headers(self, api_key: str) -> dict:
        return {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        }


# ------------------------------------------------
# OpenAI 兼容 — 直通
# ------------------------------------------------
class OpenAIAdaptor(BaseAdaptor):
    def convert_request(self, body: dict) -> tuple[dict, str]:
        return body, "/v1/chat/completions"

    def convert_response(self, body: dict, model: str) -> dict:
        if "model" not in body:
            body["model"] = model
        return body

    async def convert_stream(
        self, stream: AsyncGenerator[bytes, None], model: str
    ) -> AsyncGenerator[bytes, None]:
        async for chunk in stream:
            yield chunk


# ------------------------------------------------
# Anthropic Claude — 格式转换
# ------------------------------------------------
CLAUDE_MODEL_MAP = {
    "claude-3-opus":       "claude-3-opus-20240229",
    "claude-3-sonnet":     "claude-3-sonnet-20240229",
    "claude-3-haiku":      "claude-3-haiku-20240307",
    "claude-3.5-sonnet":   "claude-3-5-sonnet-20241022",
    "claude-3.5-haiku":    "claude-3-5-haiku-20241022",
}

FINISH_REASON_MAP = {
    "end_turn":   "stop",
    "max_tokens": "length",
    "stop_sequence": "stop",
    "tool_use":   "tool_calls",
}


class ClaudeAdaptor(BaseAdaptor):
    def _resolve_model(self, model: str) -> str:
        return CLAUDE_MODEL_MAP.get(model, model)

    def convert_request(self, body: dict) -> tuple[dict, str]:
        stream = body.get("stream", False)
        anthro: dict[str, object] = {
            "model": self._resolve_model(body.get("model", "claude-3-5-sonnet-20241022")),
            "max_tokens": body.get("max_tokens", 4096),
        }
        if stream:
            anthro["stream"] = True

        # 分离 system 消息
        system_msg = None
        messages = []
        for msg in body.get("messages", []):
            if msg["role"] == "system":
                system_msg = msg["content"]
            else:
                messages.append({"role": msg["role"], "content": msg["content"]})

        if system_msg:
            anthro["system"] = system_msg
        anthro["messages"] = messages or [{"role": "user", "content": "Hello"}]

        return anthro, "/v1/messages"

    def convert_response(self, body: dict, model: str) -> dict:
        content_parts = []
        for block in body.get("content", []):
            if block.get("type") == "text":
                content_parts.append(block.get("text", ""))
        content = "".join(content_parts)

        usage = body.get("usage", {})
        pt = usage.get("input_tokens", 0)
        ct = usage.get("output_tokens", 0)

        return {
            "id": body.get("id", f"chatcmpl-{uuid.uuid4().hex}"),
            "object": "chat.completion",
            "created": int(time.time()),
            "model": model,
            "choices": [{
                "index": 0,
                "message": {"role": "assistant", "content": content or None},
                "finish_reason": FINISH_REASON_MAP.get(body.get("stop_reason"), "stop"),
            }],
            "usage": {"prompt_tokens": pt, "completion_tokens": ct, "total_tokens": pt + ct},
        }

    async def convert_stream(
        self, stream: AsyncGenerator[bytes, None], model: str
    ) -> AsyncGenerator[bytes, None]:
        mid = f"chatcmpl-{uuid.uuid4().hex}"
        ts = int(time.time())
        scanner = SSEScanner()
        usage_info = {}

        async for raw in stream:
            events = scanner.feed(raw)
            for ev in events:
                ev_type = ev.get("_event", ev.get("type", ""))

                if ev_type == "message_start":
                    yield self._openai_chunk(mid, ts, model, 0, {"role": "assistant"}, None)

                elif ev_type == "content_block_delta":
                    delta = ev.get("delta", {})
                    if delta.get("type") == "text_delta":
                        text = delta.get("text", "")
                        if text:
                            yield self._openai_chunk(mid, ts, model, 0, {"content": text}, None)

                elif ev_type == "message_delta":
                    delta = ev.get("delta", {})
                    sr = FINISH_REASON_MAP.get(delta.get("stop_reason"), "stop")
                    yield self._openai_chunk(mid, ts, model, 0, {}, sr)
                    if "usage" in ev:
                        usage_info = ev["usage"]

        if usage_info:
            yield self._openai_chunk(mid, ts, model, 0, {}, "stop")

        yield b"data: [DONE]\n\n"

    def _openai_chunk(self, mid: str, ts: int, model: str, idx: int,
                      delta: dict, finish: str | None) -> bytes:
        obj = {
            "id": mid,
            "object": "chat.completion.chunk",
            "created": ts,
            "model": model,
            "choices": [{"index": idx, "delta": delta, "finish_reason": finish}],
        }
        return f"data: {json.dumps(obj, ensure_ascii=False)}\n\n".encode()


# ------------------------------------------------
# 适配器工厂
# ------------------------------------------------
ADAPTORS: dict[str, BaseAdaptor] = {
    "openai":   OpenAIAdaptor(),
    "deepseek": OpenAIAdaptor(),
    "azure":    OpenAIAdaptor(),
    "claude":   ClaudeAdaptor(),
}


def get_adaptor(channel_type: str) -> BaseAdaptor:
    return ADAPTORS.get(channel_type.lower(), OpenAIAdaptor())
