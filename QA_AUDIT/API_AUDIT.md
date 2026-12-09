# QA-аудит: API, интеграция Kaspi и другие интеграции (сервер, FastAPI)

Дата: 10.12.2026. Ветка `qa/autonomous-full-audit` (HEAD `ae39c22`), рабочий код не менялся. Коммитов нет.
Реального магазина Kaspi, токенов, живой модели ИИ, Apple/Google, Expo push и SMTP нет: всё внешнее подменено
(мок Kaspi `tests/kaspi_mock.py`, `httpx.MockTransport`, подмена `LiveToolPlanner._post`, подмена почты).

## Как запускалось

Из папки `server` запускались только новые файлы (полный набор тестов не запускался). Файл `QA_AUDIT\PAUSE` перед каждым запуском проверялся: его не было.

```
cd server
.venv\Scripts\python.exe -m pytest -q tests\test_qa_kaspi_sync.py tests\test_qa_api_contract.py tests\test_qa_export_xlsx.py tests\test_qa_ai_mock.py tests\test_qa_api_notify.py -p no:cacheprovider
→ 82 passed, 20 xfailed in 35.37s
```

| Файл | passed | xfail (strict) |
|---|---|---|
| `server/tests/test_qa_kaspi_sync.py` | 14 | 12 |
| `server/tests/test_qa_api_contract.py` | 26 | 2 |
| `server/tests/test_qa_export_xlsx.py` | 12 | 1 |
| `server/tests/test_qa_ai_mock.py` | 21 | 3 |
| `server/tests/test_qa_api_notify.py` | 9 | 2 |
| **Итого** | **82** | **20** |

Каждый xfail дополнительно прогонялся с `--runxfail`. Все они падают именно на проверке, которая описывает ошибку, а не на подготовке данных. Например: `assert 99 == 149`, `assert 240000 == 220000`, `assert 503 == 200`, `{"error":{"code":"internal"...}}`, `assert 429 == 200`.

## Таблица проверок

