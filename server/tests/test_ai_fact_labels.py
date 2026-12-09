"""Б-7: в «Основаниях» ответа помощника — подписи для людей, а не ключи вида top_1_name."""

import re
from pathlib import Path

from app.ai import fact_label

SRC = (Path(__file__).resolve().parents[1] / "app" / "ai.py").read_text(encoding="utf-8")


def _keys_from_source() -> set[str]:
    """Все ключи фактов из ai.py: литералы и f-строки (подставляем 0, 1, 3 и каждую операцию расчёта)."""
    keys: set[str] = set()
    for m in re.finditer(r"_mk\(facts, (f?)([\"'])([^\"']+)\2", SRC):
        is_f, key = m.group(1), m.group(3)
        if not is_f:
            keys.add(key)
        elif "{op}" in key:
            keys.update(key.replace("{op}", op) for op in ("sum", "diff", "pct_change", "average", "share"))
        else:
            keys.update(re.sub(r"\{[^}]+\}", str(n), key) for n in (0, 1, 3))
    return keys


def test_source_has_many_keys():
    assert len(_keys_from_source()) > 40


def test_every_fact_key_has_human_label():
    for key in sorted(_keys_from_source()):
        label = fact_label(key)
        assert label != key, key
        assert "_" not in label, (key, label)
        assert re.search(r"[А-Яа-яЁё]", label), (key, label)
        assert label != "Показатель", f"нет подписи для {key}"


def test_numbered_labels():
    assert fact_label("top_1_name") == "Товар №1"
    assert fact_label("top_2_profit") == "Прибыль, товар №2"
    assert fact_label("alert_3_days") == "Хватит на дней, товар №3"
    assert fact_label("minus_0") == "В минус: товар №1"
    assert fact_label("calc_diff") == "Разница"


def test_unknown_key_never_shown_raw():
    assert fact_label("something_new_7") == "Показатель"
