"""WebSocket connection registry and thread-safe broadcast bridge."""

from __future__ import annotations

import asyncio
import threading

from fastapi import WebSocket

from ..utils.logging_config import get_logger
from .schemas.analysis import WebSocketProgressEvent

logger = get_logger(__name__)


class WebSocketManager:
    """Manages per-session WebSocket subscribers and thread-safe broadcasts."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._connections: dict[str, set[WebSocket]] = {}
        self._loop: asyncio.AbstractEventLoop | None = None

    def set_event_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """Bind the FastAPI asyncio event loop for thread-safe pushes."""
        with self._lock:
            self._loop = loop

    async def connect(self, session_id: str, websocket: WebSocket) -> None:
        await websocket.accept()
        with self._lock:
            self._connections.setdefault(session_id, set()).add(websocket)

    def disconnect(self, session_id: str, websocket: WebSocket) -> None:
        with self._lock:
            sockets = self._connections.get(session_id)
            if sockets is not None:
                sockets.discard(websocket)
                if not sockets:
                    del self._connections[session_id]

    async def broadcast(self, session_id: str, event: WebSocketProgressEvent) -> None:
        with self._lock:
            targets = list(self._connections.get(session_id, set()))
        if not targets:
            return

        payload = event.model_dump_json()
        dead: list[WebSocket] = []
        for ws in targets:
            try:
                await ws.send_text(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(session_id, ws)

    def publish_from_thread(self, session_id: str, event: WebSocketProgressEvent) -> None:
        """Schedule a WebSocket broadcast from a synchronous background worker thread."""
        with self._lock:
            loop = self._loop
            has_clients = bool(self._connections.get(session_id))
        if loop is None or loop.is_closed() or not has_clients:
            return
        try:
            asyncio.run_coroutine_threadsafe(self.broadcast(session_id, event), loop)
        except Exception as exc:
            logger.debug("Failed to schedule WebSocket broadcast for %s: %s", session_id, exc)
