"""Ограничение частоты (ADR-0005, пункт 1.15): счётчики общие для всех процессов — в базе данных.

Один ключ — одна строка: начало окна и число попаданий. Строка блокируется на время проверки
(PostgreSQL: SELECT ... FOR UPDATE), поэтому два процесса не пройдут лимит одновременно.
Окно — фиксированное, начинается с первого попадания после истечения предыдущего.
"""

import ipaddress
import os
import socket
import time
from collections import defaultdict, deque
from datetime import datetime, timezone

from fastapi import Request
from sqlalchemy import DateTime, Integer, String
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base, SessionLocal, engine

WINDOW_SECONDS = 3600


class RateLimit(Base):
    __tablename__ = "rate_limits"
    key: Mapped[str] = mapped_column(String(160), primary_key=True)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    count: Mapped[int] = mapped_column(Integer, default=0)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


_hits: dict[str, deque[float]] = defaultdict(deque)  # память процесса: только для SQLite (разработка, тесты)


def _memory_allow(key: str, limit: int, window: int) -> bool:
    now = time.monotonic()
    q = _hits[key]
    while q and now - q[0] > window:
        q.popleft()
    if len(q) >= limit:
        return False
    q.append(now)
    return True


def _is_sqlite() -> bool:
    return engine.dialect.name == "sqlite"


def _allow_in_session(db, key: str, limit: int, window: int) -> bool:
    """Счётчик в переданной сессии запроса (без второго соединения). Коммит — сразу, как и в отдельной сессии."""
    now = datetime.now(timezone.utc)
    row = db.get(RateLimit, key, with_for_update=True)
    if row is None:
        row = RateLimit(key=key, window_start=now, count=0)
        db.add(row)
    elif (now - _aware(row.window_start)).total_seconds() >= window:
        row.window_start = now
        row.count = 0
    if row.count >= limit:
        db.commit()
        return False
    row.count += 1
    db.commit()
    return True


def _safe_key(key: str) -> str:
    """Аудит 27.11, L2: email в ключе лимита не хранится открытым текстом (таблица rate_limits на PostgreSQL)."""
    if "@" not in key:
        return key
    from .security import hash_token

    prefix = key.split(":", 1)[0]
    return f"{prefix}:h:{hash_token(key)[:32]}"


def purge_expired(older_than_seconds: int = 2 * 86_400) -> int:
    """Удаляет счётчики, окно которых давно закончилось (ежедневная задача)."""
    if _is_sqlite():
        return 0
    from datetime import timedelta

    db = SessionLocal()
    try:
        cut = datetime.now(timezone.utc) - timedelta(seconds=older_than_seconds)
        n = db.query(RateLimit).filter(RateLimit.window_start < cut).delete()
        db.commit()
        return n or 0
    finally:
        db.close()


def allow(key: str, limit: int, window: int = WINDOW_SECONDS, db=None) -> bool:
    """True — попадание засчитано; False — лимит исчерпан (счётчик не растёт).

    PostgreSQL: счётчик в таблице rate_limits — общий для всех процессов (ADR-0005).
    db — сессия запроса: счётчик ведётся в ней, второе соединение с базой не открывается (К-2 п.4, риск 1.16).
    При конфликте вставки сессия откатывается и счётчик ведётся отдельно (как раньше).
    SQLite: счётчик в памяти процесса (одна база на один процесс; общая запись по SQLite ломает транзакции запроса).
    """
    key = _safe_key(key)
    if _is_sqlite():
        return _memory_allow(key, limit, window)
    if db is not None:
        try:
            return _allow_in_session(db, key, limit, window)
        except IntegrityError:
            db.rollback()  # конфликт вставки нового ключа: дальше — отдельная сессия, как раньше
    for attempt in range(2):  # второй заход — если две вставки нового ключа столкнулись
        now = datetime.now(timezone.utc)
        db = SessionLocal()
        try:
            row = db.get(RateLimit, key, with_for_update=True)
            if row is None:
                row = RateLimit(key=key, window_start=now, count=0)
                db.add(row)
            elif (now - _aware(row.window_start)).total_seconds() >= window:
                row.window_start = now
                row.count = 0
            if row.count >= limit:
                db.commit()
                return False
            row.count += 1
            db.commit()
            return True
        except IntegrityError:
            db.rollback()
            if attempt == 1:
                raise
        finally:
            db.close()
    return False


def reset() -> None:
    """Для тестов: сбрасывает все счётчики."""
    _hits.clear()
    if _is_sqlite():
        return
    db = SessionLocal()
    try:
        db.query(RateLimit).delete()
        db.commit()
    finally:
        db.close()


_RESOLVE_TTL_S = 60.0
_resolved: dict[str, tuple[float, frozenset[str]]] = {}


def _resolve_host(name: str) -> frozenset[str]:
    """Адреса имени хоста (кэш 60 с). QA-SEC-1: в docker-compose прокси задан именем сервиса (caddy)."""
    now = time.monotonic()
    hit = _resolved.get(name)
    if hit and now - hit[0] < _RESOLVE_TTL_S:
        return hit[1]
    try:
        addrs = frozenset(str(ai[4][0]) for ai in socket.getaddrinfo(name, None))
    except OSError:
        addrs = frozenset()
    _resolved[name] = (now, addrs)
    return addrs


def _trusted_proxies() -> frozenset[str]:
    raw = os.environ.get("SATTI_TRUSTED_PROXIES", "")
    return frozenset(p.strip() for p in raw.split(",") if p.strip())


def _is_trusted(addr: str, trusted: frozenset[str]) -> bool:
    """Адрес — доверенный прокси: точное совпадение, подсеть (10.0.0.0/8) или имя хоста (caddy)."""
    if not trusted:
        return False
    if addr in trusted:
        return True
    try:
        ip = ipaddress.ip_address(addr)
    except ValueError:
        return False
    for entry in trusted:
        try:
            if ip in ipaddress.ip_network(entry, strict=False):
                return True
            continue
        except ValueError:
            pass
        if addr in _resolve_host(entry):
            return True
    return False


def client_ip(request: Request) -> str:
    """Адрес клиента для лимитов (AUD-14).

    За обратным прокси все запросы приходят с адреса прокси, и лимит стал бы общим для всех.
    Заголовки X-Forwarded-For / X-Real-IP учитываются только если непосредственный адрес — доверенный прокси
    (SATTI_TRUSTED_PROXIES). Иначе клиент мог бы подделать адрес и обойти лимит.
    """
    peer = request.client.host if request.client else "unknown"
    trusted = _trusted_proxies()
    if not _is_trusted(peer, trusted):
        return peer
    forwarded = [h.strip() for h in request.headers.get("x-forwarded-for", "").split(",") if h.strip()]
    for hop in reversed(forwarded):  # справа налево: первый адрес, который не наш прокси
        if not _is_trusted(hop, trusted):
            return hop
    real = request.headers.get("x-real-ip", "").strip()
    return real or peer
