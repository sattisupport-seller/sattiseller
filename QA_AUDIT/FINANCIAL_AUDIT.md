# Аудит финансовых расчётов (сервер) — QA-FIN

Дата: 10.12.2026. Ветка `qa/autonomous-full-audit` (не переключалась, коммитов нет). Продуктовый код не менялся.
Аудитор: независимый QA (Claude), область — деньги на сервере: `money.py`, `finance.py`, `kaspi_tariffs.py`,
`reports.py`, `insights.py`, разбор сумм Kaspi (`kaspi_client.py`, `kaspi.py`, `kaspi_pay.py`), ввод через API.

## Как проверялось

- Написан **независимый эталонный калькулятор** (`server/tests/test_qa_fin_reference.py`, раздел «Эталон»):
  `Fraction` + своё округление половины от нуля, своя таблица ставок Kaspi с НДС/без НДС, своя таблица тарифов
  доставки. Расчётные функции приложения эталоном не импортируются.
- Ожидаемые числа golden-набора — из `docs/spec.md` 6.6 и `docs/spec-2.1.md` 7.4, а не из кода.
- Отчёты проверялись на синтетическом магазине (`ShopData` из простых объектов, как `reports.load_plain`) —
  `server/tests/test_qa_fin_reports.py`; сквозные сценарии — через API и мок Kaspi — `server/tests/test_qa_fin_api.py`.
- Тест, показывающий ошибку, помечен `xfail(strict=True, reason="QA-FIN-n: …")`; каждая такая ошибка дополнительно
  прогнана с `--runxfail`, и причина падения сверена (числа ниже).
- Полный набор тестов не запускался (по условию). Запускались только новые файлы и `test_golden.py`, `test_tax.py`.

Команды (из `C:\Users\user\Desktop\satti-seller\server`):

```
.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests\test_qa_fin_reference.py   → 56 passed, 9 xfailed
.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests\test_qa_fin_reports.py     → 28 passed, 8 xfailed
.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests\test_qa_fin_api.py         → 12 passed, 8 xfailed
.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests\test_golden.py             → 16 passed
.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests\test_tax.py                → 6 passed
# фактические числа ошибок:
.venv\Scripts\python.exe -m pytest -q --runxfail --tb=line tests\test_qa_fin_<file>.py
```

В таблице ниже `REF` = `tests\test_qa_fin_reference.py`, `REP` = `tests\test_qa_fin_reports.py`,
`API` = `tests\test_qa_fin_api.py`; команда — `pytest -q <файл> -k <тест>`.

## Таблица проверок

