"""Подписка, пробный период и хранение данных (ТЗ 2.1, разделы 8.2, 8.6, 9.1–9.3).

Состояние подписки хранит и проверяет только сервер. Отметки о пробном периоде — только хеши (3 года).
Проверка покупок через App Store и Google Play здесь не реализована: нужны аккаунты владельца (spec-2.1, 19.3, 19.10).
Блокировка включается флагом SATTI_BILLING_ENFORCED; без него приложение работает как в версии 2.0.
"""

from __future__ import annotations

import logging

import hashlib
import uuid
from datetime import datetime, timedelta, timezone
from .timeutil import utc_now

from sqlalchemy import DateTime, String, UniqueConstraint, delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, Session as DbSession, mapped_column

from .config import settings
from .db import Base
from .errors import ApiError
from . import reportcache
from .mailer import send_notice_email
from .models import (
    AIConversation,
    AIFeedback,
    AITurn,
    CommissionPreset,
    ExpenseEntry,
    ImportBatch,
    Order,
    OrderItem,
    Product,
    ProductCostVersion,
    ProductDraft,
    ReturnEvent,
    Shop,
    TaxRate,
    User,
)

TRIAL_DAYS = 14
RETENTION_DAYS = 90
ACCESS_STATES = {"trial", "active", "cancelled", "grace"}
NOTICE_DAYS = {"letter_0": 0, "letter_60": 60, "letter_83": 83}  # письма (9.3); удаление — на 90-й день


log = logging.getLogger("satti.billing")


def _now() -> datetime:
    return utc_now()


def _uid() -> str:
    return uuid.uuid4().hex


def _aware(dt: datetime | None) -> datetime | None:
    """SQLite отдаёт даты без часового пояса: считаем их UTC."""
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


