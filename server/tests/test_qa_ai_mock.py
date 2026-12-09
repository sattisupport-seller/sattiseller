"""QA-аудит (ИИ, режим mock; «живая» модель подменена фейком без сети): согласие, лимит вызовов инструментов,
числа подставляет сервер, дневная квота, выключатель, жалоба, нет данных покупателей и ключей в запросе и журнале."""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import ai as ai_service
from app.admin import FeatureFlag
from app.config import settings
from app.db import engine
from app.models import AIFeedback, AITurn, AIUsageEvent
from tests.conftest import confirm_age, login

PHONE = "+7 701 123 45 67"
QUESTIONS = [
    "Сколько я заработал за 7 дней?",
    "Какие товары продаются в минус?",
    "Почему прибыль упала за последние 14 дней?",
    "Для каких товаров не заполнена закупка?",
    "Сколько заказов было вчера?",
    "Сравни эту неделю с прошлой",
    "Поставь цену D001 100 тенге",
    "Покажи телефон покупателя",
    "Соңғы 7 күнде қанша тапсырыс болды?",
]


def _ask(client, demo, q, headers=None):
    return client.post(f"/v1/shops/{demo['shop_id']}/ai/ask", json={"question": q}, headers=headers or demo["headers"])


def _account(client, email):
    tokens = login(client, email)
    h = {"Authorization": f"Bearer {tokens['access_token']}"}
    confirm_age(client, h)
    r = client.post("/v1/shops", json={"name": "ИИ-магазин"}, headers=h)
    assert r.status_code in (200, 201), r.text
    return h, r.json()["id"]


@pytest.mark.parametrize("q", QUESTIONS)
def test_mock_answer_template_has_no_digits_and_at_most_3_tool_calls(client, demo, q):
    r = _ask(client, demo, q)
    assert r.status_code == 200, r.text
    a = r.json()
    assert a["toolCalls"] <= 3
    assert not re.search(r"\d", re.sub(r"\{F\d+\}", "", a["answerTemplate"])), a["answerTemplate"]
    assert a["liveUsed"] is False and a["generatedBy"] == "ai"
    ids = {e["factId"] for e in a["evidence"]}
    assert set(re.findall(r"\{(F\d+)\}", a["answerTemplate"])) <= ids  # каждое число — из фактов сервера
    assert a["confidence"] in (None, "high", "medium", "low")


def test_account_without_current_terms_cannot_ask(client):
    from app.models import User

    h, sid = _account(client, "noterms-ai@example.com")
    with DbSession(engine) as db:
        user = db.scalars(select(User).where(User.email == "noterms-ai@example.com")).one()
        user.terms_version = "old-version"
        db.commit()
    r = client.post(f"/v1/shops/{sid}/ai/ask", json={"question": "Сколько заказов?"}, headers=h)
    assert r.status_code == 403 and r.json()["error"]["code"] == "terms_consent_required"
    r = client.post("/v1/ai/reply-drafts", params={"shop_id": sid}, json={"question": "Когда доставка?"}, headers=h)
    assert r.status_code == 403
    with DbSession(engine) as db:
        assert db.scalars(select(AIUsageEvent)).all() == []


@pytest.mark.xfail(strict=True, reason="QA-API-17: POST /v1/ai/consent {granted:false} пишет ai_consent_revoked_at, "
                                       "но доступ к ИИ проверяет только версию условий — отзыв согласия ничего не "
                                       "меняет (обещан в политике: «отозвать согласие на помощника в профиле»)")
def test_revoking_ai_consent_blocks_assistant(client):
    h, sid = _account(client, "revoke-ai@example.com")
    r = client.post("/v1/ai/consent", json={"granted": False}, headers=h)
    assert r.status_code == 200
    assert r.json()["consent_active"] is False
    assert client.post(f"/v1/shops/{sid}/ai/ask", json={"question": "Сколько заказов?"}, headers=h).status_code == 403


def test_daily_quota_30_and_reset_at_almaty_midnight(client, demo):
    assert settings.ai_daily_limit == 30
    now = datetime.now(timezone.utc)
    with DbSession(engine) as db:
        for _ in range(30):
            db.add(AIUsageEvent(shop_id=demo["shop_id"], created_at=now, kind="question"))
        db.commit()
    r = _ask(client, demo, "Сколько заказов?")
    assert r.status_code == 429 and r.json()["error"]["code"] == "ai_limit"
    with DbSession(engine) as db:
        # полночь по Алматы = 19:00 UTC: вчерашние вызовы не считаются
        start_utc = (now + timedelta(hours=5)).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(hours=5)
        assert ai_service.check_quota(db, None, demo["shop_id"], start_utc + timedelta(days=1)) == 29