| # | Проверка | Тест (`-k`) | Статус | Доказательство: эталон vs приложение |
|---|---|---|---|---|
| 1 | Golden G001–G008 по строкам (эталон и приложение против ТЗ) | REF `test_golden_line_reference_and_app_match_spec` | PASS | 1 400 / −700 / 0 / 0 / unknown / −200 / 850 / 700+400 ₸ — совпало у обоих |
| 2 | Агрегат G001–G008 | REF `test_golden_aggregate_matches_spec` | PASS | заказы 22 500; выручка 20 500; возвраты 7 000; отмены 2 000; чистые 13 500 / 12 000; прибыль 2 450 ₸; покрытие 8 889 bp; маржа 2 042 bp |
| 3 | Golden через конвейер отчётов (`build_facts`→`metrics_for`, даты 01–14.11 Алматы, версии затрат G008) | REP `test_golden_through_reports_pipeline` | PASS | те же числа, что в п.2 |
| 4 | R001–R004 округление и показ | REF `test_rounding_r001_r004` | PASS | комиссия 7 493 тиына; прибыль 42 407 → «424 ₸»; 42 450 → «425 ₸»; −42 450 → «−425 ₸»; налог 499,5 → 500 |
| 5 | G009, G010 (налог) | REF `test_golden_tax_g009_g010` | PASS | 2 600 ₸; 0 ₸ |
| 6 | Существующие golden/налог | `tests\test_golden.py`, `tests\test_tax.py` | PASS | 16 passed; 6 passed |
| 7 | Случайная сверка строки (3 000 строк, неплательщик НДС): выручка, комиссия по строке, доставка, себестоимость, налог, прибыль, возвраты, отмены, qty 0, цены до 10¹³ тиынов | REF `test_random_lines_match_reference[False]` | PASS | 0 расхождений |
| 8 | То же для плательщика НДС (÷1,16, табличная ставка без НДС) | REF `test_random_lines_match_reference[True]` | PASS | 0 расхождений (на уровне `finance`) |
| 9 | Итоги/покрытие/маржа на 300 случайных наборах | REF `test_random_totals_match_reference` | PASS | 0 расхождений |
| 10 | Маржа по одному набору при смеси известных/неизвестных затрат | REF `test_margin_uses_same_set_mixed_known_unknown`; REP `test_coverage_with_mixed_known_unknown_costs` | PASS | покрытие 2 500 bp; маржа 3 000 bp (300/1 000, не 300/4 000); неизвестная себестоимость ≠ 0 |
| 11 | 0,5 тиына — от нуля, в т.ч. отрицательные | REF `test_one_tiyn_half_up_cases` | PASS | 0,5→1; 2,5→3; −0,5→−1; −2,5→−3 |
| 12 | Огромные суммы (9·10¹⁸ тиынов), формат | REF `test_huge_amounts_exact_and_formatted` | PASS | комиссия 1 125 000 000 000 000; «90 000 000 000 000 ₸» |
| 13 | qty = 0 в `finance`/`metrics_for`/`product_stats` | REF `test_zero_qty_line_is_harmless`; REP `test_zero_qty_line_in_report` | PASS | 0 / 0 / 0 |
| 14 | qty = 0 в карточке товара | REP `test_product_detail_zero_qty_does_not_crash` | FAIL (xfail) | `ValueError: деление на ноль` (reports.py:872) — QA-FIN-4 |
| 15 | Цена 0 ₸ в карточке товара | REP `test_product_detail_zero_price_sales_do_not_crash` | FAIL (xfail) | `ValueError: деление на ноль` (reports.py:885) — QA-FIN-4 |
| 16 | Отрицательная прибыль и маржа | REF `test_negative_profit_and_margin` | PASS | −1 200 ₸; −12 000 bp |
| 17 | «−0 ₸» для −0,49 ₸ | REF `test_format_small_negative_is_zero_without_minus` | FAIL (xfail) | ожидалось «0 ₸», получено «−0 ₸» — QA-FIN-9 |
| 18 | Разбор сумм `parse_tenge_to_minor`: допустимые/недопустимые | REF `test_parse_tenge_ok`, `test_parse_tenge_rejects` | PASS | 0,01→1; 1e3→100 000; «0.001», «NaN», «abc» — ValueError |
| 19 | `Infinity`, `-Infinity`, `sNaN` | REF `test_parse_tenge_rejects_special_values` | FAIL (xfail) | OverflowError / InvalidOperation вместо ValueError — QA-FIN-6 |
| 20 | Импорт затрат: ячейка «NaN»/«Infinity»/«inf» | REF `test_import_cell_special_values_are_row_errors` | FAIL (xfail) | исключение вместо ошибки строки (imports.py:231, money.py:23) — QA-FIN-6 |
| 21 | API: «NaN» в комиссии, налоге, проценте расхода; «Infinity» в сумме расхода | API `test_special_numbers_rejected_with_422` | FAIL (xfail) | 500 `internal` во всех 4 случаях — QA-FIN-6 |
| 22 | API: расход 10¹⁷ ₸ (больше BigInteger) | API `test_huge_expense_amount_rejected` | FAIL (xfail) | 500 вместо 422 — QA-FIN-6 |
| 23 | API: крупная допустимая сумма 90 трлн ₸ + 1 тиын — точно | API `test_expense_amount_max_safe_roundtrip` | PASS | 9 000 000 000 000 001 тиын |
| 24 | API: валидация комиссии и налога | API `test_commission_valid`, `test_commission_invalid_is_422`, `test_tax_rate_validation` | PASS | 7,5→750 bp; 1,5 %→150 bp; 30,1 / 1,25 / −1 / 101 → 422 |
| 25 | Kaspi: дробные `basePrice`/`deliveryCostForSeller` | REF `test_kaspi_fractional_amounts_half_up` | FAIL (xfail) | 2000.5 → 2000 (ожидалось 2001 по HALF_UP; тиыны теряются) — QA-FIN-5 |
| 26 | Kaspi Pay: округление сумм выписки | REF `test_kaspi_pay_money_half_up` | FAIL (xfail) | «0,125» → 12 тиынов (ожидалось 13) — QA-FIN-10 |
| 27 | Тарифы доставки Kaspi на порогах 999/1 000/2 999/3 000/4 999/5 000/9 999/10 000, город/КЗ | REF `test_delivery_tariff_boundaries` | PASS | совпадает с таблицей q2288 |
| 28 | НДС: `with_vat`, `without_vat`, `net_rate_bp` | REF `test_vat_helpers_against_reference` | PASS | 0 расхождений |
| 29 | Прибыль единицы (прогноз), 3 000 случаев, НДС/налог | REF `test_unit_profit_random_against_reference` | PASS | 0 расхождений |
| 30 | Минимальная цена без убытка = настоящий минимум (перебор по эталону, пороги доставки) | REF `test_min_price_no_loss_is_true_minimum` | PASS | 84 комбинации × НДС вкл/выкл |
| 31 | Невозможная ставка (комиссия+налог ≥ 100 %) в `min_price_no_loss` | REF `test_min_price_impossible_rate_raises_value_error` | PASS | ValueError (ожидаемо на уровне функции) |
| 32 | …то же в «Обзор → деньги» / карточке | REP `test_price_guard_survives_extreme_rates` | FAIL (xfail) | ValueError пробрасывается из `_price_guard` → 500 — QA-FIN-8 |
| 33 | Средняя цена в «Утечках маржи»/карточке при возвратах | REP `test_price_guard_avg_price_ignores_returns` | FAIL (xfail) | 2 × 5 000 ₸, 1 возврат: ожидалось 5 000 ₸, получено 2 500 ₸ — QA-FIN-2 |
| 34 | Лесенка «Подробно о прибыли» сходится (налог, реклама, % от оборота) | REP `test_profit_breakdown_ladder_adds_up` | PASS | шаги = прибыль по товарам; − реклама 1 400 ₸ (14/30 от 3 000) − 5 % от 13 500 ₸ = прибыль магазина |
| 35 | Границы периода: 23:59:59 / 00:00 по Алматы (UTC+5) | REP `test_almaty_is_utc_plus_5`, `test_sale_attributed_to_local_day` (4 случая) | PASS | 18:59:59Z 14.11 — в периоде, 19:00Z — нет; 19:00Z 31.10 — в периоде |
| 36 | Версия затрат и ставка налога «с 10.11» для продажи в 00:30 10.11 Алматы (19:30Z 09.11) | REP `test_cost_version_effective_at_local_midnight`, `test_tax_rate_effective_at_local_midnight` | PASS | себестоимость 300 ₸; налог 40 ₸ |
| 37 | Возврат уменьшает период возврата, а не продажи | REP `test_return_reduces_its_own_period_not_the_sale_period` | PASS | период 1: +3 000 / +1 700 ₸; период 2: −3 000 / −1 700 ₸; маржа/покрытие 0 при отрицательных продажах |
| 38 | Отмена (в т.ч. после передачи в доставку) | REP `test_cancelled_after_shipping_is_not_a_sale`; API `test_kaspi_cancelled_after_transit_no_profit_effect` | PASS | сумма заказов 2 000, отмены 2 000, продажи 0, прибыль 0 |
| 39 | Неизвестная ставка комиссии → строка unknown | REP `test_unknown_commission_rate_makes_line_unknown` | PASS | покрытие 0, прибыль не считается нулём |
| 40 | Прибыль товара с частично неизвестными данными в списке товаров | REP `test_product_row_marks_partial_profit` | FAIL (xfail) | прибыль 400 ₸ по 1 из 6 штук показана без признака неполноты — QA-FIN-7 |
| 41 | Плательщик НДС: продажа (выручка ÷1,16, комиссия по таблице, доставка ÷1,16, налог с выручки без НДС) | REP `test_vat_payer_sale_against_reference`; API `test_kaspi_vat_payer_sale_matches_reference` | PASS | совпадает с эталоном до тиына |
| 42 | Плательщик НДС: полный возврат, комиссия к возврату не указана | REP `test_vat_payer_full_return_without_kaspi_commission_nets_to_zero` | PASS | 0 |
| 43 | Плательщик НДС: полный возврат заказа в рассрочку (комиссию к возврату пишет синхронизация Kaspi) | REP `test_vat_payer_full_return_with_kaspi_commission_nets_to_zero`; API `test_kaspi_vat_payer_installment_full_return_is_zero` | FAIL (xfail) | ожидалось 0, получено −1 065 тиынов (−10,65 ₸) — QA-FIN-1 |
| 44 | Налог на продажу и возврат (одна ставка) | REP `test_tax_on_sale_and_return_same_rate` | PASS | 120 / 120 ₸, прибыль 0 |
| 45 | Налог при смене ставки между продажей и возвратом | REP `test_tax_rate_change_between_sale_and_return` | PASS (документирует) | 90 ₸ удержано, 120 ₸ «возвращено», +30 ₸ — см. «Требует решения владельца» |
| 46 | Постоянный расход по дням периода; разовый расход | REP `test_fixed_expense_prorated_by_days`, `test_one_off_expense_single_day` | PASS | 30 000 ₸ за 30 дн. → 14 000 ₸ за 14; разовый — только в свой день |
| 47 | Аддитивность расхода по дням | REP `test_expense_daily_split_is_additive` | FAIL (xfail) | 1 ₸ на 3 дня: по дням 33+33+33 = 99 тиынов, ожидалось 100 — QA-FIN-3 |
| 48 | Расход «% от оборота», отрицательные продажи | REP `test_percent_of_turnover_expense_and_negative_sales` | PASS | 2,5 % от 3 × 333,33 ₸; при продажах < 0 — 0 |
| 49 | Реклама без товара делится по долям продаж полностью; реклама товара — этому товару | REP `test_untargeted_ads_allocated_fully_by_net_sales_share` | PASS | A 500 ₸ + 1,42; B 2,85; C 5,73; сумма = 510 ₸ |
| 50 | Прибыль магазина после рекламы | REP `test_product_profit_after_ads_matches_shop_profit` | PASS (документирует) | KPI 1 750 ₸ = 2 450 − 700; сумма прибылей товаров больше на долю G005 (77,77 ₸) — см. «Требует решения» |
| 51 | Две версии затрат на одну дату — действует последняя созданная | REP `test_same_day_versions_latest_created_wins` | PASS | 200 ₸ |
| 52 | «Экономика одной продажи»: части себестоимости = landed, комиссия на штуку | REP `test_product_detail_economics_packaging_split_sums_to_landed` | PASS | 1 001 тиын; комиссия round(375/3) |
| 53 | Объяснение изменения прибыли: сумма эффектов = изменение | REP `test_explain_profit_change_effects_sum_to_change` (без/с налогом) | PASS | 1 500 ₸ = 300 + 1 200 |
| 54 | …строка товара включает налог | REP `test_explain_profit_change_product_row_includes_tax` | FAIL (xfail) | effect 1 500 ₸, но volume 300 + unit 1 350 + returns 0 = 1 650 ₸ — QA-FIN-11 |
| 55 | Kaspi (мок), неплательщик НДС: 3 × 3 333 ₸, закупка 1 234,56 ₸, доставка 699 ₸ без НДС | API `test_kaspi_non_vat_sale_matches_reference` | PASS | прибыль = эталон до тиына |
| 56 | Kaspi: один товар двумя позициями с разной ценой | API `test_kaspi_same_product_two_prices_keeps_revenue` | FAIL (xfail) | 5 000 + 3 000 ₸: ожидалось 8 000 ₸, получено 6 000 ₸ — QA-FIN-12 |
| 57 | Kaspi: ставка рассрочки по дню магазина | API `test_kaspi_installment_rate_uses_shop_local_day` | FAIL (xfail) | заказ 01:00 01.12 Алматы: ожидалось 1 400 ₸ (14 %), получено 1 300 ₸ (13 %) — QA-FIN-13 |
| 58 | Ставка рассрочки на PostgreSQL (NULL в сортировке) | `tests/test_qa_fin14_installment_rate.py` на PostgreSQL 16 :55432 | PASS после исправления | без исправления на PG: 1 failed (ставка без даты перекрывала датированную) — QA-FIN-14 FIXED |
| 59 | Реальный Kaspi (формат дробных сумм, комиссия к возврату, доставка при возврате) | — | BLOCKED | нет доступа к реальному магазину/API (см. KASPI_TEST.md) |
| 60 | Остатки (`stock.py`) — денег не содержит, себестоимость не использует | чтение кода | NOT TESTED | вне денежной части; `analytics.py` денег не содержит |

