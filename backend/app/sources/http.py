"""수집용 HTTP 클라이언트: 요청 간격 제한 + 재시도."""

import logging
import time
from typing import Any

import httpx

from app.core.config import Settings

log = logging.getLogger(__name__)


class PoliteClient:
    def __init__(self, settings: Settings) -> None:
        self._interval = settings.http_request_interval_seconds
        self._retries = settings.http_max_retries
        self._last_request = 0.0
        self._client = httpx.Client(
            timeout=settings.http_timeout_seconds,
            headers={"User-Agent": settings.http_user_agent},
            follow_redirects=True,
        )

    def request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        last_exc: Exception | None = None
        for attempt in range(1, self._retries + 1):
            wait = self._interval - (time.monotonic() - self._last_request)
            if wait > 0:
                time.sleep(wait)
            try:
                self._last_request = time.monotonic()
                resp = self._client.request(method, url, **kwargs)
                if resp.status_code >= 500:
                    raise httpx.HTTPStatusError(f"server error {resp.status_code}", request=resp.request,
                                                response=resp)
                resp.raise_for_status()
                return resp
            except (httpx.TransportError, httpx.HTTPStatusError) as exc:
                last_exc = exc
                log.warning("요청 실패 (%s/%s) %s %s: %s", attempt, self._retries, method, url, exc)
                time.sleep(min(2**attempt, 10))
        assert last_exc is not None
        raise last_exc

    def get(self, url: str, **kwargs: Any) -> httpx.Response:
        return self.request("GET", url, **kwargs)

    def post(self, url: str, **kwargs: Any) -> httpx.Response:
        return self.request("POST", url, **kwargs)

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "PoliteClient":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
