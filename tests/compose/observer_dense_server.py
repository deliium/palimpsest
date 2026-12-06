"""Same-origin qualification server for the dense observer Web workload.

Serves the prebuilt Web export, proxies existing reads to the published API,
and owns the observer stream so a deterministic ordered trace can be paced at a
chosen rate. Test-only; never imported by application code.
"""

from __future__ import annotations

import asyncio
import json
import socket
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

import httpx
import uvicorn
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles

PROTOCOL_VERSION = "observer-protocol-v1"


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@dataclass
class DenseTrace:
    """Deterministic header plus ordered envelopes for one observer stream."""

    run_id: str
    frame: dict[str, Any]
    initial_events: list[dict[str, Any]]
    head: tuple[int, int] = (1, 10_000)
    events: list[dict[str, Any]] = field(default_factory=list)
    queue: asyncio.Queue[str] | None = None
    loop: asyncio.AbstractEventLoop | None = None
    websocket: WebSocket | None = None
    task: asyncio.Task[None] | None = None
    sent: int = 0
    connected: int = 0
    closed: int = 0

    def attach_loop(self) -> None:
        self.loop = asyncio.get_running_loop()
        self.queue = asyncio.Queue()

    def frame_payload(self) -> dict[str, Any]:
        frame = self.frame
        tick, sequence = self.head
        frame["world"]["tick"] = tick
        frame["cursor"].update(
            tick=tick,
            sequence=sequence,
            after_tick=tick,
            after_sequence=sequence,
        )
        return frame

    def seek_payload(self, tick: int) -> dict[str, Any]:
        world = dict(self.frame["world"])
        world["tick"] = tick
        return {
            "protocol_version": PROTOCOL_VERSION,
            "cursor": {
                "run_id": self.run_id,
                "mode": "replay",
                "tick": tick,
                "protocol_version": PROTOCOL_VERSION,
                "sequence": 0,
                "after_tick": tick,
                "after_sequence": 0,
            },
            "world": world,
            "events": [],
        }

    def page(self, limit: int, after: tuple[int, int] | None) -> dict[str, Any]:
        rows = [
            event
            for event in self.events
            if after is None
            or (int(event["tick"]), int(event["sequence"])) > after
        ]
        chunk = rows[:limit]
        return {"count": len(chunk), "limit": limit, "events": chunk}

    def _put_many(self, envelopes: list[str]) -> None:
        assert self.queue is not None
        for envelope in envelopes:
            self.queue.put_nowait(envelope)

    def enqueue_batch(self, events: list[dict[str, Any]]) -> None:
        if self.loop is None or self.queue is None:
            raise RuntimeError("trace loop is not running")
        self.events.extend(events)
        envelopes = [
            json.dumps({"kind": "event", "event": event}, separators=(",", ":"))
            for event in events
        ]
        self.loop.call_soon_threadsafe(self._put_many, envelopes)

    def enqueue(self, events: list[dict[str, Any]]) -> None:
        self.enqueue_batch(events)

    def record_only(self, events: list[dict[str, Any]]) -> None:
        """Record receipts for HTTP catch-up without delivering them live."""

        self.events.extend(events)

    def drop(self) -> None:
        """Close the active stream so the client must resume from its cursor."""

        websocket = self.websocket
        loop = self.loop
        task = self.task
        if websocket is None or loop is None:
            raise RuntimeError("trace stream is not connected")

        async def _close() -> None:
            if task is not None:
                task.cancel()
            try:
                await websocket.close(code=1013)
            except RuntimeError:
                pass

        asyncio.run_coroutine_threadsafe(_close(), loop).result(timeout=5.0)


@dataclass
class ServerHandle:
    base_url: str
    stop: Any


def build_app(export_dir: Path, api_base: str, trace: DenseTrace) -> FastAPI:
    app = FastAPI()

    async def _proxy(request: Request) -> Response:
        url = f"{api_base}{request.url.path}"
        if request.url.query:
            url = f"{url}?{request.url.query}"
        headers = {
            key: value
            for key, value in request.headers.items()
            if key.lower().startswith("x-palimpsest") or key.lower() == "authorization"
        }
        async with httpx.AsyncClient(timeout=60.0) as client:
            upstream = await client.request(
                request.method, url, headers=headers, content=await request.body()
            )
        return Response(
            content=upstream.content,
            status_code=upstream.status_code,
            headers={
                key: value
                for key, value in upstream.headers.items()
                if key.lower()
                in {"content-type", "cache-control", "etag", "content-encoding"}
            },
        )

    @app.get("/version")
    async def version(request: Request) -> Response:
        return await _proxy(request)

    @app.get("/v1/simulations/{run_id}/observer/state")
    async def state(request: Request, run_id: str) -> JSONResponse:
        requested = parse_qs(request.url.query).get("tick", [""])[0]
        payload = (
            trace.frame_payload()
            if requested in {"", "null"}
            else trace.seek_payload(int(requested))
        )
        return JSONResponse(payload)

    @app.get("/v1/simulations/{run_id}/observer/events")
    async def events(request: Request, run_id: str) -> JSONResponse:
        query = parse_qs(request.url.query)
        limit = int(query.get("limit", ["250"])[0])
        after: tuple[int, int] | None = None
        raw_tick = query.get("after_tick", [""])[0]
        raw_sequence = query.get("after_sequence", [""])[0]
        if raw_tick not in {"", "null"} and raw_sequence not in {"", "null"}:
            after = (int(raw_tick), int(raw_sequence))
        if after is None:
            return JSONResponse(
                {
                    "count": min(limit, len(trace.initial_events)),
                    "limit": limit,
                    "events": trace.initial_events[:limit],
                }
            )
        return JSONResponse(trace.page(limit, after))

    @app.get("/v1/{path:path}")
    async def other(request: Request, path: str) -> Response:
        del path
        return await _proxy(request)

    @app.websocket("/v1/simulations/{run_id}/observer/stream")
    async def stream(websocket: WebSocket, run_id: str) -> None:
        del run_id
        protocols = websocket.scope.get("subprotocols", [])
        chosen = next(
            (item for item in protocols if item.startswith("palimpsest.")), None
        )
        await websocket.accept(subprotocol=chosen)
        if trace.queue is None:
            trace.attach_loop()
        trace.websocket = websocket
        trace.task = asyncio.current_task()
        trace.connected += 1
        assert trace.queue is not None
        try:
            while True:
                envelope = await trace.queue.get()
                await websocket.send_text(envelope)
                trace.sent += 1
        except (WebSocketDisconnect, RuntimeError, asyncio.CancelledError):
            pass
        finally:
            trace.closed += 1
            if trace.websocket is websocket:
                trace.websocket = None
            if trace.task is asyncio.current_task():
                trace.task = None

    app.mount("/", StaticFiles(directory=str(export_dir), html=True), name="static")
    return app


def start_server(
    export_dir: Path,
    api_base: str,
    trace: DenseTrace,
) -> ServerHandle:
    port = free_port()
    config = uvicorn.Config(
        build_app(export_dir, api_base, trace),
        host="127.0.0.1",
        port=port,
        log_level="warning",
        lifespan="on",
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 20.0
    while time.monotonic() < deadline and not server.started:
        time.sleep(0.05)
    if not server.started:
        raise RuntimeError("qualification server did not start")
    return ServerHandle(base_url=f"http://127.0.0.1:{port}", stop=server)