Итого по новым тестам: **96 passed, 25 xfailed (все xfail подтверждены `--runxfail`), 0 failed**.

## Ошибки

### QA-FIN-1 — P1. Плательщик НДС: возврат с комиссией от Kaspi даёт ложный убыток
- Где: `server/app/reports.py:282` (`commission_back = without_vat(commission_back)`) в паре с
  `server/app/kaspi.py:368` (возврат пишет `commission_returned = apply_bp(gross, item.commission_rate_bp)` — с НДС)
  и `server/app/finance.py` `sale_result` (комиссия продажи = `apply_bp(цена, net_rate_bp(ставка))` — по таблице Kaspi).
- Воспроизведение: магазин — плательщик НДС; заказ Kaspi в рассрочку 1 × 8 000 ₸, статус RETURNED, товар на складе;
  закупка 3 000 ₸. `pytest -q tests\test_qa_fin_api.py -k installment_full_return --runxfail`.
- Ожидалось: прибыль 0 ₸ (продажа и возврат гасятся). Фактически: −10,65 ₸ (−1 065 тиынов): комиссия продажи
  8 000 × 11,34 % = 907,20 ₸, а возвращено 1 040 / 1,16 = 896,55 ₸. Ошибка ≈ 0,13 % цены на каждый возврат заказа
  с ставкой из `commission_rate_bp` (рассрочка) и на любой возврат, где Kaspi укажет комиссию.
