"""HTTP client with JWT token management and retry mechanism."""

import requests
import jwt
import time
from typing import Optional, Dict, Any
import threading


class HTTPClient:
    """HTTP client with automatic JWT token management."""

    def __init__(self, base_url: str, api_key: str = ""):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.session = requests.Session()
        self.access_token: Optional[str] = None
        self.refresh_token: Optional[str] = None
        self.token_expires_at: float = 0
        self._lock = threading.Lock()

        # Configure session defaults
        self.session.headers.update({
            "User-Agent": "MinimaxChatBot/1.0"
        })
        if api_key:
            self.session.headers["X-API-Key"] = api_key

    def set_tokens(self, access_token: str, refresh_token: str = None):
        """Set authentication tokens."""
        with self._lock:
            self.access_token = access_token
            self.refresh_token = refresh_token or access_token
            # Decode JWT to get expiration
            try:
                payload = jwt.decode(access_token, options={"verify_signature": False})
                exp = payload.get("exp", 0)
                self.token_expires_at = exp - 60  # Refresh 1 minute early
            except:
                self.token_expires_at = time.time() + 3600  # Default 1 hour

        self.session.headers["Authorization"] = f"Bearer {access_token}"

    def is_token_valid(self) -> bool:
        """Check if current token is valid."""
        if not self.access_token:
            return False
        return time.time() < self.token_expires_at

    def _ensure_token(self):
        """Ensure we have a token header set when token exists."""
        if self.access_token and "Authorization" not in self.session.headers:
            self.session.headers["Authorization"] = f"Bearer {self.access_token}"

    @classmethod
    def _retry_with_backoff(cls, func, max_retries: int = 3, initial_delay: float = 1.0):
        """Execute function with exponential backoff retry."""
        delay = initial_delay
        last_exception = None

        for attempt in range(max_retries):
            try:
                return func()
            except Exception as e:
                last_exception = e
                if attempt < max_retries - 1:
                    time.sleep(delay)
                    delay *= 2
                else:
                    raise last_exception

    def get(self, path: str, **kwargs) -> requests.Response:
        """Make GET request with retry."""
        self._ensure_token()
        url = f"{self.base_url}{path}"

        def _request():
            return self.session.get(url, **kwargs)

        return self._retry_with_backoff(_request)

    def post(self, path: str, **kwargs) -> requests.Response:
        """Make POST request with retry."""
        self._ensure_token()
        url = f"{self.base_url}{path}"

        def _request():
            return self.session.post(url, **kwargs)

        return self._retry_with_backoff(_request)

    def put(self, path: str, **kwargs) -> requests.Response:
        """Make PUT request with retry."""
        self._ensure_token()
        url = f"{self.base_url}{path}"

        def _request():
            return self.session.put(url, **kwargs)

        return self._retry_with_backoff(_request)

    def delete(self, path: str, **kwargs) -> requests.Response:
        """Make DELETE request with retry."""
        self._ensure_token()
        url = f"{self.base_url}{path}"

        def _request():
            return self.session.delete(url, **kwargs)

        return self._retry_with_backoff(_request)

    def login(self, username: str, password: str) -> Dict[str, Any]:
        """Authenticate and get tokens."""
        response = self.session.post(
            f"{self.base_url}/auth/login",
            data={"username": username, "password": password},
            headers={"Content-Type": "application/x-www-form-urlencoded"}
        )
        response.raise_for_status()
        data = response.json()
        self.set_tokens(data.get("access_token", ""), data.get("refresh_token"))
        return data

    def register(self, username: str, password: str, email: str = "") -> Dict[str, Any]:
        """Register a new user."""
        response = self.session.post(
            f"{self.base_url}/auth/register",
            json={"username": username, "password": password, "email": email}
        )
        response.raise_for_status()
        return response.json()

    def close(self):
        """Close the session."""
        self.session.close()
