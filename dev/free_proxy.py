"""Dev-only model proxy: serves google-cloud model names from a free Google AI Studio key.

The PLE kit runs `google-cloud/<id>` entries locally through a proxy at MODEL_PROXY_URL that serves
the sponsored model names (docs/models.md: "Any other LiteLLM or OpenAI-compatible proxy that serves
those names works too"). This one forwards OpenAI Chat Completions requests to AI Studio's
OpenAI-compatible endpoint and keeps within the free tier:

- `gemma-4-26b` (the entry's model) -> `gemma-4-26b-a4b-it`; a few other free models pass through for
  the local judge and cross-model runs; `<model>-judge` is served as `<model>`.
- Paces requests per model under the free per-minute limits (requests and input tokens), so a busy
  minute waits here instead of failing.
- Retries 429 / 5xx / connection errors with backoff, honouring the server's retry delay; a daily
  quota (retry delay over 15 minutes) is passed back to the caller. Retries stop when the caller
  has hung up, and after FREE_RETRY_SEC (default 600 s, under the harness's 900 s client timeout),
  so a request the caller gave up on is not still being retried beside its replacement.
- A request larger than the model's per-minute input-token limit can never be served on the free
  tier, so it is refused at once as a 400 "prompt is too long" error, which the harness answers by
  compacting its conversation.
- Drops request parameters the upstream model rejects (as the kit's own proxy does with
  `drop_params`), remembering them per model.

It is not part of the entry: it only stands in for Google's gateway on dev machines and CI runners.

Usage: GEMINI_API_KEY=... MODEL_PROXY_KEY=... python dev/free_proxy.py  (listens on 0.0.0.0:4000)
"""

from __future__ import annotations

import asyncio
import collections
import json
import os
import re
import sys
import time

from aiohttp import ClientSession, ClientTimeout, ClientError, web

UPSTREAM = os.environ.get("FREE_UPSTREAM", "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions")
KEY = os.environ["GEMINI_API_KEY"]
PROXY_KEY = os.environ["MODEL_PROXY_KEY"]
# served name -> (upstream model, requests per minute, input tokens per minute)
MODELS = {
    "gemma-4-26b": ("gemma-4-26b-a4b-it", 28, 15000),
    "gemini-3.8-flash": ("gemini-3.8-flash", 5, 240000),  # 20 requests a day
    "gemma-4-31b-it": ("gemma-4-31b-it", 28, 15000),
    "gemini-3.5-flash-lite": ("gemini-3.5-flash-lite", 14, 240000),
    "gemini-3.1-flash-lite": ("gemini-3.1-flash-lite", 14, 240000),
}
CHARS_PER_TOKEN = 3.2  # conservative: JSON and code tokenize densely
MAX_RETRY_SEC = int(os.environ.get("FREE_RETRY_SEC", "600"))
BACKOFF = (10, 20, 40, 60, 90, 120)
DAILY = 900  # a retry delay longer than this means the day's quota is gone
PARAM_RE = re.compile(r"\b([a-z_]{4,})\b")


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, file=sys.stderr, flush=True)


class Pace:
    def __init__(self, rpm: int, tpm: int):
        self.rpm, self.tpm = rpm, tpm
        self.sent: collections.deque[tuple[float, int]] = collections.deque()
        self.lock = asyncio.Lock()

    async def wait(self, tokens: int) -> float:
        start = time.monotonic()
        async with self.lock:
            while True:
                now = time.monotonic()
                while self.sent and now - self.sent[0][0] >= 60:
                    self.sent.popleft()
                used = sum(t for _, t in self.sent)
                if not self.sent or (len(self.sent) < self.rpm and used + min(tokens, self.tpm) <= self.tpm):
                    self.sent.append((now, tokens))
                    return now - start
                await asyncio.sleep(max(0.5, 60 - (now - self.sent[0][0]) + 0.1))