- Исправление: переводить возвращённую комиссию в «без НДС» тем же правилом, что комиссию продажи:
  `commission_back * net_rate_bp(rate) / rate` (округление HALF_UP), а не `/1,16`; либо в `_ensure_full_return`
  хранить `None` и давать отчёту посчитать её по ставке продажи (ветка `commission_back is None` уже верная).

### QA-FIN-2 — P1. «Утечки маржи» и карточка товара: средняя цена занижается возвратами
- Где: `server/app/insights.py:81` — `price = round_half_up_div(s.net_sales, s.sold_qty)`; `net_sales` уже за вычетом
  возвратов периода (в т.ч. возвратов продаж прошлых периодов).
- Воспроизведение: 2 × 5 000 ₸, 1 возврат в том же периоде. `pytest -q tests\test_qa_fin_reports.py -k avg_price --runxfail`.
- Ожидалось 5 000 ₸, фактически 2 500 ₸. От цены зависят `avg_price_minor`, `worst_unit_profit_minor` и подсказка
  о пороге доставки (`threshold_hint` получает неверную цену → неверный совет «снизьте до порога»). Если возвратов
  больше продаж — `net_sales ≤ 0`, и товар молча выпадает из «Утечек».
- Исправление: как в ветке плательщика НДС — средняя цена из `unit_price × qty` продаж периода (с НДС), без возвратов.