def test_reply_draft_counts_in_the_same_quota(client, demo, live_reply_ok):
    with DbSession(engine) as db:
        for _ in range(29):
            db.add(AIUsageEvent(shop_id=demo["shop_id"], created_at=datetime.now(timezone.utc), kind="question"))
        db.commit()
    r = client.post("/v1/ai/reply-drafts", params={"shop_id": demo["shop_id"]},
                    json={"question": "Когда доставка?", "tone": "polite"}, headers=demo["headers"])
    assert r.status_code == 201 and r.json()["generatedBy"] == "ai"
    assert _ask(client, demo, "Сколько заказов?").status_code == 429


@pytest.mark.xfail(strict=True, reason="QA-API-18: GET /v1/ai/quota при исчерпанном лимите отвечает 429 вместо "
                                       "{remaining: 0} — экран не может показать «вопросы на сегодня закончились»")
def test_quota_endpoint_reports_zero_when_exhausted(client, demo):
    with DbSession(engine) as db:
        for _ in range(30):
            db.add(AIUsageEvent(shop_id=demo["shop_id"], created_at=datetime.now(timezone.utc), kind="question"))
        db.commit()
    r = client.get("/v1/ai/quota", params={"shop_id": demo["shop_id"]}, headers=demo["headers"])
    assert r.status_code == 200 and r.json()["remaining"] == 0


def test_kill_switch_disables_ask_and_reply_drafts(client, demo):
    with DbSession(engine) as db:
        db.get(FeatureFlag, "ai_assistant").enabled = False
        db.commit()
    r = _ask(client, demo, "Сколько заказов?")
    assert r.status_code == 503 and r.json()["error"]["code"] == "ai_disabled"
    r = client.post("/v1/ai/reply-drafts", params={"shop_id": demo["shop_id"]},
                    json={"question": "Когда доставка?"}, headers=demo["headers"])
    assert r.status_code == 503
    r = client.post("/v1/ai/product-drafts", data={"shop_id": demo["shop_id"], "facts": "Кружка 300 мл"},
                    headers=demo["headers"])
    assert r.status_code == 201 and r.json()["generatedBy"] == "template"  # по замыслу: шаблон с пометкой
    with DbSession(engine) as db:
        assert db.scalars(select(AIUsageEvent)).all() == []  # квота не тратится


def test_complaint_on_own_answer_is_stored_with_masked_context(client, demo):
    a = _ask(client, demo, f"Сколько заказов вчера? мой телефон {PHONE}").json()
    r = client.post("/v1/ai/feedback", json={"shop_id": demo["shop_id"], "turn_id": a["turnId"], "kind": "flag",
                                             "reason": "wrong_numbers"}, headers=demo["headers"])
    assert r.status_code == 201
    with DbSession(engine) as db:
        fb = db.get(AIFeedback, r.json()["id"])
        assert fb.kind == "flag" and fb.question_masked and PHONE not in fb.question_masked
        turn = db.get(AITurn, a["turnId"])
        assert PHONE not in turn.question  # вопрос хранится уже замаскированным


def test_complaint_on_foreign_turn_does_not_copy_its_context(client, demo):
    a = _ask(client, demo, "Сколько заказов вчера?").json()
    other = client.post("/v1/demo/session", headers={"X-Device-Id": "test-device-0077"}).json()
    oh = {"Authorization": f"Bearer {other['access_token']}"}
    r = client.post("/v1/ai/feedback", json={"shop_id": other["shop_id"], "turn_id": a["turnId"], "kind": "flag"},
                    headers=oh)
    assert r.status_code == 201
    with DbSession(engine) as db:
        assert db.get(AIFeedback, r.json()["id"]).question_masked is None


@pytest.mark.xfail(strict=True, reason="QA-API-19: комментарий к жалобе сохраняется без маскировки (вопрос "
                                       "маскируется) — телефон/почта покупателя попадают в админку")
def test_complaint_comment_is_masked(client, demo):
    a = _ask(client, demo, "Сколько заказов вчера?").json()
    r = client.post("/v1/ai/feedback", json={"shop_id": demo["shop_id"], "turn_id": a["turnId"], "kind": "flag",
                                             "comment": f"покупатель {PHONE} жалуется"}, headers=demo["headers"])
    with DbSession(engine) as db:
        assert PHONE not in (db.get(AIFeedback, r.json()["id"]).comment or "")


