"""Карточка товара через ИИ (К-14, решение владельца 22.11.2026, ADR 0011).

- Живая модель (та же, что у помощника) получает факты продавца и фото (если есть). Фото не сохраняются на сервере,
  но уходят в ИИ-сервис (согласие покупателя/продавца на это — в тексте согласия).
- Результат только на русском: 3 названия, описание, характеристики.
- Правила для модели и проверка кодом: только факты из текста продавца и то, что явно видно на фото; неизвестное —
  «Уточнить»; без контактов, ссылок, выдуманного бренда, «оригинала», «гарантии»; каждое число — из фактов.
  Ответ, который не проходит проверку, пересобирается по шаблону (app.ai.product_draft).
- Ошибка модели, исчерпанный бюджет, выключатель — шаблон с понятной пометкой (вызывающий код).
"""

from __future__ import annotations

import base64
import json
import logging
import re
from dataclasses import dataclass, field

import httpx

from .config import settings
from .privacy import contains_pii, mask_text

log = logging.getLogger(__name__)

MODEL_URL = "https://api.anthropic.com/v1/messages"
MAX_PHOTO_BYTES = 5 * 1024 * 1024
KK_LETTERS = set("әғқңөұүһі")
NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
LINK = re.compile(r"https?://|www\.|@|\.(?:kz|com|ru|net|org)\b", re.I)
# слова, которые нельзя писать без фактов продавца (правило ADR 0011)
FORBIDDEN_CLAIMS = re.compile(r"оригинал|гарант|сертифицир|подлинн", re.I)

SYSTEM = (
    "Ты составляешь карточку товара для продавца маркетплейса Kaspi. Пиши только по-русски.\n"
    "Правила:\n"
    "1. Используй только факты, которые продавец написал в тексте, и то, что явно видно на фото.\n"
    "2. Не выдумывай характеристики, числа, бренд, материал, гарантию, «оригинал», комплектацию.\n"
    "3. Если сведения неизвестны — пиши значение «Уточнить».\n"
    "4. Никаких контактов, ссылок, адресов, телефонов, электронной почты.\n"
    "5. Каждое число в ответе должно быть в фактах продавца.\n"
    "Ответ — только JSON без пояснений, по схеме:\n"
    '{"titles": ["название 1", "название 2", "название 3"], '
    '"description": "описание в 2–4 предложениях", '
    '"characteristics": [{"name": "Материал", "value": "..."}, {"name": "Размеры", "value": "..."}, '
    '{"name": "Комплектация", "value": "..."}]}\n'
    "Каждое название — не длиннее 60 символов."
)


# К-37 (30.11, реальный продавец): «Карточка по фото» дважды ушла в шаблон — «модель вернула не JSON».
# У claude-haiku-5-5 размышление включено по умолчанию и тратит тот же max_tokens (было 1200): ответ мог не успеть
# начаться (stop_reason=max_tokens). Теперь: запас по токенам, effort=low (задача простая), для карточки — JSON-схема
# (output_config.format: ответ гарантированно JSON по схеме), отказ модели (stop_reason=refusal) — отдельной причиной.
DRAFT_MAX_TOKENS = 8000
REPLY_MAX_TOKENS = 4000
DRAFT_SCHEMA = {
    "type": "object",
    "properties": {
        "titles": {"type": "array", "items": {"type": "string"}},
        "description": {"type": "string"},
        "characteristics": {"type": "array", "items": {
            "type": "object",
            "properties": {"name": {"type": "string"}, "value": {"type": "string"}},
            "required": ["name", "value"],
            "additionalProperties": False,
        }},
    },
    "required": ["titles", "description", "characteristics"],
    "additionalProperties": False,
}