### QA-FIN-3 — P3. Расход за период: остаток округления не уходит на последний день
- Где: `server/app/reports.py:442` — `share = round(amount × дни_пересечения / дни_всего)` для каждого периода отдельно.
- Воспроизведение: расход 1 ₸ на 01–03.11, запросы по одному дню. `-k expense_daily_split --runxfail`.
- Ожидалось 100 тиынов суммарно (spec 6.5: «остаток округления — на последний день записи»), фактически 33+33+33 = 99.
  Итоги соседних периодов не складываются в итог за весь срок (до ±1 тиына на день).
- Исправление: доля периода = `alloc(конец) − alloc(начало − 1)`, где `alloc(k) = round(amount × k / дни_всего)`
  (k — число дней от начала записи); тогда сумма по любому разбиению = amount, а остаток — на последнем дне.

### QA-FIN-4 — P2. Карточка товара падает (500) при цене 0 ₸ или qty = 0
- Где: `server/app/reports.py:872` (`round_half_up_div(…, units)` при `units = 0`) и `:885`
  (`commission_bp` делится на сумму выручки = 0).
- Воспроизведение: `-k "product_detail_zero" --runxfail` → `ValueError: деление на ноль`.
- Ожидалось: карточка открывается, комиссия % = 0/«—». Исправление: `if units == 0: econ = None`; `commission_bp`
  = `None`, если выручка 0.