| # | Проверка | Итог | Доказательство |
|---|---|---|---|
| 1 | Все маршруты OpenAPI (110 операций) без входа → 401 в формате `{"error":{code,message,error_id}}`; кроме 12 публичных | PASS | `test_every_non_public_route_requires_auth_with_spec_error_shape`, `test_public_route_list_is_exactly_what_is_exposed_without_auth` |
| 2 | Неверный, пустой или Basic-токен → 401 | PASS | `test_garbage_and_expired_bearer_are_401` |
| 3 | Формат ошибки 422 (валидация) по spec 5.1 | **FAIL** | QA-API-8 |
| 4 | Неверный ввод → 4xx, а не 500 (ИИ, жалоба, согласие, уведомления, push-токен) | PASS | `test_validation_error_status_is_422_not_500` |
| 5 | Чужой магазин (обзор, заказы, товары, Excel, склад, деньги, Kaspi) → 403/404 | PASS | `test_other_shop_is_not_accessible`, `test_other_shop_kaspi_status_is_refused_when_kaspi_is_on` |
| 6 | Пагинация: не больше 50, курсор проходит все записи без дублей; плохие `limit` и `cursor` не роняют | PASS | `test_orders_pagination_*`, `test_products_pagination_caps_at_50` |
| 7 | OpenAPI сервера = `mobile/src/api/openapi.json`; `schema.ts` покрывает все пути и модели; все пути приложения есть на сервере | PASS (одно замечание, QA-API-23) | `test_mobile_openapi_copy_matches_live_server_schema`, `test_generated_schema_ts_covers_every_path_and_model`, `test_every_path_called_by_the_app_exists_on_the_server` |
| 8 | Kaspi: новые, принятые, выполненные, отменённые и возвращённые заказы; повторная синхронизация без дублей; возврат записан один раз | PASS | `test_resync_with_state_changes_is_idempotent`, `test_cancelled_order_has_no_sale_*` |
| 9 | Kaspi: `id` против `code` (номер кабинета хранится отдельно) | PASS | там же |
| 10 | Kaspi: поиск заказа по номеру кабинета | **FAIL** (P3) | QA-API-11 |
| 11 | Kaspi: пагинация при «странной» записи на полной странице | **FAIL** | QA-API-1 |
| 12 | Kaspi: заказ пропал из списка Kaspi | PASS (характеристика: заказ остаётся как был) | `test_order_that_disappears_from_kaspi_list_is_kept_unchanged`. **Требует решения владельца** |
| 13 | Kaspi: заголовки User-Agent `SattiSeller/1.0`, `Accept: application/vnd.api+json`, `X-Auth-Token`, фильтр `$ge`/`$le`, `page[size]=100` | PASS | `test_client_sends_user_agent_accept_and_token_header` |
| 14 | Kaspi: таймауты, 429 с Retry-After (потолок 60 с), 5xx → повторы → `KaspiUnavailable`; пауза 0,25 с между запросами | PASS | `test_timeouts_*`, `test_retry_after_*`, `test_min_interval_*` |
| 15 | Kaspi: лишняя пауза после последней попытки | **FAIL** (P3) | QA-API-9 |
| 16 | Kaspi: 200 с ответом не в JSON | **FAIL** | QA-API-6 |
| 17 | Kaspi: частичный сбой посреди загрузки (страницы сохранены, продолжение без дублей) | PASS (уже есть тест, повторно не запускался) | `test_kaspi.py::test_failure_in_the_middle_*`: NOT RUN в этом аудите |
| 18 | Kaspi: токен не расшифровывается | **FAIL** | QA-API-4. `test_decrypt_failure_raises_auth_error`: PASS |
| 19 | Kaspi: 401 → `token_invalid`, планировщик такое подключение пропускает | PASS | `test_401_on_sync_marks_token_invalid_and_scheduler_skips_it` |
| 20 | Планировщик: без `SATTI_SCHEDULER=1` не стартует; ночной проход в 03:00 по Алматы | PASS | `test_scheduler_is_off_without_env`, `test_nightly_reread_uses_almaty_clock` |
| 21 | Планировщик: справедливость очереди `sync_due` | **FAIL** | QA-API-5 |
| 22 | Время Kaspi (мс epoch) → UTC в БД | PASS | первая проверка в `test_creation_date_ms_epoch_*` |
| 23 | Время в карточке и списке заказов на SQLite | **FAIL** (зависит от пояса ОС) | QA-API-10 |
| 24 | Прайс-лист Kaspi для магазина без свежих заказов | **FAIL** | QA-API-2 |
| 25 | Один товар двумя позициями с разной ценой | **FAIL** | QA-API-3 |
| 26 | Округление `basePrice` | **FAIL** (P3) | QA-API-7 |
| 27 | Дробное количество (весовой товар) | PASS (характеристика: обрезается до целого) | `test_fractional_quantity_*`. **Требует решения владельца** |
| 28 | Уникальность заказа в БД | **FAIL** (скрытая) | QA-API-15 |
| 29 | Токен Kaspi не попадает в журнал | PASS | `test_token_never_appears_in_logs` |
| 30 | Сбой проверки токена при подключении — ничего не сохранено, 503 | PASS | `test_ping_failure_on_connect_saves_nothing` |
| 31 | Excel «Отчёт о прибыли»: листы, заголовки, имя файла латиницей, деньги числами, нет формул | PASS | `test_profit_xlsx_sheets_*`, `test_profit_xlsx_orders_sheet_*` |
| 32 | Excel: «Сводка» = `/profit-breakdown` до тиына; «Товары» = `/products` по каждому товару | PASS | `test_profit_xlsx_summary_matches_*`, `test_profit_xlsx_products_sheet_totals_match_breakdown` |
| 33 | Excel: колонки листа «Товары» сходятся со «Сводкой» и между собой | **FAIL** | QA-API-16 |
| 34 | Excel и ZIP: защита от формул (`=`, `+`, `-`, `@`, `\t`, `\r`) в названии магазина и товара, артикуле | PASS | `test_formula_injection_is_neutralised_in_profit_xlsx`, `test_my_data_zip_contents` |
| 35 | Excel: пустой период; 5 000 заказов (суммы до тиына, меньше 60 с) | PASS | `test_profit_xlsx_for_period_without_data`, `test_profit_xlsx_large_shop` |
| 36 | ZIP «Мои данные»: состав файлов, листы, кириллица, пустой аккаунт, нет токена Kaspi и price_key, демо → 403, лимит 3 в сутки | PASS | `test_my_data_zip_*`, `test_demo_cannot_download_my_data`, `test_my_data_export_rate_limit` |
| 37 | Импорт: CSV в cp1251, битый XLSX, UTF-16, XLS, PDF, пустой файл → 400; больше 5 МБ → 413; дубли; файл ошибок без формул | PASS | `test_import_*` |
| 38 | Импорт: zip-бомба и 5 000+ строк | NOT TESTED в этом аудите (есть `test_import_limits.py`, не запускался) | — |
| 39 | Сверка Kaspi Pay: сумма `Infinity` | **FAIL** | QA-API-12 |
| 40 | Сверка Kaspi Pay: нет нужных колонок → 422; разбор сумм | PASS | `test_pay_report_without_required_columns_is_422`, `test_pay_money_rounding_half_up_characterization` (QA-API-13) |
| 41 | ИИ (мок): в шаблоне нет цифр; плейсхолдеры только из фактов сервера; не больше 3 вызовов инструментов — 9 вопросов, включая отказы и казахский | PASS | `test_mock_answer_template_has_no_digits_*` |
| 42 | ИИ: без действующего согласия (условий) — 403, квота не тратится | PASS | `test_account_without_current_terms_cannot_ask` |
| 43 | ИИ: отзыв согласия | **FAIL** | QA-API-17 |
| 44 | ИИ: 30 в день, черновики в той же квоте, сброс в полночь по Алматы | PASS | `test_daily_quota_30_*`, `test_reply_draft_counts_in_the_same_quota` |
| 45 | ИИ: `GET /ai/quota` при исчерпанном лимите | **FAIL** | QA-API-18 |
| 46 | ИИ: выключатель → 503 `ai_disabled` (вопрос, ответ покупателю); карточка товара — шаблон; квота не тратится | PASS | `test_kill_switch_*` |
| 47 | ИИ: жалоба (flag) на свой ответ сохраняется с замаскированным вопросом; на чужой ход — без контекста | PASS | `test_complaint_on_*` |
| 48 | ИИ: комментарий к жалобе маскируется | **FAIL** | QA-API-19 |
| 49 | ИИ: удаление диалога удаляет ходы; чужой диалог не читается и не удаляется | PASS | `test_conversation_delete_removes_turns`, `test_foreign_conversation_*` |
| 50 | ИИ («живая» модель — фейк без сети): в запросе к модели и в журнале нет телефона, почты и ключа API; цифры модели не доходят до пользователя; плейсхолдеры подставляет сервер; число вызовов ограничено | PASS | `test_live_*` (4 теста) |
| 51 | ИИ: лимит вызовов инструментов 3 (CLAUDE.md, spec 8.2) против `TOOL_LIMIT = 6` в коде | **Требует решения владельца** | QA-API-14 |
| 52 | Push: отказ от сводки и «товара в минусе» соблюдается; демо без push; тихие часы → 09:00 Алматы; деактивированный аккаунт без push; в сводке нет данных покупателя | PASS | `test_qa_api_notify.py` (5 тестов) |
| 53 | Push: HTTP-ошибка Expo → повтор; DeviceNotRegistered → токен удаляется | PASS | `test_expo_*` |
| 54 | Push: ответ Expo не в JSON | **FAIL** | QA-API-20 |
| 55 | Почта: сбой SMTP при коде входа → 503 `mail_unavailable`; в журнале нет адреса и кода | PASS | `test_login_code_mail_failure_is_clean_503`, `test_smtp_failure_log_has_no_address_or_code` |
| 56 | Почта: сбой в ежедневной задаче хранения | **FAIL** | QA-API-21 |
| 57 | Реальный Kaspi Shop API (форматы ответов, лимиты частоты, коды ошибок) | BLOCKED | нет токена и разрешения Kaspi |
| 58 | Живая модель Anthropic (качество, токены, бюджет) | BLOCKED | живой вызов запрещён |
| 59 | Apple / Google: покупки, уведомления RTDN и App Store, `store_billing.py` | BLOCKED (только проверка входа маршрутов, п. 1) | нет магазинов приложений |
| 60 | Реальная доставка push (Expo, FCM, APNs) и SMTP | BLOCKED | — |
| 61 | `demo.py`: создание и сброс песочницы | NOT TESTED отдельно (используется фикстурой `demo` во всех тестах) | — |