def _answer_text(data: dict, kind: str) -> str:
    """Текст ответа модели. Отказ и обрыв по лимиту — понятной причиной; в журнал — только причина остановки."""
    stop = data.get("stop_reason")
    text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
    if stop == "refusal":
        category = (data.get("stop_details") or {}).get("category")
        log.warning("%s: модель отказала (category=%s)", kind, category)
        raise DraftFallback("модель отказала")
    if stop == "max_tokens":
        log.warning("%s: ответ обрезан по лимиту токенов (output_tokens=%s)", kind,
                    (data.get("usage") or {}).get("output_tokens"))
        raise DraftFallback("ответ обрезан")
    if not text.strip():
        log.warning("%s: пустой ответ (stop_reason=%s)", kind, stop)
        raise DraftFallback("пустой ответ")
    return text


class DraftFallback(Exception):
    """Живой черновик не получен или не прошёл проверку: вызывающий код отдаёт шаблон."""


@dataclass
class LiveResult:
    draft: dict
    tin: int = 0
    tout: int = 0
    tcw: int = 0
    tcr: int = 0
    photos_sent: int = 0
    notes: list[str] = field(default_factory=list)


def _mime(head: bytes) -> str | None:
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith(b"\x89PNG"):
        return "image/png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    return None


def _image_blocks(photos: list[bytes]) -> list[dict]:
    blocks = []
    for data in photos:
        mime = _mime(data[:16])
        if mime is None or len(data) > MAX_PHOTO_BYTES:
            continue  # такие фото проверяет вызывающий код; здесь — молча пропускаем
        blocks.append({"type": "image", "source": {"type": "base64", "media_type": mime,
                                                   "data": base64.b64encode(data).decode("ascii")}})
    return blocks


SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")


def _allowed_numbers(facts: str) -> set[str]:
    return {n.replace(",", ".") for n in NUMBER.findall(facts)}