### QA-FIN-5 — P2. Суммы Kaspi разбираются через float и банковское `round()`
- Где: `server/app/kaspi_client.py:94` и `:155` — `int(round(float(...)))`.
- Нарушает правило «float для денег запрещён, ROUND_HALF_UP»: `basePrice = 2000.5` → 2 000 ₸ (Python `round`
  округляет половину к чётному; 2001.5 → 2002), тиыны отбрасываются. `-k kaspi_fractional --runxfail`.
- Исправление: `parse_tenge_to_minor(str(value))` (с округлением `Decimal.quantize(ROUND_HALF_UP)` до тиына, если Kaspi
  когда-то пришлёт больше двух знаков) и хранить тиыны, а не целые тенге (`_reconcile` умножает на 100).

### QA-FIN-6 — P2. Особые числа и сверхбольшие суммы → 500 вместо 422
- Где: `server/app/money.py:17–23` (`Infinity` → OverflowError, `sNaN` → InvalidOperation — не ValueError);
  `server/app/api.py:1436`, `:1485`, `:1516` (сравнение `Decimal('NaN') < 0` бросает InvalidOperation, который не
  ловится); `server/app/imports.py:231` (то же при импорте); `server/app/api.py:1556` (сумма > 9,2·10¹⁸ тиынов не
  проверяется — падение при записи в BigInteger).
- Воспроизведение: `-k "special_numbers or huge_expense or special_values" --runxfail` — 500 `internal` во всех случаях.
- Исправление: в `parse_tenge_to_minor` и разборе процентов — `if not dec.is_finite(): raise ValueError`; ловить
  `(ValueError, ArithmeticError)`; ограничить суммы (например, ≤ 10¹² ₸) с ответом 422.