## Найденные ошибки

### QA-API-1 (P0: потеря данных). Одна «странная» запись Kaspi обрывает пагинацию; в догрузке 90 дней заказы теряются навсегда
- **Где:** `server/app/kaspi.py:520` (`if len(orders) < PAGE_SIZE: break`) и `server/app/kaspi.py:591` (`if not orders or len(orders) < PAGE_SIZE`). `orders` — уже разобранный список. `KaspiClient._parse_each` пропускает записи, которые не удалось разобрать, поэтому страница из 100 записей с одной плохой даёт 99 заказов и считается последней.
- **Воспроизведение:** 150 заказов в одном окне, у одного `completionDate: "not-a-number"`. Первая синхронизация сохраняет 99 заказов вместо 149: `test_one_malformed_record_on_a_full_page_does_not_stop_first_stage`. В этапе 1 потерянные заказы подтягиваются только следующей синхронизацией, потому что окно сдвигается. В догрузке (окно от −20 до −14 дней) после трёх синхронизаций по-прежнему 99 заказов, `backfill_done=True`, остальные 50 не загрузятся никогда: `test_one_malformed_record_in_backfill_window_loses_orders_forever`.
- **Исправление:** `list_orders_page` должен возвращать число записей в ответе (`len(body["data"])`) или `meta.pageCount`, и конец списка определять по ним, а не по числу разобранных заказов.