def _extract_json(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise DraftFallback("модель вернула не JSON")
    try:
        obj = json.loads(m.group(0))
    except ValueError as exc:
        raise DraftFallback("JSON не разобран") from exc
    if not isinstance(obj, dict):
        raise DraftFallback("ответ не объект")
    return obj


def check_draft(obj: dict, facts: str) -> dict:
    """Проверка кодом. Возвращает очищенный черновик или бросает DraftFallback."""
    titles = obj.get("titles")
    if not isinstance(titles, list) or len(titles) != 3 or not all(isinstance(t, str) and t.strip() for t in titles):
        raise DraftFallback("нет трёх названий")
    titles = [t.strip() for t in titles]
    if any(len(t) > 60 for t in titles):
        raise DraftFallback("название длиннее 60 знаков")
    description = obj.get("description")
    if not isinstance(description, str) or not description.strip() or len(description) > 1500:
        raise DraftFallback("описание пустое или слишком длинное")
    raw_chars = obj.get("characteristics")
    if not isinstance(raw_chars, list) or not raw_chars or len(raw_chars) > 20:
        raise DraftFallback("нет характеристик")
    allowed = _allowed_numbers(facts)

    def _has_unknown_number(text: str) -> bool:
        return any(n.replace(",", ".") not in allowed for n in NUMBER.findall(text))

    chars = []
    for row in raw_chars:
        if not isinstance(row, dict) or not isinstance(row.get("name"), str) or not isinstance(row.get("value"), str):
            raise DraftFallback("характеристика не в формате name/value")
        value = row["value"].strip()[:200] or "Уточнить"
        # К-20 п.3: число в характеристике, которого нет в фактах (например, снято с фото), не отдаёт
        # весь ответ в шаблон: такое значение становится «Уточнить».
        if _has_unknown_number(value):
            value = "Уточнить"
        chars.append({"name": row["name"].strip()[:60], "value": value})

    # К-37 (30.11): слово «оригинал/гарантия/сертифицирован/подлинный», которого нет в фактах, — как с числами:
    # убираем только строку характеристики («Гарантия: Уточнить») или предложение описания, а не весь ответ.
    lowered_facts = facts.lower()

    def _has_claim(text: str) -> bool:
        return any(c.lower() not in lowered_facts for c in FORBIDDEN_CLAIMS.findall(text))

    chars = [c for c in chars if not _has_claim(c["name"] + " " + c["value"])]

    # К-22 п.4 (решение координатора): число, которого нет в фактах, не отдаёт весь ответ в шаблон.
    # В описании убираем только предложение с этим числом; название с таким числом берём из шаблона.
    # Шаблон целиком — только если ответ не разобран или после проверки пуст.
    sentences = [x for x in SENTENCE_SPLIT.split(description.strip()) if x.strip()]
    kept = [x for x in sentences if not _has_unknown_number(x) and not _has_claim(x)]
    if not kept:
        raise DraftFallback("описание пустое после проверки чисел")
    description = " ".join(kept)
    if any(_has_unknown_number(t) or _has_claim(t) for t in titles):
        from .ai import product_draft  # отложенный импорт: ai.py большой и тянет отчёты

        template = product_draft(facts, "ru", 0)["titles"]
        titles = [template[i % len(template)] if _has_unknown_number(t) or _has_claim(t) else t
                  for i, t in enumerate(titles)]

    everything = " ".join([*titles, description, *(c["name"] + " " + c["value"] for c in chars)])
    if LINK.search(everything) or contains_pii(everything):
        raise DraftFallback("контакты или ссылки в ответе")
    for claim in FORBIDDEN_CLAIMS.findall(everything):  # страховка: после чистки выше сюда не доходит
        if claim.lower() not in lowered_facts:
            raise DraftFallback("выдуманное утверждение (оригинал, гарантия)")
    if any(ch in KK_LETTERS for ch in everything.lower()):
        raise DraftFallback("ответ не на русском")
    return {"titles": titles, "description": description.strip(), "characteristics": chars}


def live_draft(facts: str, photos: list[bytes], transport=None) -> LiveResult:
    """Вызов модели. Факты маскируются до отправки. Бросает DraftFallback при любой проблеме."""
    if not settings.anthropic_api_key:
        raise DraftFallback("нет ключа")
    masked = mask_text(facts)
    blocks = _image_blocks(photos)
    content: list[dict] = [*blocks, {"type": "text", "text": f"Факты продавца:\n{masked}\n\nФото приложены выше, если есть."}]
    body = {"model": settings.ai_model, "max_tokens": DRAFT_MAX_TOKENS, "system": SYSTEM,
            "messages": [{"role": "user", "content": content}],
            "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": DRAFT_SCHEMA}}}
    try:
        with httpx.Client(timeout=60.0, transport=transport) as http:
            resp = http.post(MODEL_URL, json=body, headers={
                "x-api-key": settings.anthropic_api_key, "anthropic-version": "2023-06-01",
                "content-type": "application/json"})
    except httpx.HTTPError as exc:
        raise DraftFallback(f"сеть: {type(exc).__name__}") from exc
    if resp.status_code >= 400:
        log.warning("draft provider error %s", resp.status_code)  # без текста фактов
        raise DraftFallback(f"ошибка модели {resp.status_code}")
    data = resp.json()
    text = _answer_text(data, "product draft")
    usage = data.get("usage", {})
    draft = check_draft(_extract_json(text), masked)
    return LiveResult(draft=draft, tin=int(usage.get("input_tokens", 0)), tout=int(usage.get("output_tokens", 0)),
                      tcw=int(usage.get("cache_creation_input_tokens", 0) or 0),
                      tcr=int(usage.get("cache_read_input_tokens", 0) or 0), photos_sent=len(blocks))


# ---------- К-35 п.2: ответ покупателю — живой ИИ по сути вопроса ----------

