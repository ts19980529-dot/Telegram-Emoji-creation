"""Minimal Bot API client: paced calls, ``retry_after`` back-off, no token in errors.

Methods: https://core.telegram.org/bots/api (checked 2026-11-29).
"""

from __future__ import annotations

import time
from collections.abc import Callable

import httpx

API_ROOT = "https://api.telegram.org"
MAX_RETRIES = 5
MIN_INTERVAL = 1.0  # seconds between calls; sticker methods are rate limited per bot


def _default_sleep(seconds: float) -> None:  # replaced in tests
    time.sleep(seconds)


class TelegramError(Exception):
    def __init__(self, code: int, description: str):
        super().__init__(f"{code}: {description}")
        self.code = code
        self.description = description


class BotApi:
    def __init__(
        self,
        token: str,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] | None = None,
        clock: Callable[[], float] = time.monotonic,
        min_interval: float = MIN_INTERVAL,
    ):
        self._base = f"{API_ROOT}/bot{token}/"
        self._client = client or httpx.Client(timeout=60)
        self._sleep = sleep
        self._clock = clock
        self._min_interval = min_interval
        self._last: float | None = None

    def _pause(self, seconds: float) -> None:
        (self._sleep or _default_sleep)(seconds)

    def _pace(self) -> None:
        if self._last is not None:
            wait = self._min_interval - (self._clock() - self._last)
            if wait > 0:
                self._pause(wait)
        self._last = self._clock()

    def call(self, method: str, data: dict | None = None, files: dict | None = None):
        for attempt in range(MAX_RETRIES + 1):
            self._pace()
            failure = None
            try:
                resp = self._client.post(self._base + method, data=data or {}, files=files)
                body = resp.json()
            except (httpx.HTTPError, ValueError) as exc:
                failure = type(exc).__name__
            if failure:
                # Raised outside the except block so the httpx error, whose message holds
                # the URL and therefore the token, is not chained as __context__.
                if attempt == MAX_RETRIES:
                    raise TelegramError(0, f"{method}: {failure}")
                self._pause(2**attempt)
                continue
            if body.get("ok"):
                return body["result"]
            err = TelegramError(
                body.get("error_code", resp.status_code), body.get("description", "")
            )
            retry_after = (body.get("parameters") or {}).get("retry_after")
            if attempt == MAX_RETRIES or not (retry_after or err.code >= 500):
                raise err
            self._pause(retry_after if retry_after else 2**attempt)
        raise AssertionError("unreachable")  # pragma: no cover