### QA-API-2 (P1). Магазин без заказов за последние 14 дней никогда не получает прайс с остатками
- **Где:** `server/app/kaspi.py:524`: курсор ставится только по заказам этапа 1, догрузка его не двигает. `server/app/kaspi.py:623`: `refresh_before_price` при `cursor_ms is None` возвращает False, и `/v1/kaspi/price/...` отвечает 503.
- **Воспроизведение:** заказы только 30–40-дневной давности (или заказов нет вовсе, новый продавец). Синхронизация, импорт прайса, код склада PP1. `GET price_url` → **503** навсегда: `test_price_feed_works_for_shop_without_recent_orders`. Снятия с продажи и остатки в Kaspi не уходят.
- **Исправление:** после успешного прохода ставить курсор и при пустом результате (например, `max(cursor, since_ms)` или отдельный признак «первая загрузка завершена»). В `refresh_before_price` проверять этот признак, а не наличие курсора.

### QA-API-3 (P0: неверные деньги, редкий случай). Один товар двумя позициями с разной ценой — выручка искажается
- **Где:** `server/app/kaspi.py:257`: `fresh[product.id] = (q0 + qty, price)`. Количество суммируется, а цена берётся у последней позиции.
- **Воспроизведение:** позиции K0×1 по 1 000 ₸ и K0×1 по 1 200 ₸. В базе 2 шт. × 1 200 = **2 400 ₸ вместо 2 200 ₸**: `test_same_product_in_two_entries_with_different_prices_keeps_revenue`.
- **Исправление:** хранить позиции Kaspi по `entry_id` (отдельные `OrderItem`) или хранить сумму и средневзвешенную цену в тиынах, без потери остатка. Бывает ли такое у реального Kaspi (акция, разные продавцы), нужно проверить на реальном магазине.

### QA-API-4 (P2). Ключ Kaspi не расшифровывается — продавец ничего не видит, ошибка повторяется каждые 15 минут
- **Где:** `server/app/kaspi.py:884`: `client_for` бросает `KaspiAuthError` до `sync()`. В итоге «token_invalid», но `conn.status` остаётся `active`, а `last_error` — пустым.
- **Воспроизведение:** `test_token_decrypt_failure_is_visible_to_the_seller` (после ротации `SATTI_KASPI_KEY` без старого ключа).
- **Исправление:** в `sync_due` и в ночном проходе при `KaspiAuthError` из `client_for` записывать `last_error`. Статус `token_invalid` не ставить автоматически: это ошибка сервера, а не продавца. Отправлять письмо владельцу через `owner_alerts`.

### QA-API-5 (P2, при росте числа магазинов). Голодание очереди синхронизации
- **Где:** `server/app/kaspi.py:873`: `select(...).limit(limit)` без `order_by`. При ошибке (`unavailable` или `error`) `last_sync_at` не меняется, и сбойные подключения снова попадают в первые 50.
- **Воспроизведение:** `limit=1`, первое подключение всегда отвечает «Kaspi недоступен». За три прохода второе не синхронизировано ни разу: `test_failing_connections_do_not_starve_others`.
- **Исправление:** `order_by(KaspiConnection.last_sync_at.asc().nullsfirst())` и отдельное поле `last_attempt_at` с отсрочкой (backoff) для сбойных подключений.