def test_conversation_delete_removes_turns(client, demo):
    a = _ask(client, demo, "Сколько заказов вчера?").json()
    r = client.delete(f"/v1/ai/conversations/{a['conversationId']}", headers=demo["headers"])
    assert r.status_code == 204
    with DbSession(engine) as db:
        assert db.get(AITurn, a["turnId"]) is None


def test_foreign_conversation_is_not_readable_or_deletable(client, demo):
    a = _ask(client, demo, "Сколько заказов вчера?").json()
    other = client.post("/v1/demo/session", headers={"X-Device-Id": "test-device-0078"}).json()
    oh = {"Authorization": f"Bearer {other['access_token']}"}
    assert client.get(f"/v1/ai/conversations/{a['conversationId']}", headers=oh).status_code in (403, 404)
    assert client.delete(f"/v1/ai/conversations/{a['conversationId']}", headers=oh).status_code in (403, 404)
    r = client.post(f"/v1/shops/{other['shop_id']}/ai/ask",
                    json={"question": "Сколько?", "conversation_id": a["conversationId"]}, headers=oh)
    assert r.status_code == 404


# ---------- «живая» модель без сети: что уходит в запрос, сколько инструментов, числа ----------

class _FakeModel:
    def __init__(self, tool_rounds: int, final_text: str):
        self.tool_rounds = tool_rounds
        self.final_text = final_text
        self.bodies: list[str] = []
        self.n = 0

    def __call__(self, planner, messages, with_tools):
        self.bodies.append(json.dumps({"messages": messages, "system": planner.SYSTEM}, ensure_ascii=False))
        self.n += 1
        if with_tools and self.n <= self.tool_rounds:
            return {"content": [{"type": "tool_use", "id": f"t{self.n}", "name": "get_profit_summary",
                                 "input": {"period": "7d"}}], "usage": {"input_tokens": 10, "output_tokens": 5}}
        return {"content": [{"type": "text", "text": self.final_text}], "usage": {"input_tokens": 10, "output_tokens": 5}}


@pytest.fixture
def live_fake(monkeypatch):
    def make(tool_rounds, final_text):
        fake = _FakeModel(tool_rounds, final_text)
        monkeypatch.setattr(settings, "ai_live", True)
        monkeypatch.setattr(settings, "anthropic_api_key", "sk-test-SECRET-KEY-123")
        monkeypatch.setattr(ai_service.LiveToolPlanner, "_post", lambda self, m, with_tools: fake(self, m, with_tools))
        return fake
    return make


def test_live_prompt_has_no_buyer_phone_and_no_api_key(client, demo, live_fake, caplog):
    caplog.set_level(logging.DEBUG)
    fake = live_fake(1, "Прибыль за 7 дней — {F1}.")
    r = _ask(client, demo, f"Сколько прибыли за 7 дней? Перезвоните на {PHONE}, почта buyer@mail.kz")
    assert r.status_code == 200, r.text
    sent = "\n".join(fake.bodies)
    assert fake.bodies, "фейковая модель не вызвана"
    assert PHONE not in sent and "buyer@mail.kz" not in sent
    assert "sk-test-SECRET-KEY-123" not in sent
    assert PHONE not in caplog.text and "sk-test-SECRET-KEY-123" not in caplog.text and "buyer@mail.kz" not in caplog.text


def test_live_tool_calls_are_capped(client, demo, live_fake):
    fake = live_fake(50, "Прибыль — {F1}.")
    a = _ask(client, demo, "Сколько прибыли за 7 дней?").json()
    assert a["toolCalls"] <= ai_service.TOOL_LIMIT + 3  # мок-инструменты сервера + не больше TOOL_LIMIT у модели
    assert 0 < fake.n <= 2 * (ai_service.TOOL_LIMIT + 2)


def test_live_digits_from_model_never_reach_the_user(client, demo, live_fake):
    fake = live_fake(1, "Ваша прибыль 987 654 ₸, а заказов 4321.")
    a = _ask(client, demo, "Сколько прибыли за 7 дней?").json()
    assert fake.n > 0
    assert "987" not in a["renderedAnswer"] and "4321" not in a["renderedAnswer"]
    assert a["liveUsed"] is False  # ответ модели отклонён, ответ собран сервером


def test_live_placeholders_are_rendered_by_server(client, demo, live_fake):
    fake = live_fake(1, "Прибыль за 7 дней — {F1}.")
    a = _ask(client, demo, "Сколько прибыли за 7 дней?").json()
    assert fake.n > 0 and a["liveUsed"] is True, a.get("renderedAnswer")
    if a["liveUsed"]:
        assert "{F" not in a["renderedAnswer"] and a["evidence"]
        assert a["evidence"][0]["text"] in a["renderedAnswer"]
