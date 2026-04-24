"""HTTP and WebSocket clients."""

import httpx
import asyncio
import json
import uuid
from urllib.parse import quote


class HTTPClient:
    """HTTP client for API calls."""

    def __init__(self, server_url: str, username: str, password: str):
        self.server_url = server_url.rstrip('/')
        self.username = username
        self.password = password
        self.access_token = None
        self.client = httpx.Client(timeout=60, trust_env=False)

    def login(self) -> dict:
        """Login and get access token."""
        try:
            # Register if not exists
            self.client.post(f'{self.server_url}/auth/register', json={
                'username': self.username,
                'password': self.password
            })
        except:
            pass

        # Login - use form data for OAuth2PasswordRequestForm
        resp = self.client.post(
            f'{self.server_url}/auth/login',
            data={
                'username': self.username,
                'password': self.password
            }
        )
        resp.raise_for_status()
        data = resp.json()
        self.access_token = data.get('access_token')
        if not self.access_token:
            raise RuntimeError('登录成功但未返回 access_token')
        return data

    def api_get(self, path: str) -> dict:
        """GET request with auth."""
        resp = self.client.get(
            f'{self.server_url}{path}',
            headers={'Authorization': f'Bearer {self.access_token}'}
        )
        return resp.json()

    def api_post(self, path: str, json_data: dict) -> dict:
        """POST request with auth."""
        resp = self.client.post(
            f'{self.server_url}{path}',
            json=json_data,
            headers={'Authorization': f'Bearer {self.access_token}'}
        )
        return resp.json()

    def close(self):
        """Close client."""
        self.client.close()


class WSClient:
    """WebSocket client for real-time chat."""

    def __init__(self, url: str, token: str, on_message=None, session_id: str = None):
        self.url = url.replace('http://', 'ws://').replace('https://', 'wss://').rstrip('/') + '/ws/chat'
        self.token = token
        self.on_message = on_message
        self.session_id = session_id or f'linux-{uuid.uuid4().hex[:8]}'
        self.connected = False
        self.websocket = None

    def _build_url(self) -> str:
        return f"{self.url}?token={quote(self.token)}&session_id={quote(self.session_id)}"

    async def connect(self):
        """Connect to WebSocket."""
        import websockets

        try:
            async with websockets.connect(self._build_url(), ping_interval=30, ping_timeout=10) as websocket:
                self.connected = True
                self.websocket = websocket

                while True:
                    msg = await websocket.recv()
                    if self.on_message:
                        data = json.loads(msg)
                        self.on_message(data)
        except Exception as e:
            print(f'WebSocket error: {e}')
            self.connected = False
            self.websocket = None

    async def disconnect(self):
        """Disconnect from WebSocket."""
        self.connected = False
        if self.websocket:
            await self.websocket.close()
            self.websocket = None

    async def send(self, message: str, images: list = None) -> bool:
        """Send chat message with optional images."""
        if not self.connected or not self.websocket:
            return False
        payload = {'type': 'chat', 'content': message}
        if images:
            payload['images'] = images
        await self.websocket.send(json.dumps(payload))
        return True

    async def send_confirm(self, command: str, confirmed: bool) -> bool:
        """Send command confirmation response."""
        if not self.connected or not self.websocket:
            return False
        await self.websocket.send(json.dumps({
            'type': 'confirm',
            'command': command,
            'confirmed': confirmed
        }))
        return True