### QA-API-6 (P2). Kaspi или прокси ответили 200 не в JSON → 500 «internal»
- **Где:** `server/app/kaspi_client.py:207`: `resp.json()` без перехвата. `ValueError` не относится к `KaspiError`: ручная синхронизация отдаёт 500, `last_error` не пишется.
- **Воспроизведение:** `test_non_json_200_from_kaspi_is_a_clean_502` (страница техработ в HTML).
- **Исправление:** `try: body = resp.json() except ValueError: raise KaspiUnavailable("ответ не JSON")` (с повтором) или `KaspiError`.

### QA-API-7 (P3). `basePrice` округляется банковским `round()`
- **Где:** `server/app/kaspi_client.py:155` (так же устроено `deliveryCostForSeller`). Через float: 100,5 → 100, а правило денег — ROUND_HALF_UP (101).
- **Тест:** `test_base_price_rounding_is_half_up`. Цены Kaspi обычно целые, поэтому P3.
- **Исправление:** `Decimal(str(v)).quantize(Decimal(1), ROUND_HALF_UP)`.

### QA-API-8 (P2). Ошибки валидации 422 — не в формате spec 5.1; приложение их не разбирает
- **Где:** `server/app/main.py:55`: обработчик есть только для `ApiError`, а `RequestValidationError` отдаёт `{"detail":[...]}` (8 публичных маршрутов и все тела запросов). В приложении `mobile/src/api/client.ts:49` и `:221`: `body?.error.code` — при `body.error === undefined` получается **TypeError** вместо `ApiError`, и пользователь видит «неизвестную ошибку» (например, токен Kaspi короче 8 знаков, вопрос ИИ длиннее 500).
- **Тест:** `test_validation_error_uses_spec_error_shape`.
- **Исправление:** `app.add_exception_handler(RequestValidationError, ...)` → `{"error":{"code":"validation","message": <по-русски>,"error_id"}}`. В клиенте — `body?.error?.code`.

### QA-API-9 (P3). Клиент Kaspi спит после последней неудачной попытки
- **Где:** `server/app/kaspi_client.py:204` и `:214`: `_backoff` вызывается и после 4-й попытки (+8 с; с Retry-After — до +60 с), в том числе внутри HTTP-запроса «Синхронизировать».
- **Тест:** `test_no_sleep_after_the_last_attempt`.
- **Исправление:** не вызывать `_backoff`, если `attempt == max_attempts - 1`.

### QA-API-10 (P2; на продакшене с PostgreSQL не проявляется). Время заказа на SQLite сдвинуто на пояс ОС сервера
- **Где:** `server/app/reports.py:748` и `:784`: `o.created_at.astimezone(data.tz)`. SQLite возвращает время без пояса, и Python считает его местным временем ОС, а не UTC. При этом `local_day()` (`reports.py:159`) считает его UTC, поэтому дата в карточке и дата в отчётах расходятся.
- **Воспроизведение (ноутбук владельца, Windows, Central Asia Standard Time):** заказ в 19:30 UTC показан как `2026-12-06T18:30+05:00` вместо `2026-12-07T00:30+05:00`. Тест: `test_creation_date_ms_epoch_is_utc_and_local_day_is_almaty` (xfail только если пояс ОС не UTC). Это тот самый сервер, через который владелец смотрит демо на iPhone.
- **Исправление:** везде `_aware(dt).astimezone(tz)`, как в `local_day`.

### QA-API-11 (P3). Поиск заказа чувствителен к регистру
- **Где:** `server/app/reports.py:719`: запрос переводится в нижний регистр (`q`), а `o.number` и `kaspi_code` — нет. Реальные номера Kaspi цифровые, поэтому P3.
- **Тест:** `test_order_search_by_cabinet_code_is_case_insensitive`.
- **Исправление:** `.lower()` у номера и кода.