### QA-FIN-7 — P2. Список товаров показывает прибыль части продаж как полную
- Где: `server/app/reports.py:571` (`profit = net_profit if complete_any`) и `_product_row` (`reports.py:~835`) —
  признак `complete` в строку не попадает; бейджа нет.
- Воспроизведение: 5 шт. до даты закупки + 1 шт. после → строка «прибыль 400 ₸» без пометки.
  `-k product_row_marks_partial --runxfail`. Частый случай: возврат Kaspi без `returnedToWarehouse` (годность None).
- Исправление: отдавать `data_complete` в строке товара (как в карточке) или бейдж `incomplete`; в приложении —
  подпись «по части продаж».

### QA-FIN-8 — P2. Ставка комиссии ≈100 % (или комиссия + налог ≥ 100 %) роняет «Обзор → деньги»
- Где: `server/app/insights.py:96` → `kaspi_tariffs.py:190` (`ValueError`), не перехвачено в `_price_guard`.
  Ввод ставки до 100 % и налога до 30 % API разрешает; `promo_rate_bp` добавляет ещё 0,5 п.п.
  Во второй ветке (`_min_price_fixed_delivery`) при той же ставке возвращается «минимальная цена» 100 000 000 ₸.
- Воспроизведение: ставка 90 %, налог 15 %. `-k extreme_rates --runxfail`.
- Исправление: ловить ValueError → `min_price_minor = None` («безубыточной цены нет»); в двоичном поиске так же
  возвращать None, если и при верхней границе прибыль < 0.

### QA-FIN-9 — P3. «−0 ₸» для сумм от −0,01 до −0,49 ₸
- Где: `server/app/money.py:46` — знак берётся от тиынов, а не от округлённых тенге. `-k small_negative --runxfail`.
- Исправление: вычислить `tenge` со знаком, затем `sign = "−" if tenge < 0`.

### QA-FIN-10 — P3. Kaspi Pay: округление до тиына банковским правилом
- Где: `server/app/kaspi_pay.py:88` — `to_integral_value()` по умолчанию ROUND_HALF_EVEN: «0,125» → 12 тиынов.
- Исправление: `to_integral_value(rounding=ROUND_HALF_UP)` (или отклонять больше двух знаков).

### QA-FIN-11 — P2. Помощник: в строке товара «юнит-экономика» без налога
- Где: `server/app/reports.py:1048` — `"unit_minor": _round_fraction(price_e + cost_e + comm_e + del_e)` (нет `tax_e`),
  хотя в итоговых `effects` налог учтён.
- Воспроизведение: налог 10 %, 2 × 1 000 ₸ → 3 × 1 500 ₸. effect 1 500 ₸, а volume 300 + unit 1 350 = 1 650 ₸.
  `-k product_row_includes_tax --runxfail`. Помощник может назвать неверную причину/сумму по товару.
- Исправление: добавить `+ tax_e` в `unit_minor`.

### QA-FIN-12 — P2. Один товар двумя позициями заказа с разной ценой — выручка неверна
- Где: `server/app/kaspi.py:258` — `fresh[product.id] = (q0 + qty, price)`: количество суммируется, цена берётся от
  последней позиции.
- Воспроизведение (мок Kaspi): позиции 5 000 ₸ и 3 000 ₸ одного товара → выручка 6 000 ₸ вместо 8 000 ₸.
  `-k same_product_two_prices --runxfail`.
- Исправление: хранить позиции отдельно (по `entry_id`) или средневзвешенную цену в тиынах с остатком; минимум —
  сумму `price × qty` по позициям.

### QA-FIN-13 — P2. Ставка рассрочки выбирается по UTC-дате создания заказа
- Где: `server/app/kaspi.py:271` — `order.created_at.date()` (UTC), а периоды/версии — по дню магазина.
- Воспроизведение: ставки рассрочки 13 % (вся история) и 14 % с 01.12; заказ 30.11 20:00 UTC = 01.12 01:00 Алматы →
  комиссия 1 300 ₸ вместо 1 400 ₸. `-k installment_rate_uses_shop_local_day --runxfail`.