class Subscription(Base):
    """Подписка магазина. Одна подписка — один магазин (ТЗ 2.1, раздел 1)."""

    __tablename__ = "subscriptions"
    shop_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    state: Mapped[str] = mapped_column(String(16))  # trial|active|cancelled|grace|on_hold|expired|revoked|refunded
    access_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    trial_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    store: Mapped[str] = mapped_column(String(16), default="none")  # apple | google | test | none
    lapsed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class BillingMark(Base):
    """Отметка защиты пробного периода: только хеш (аккаунт, телефон, магазин Kaspi). Хранится 3 года."""

    __tablename__ = "billing_marks"
    __table_args__ = (UniqueConstraint("kind", "key_hash", name="uq_billing_marks_kind_key"),)  # AUD-16
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uid)
    kind: Mapped[str] = mapped_column(String(16))  # user | device | shop
    key_hash: Mapped[str] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class RetentionEvent(Base):
    """Какие письма о хранении уже отправлены магазину (каждое — один раз за период без подписки)."""

    __tablename__ = "retention_events"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uid)
    shop_id: Mapped[str] = mapped_column(String(32), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # letter_0 | letter_60 | letter_83 | deleted
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


def _hash(kind: str, value: str) -> str:
    return hashlib.sha256(f"{settings.billing_pepper}|{kind}|{value}".encode("utf-8")).hexdigest()


def get_subscription(db: DbSession, shop_id: str) -> Subscription | None:
    return db.get(Subscription, shop_id)


def has_access(sub: Subscription | None, now: datetime) -> bool:
    if sub is None or sub.state not in ACCESS_STATES or sub.access_until is None:
        return False
    return now < _aware(sub.access_until)


def effective_state(sub: Subscription | None, now: datetime) -> str:
    """Состояние для экрана: none — подписки не было; expired — доступ закончился."""
    if sub is None:
        return "none"
    if has_access(sub, now):
        return sub.state
    if sub.state in ("trial_denied", "on_hold", "revoked", "pending"):
        return sub.state  # экрану важно отличать «ждём первую оплату» и «проблема со списанием» от «закончилась»
    return "expired"


def trial_eligible(db: DbSession, account_key: str | None, kaspi_key_id: str | None) -> bool:
    """Отметки защиты пробного периода (ТЗ 2.1, 8.2, решение владельца 20.11.2026).

    Телефон не используется: входа по телефону нет, а идентификатор устройства из заголовка клиент может подменить.
    Постоянный идентификатор телефона даст DeviceCheck (iOS) и Android ID — нужны нативные модули, задача 21.
    Отметка магазина появится при подключении Kaspi (задача 34): до этого магазин не проверяется.
    """
    checks = [("user", account_key), ("shop", kaspi_key_id)]
    # account_key — нормализованный email; хеш с секретом сервера (BillingMark.key_hash)
    for kind, value in checks:
        if not value:
            continue
        if db.scalar(select(BillingMark.id).where(BillingMark.kind == kind,
                                                  BillingMark.key_hash == _hash(kind, value))) is not None:
            return False
    return True


def kaspi_seller_id(db: DbSession, shop: Shop) -> str | None:
    """ID продавца Kaspi подключённого магазина: к нему привязан пробный период (решение владельца 23.11)."""
    from .models import KaspiConnection

    conn = db.get(KaspiConnection, shop.id)
    return conn.seller_id if conn is not None else None


def trial_decision(db: DbSession, shop: Shop, account_key: str | None, device) -> tuple[bool, str]:
    """Можно ли дать пробный период (К-21): только после подключения Kaspi; один на магазин Kaspi, на аккаунт
    и на телефон навсегда. device — device_trust.DeviceVerdict. Возвращает (можно, код причины)."""
    sub = get_subscription(db, shop.id)
    if sub is not None and sub.state != "trial_denied":  # отказ можно пересмотреть, когда придёт проверка телефона
        return False, "trial_used"
    seller = kaspi_seller_id(db, shop)
    if seller is None:
        return False, "kaspi_required"
    if not trial_eligible(db, account_key, seller):
        return False, "trial_used"
    if not device.available:
        return False, "device_unverified"
    if device.trial_used:
        return False, "trial_used_device"
    return True, "ok"


def mark_trial_used(db: DbSession, shop: Shop, account_key: str | None, platform: str | None,
                    device_token: str | None) -> None:
    """Отметки «пробный период был»: аккаунт, магазин Kaspi, телефон. Удаление аккаунта их не снимает.
    Вызывается только после решения «можно», поэтому отметок ещё нет; если параллельный запрос успел раньше,
    уникальное ограничение (AUD-16) даст IntegrityError при записи — второй пробный период не появится."""
    from . import device_trust

    for kind, value in (("user", account_key), ("shop", kaspi_seller_id(db, shop))):
        if value:
            db.add(BillingMark(kind=kind, key_hash=_hash(kind, value)))
    device_trust.mark_trial(db, platform, device_token)


TRIAL_REASON_TEXT = {
    "trial_used": "Пробный период уже использован для этого аккаунта или магазина Kaspi.",
    "trial_used_device": "Пробный период на этом телефоне уже был.",
    "kaspi_required": "Пробный период доступен после подключения магазина Kaspi.",
    "device_unverified": "Не удалось проверить телефон, поэтому пробный период недоступен. Подписка оформляется сразу.",
}


def start_trial(db: DbSession, shop: Shop, account_key: str | None, device,
                platform: str | None = None, device_token: str | None = None,
                now: datetime | None = None) -> Subscription:
    """Пробный период 14 дней без магазина приложений — только в тестовом режиме (SATTI_BILLING_TEST_MODE).
    В боевом режиме пробный период даёт App Store или Google Play (вводное предложение), см. store_billing."""
    now = now or _now()
    ok, reason = trial_decision(db, shop, account_key, device)
    if not ok:
        raise ApiError(409, reason if reason != "device_unverified" else "trial_unavailable", TRIAL_REASON_TEXT[reason])
    sub = Subscription(shop_id=shop.id, state="trial", access_until=now + timedelta(days=TRIAL_DAYS),
                       trial_started_at=now, store="test" if settings.billing_test_mode else "none")
    db.add(sub)
    mark_trial_used(db, shop, account_key, platform, device_token)
    try:
        db.commit()
    except IntegrityError:
        # AUD-16: два параллельных запроса прошли проверку; уникальные ограничения оставляют один пробный период
        db.rollback()
        raise ApiError(409, "trial_used", "Пробный период уже использован для этого аккаунта или магазина.")
    return sub


def activate_paid(db: DbSession, shop: Shop, until: datetime, store: str, now: datetime | None = None) -> Subscription:
    """Оплаченный период: доступ возвращается; письма и отсчёт хранения сбрасываются, если данные ещё не удалены."""
    sub = get_subscription(db, shop.id) or Subscription(shop_id=shop.id, state="active")
    sub.state = "active"
    sub.access_until = until
    sub.store = store
    sub.lapsed_at = None
    db.add(sub)
    if sub.deleted_at is None:
        db.execute(delete(RetentionEvent).where(RetentionEvent.shop_id == shop.id))
    db.commit()
    return sub


def guard(db: DbSession, shop: Shop, now: datetime | None = None) -> None:
    """Блокировка данных магазина (ТЗ 2.1, 9.1). Демо и выключенный флаг — без проверок."""
    if not settings.billing_enforced or shop.is_demo:
        return
    now = now or _now()
    if not has_access(get_subscription(db, shop.id), now) and special_until(db, shop, now) is None:
        raise ApiError(403, "subscription_required", "Подписка закончилась. Оформите подписку, чтобы продолжить работу.")


def special_until(db: DbSession, shop: Shop, now: datetime | None = None) -> datetime | None:
    """Доступ без подписки, выданный владельцем через админку (К-21): дата окончания или None."""
    from . import seller_access

    sa = seller_access.active_special(db, shop.id, now)
    return _aware(sa.ends_at) if sa is not None else None


def special_ended_at(db: DbSession, shop_id: str, now: datetime) -> datetime | None:
    """Когда закончился последний доступ без подписки от владельца (или его досрочная отмена)."""
    from . import seller_access

    row = seller_access.for_shop(db, shop_id)
    if row is None:
        return None
    ends = []
    for sa in db.scalars(select(seller_access.SpecialAccess).where(seller_access.SpecialAccess.number == row.number)).all():
        end = _aware(sa.cancelled_at) if sa.cancelled_at is not None else _aware(sa.ends_at)
        end = min(end, _aware(sa.ends_at))
        if end <= now:
            ends.append(end)
    return max(ends) if ends else None


def reset_retention(db: DbSession, shop_id: str) -> None:
    """К-30, D3: доступ открыт заново (особые условия) — отсчёт 90 дней и письма начинаются с нуля."""
    sub = get_subscription(db, shop_id)
    if sub is not None:
        sub.lapsed_at = None
    db.execute(delete(RetentionEvent).where(RetentionEvent.shop_id == shop_id))


def mark_lapsed(db: DbSession, now: datetime | None = None) -> int:
    """Фиксирует момент окончания доступа: от него считаются 90 дней хранения.
    К-30, D3: если после подписки был доступ без подписки от владельца — отсчёт от его окончания."""
    now = now or _now()
    count = 0
    for sub in db.scalars(select(Subscription).where(Subscription.lapsed_at.is_(None),
                                                     Subscription.deleted_at.is_(None))).all():
        if not has_access(sub, now):
            shop = db.get(Shop, sub.shop_id)
            if shop is not None and special_until(db, shop, now) is not None:
                continue  # доступ открыт владельцем — хранение не начинается
            lapsed = _aware(sub.access_until) or now
            special_end = special_ended_at(db, sub.shop_id, now)
            sub.lapsed_at = max(lapsed, special_end) if special_end else lapsed
            count += 1
    db.commit()
    return count


def wipe_shop_content(db: DbSession, shop_id: str) -> None:
    """Удаляет все данные магазина (заказы, товары, затраты, налог, импорт, ИИ). Сам магазин и подписка не трогаются.
    Общая реализация: удаление на 90-й день (ТЗ 2.1, 9.3) и сброс демо-магазина (AUD-26)."""
    db.execute(delete(ReturnEvent).where(ReturnEvent.shop_id == shop_id))
    db.execute(delete(OrderItem).where(OrderItem.shop_id == shop_id))
    db.execute(delete(Order).where(Order.shop_id == shop_id))
    db.execute(delete(ProductCostVersion).where(ProductCostVersion.shop_id == shop_id))
    db.execute(delete(Product).where(Product.shop_id == shop_id))
    db.execute(delete(CommissionPreset).where(CommissionPreset.shop_id == shop_id))
    db.execute(delete(ExpenseEntry).where(ExpenseEntry.shop_id == shop_id))
    db.execute(delete(TaxRate).where(TaxRate.shop_id == shop_id))
    db.execute(delete(ImportBatch).where(ImportBatch.shop_id == shop_id))
    db.execute(delete(AITurn).where(AITurn.shop_id == shop_id))
    db.execute(delete(AIConversation).where(AIConversation.shop_id == shop_id))
    db.execute(delete(AIFeedback).where(AIFeedback.shop_id == shop_id))
    db.execute(delete(ProductDraft).where(ProductDraft.shop_id == shop_id))


def delete_shop_data(db: DbSession, shop_id: str) -> None:
    """Удаление данных магазина на 90-й день (ТЗ 2.1, 9.3). Аккаунт и подписка остаются."""
    wipe_shop_content(db, shop_id)
    sub = get_subscription(db, shop_id)
    if sub is not None:
        sub.deleted_at = _now()
    db.commit()
    reportcache.invalidate(shop_id)  # AUD-12: отчёты удалённого магазина больше не отдаём из кэша


def _letter_text(kind: str, lapsed_at: datetime) -> tuple[str, str]:
    delete_on = (_aware(lapsed_at) + timedelta(days=RETENTION_DAYS)).date()
    if kind == "letter_0":
        return ("Подписка закончилась — данные сохранены",
                f"Ваши данные магазина сохранены до {delete_on:%d.%m.%Y}. Оформите подписку, чтобы продолжить работу.")
    if kind == "letter_60":
        return ("Через 30 дней данные магазина будут удалены",
                "Оформите подписку, чтобы сохранить данные магазина.")
    if kind == "letter_83":
        return ("Через 7 дней данные магазина будут удалены",
                "Оформите подписку до удаления, чтобы сохранить данные магазина.")
    return ("Данные магазина удалены",
            "Срок хранения данных без подписки закончился. Аккаунт сохранён: можно оформить подписку заново.")


def _owner_email(db: DbSession, shop: Shop) -> str | None:
    if shop.owner_user_id is None:
        return None
    user = db.get(User, shop.owner_user_id)
    return user.email if user else None


def run_retention(db: DbSession, now: datetime | None = None) -> list[tuple[str, str]]:
    """Ежедневная задача (ТЗ 2.1, 9.3): письма на 0, 60, 83 день и удаление на 90-й. Возвращает сделанное."""
    now = now or _now()
    mark_lapsed(db, now)
    done: list[tuple[str, str]] = []
    subs = db.scalars(select(Subscription).where(Subscription.lapsed_at.is_not(None),
                                                 Subscription.deleted_at.is_(None))).all()
    for sub in subs:
        if has_access(sub, now):
            continue
        shop = db.get(Shop, sub.shop_id)
        if shop is None or shop.is_demo or special_until(db, shop, now) is not None:
            continue  # особые условия владельца: данные не удаляются, письма не идут
        owner = db.get(User, shop.owner_user_id)
        if owner is not None and owner.deactivated_at is not None:
            continue  # К-21: при деактивации письма не идут; удаление — через 30 дней по правилу деактивации
        days = (now - _aware(sub.lapsed_at)).days
        sent = set(db.scalars(select(RetentionEvent.kind).where(RetentionEvent.shop_id == shop.id)).all())
        for kind, threshold in NOTICE_DAYS.items():
            if days >= threshold and kind not in sent:
                if _notify(db, shop, sub, kind, now):
                    done.append((shop.id, kind))
        if days >= RETENTION_DAYS and "deleted" not in sent:
            delete_shop_data(db, shop.id)
            _notify(db, shop, sub, "deleted", now)
            done.append((shop.id, "deleted"))
    return done


def _notify(db: DbSession, shop: Shop, sub: Subscription, kind: str, now: datetime) -> bool:
    email = _owner_email(db, shop)
    if email:
        subject, text = _letter_text(kind, sub.lapsed_at)
        try:
            send_notice_email(email, subject, text)
        except Exception as exc:  # noqa: BLE001 — QA-API-21: сбой почты одного магазина не останавливает проход
            log.warning("retention mail failed: %s", type(exc).__name__)
            if kind != "deleted":
                return False  # предупреждение не записано — письмо повторится в следующий проход
    db.add(RetentionEvent(shop_id=shop.id, kind=kind, created_at=now))
    db.commit()
    return True


def subscription_view(db: DbSession, shop: Shop, now: datetime | None = None) -> dict:
    now = now or _now()
    sub = get_subscription(db, shop.id)
    granted = special_until(db, shop, now)
    if granted is not None and not has_access(sub, now):
        # «Доступ открыт до <дата>» — особые условия владельца; по окончании — обычная подписка
        return {"state": "granted", "access_until": granted.isoformat(), "store": "owner",
                "price_text": settings.subscription_price_text, "trial_days": TRIAL_DAYS, "data_delete_on": None}
    return {
        "state": effective_state(sub, now),
        "access_until": _aware(sub.access_until).isoformat() if sub and sub.access_until else None,
        "store": sub.store if sub else "none",
        "price_text": settings.subscription_price_text,
        "trial_days": TRIAL_DAYS,
        "data_delete_on": ((_aware(sub.lapsed_at) + timedelta(days=RETENTION_DAYS)).date().isoformat()
                           if sub and sub.lapsed_at else None),
    }


__all__ = ["guard", "start_trial", "activate_paid", "run_retention", "mark_lapsed", "subscription_view",
           "effective_state", "trial_eligible", "has_access"]