### QA-API-12 (P2). Сверка Kaspi Pay: сумма `Infinity` или `inf` → 500
- **Где:** `server/app/kaspi_pay.py:88`: `int(Decimal('Infinity'))` бросает `OverflowError`, а в `parse_pay` перехватывается только `ValueError`. Огромные значения (`1e30`) тоже не ограничены (BigInteger).
- **Тест:** `test_pay_report_with_infinite_amount_is_not_500`.
- **Исправление:** `if not dec.is_finite() or abs(dec) > LIMIT: raise ValueError`.

### QA-API-13 (P3). Сверка Kaspi Pay округляет полтиына к чётному
- **Где:** `server/app/kaspi_pay.py:88`: `to_integral_value()` по умолчанию использует ROUND_HALF_EVEN (`"0,005"` → 0 вместо 1).
- **Тест (характеристика, PASS):** `test_pay_money_rounding_half_up_characterization`.
- **Исправление:** `quantize(Decimal(1), ROUND_HALF_UP)`.

### QA-API-14 (Требует решения владельца). Лимит вызовов инструментов ИИ: 6 в коде, 3 в правилах
- **Где:** `server/app/ai.py:49`: `TOOL_LIMIT = 6` с пометкой «решение владельца по итогам G». CLAUDE.md («не больше 3 вызовов») и spec 8.2 не обновлены. Кроме того, `toolCalls` в ответе (`ai.py:1349`) складывает вызовы мок-инструментов сервера и вызовы модели, поэтому в живом режиме может показать до 9.
- **Нужно:** подтвердить 6 и обновить CLAUDE.md и spec или вернуть 3. В мок-режиме ограничение 3 соблюдается (п. 41).

### QA-API-15 (P2, скрытая). В БД нет уникальности номера заказа в магазине
- **Где:** `server/app/models.py:182` (`number` — обычный индекс) и миграция `9b8f1d579484`. Дубли не появляются только благодаря `threading.Lock` в памяти процесса (`kaspi.py`, `_SHOP_LOCKS`). Сейчас Dockerfile запускает один процесс uvicorn. При двух процессах или серверах, или при ручном запуске `python -m app.scheduler` рядом с сервером возможны двойные заказы, то есть двойная выручка.
- **Тест:** `test_order_number_is_unique_per_shop_in_db`.
- **Исправление:** миграция `UniqueConstraint("shop_id", "number")` (сначала проверить, что дублей нет), блокировка в БД (`SELECT … FOR UPDATE` или advisory lock).

### QA-API-16 (P2). Excel «Отчёт о прибыли»: колонки листа «Товары» не сходятся
- **Где:** `server/app/exports.py:121` и ниже: себестоимость, комиссия и доставка считаются по всем `is_sale`-фактам, включая возвращённые единицы, а «Чистые продажи» и «Прибыль» берутся из `product_stats` (за вычетом возвратов и с распределённой рекламой).
- **Воспроизведение (демо, 30 дней):** сумма «Себестоимость» на «Товарах» = 284 065 ₸, в «Сводке» — 260 365 ₸. Комиссия: 59 243,75 ₸ против 54 560 ₸. В строке D002 38 400 − 22 320 − 4 800 − 900 − 0 = 10 380 ₸, а «Прибыль» = 7 242,64 ₸ (реклама не показана). Тест: `test_profit_xlsx_products_columns_reconcile_with_summary`. Продавец не может сверить файл.
- **Исправление:** брать колонки из того же расчёта, что `product_stats` (за вычетом возвратов), и добавить колонку «Реклама (распределено)». Колонки или примечание — **Требует решения владельца**.

### QA-API-17 (P1: приватность и требования магазинов). Отзыв согласия на ИИ ничего не делает
- **Где:** `server/app/auth.py:123–138`: `ai_consent_state` проверяет только `terms_version`. `set_ai_consent(False)` пишет `ai_consent_revoked_at`, но на доступ это не влияет, и ответ — `consent_active: true`. В приложении экрана отзыва нет (`useAIConsent` используется только в тестах). Политика (spec-2.1, стр. 1203 и 1259) обещает: «Согласие можно отозвать: Профиль → «Помощник: доступ к данным»».
- **Тест:** `test_revoking_ai_consent_blocks_assistant`.
- **Исправление:** учитывать `ai_consent_revoked_at` в `ai_consent_state` и добавить переключатель в профиль. Или изменить текст политики. После К-24 — **Требует решения владельца**.