- Исправление: `local_day(order.created_at, ZoneInfo(shop.timezone))` (как в `reports.local_day`).

### QA-FIN-14 — P1 (не проверено на PostgreSQL). Ставка рассрочки «ко всей истории» перекрывает датированную
- Где: `server/app/kaspi.py:792` — `order_by(CommissionPreset.effective_from.desc()).limit(1)`. В PostgreSQL при
  `DESC` NULL идут **первыми** (в SQLite — последними), поэтому при наличии ставки без даты она выбирается всегда,
  и новая датированная ставка рассрочки никогда не применяется. Тесты идут на SQLite и этого не видят.
- Статус: NOT TESTED (нет стенда PostgreSQL); вывод сделан по коду и документированному поведению PostgreSQL.
- Исправление: `.order_by(CommissionPreset.effective_from.desc().nulls_last())` или выбирать в Python так же, как
  `reports.rate_on`. Проверить прогоном `SATTI_TEST_DATABASE_URL=postgresql://… pytest tests\test_qa_fin_api.py -k installment`.

## Требует решения владельца (не ошибки)

1. **Налог при смене ставки между продажей и возвратом.** По ТЗ 2.1, 7.1 налог возврата считается по ставке на дату
   возврата. Продажа при 3 %, возврат при 4 %: удержано 90 ₸, «возвращено» 120 ₸ → +30 ₸ прибыли из ничего
   (REP `test_tax_rate_change_between_sale_and_return`). Альтернатива — возвращать налог по ставке продажи.
2. **Доставка при возврате Kaspi.** `_ensure_full_return` пишет `delivery_returned = 0`, `reverse_delivery = 0`
   (kaspi.py:370): доставка продавца по возвращённому заказу остаётся расходом, обратная доставка не учитывается.
   Нужны правила Kaspi (BLOCKED без реального магазина).
3. **Годность товара неизвестна** (`returnedToWarehouse` нет) → возврат «неизвестен» → вся строка выпадает из полного
   набора, покрытие падает. Принять ли «годен» по умолчанию с пометкой «оценка»?
4. **Поздний возврат с неизвестной суммой меняет закрытый период**: продажа 05.11 полная, возврат 20.11 с неизвестной
   суммой → прибыль и покрытие за 01–14.11 меняются с 400 ₸ / 100 % на 0 / 0 % (REP
   `test_later_unknown_return_changes_closed_period`). spec 6.4 «прошлые периоды не пересчитываются» трактуется
   по-разному.
5. **Реклама товаров без себестоимости**: их доля общей рекламы не вычитается ни из одной известной прибыли товара —
   сумма прибылей товаров больше прибыли магазина на эту долю (в golden-магазине 77,77 ₸).
6. **Версия затрат «с сегодня»** действует с начала дня — продажи, уже прошедшие сегодня, пересчитываются (spec 7.5
   говорит «с момента загрузки»).
7. **Ставки без НДС**: для акций 0-0-24 и ставок не из таблицы — пересчёт по отношению 10,9/12,5 (допущение в
   `kaspi_tariffs.py`); `DELIVERY_FACT_INCLUDES_VAT = False` — допущение. Нужна сверка с реальными актами Kaspi.
8. **База «% от оборота»** — чистые продажи всех строк (включая строки без себестоимости). Это ожидаемо?

## Новые файлы

- `server/tests/test_qa_fin_reference.py` — эталон + 65 тестов: 56 passed, 9 xfailed.
- `server/tests/test_qa_fin_reports.py` — 36 тестов: 28 passed, 8 xfailed.
- `server/tests/test_qa_fin_api.py` — 20 тестов: 12 passed, 8 xfailed.
