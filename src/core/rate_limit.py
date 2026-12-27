import os
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException

MAX_ATTEMPTS = int(os.getenv("LOGIN_MAX_ATTEMPTS", "5"))
BLOCK_TIME_MINUTES = int(os.getenv("LOGIN_BLOCK_MINUTES", "15"))
MAX_TRACKED_IPS = 10_000

login_attempts: dict[str, list[datetime]] = defaultdict(list)


def _now() -> datetime:
    """Naive UTC — совместимо с datetime.utcnow в моделях."""
    return datetime.now(tz=timezone.utc).replace(tzinfo=None)


def _gc_if_needed(now: datetime) -> None:
    if len(login_attempts) <= MAX_TRACKED_IPS:
        return
    cutoff = now - timedelta(minutes=BLOCK_TIME_MINUTES)
    for ip in list(login_attempts.keys()):
        fresh = [t for t in login_attempts[ip] if t >= cutoff]
        if fresh:
            login_attempts[ip] = fresh
        else:
            login_attempts.pop(ip, None)


def check_login_rate_limit(client_ip: str) -> None:
    now = _now()
    attempts = [t for t in login_attempts.get(client_ip, []) if now - t < timedelta(minutes=BLOCK_TIME_MINUTES)]
    login_attempts[client_ip] = attempts
    if len(attempts) >= MAX_ATTEMPTS:
        raise HTTPException(
            status_code=429,
            detail=f"Слишком много попыток входа. Попробуйте через {BLOCK_TIME_MINUTES} минут.",
        )


def register_failed_login(client_ip: str) -> None:
    now = _now()
    attempts = [t for t in login_attempts.get(client_ip, []) if now - t < timedelta(minutes=BLOCK_TIME_MINUTES)]
    attempts.append(now)
    login_attempts[client_ip] = attempts
    _gc_if_needed(now)


def reset_login_attempts(client_ip: str) -> None:
    login_attempts.pop(client_ip, None)