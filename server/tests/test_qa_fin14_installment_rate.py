"""QA-FIN-14: ставка рассрочки на дату заказа — датированная ставка важнее ставки «ко всей истории».

В PostgreSQL при ORDER BY ... DESC значения NULL идут первыми, поэтому без NULLS LAST ставка без даты
перекрывала любую датированную. Тест идёт и на SQLite, и на PostgreSQL (SATTI_TEST_DATABASE_URL, release_check).
"""
from datetime import date

from sqlalchemy.orm import Session as DbSession

from app.db import engine
from app.kaspi import INSTALLMENT_CATEGORY, INSTALLMENT_DEFAULT_BP, installment_rate_bp
from app.models import CommissionPreset


def _preset(s, shop_id, rate_bp, eff):
    s.add(CommissionPreset(shop_id=shop_id, category=INSTALLMENT_CATEGORY, rate_bp=rate_bp, effective_from=eff))


def test_dated_installment_rate_beats_undated(demo):
    shop_id = demo["shop_id"]
    with DbSession(engine) as s:
        s.query(CommissionPreset).filter(CommissionPreset.shop_id == shop_id,
                                         CommissionPreset.category == INSTALLMENT_CATEGORY).delete()
        _preset(s, shop_id, 1200, None)               # «ко всей истории»
        _preset(s, shop_id, 1400, date(2026, 12, 1))  # с 01.12
        s.commit()
        assert installment_rate_bp(s, shop_id, date(2026, 12, 5)) == 1400
        assert installment_rate_bp(s, shop_id, date(2026, 11, 30)) == 1200
        assert installment_rate_bp(s, shop_id, None) == 1400


def test_installment_rate_default_without_presets(demo):
    shop_id = demo["shop_id"]
    with DbSession(engine) as s:
        s.query(CommissionPreset).filter(CommissionPreset.shop_id == shop_id,
                                         CommissionPreset.category == INSTALLMENT_CATEGORY).delete()
        s.commit()
        assert installment_rate_bp(s, shop_id, date(2026, 12, 5)) == INSTALLMENT_DEFAULT_BP