REPLY_SYSTEM = (
    "Ты помогаешь продавцу маркетплейса Kaspi ответить покупателю. Пиши только по-русски.\n"
    "Ответь по сути вопроса или жалобы покупателя (доставка, наличие, сроки, возврат, брак, качество и т. п.):\n"
    "признай проблему, если она есть, коротко объясни, что продавец сделает, и что нужно от покупателя.\n"
    "Правила:\n"
    "1. Не выдумывай факты о заказе: номера, даты, сроки, статусы, причины задержки — их ты не знаешь.\n"
    "2. Не обещай деньги, компенсацию, скидку, промокод, бонусы, бесплатную доставку, возврат денег от имени "
    "продавца. Про возврат — только «оформите возврат в Kaspi» или «мы проверим и ответим».\n"
    "3. Никаких контактов, ссылок, телефонов, электронной почты, мессенджеров.\n"
    "4. Не пиши чисел, которых нет в вопросе покупателя.\n"
    "5. Без грубости и без спора с покупателем.\n"
    "Ответ — только текст ответа покупателю, без кавычек и пояснений для продавца."
)
TONE_HINT = {
    "polite": "Тон: вежливый и тёплый, 2–4 предложения, начни с «Здравствуйте!».",
    "short": "Тон: коротко и по делу, 1–2 предложения, начни с «Здравствуйте.».",
}
# обещания денег и выгод от имени продавца — запрещены (К-35)
MONEY_PROMISE = re.compile(r"компенс|вернём\s+деньги|вернем\s+деньги|возврат\w*\s+(денег|средств)|скидк|промокод|"
                           r"бонус|кэшбэк|кешбэк|бесплатн\w*\s+доставк|подар", re.I)
REPLY_MAX = 600


def check_reply(text: str, question: str) -> str:
    reply = " ".join((text or "").strip().strip('"«»').split())
    if not reply or len(reply) > REPLY_MAX:
        raise DraftFallback("пустой или слишком длинный ответ")
    if not re.search(r"[а-яё]", reply, re.I) or set(reply.lower()) & KK_LETTERS:
        raise DraftFallback("ответ не на русском")
    if LINK.search(reply) or contains_pii(reply):
        raise DraftFallback("в ответе контакты или ссылки")
    if MONEY_PROMISE.search(reply):
        raise DraftFallback("в ответе обещание денег или выгоды")
    allowed = set(NUMBER.findall(question))
    if any(n not in allowed for n in NUMBER.findall(reply)):
        raise DraftFallback("в ответе число, которого нет в вопросе")
    return reply


def live_reply(question: str, tone: str, transport=None) -> LiveResult:
    """Ответ покупателю живой моделью. Вопрос уже замаскирован. Бросает DraftFallback при любой проблеме."""
    if not settings.anthropic_api_key:
        raise DraftFallback("нет ключа")
    body = {"model": settings.ai_model, "max_tokens": REPLY_MAX_TOKENS, "output_config": {"effort": "low"},
            "system": REPLY_SYSTEM + "\n" + TONE_HINT.get(tone, TONE_HINT["polite"]),
            "messages": [{"role": "user", "content": f"Вопрос или отзыв покупателя:\n{question}"}]}
    try:
        with httpx.Client(timeout=30.0, transport=transport) as http:
            resp = http.post(MODEL_URL, json=body, headers={
                "x-api-key": settings.anthropic_api_key, "anthropic-version": "2023-06-01",
                "content-type": "application/json"})
    except httpx.HTTPError as exc:
        raise DraftFallback(f"сеть: {type(exc).__name__}") from exc
    if resp.status_code >= 400:
        log.warning("reply provider error %s", resp.status_code)  # без текста вопроса
        raise DraftFallback(f"ошибка модели {resp.status_code}")
    data = resp.json()
    text = _answer_text(data, "reply draft")
    usage = data.get("usage", {})
    reply = check_reply(text, question)
    return LiveResult(draft={"reply": reply}, tin=int(usage.get("input_tokens", 0)),
                      tout=int(usage.get("output_tokens", 0)),
                      tcw=int(usage.get("cache_creation_input_tokens", 0) or 0),
                      tcr=int(usage.get("cache_read_input_tokens", 0) or 0))