# CI runs several jobs at once on one key: each job takes an equal share of the per-minute limits
SHARE = max(1, int(os.environ.get("PACE_SHARE", "1")))
PACES = {name: Pace(max(1, rpm // SHARE), max(4000, tpm // SHARE)) for name, (_, rpm, tpm) in MODELS.items()}
DROPPED: dict[str, set[str]] = collections.defaultdict(set)


def retry_delay(text: str) -> float | None:
    m = re.search(r'"retryDelay":\s*"(\d+(?:\.\d+)?)s"', text) or re.search(r"retry in (\d+(?:\.\d+)?)s", text)
    return float(m.group(1)) if m else None


async def chat(request: web.Request) -> web.StreamResponse:
    if request.headers.get("Authorization", "") != f"Bearer {PROXY_KEY}":
        return web.json_response({"error": {"message": "bad key"}}, status=401)
    body = await request.json()
    served = str(body.get("model", "")).removesuffix("-judge")
    if served not in MODELS:
        return web.json_response({"error": {"message": f"model {served!r} is not served here"}}, status=404)
    upstream, _, tpm = MODELS[served]
    body["model"] = upstream
    for p in DROPPED[served]:
        body.pop(p, None)
    tokens = int(len(json.dumps({"m": body.get("messages"), "t": body.get("tools")})) / CHARS_PER_TOKEN)
    if tokens > tpm:
        log(f"{served} ~{tokens} tok refused: over the {tpm} input tokens per minute")
        message = (f"prompt is too long: {tokens} tokens (estimated), more than the {tpm} input tokens "
                   "per minute the free tier allows for this model")
        return web.json_response({"error": {"message": message, "type": "invalid_request_error",
                                            "code": "context_length_exceeded"}}, status=400)
    stream = bool(body.get("stream"))
    deadline = time.monotonic() + MAX_RETRY_SEC
    waits = iter(BACKOFF)
    attempt = 0
    session: ClientSession = request.app["session"]
    while True:
        attempt += 1
        if request.transport is None or request.transport.is_closing():
            log(f"{served}: the caller hung up; not retrying")
            return web.Response(status=499)
        waited = await PACES[served].wait(tokens)
        try:
            resp = await session.post(UPSTREAM, json=body, headers={"Authorization": f"Bearer {KEY}"})
        except (ClientError, asyncio.TimeoutError) as exc:
            status, text, resp = 599, str(exc), None
        else:
            status = resp.status
            text = "" if status == 200 else await resp.text()
        why = "" if status == 200 else " " + re.sub(r"\s+", " ", text)[:160]
        log(f"{served} ~{tokens} tok paced {waited:.0f}s attempt {attempt} -> {status}{why}")
        if status == 200:
            break
        if status == 400:
            bad = [p for p in PARAM_RE.findall(text) if p in body and p not in ("model", "messages", "tools")]
            if bad and attempt < 4:
                for p in bad:
                    DROPPED[served].add(p)
                    body.pop(p, None)
                log(f"{served}: dropped {bad} after 400")
                continue
        if status in (408, 409, 429, 500, 502, 503, 504, 599):
            delay = retry_delay(text)
            if delay is not None and delay > DAILY:
                log(f"{served}: daily quota used up ({delay:.0f}s)")
            else:
                wait = max(delay or 0, next(waits, BACKOFF[-1]))
                if time.monotonic() + wait < deadline:
                    await asyncio.sleep(wait)
                    continue
        return web.Response(status=status if status != 599 else 502, text=text or "{}", content_type="application/json")
    if not stream:
        data = await resp.read()
        return web.Response(status=200, body=data, content_type="application/json")
    out = web.StreamResponse(status=200, headers={"Content-Type": "text/event-stream", "Cache-Control": "no-cache"})
    await out.prepare(request)
    try:
        async for chunk in resp.content.iter_any():
            await out.write(chunk)
    except (ClientError, asyncio.TimeoutError) as exc:
        log(f"{served}: stream cut ({exc})")
    await out.write_eof()
    return out


async def models(request: web.Request) -> web.Response:
    return web.json_response({"object": "list", "data": [{"id": m, "object": "model"} for m in MODELS]})


async def start(app: web.Application):
    app["session"] = ClientSession(timeout=ClientTimeout(total=1800, sock_read=900))
    yield
    await app["session"].close()


def main():
    app = web.Application(client_max_size=64 * 1024 * 1024)
    app.cleanup_ctx.append(start)
    for prefix in ("", "/v1"):
        app.router.add_post(prefix + "/chat/completions", chat)
        app.router.add_get(prefix + "/models", models)
    web.run_app(app, host=os.environ.get("MODEL_PROXY_HOST", "0.0.0.0"), port=int(os.environ.get("MODEL_PROXY_PORT", "4000")),
                print=lambda *_: log("free proxy listening"))


if __name__ == "__main__":
    main()
