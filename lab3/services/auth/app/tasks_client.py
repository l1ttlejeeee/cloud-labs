"""Синхронний HTTP-клієнт до сервісу задач (внутрішні ендпоінти)."""
from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request

from .config import Settings

log = logging.getLogger("cloudtasks.auth")


class TasksUnavailable(Exception):
    """Сервіс задач не відповів або повернув помилку."""


class TasksClient:
    def __init__(self, settings: Settings):
        self.base = settings.tasks_url
        self.token = settings.internal_token
        self.timeout = settings.tasks_timeout

    def get(self, path: str) -> dict:
        req = urllib.request.Request(self.base + path, headers={"X-Internal-Token": self.token,
                                                                "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read())
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            log.warning("tasks service call %s failed: %s", path, exc)
            raise TasksUnavailable(str(exc)) from exc
