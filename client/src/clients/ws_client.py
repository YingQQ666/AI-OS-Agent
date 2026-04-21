"""WebSocket client with auto-reconnect and message queue."""

import asyncio
import json
import logging
from typing import Optional, Callable, List
from dataclasses import dataclass, field
from datetime import datetime
from urllib.parse import urlparse, parse_qsl, urlencode, urlunparse
import websockets
from websockets.exceptions import ConnectionClosed, WebSocketException


logger = logging.getLogger(__name__)


@dataclass
class QueuedMessage:
    """Message in the queue."""
    content: str
    timestamp: datetime = field(default_factory=datetime.now)
    retry_count: int = 0


class WSClient:
    """WebSocket client with auto-reconnect and message queue."""

    def __init__(
        self,
        url: str,
        auth_token: str = "",
        session_id: str = "",
        on_message: Optional[Callable] = None,
        on_connect: Optional[Callable] = None,
        on_disconnect: Optional[Callable] = None,
        max_reconnect_attempts: int = 10,
        reconnect_delay: float = 2.0,
        max_queue_size: int = 100
    ):
        self.url = url
        self.auth_token = auth_token
        self.session_id = session_id
        self.on_message = on_message
        self.on_connect = on_connect
        self.on_disconnect = on_disconnect
        self.max_reconnect_attempts = max_reconnect_attempts
        self.reconnect_delay = reconnect_delay
        self.max_queue_size = max_queue_size

        self._ws: Optional[websockets.WebSocketClientProtocol] = None
        self._connected = False
        self._should_reconnect = True
        self._message_queue: List[QueuedMessage] = []
        self._recv_task: Optional[asyncio.Task] = None
        self._send_task: Optional[asyncio.Task] = None

    @property
    def connected(self) -> bool:
        """Check if WebSocket is connected."""
        return self._connected

    async def connect(self):
        """Establish WebSocket connection."""
        if self._ws and self._connected:
            return

        ws_url = self._build_ws_url()

        try:
            self._ws = await websockets.connect(
                ws_url,
                ping_interval=30,
                ping_timeout=10
            )
            self._connected = True
            logger.info(f"WebSocket connected to {ws_url}")

            if self.on_connect:
                self.on_connect()

            # Start receive and send tasks
            self._recv_task = asyncio.create_task(self._receive_loop())
            self._send_task = asyncio.create_task(self._send_loop())

        except WebSocketException as e:
            logger.error(f"WebSocket connection failed: {e}")
            self._connected = False
            raise

    async def disconnect(self):
        """Close WebSocket connection."""
        self._should_reconnect = False
        self._connected = False

        if self._recv_task:
            self._recv_task.cancel()
            try:
                await self._recv_task
            except asyncio.CancelledError:
                pass

        if self._send_task:
            self._send_task.cancel()
            try:
                await self._send_task
            except asyncio.CancelledError:
                pass

        if self._ws:
            await self._ws.close()
            self._ws = None

        if self.on_disconnect:
            self.on_disconnect()

        logger.info("WebSocket disconnected")

    async def _receive_loop(self):
        """Receive messages from WebSocket."""
        try:
            while self._connected and self._ws:
                try:
                    message = await asyncio.wait_for(
                        self._ws.recv(),
                        timeout=60.0
                    )
                    await self._handle_message(message)
                except asyncio.TimeoutError:
                    # Send ping to keep connection alive
                    if self._ws:
                        await self._ws.ping()
        except asyncio.CancelledError:
            pass
        except ConnectionClosed:
            logger.warning("WebSocket connection closed by server")
            await self._handle_disconnect()
        except Exception as e:
            logger.error(f"Error in receive loop: {e}")
            await self._handle_disconnect()

    async def _send_loop(self):
        """Send messages from queue to WebSocket."""
        while self._connected and self._ws:
            if self._message_queue:
                message = self._message_queue.pop(0)
                try:
                    await self._ws.send(message.content)
                    logger.debug(f"Sent message: {message.content[:50]}...")
                except ConnectionClosed:
                    # Re-queue the message
                    if message.retry_count < 3:
                        message.retry_count += 1
                        self._message_queue.insert(0, message)
                    await self._handle_disconnect()
                    break
            else:
                await asyncio.sleep(0.1)

    async def _handle_message(self, raw_message: str):
        """Process received message."""
        try:
            message = json.loads(raw_message)
            if self.on_message:
                self.on_message(message)
        except json.JSONDecodeError:
            logger.warning(f"Invalid JSON received: {raw_message[:100]}")

    async def _handle_disconnect(self):
        """Handle disconnection and attempt reconnection."""
        self._connected = False

        if self.on_disconnect:
            self.on_disconnect()

        if self._should_reconnect:
            await self._attempt_reconnect()

    async def _attempt_reconnect(self):
        """Attempt to reconnect with exponential backoff."""
        attempts = 0
        delay = self.reconnect_delay

        while self._should_reconnect and attempts < self.max_reconnect_attempts:
            logger.info(f"Reconnection attempt {attempts + 1}/{self.max_reconnect_attempts}")
            try:
                await asyncio.sleep(delay)
                await self.connect()
                logger.info("Reconnection successful")
                return
            except Exception as e:
                logger.warning(f"Reconnection failed: {e}")
                attempts += 1
                delay = min(delay * 1.5, 30)  # Max 30 second delay

        logger.error("Max reconnection attempts reached")

    async def send_message(self, content: str):
        """Queue a chat message to be sent."""
        payload = {
            "type": "chat",
            "content": content
        }
        message = QueuedMessage(content=json.dumps(payload))
        self._message_queue.append(message)

        # Limit queue size
        while len(self._message_queue) > self.max_queue_size:
            self._message_queue.pop(0)

    async def send_json(self, data: dict):
        """Queue a JSON message to be sent."""
        message = QueuedMessage(content=json.dumps(data))
        self._message_queue.append(message)

        while len(self._message_queue) > self.max_queue_size:
            self._message_queue.pop(0)

    def clear_queue(self):
        """Clear the message queue."""
        self._message_queue.clear()

    async def ping(self):
        """Send ping to server."""
        if self._ws and self._connected:
            await self._ws.ping()

    def _build_ws_url(self) -> str:
        """Build websocket URL with token and session_id query parameters."""
        parsed = urlparse(self.url)
        query = dict(parse_qsl(parsed.query, keep_blank_values=True))

        if self.auth_token and "token" not in query:
            query["token"] = self.auth_token
        if self.session_id and "session_id" not in query:
            query["session_id"] = self.session_id

        new_query = urlencode(query)
        return urlunparse((
            parsed.scheme,
            parsed.netloc,
            parsed.path,
            parsed.params,
            new_query,
            parsed.fragment,
        ))