### QA-API-18 (P2). `GET /v1/ai/quota` при исчерпанном лимите отвечает 429
- **Где:** `server/app/api.py:1764` вызывает `check_quota`, который бросает 429 (`ai.py:1229`) вместо `remaining: 0`.
- **Тест:** `test_quota_endpoint_reports_zero_when_exhausted`.
- **Исправление:** отдельная функция `quota_remaining()` без исключения.

### QA-API-19 (P2: приватность). Комментарий к жалобе на ответ ИИ не маскируется
- **Где:** `server/app/ai.py:1600`: `comment` сохраняется как есть (вопрос маскируется). В комментарии телефон покупателя виден в админке.
- **Тест:** `test_complaint_comment_is_masked`.
- **Исправление:** `mask_text(comment)`.

### QA-API-20 (P2). Push: после ответа Expo не в JSON уже доставленные уведомления отправляются повторно
- **Где:** `server/app/push.py:135` (`r.json()`) и `:163`: перехватывается только `httpx.HTTPError`. Исключение выходит из `dispatch_due` до общего `db.commit()`, и `sent_at` уже отправленных сообщений теряется.
- **Тест:** `test_non_json_expo_reply_does_not_resend_delivered_messages`.
- **Исправление:** перехватывать `Exception` на сообщение и делать `commit` после каждого сообщения или каждой пачки.

### QA-API-21 (P2). Сбой почты останавливает ежедневную задачу хранения для всех магазинов
- **Где:** `server/app/billing.py:367` (`_notify` → `send_notice_email` без `try`). `MailError` прерывает `run_retention`, и остальные магазины остаются без писем и без удаления на 90-й день. Если сбой случился после `delete_shop_data`, событие «deleted» не записывается.
- **Тест:** `test_retention_mail_failure_for_one_shop_does_not_stop_others` (из двух писем отправлено одно, проход упал).
- **Исправление:** `try/except MailError` по каждому магазину с повтором на следующий день (событие не записывать или записывать отдельно).

### Мелкие замечания (P3, без отдельных тестов)
- **QA-API-22.** `server/app/exports.py:39`: в `_FORMULA_PREFIXES` нет `\n`, а `imports.csv_safe` и spec 7.6 его включают. Формулы Excel так не запускаются, но поведение двух мест расходится.
- **QA-API-23.** `/v1/analytics/batch` скрыт из OpenAPI (`include_in_schema=False`), а приложение его вызывает. Тип для него не генерируется, что противоречит правилу «типы API — только из OpenAPI».
- **QA-API-24.** `server/app/kaspi.py:723`: `date.today()` — дата ОС сервера, а не Алматы (атрибут `date` прайс-листа около полуночи).
- **QA-API-25.** В `KASPI_TEST.md` §5 сказано: «каждую ночь… перечитывание заказов за 60 дней». Код (`refresh_open_orders`) перечитывает только незавершённые заказы и заказы в окне возврата (выдача + 17 дней). Нужно привести документ к коду.
- **QA-API-26.** Курсор заказов и товаров — это смещение (`offset`). Если между страницами пришли новые заказы, записи могут повториться или пропасть. spec 5.1 требует «курсором».
- **Наблюдение (не ошибка).** `GET /shops/{id}/kaspi/connection` при выключенном Kaspi отвечает `{"enabled": false}` для любого `shop_id`, без проверки доступа. Данных магазина в ответе нет.

## Требует решения владельца
1. Заказ пропал из списка Kaspi (п. 12): сейчас он остаётся у нас как был. Помечать ли такой заказ или перечитывать его по id?
2. Весовые товары (`unitType=MEASURABLE`, дробное `quantity`): сейчас 1,5 превращается в 1, а строка «1.5» вообще пропускается вместе с выручкой позиции. Модель хранит `qty` целым.
3. QA-API-14 (лимит инструментов 3 или 6), QA-API-16 (колонки Excel), QA-API-17 (отзыв согласия на ИИ после К-24).

## Новые файлы
`server/tests/test_qa_kaspi_sync.py`, `server/tests/test_qa_api_contract.py`, `server/tests/test_qa_export_xlsx.py`, `server/tests/test_qa_ai_mock.py`, `server/tests/test_qa_api_notify.py`. Рабочий код не менялся. Сетевых вызовов нет: Kaspi — `MockTransport`, ИИ — подмена `_post`, Expo — `push.transport`, почта — outbox и подмена `smtplib`.
