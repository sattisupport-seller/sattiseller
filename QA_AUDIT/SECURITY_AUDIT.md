# Аудит безопасности Satti Seller (сервер FastAPI + приложение Expo)

Дата: 10.12.2026. Ветка `qa/autonomous-full-audit`. Код продукта не менялся, коммитов нет.
Проверки только локальные: TestClient, временная SQLite из `tests/conftest.py`, моки Kaspi/Apple/Google. К удалённым адресам запросов не было.
Значения из `.env` и `secrets/` не выводились: проверялось только, есть ли они.

## Итог

- **P0 нет.** Ни один маршрут не отдаёт и не меняет данные чужого аккаунта или демо-сессии. Обхода входа не найдено, токен Kaspi нигде не утекает.
- **P1: 1 находка.** QA-SEC-1: за Caddy в `docker-compose.yml` все клиенты получают один и тот же адрес. Лимиты по адресу становятся общими на весь сервис, и сервис легко положить (DoS).
- **P2: 3 находки.** Повтор `id_token` Apple/Google, повтор refresh-токена не гасит цепочку сессий, заблокированный пользователь входит.
- **P3: 13 находок.** Ужесточение и информация.
- Новые тесты: 4 файла, **70 прошли, 6 xfail (strict)**, полный набор тестов не запускался.

## Таблица проверок

| # | Проверка | Результат | Доказательство |
|---|---|---|---|
| 1 | Код из почты: одноразовый, срок 10 мин, 5 попыток на код, привязан к адресу | PASS | `test_qa_sec_authn.py::test_login_code_is_single_use`, `test_login_code_expires`, `test_login_code_burns_after_max_attempts_even_if_then_correct`, `test_code_is_bound_to_email` |
| 2 | Лимит запросов кода (5 в час на адрес, 20 в час на IP) | PASS | `test_code_requests_are_limited_per_email`, `test_qa_sec_web.py::test_spoofed_xff_does_not_bypass_code_ip_limit` |
| 3 | Коды и токены хранятся только как HMAC-хеши | PASS | `test_codes_and_tokens_are_stored_only_as_hashes`; `security.py:182-195` |
| 4 | Энтропия токенов (256 бит), уникальность, срок доступа 15 мин | PASS | `test_session_tokens_have_enough_entropy_and_are_unique` |
| 5 | Выход гасит токены доступа и обновления | PASS | `test_logout_revokes_access_and_refresh` |
| 6 | Ротация refresh, старый refresh не работает, типы токенов не взаимозаменяемы, истёкшие токены отклоняются | PASS | `test_refresh_rotates_and_old_refresh_is_dead`, `test_token_types_are_not_interchangeable`, `test_expired_*` |
| 7 | Повтор украденного refresh гасит всю цепочку | **FAIL** (QA-SEC-3) | `test_refresh_reuse_kills_whole_session_family` (xfail) |
| 8 | Удаление аккаунта гасит все сессии на всех телефонах | PASS | `test_account_deletion_kills_all_sessions` |
| 9 | Код удаления: другое назначение, 5 попыток | PASS | `test_login_code_is_not_a_delete_code`, `test_delete_code_attempts_are_limited` |
| 10 | Заблокированный пользователь не может войти | **FAIL** (QA-SEC-4) | `test_blocked_user_cannot_obtain_new_session` (xfail) |
| 11 | Apple/Google: подпись RS256, `alg=none` и HS256 с открытым ключом, kid, обязательные `exp/iat/sub/aud/iss`, чужой `iss`, неверный nonce | PASS | `test_apple_alg_none_is_refused`, `test_apple_hs256_with_public_key_confusion_is_refused`, `test_apple_missing_or_unknown_kid_is_refused`, `test_apple_required_claims[5]`, `test_apple_google_token_on_apple_endpoint_is_refused`, `test_apple_wrong_nonce_is_refused`. Ещё есть `tests/test_social_auth.py` (aud/iss/exp) |
| 12 | Защита от повтора `id_token` (nonce или jti) | **FAIL** (QA-SEC-2) | `test_apple_id_token_cannot_be_replayed` (xfail) |
| 13 | IDOR: 50 маршрутов с `shop_id` A под токеном B | PASS | `test_qa_sec_idor.py::test_b_cannot_touch_a_via_a_shop_path`: везде 403/404, данные A не изменились |
| 14 | IDOR: объекты A (товар, заказ, версия затрат, расход, импорт, диалог ИИ) под магазином B | PASS | `test_b_cannot_touch_a_objects_through_own_shop_path` (≥20 маршрутов), `test_ai_conversation_by_id_is_private`, `test_ai_feedback_with_foreign_turn_does_not_copy_question` |
| 15 | Выгрузка «Мои данные» содержит только свои данные | PASS | `test_user_data_export_contains_only_own_data` |
| 16 | Изоляция демо (X-Device-Id): демо и демо, демо и аккаунт, шаблон демо | PASS | `test_demo_sessions_are_isolated_from_each_other_and_from_accounts`, `test_demo_template_shop_is_not_reachable` |
| 17 | Админка: для не-владельца 404, без 2FA 403, поддельная или чужая `X-Admin-Session` 403, шаг TOTP одноразовый, выход гасит сессию админки | PASS | `test_admin_routes_are_hidden_for_regular_user`, `test_admin_requires_2fa_session_even_for_owner_email`, `test_admin_session_token_dies_with_login_session` |
| 18 | Kaspi: маршруты только для владельца; один магазин Kaspi = один аккаунт | PASS | `test_qa_sec_kaspi_data.py::test_kaspi_routes_are_owner_only`, `test_same_kaspi_seller_cannot_be_bound_to_second_account` |
| 19 | Токен Kaspi: Fernet в базе, открытого текста нет ни в одной таблице; токена нет в ответах (статус, синхронизация, /me, /shops, выгрузка ZIP, админка) и в журнале | PASS | `test_kaspi_token_encrypted_at_rest_and_never_returned` (обход всех таблиц и caplog) |
| 20 | Отклонённый токен Kaspi не возвращается в ответе и не пишется в журнал | PASS | `test_rejected_kaspi_token_is_not_echoed_or_logged` |
| 21 | Нет ключа Kaspi: продакшен не стартует; неверный ключ: отказ без текста токена | PASS | `test_production_refuses_kaspi_without_key`, `test_decrypt_with_wrong_key_fails_closed`; `config.py:42-43` |
| 22 | Прайс-лист Kaspi только по секрету (`price_key` ≥ 32 знака, `compare_digest`) | PASS | `test_price_list_needs_secret_key` |
| 23 | Удаление аккаунта удаляет всё, что связано с пользователем и магазином (обход всех таблиц) | PASS | `test_account_deletion_leaves_no_rows_referencing_user_or_shop`. Остаётся только `audit_events` (id без ПДн), см. QA-SEC-15 |
| 24 | SQL-инъекции | PASS (ревью + тесты) | Сырые SQL только в `demo_template.py:59`: константы и bind-параметры. `sqlfuncs.py` регистрирует чистые функции. Остальное — ORM. Ещё есть `tests/test_qa_security.py` (SQLI-нагрузки) |
| 25 | Path traversal в статике, выгрузках, импорте | PASS | `test_static_routes_have_no_path_traversal`. Имена файлов выгрузок строит сервер (`exports.py:179`), импорт ничего не пишет на диск |
| 26 | ZIP-slip, zip-бомба, XXE | PASS (ревью) | ZIP только читается в память с лимитом распаковки (`imports.py:75-99`), XML Kaspi разбирается через `defusedxml` (`kaspi.py:19`) |
| 27 | Формулы в Excel | PASS | `test_excel_export_neutralises_formulas` (`=`, `+`, `-`, `@` в названии, SKU, категории, номере заказа) |
| 28 | Внедрение заголовков (CRLF в `period` выгрузки) | PASS | `test_export_period_cannot_inject_headers[4]` |
| 29 | XSS на веб-страницах и в админке | PASS | `test_delete_account_form_escapes_email`. `static/admin.js`: все вставки через `esc()`, CSP `script-src 'self'` |
| 30 | Перечисление аккаунтов через веб-удаление | PASS | `test_delete_account_start_does_not_reveal_registration`, `test_web_delete_confirm_wrong_code_does_not_delete` |
| 31 | SSRF | PASS (ревью), см. QA-SEC-10 | URL из ввода пользователя нет. Хосты Kaspi, Apple, Google и Expo фиксированы. В путь запроса к API магазинов попадает идентификатор покупки без проверки |
| 32 | CORS (чужой Origin, credentials) | PASS | `test_cors_does_not_allow_foreign_origin` |
| 33 | Заголовки безопасности (nosniff, DENY, CSP) | PASS | `test_security_headers_present[5]`. HSTS ставит Caddy (`deploy/Caddyfile:11`) |
| 34 | Cookie | PASS | `test_no_cookies_are_set_by_auth`: сессия — только Bearer |
| 35 | Подмена X-Forwarded-For (без доверенного прокси и левый хоп при доверенном) | PASS | `test_spoofed_xff_does_not_bypass_code_ip_limit`, `test_left_spoofed_hop_is_ignored_behind_trusted_proxy` |
| 36 | Адрес клиента в боевой конфигурации (`docker-compose.yml`) | **FAIL** (QA-SEC-1) | `test_compose_proxy_setting_distinguishes_clients` (xfail) |
| 37 | Ответ 500 без внутренних деталей | PASS | `test_server_error_response_has_no_internals` |
| 38 | Отчёты об ошибках: маскировка email, телефона, карты, ИИН | PASS | `test_client_error_report_masks_personal_data` |
| 39 | Отчёты об ошибках: маскировка токенов | **FAIL** (QA-SEC-6) | `test_client_error_report_masks_bearer_tokens` (xfail) |
| 40 | Проверка часового пояса (POST / PATCH) | POST PASS, **PATCH FAIL** (QA-SEC-5) | `test_create_shop_rejects_bad_timezone`, `test_patch_shop_rejects_bad_timezone` (xfail). Проба: PATCH `../../etc/passwd` → 200, затем `/overview` → 500 |
| 41 | Журналы: нет токенов, кодов, email, телефонов, имён | PASS с замечанием (QA-SEC-14) | Ревью всех `log.*` в `server/app`. caplog в тестах Kaspi. В журнал попадают номера заказов Kaspi и до 300 знаков тела ошибки Kaspi |
| 42 | Поиск секретов (gitleaks) | PASS | `gitleaks.exe detect --no-banner --redact --source .`: 361 коммит, **no leaks found** (`QA_AUDIT/evidence/sec/gitleaks.txt`) |
| 43 | Секреты в приложении (EXPO_PUBLIC_*, ключи в src/app.json/eas.json) | PASS | В приложении только `EXPO_PUBLIC_API_URL`, `EXPO_PUBLIC_EMAIL_LOGIN` (в eas.json `0`) и публичные Google client ID. grep `sk-ant`, `AIza`, `BEGIN … PRIVATE`, `api_key=`, `secret=`: совпадений нет |
| 44 | Токены в приложении только в Keychain/Keystore | PASS (ревью) | `mobile/src/lib/storage.ts`: `expo-secure-store`, `localStorage` только для web-dev. Логов токенов (`console.*`) в `src` нет |
| 45 | Статический анализ (bandit `-ll`) | PASS | `.venv\Scripts\python.exe -m bandit -r app -ll -q`: находок уровня medium/high нет (`evidence/sec/bandit.txt`) |
| 46 | Зависимости Python (pip-audit) | FAIL (P3, QA-SEC-17) | 36 уязвимостей: `filelock 4.2.12` (30), `pip 25.0.1` (6). Это инструменты окружения, а не `requirements.txt` (`evidence/sec/pip_audit.txt`) |
| 47 | Зависимости приложения (`npm audit --omit=dev`) | FAIL (P3, QA-SEC-17) | 18 moderate: glob/minimatch в цепочке `expo-router → @testing-library/react-native → jest`, в сборку не попадают (`evidence/sec/npm_audit.txt`) |
| 48 | Документация API в продакшене | FAIL (P3, QA-SEC-8) | Проба: `/v1/docs` 200, `/v1/openapi.json` 200 |
| 49 | Один пробный период на телефон (DeviceCheck / Play Integrity) в режиме `store` | BLOCKED | Нужны ключи Apple и Google и настоящие устройства. Режим `fake` покрыт существующими тестами |
| 50 | Настоящие Apple/Google JWKS, обмен и отзыв токена Apple | BLOCKED | Нужны аккаунты владельца и сеть. Проверено на своих RSA-ключах и моках |
| 51 | TLS, HSTS, Caddy на настоящем сервере | NOT TESTED | Нет Docker, домена и сервера. Только ревью `deploy/Caddyfile` |
| 52 | Гонка параллельных refresh | NOT TESTED (ревью) | На SQLite через TestClient параллельность не воспроизвести, см. QA-SEC-7 |

Команды:
```
cd server; .venv\Scripts\python.exe -m pytest -q tests\test_qa_sec_idor.py tests\test_qa_sec_authn.py tests\test_qa_sec_kaspi_data.py tests\test_qa_sec_web.py -rx
  → 70 passed, 6 xfailed (QA_AUDIT/evidence/sec/pytest_qa_sec.txt)
C:\Users\user\tools\gitleaks\gitleaks.exe detect --no-banner --redact --source .   → no leaks found
cd server; .venv\Scripts\python.exe -m bandit -r app -ll -q                          → 0 issues
cd server; .venv\Scripts\python.exe -m pip_audit                                    → 36 known vulns in 2 packages (filelock, pip)
cd mobile; npm audit --omit=dev                                                     → 18 moderate
```

## Находки

### QA-SEC-1 (P1). За Caddy все клиенты получают один адрес: лимиты по адресу общие на весь сервис
- **Где:** `deploy/docker-compose.yml:29` (`SATTI_TRUSTED_PROXIES: caddy`); `server/app/ratelimit.py:151-172`; `server/Dockerfile:39` (`--proxy-headers` без `--forwarded-allow-ips`).
- **Суть:** `client_ip()` сравнивает `request.client.host`, то есть IP контейнера Caddy (например `172.18.0.3`), со строкой `caddy`. Имя не резолвится, совпадения нет, и `X-Forwarded-For` игнорируется. uvicorn тоже не подставляет адрес клиента: по умолчанию он доверяет только `127.0.0.1`. В итоге все запросы из интернета считаются запросами с одного адреса. Затронуты лимиты:
  - `SATTI_IP_REQUESTS_PER_MINUTE=300` на весь сервис (`iplimit.py`);
  - 20 новых демо в час на весь сервис;
  - 20 запросов кода в час;
  - 60 отчётов об ошибках в час;
  - лимиты веб-удаления и аналитики.

  Один клиент, отправив больше 300 запросов в минуту, получает 429 для всех продавцов. Даже без атаки обычная нагрузка упрётся в 300 запросов в минуту на всех.
- **Воспроизведение:** `tests/test_qa_sec_web.py::test_compose_proxy_setting_distinguishes_clients` (xfail strict): два разных `X-Forwarded-For` от адреса Caddy дают один `client_ip`.
- **Исправление:** задавать в `SATTI_TRUSTED_PROXIES` IP или подсеть (например фиксированный `ipv4_address` Caddy в сети compose или CIDR сети) и сравнивать через `ipaddress.ip_network`. Либо резолвить имена при старте. Добавить проверку в `production_config_problems()`: значение должно разбираться как IP или CIDR.

### QA-SEC-2 (P2). Повтор `id_token` Apple/Google: nonce необязателен и не выдаётся сервером
- **Где:** `server/app/social_auth.py:103-106`, `SocialIn.nonce` (`:134`).
- **Суть:** nonce проверяется, только если клиент сам его прислал. Значение берётся из того же токена, поэтому сервер ничего не привязывает к своей выдаче. Перехваченный `id_token` (логи прокси, вредоносная библиотека на телефоне) можно предъявлять до `exp`, обычно 10 минут – 1 час, и получать новые сессии.
- **Воспроизведение:** `test_qa_sec_authn.py::test_apple_id_token_cannot_be_replayed` (xfail): один токен дважды даёт 200.
- **Исправление:** сервер выдаёт одноразовый nonce (`POST /auth/nonce`, срок 5 минут, хранится хешем), приложение передаёт его в Apple и Google, при входе nonce обязателен и гасится. Дополнительно можно не принимать повтор пары (`sub`, `iat`) или `jti` в пределах `exp`.

### QA-SEC-3 (P2). Повтор использованного refresh-токена не гасит цепочку
- **Где:** `server/app/api.py:257-268` (`auth_refresh`).
- **Суть:** если злоумышленник первым обновит украденный refresh, владелец получит 401. Но и в обратном порядке повторное предъявление старого refresh лишь даёт 401 и не отзывает новую пару. Признак кражи теряется. Кроме того, проверка и отзыв не атомарны: `sess.revoked = True` без `UPDATE … WHERE revoked = false`, поэтому два параллельных запроса с одним refresh могут оба получить новые пары (см. QA-SEC-7).
- **Воспроизведение:** `test_refresh_reuse_kills_whole_session_family` (xfail).
- **Исправление:** хранить `family_id` у сессий. При предъявлении отозванного refresh отзывать все сессии семейства (RFC 9700 §4.14.2). Ротацию делать атомарным `UPDATE sessions SET revoked = true WHERE id = :id AND revoked = false` и проверять rowcount.

### QA-SEC-4 (P2). Заблокированный пользователь продолжает входить
- **Где:** `server/app/api.py:219-254` (`auth_email_verify`), `server/app/social_auth.py:142-163`, `server/app/auth.py:66-80`.
- **Суть:** `blocked_at` проверяется только в `shop_for()`. Вход по коду, Apple и Google выдаёт токены, работают `/me`, `/ai/consent`, `/devices/push-token`, `/me/support-access`. Данные магазина закрыты, поэтому это P2, а не P1.
- **Воспроизведение:** `test_blocked_user_cannot_obtain_new_session` (xfail): verify → 200.
- **Исправление:** при входе отвечать 403 `account_blocked` (тот же экран в приложении). Удаление аккаунта при блокировке по правилам магазинов должно оставаться доступным: выдавать ограниченную сессию только для удаления или использовать веб-форму `/delete-account`.

### QA-SEC-5 (P3). PATCH `/shops/{id}` не проверяет часовой пояс
- **Где:** `server/app/api.py:568-580`. Для сравнения: POST проверяет в `:548-551`.
- **Суть:** владелец может сохранить `../../etc/passwd` или `Mars/Olympus`, после чего отчёты его магазина отвечают 500. Фоновые задачи с отчётами (`reports.warm_recent`, недельная сводка) ловят ошибку на каждом магазине, поэтому страдает только сам магазин. Чтения файла нет: `ZoneInfo` отклоняет пути.
- **Воспроизведение:** `test_patch_shop_rejects_bad_timezone` (xfail). Проба: PATCH → 200, `/overview` → 500.
- **Исправление:** вынести проверку `resolve("7d", tz)` из `shops_create` в валидатор `ShopPatch.timezone` или проверять по `zoneinfo.available_timezones()`.

### QA-SEC-6 (P3). Маскировка в отчётах об ошибках не скрывает токены
- **Где:** `server/app/errorlog.py:107`, `server/app/privacy.py:76-85`.
- **Суть:** `mask_text` скрывает email, телефон, карту, ИИН и адрес, но не `Bearer …`, JWT (`eyJ…`) и длинные base64url-строки. Клиент сейчас отправляет `e.message`; если в будущем там окажется токен, он попадёт в `app_errors` и админку. Это нарушит правило CLAUDE.md «в отчётах об ошибках нет токенов».
- **Воспроизведение:** `test_client_error_report_masks_bearer_tokens` (xfail).
- **Исправление:** в `mask_text` или отдельно в `record_error` заменять `(?i)bearer\s+\S+`, `eyJ[\w-]+\.[\w-]+\.[\w-]*` и строки `[A-Za-z0-9_-]{32,}` на `[токен]`.

### QA-SEC-7 (P3). Гонка при обновлении токена
- **Где:** `server/app/api.py:262-266`.
- **Суть:** чтение `revoked`, затем запись без условия. Детали и исправление — в QA-SEC-3. Не воспроизводилось: SQLite + TestClient.

### QA-SEC-8 (P3). Swagger и OpenAPI открыты в продакшене
- **Где:** `server/app/main.py:47-55`.
- **Суть:** `/v1/docs` и `/v1/openapi.json` отвечают 200 без входа. Карта всех 88 операций упрощает разведку.
- **Исправление:** при `SATTI_ENV=production` задавать `docs_url=None`, `openapi_url=None` или закрыть пути в Caddy. Генерацию типов приложения (CLAUDE.md: «типы — только из OpenAPI») делать из локального файла.

### QA-SEC-9 (P3). X-Device-Id — фактически пароль демо-сессии; генерируется `Math.random`
- **Где:** `mobile/src/api/client.ts:102-111`, `server/app/api.py:282-317`.
- **Суть:** кто знает X-Device-Id, тот получает токены того же демо-магазина. Это подтверждено пробой: повторный `/demo/session` с тем же ID даёт тот же магазин. ID строится через `Math.random()`, а это не криптостойкий генератор. Данные демо вымышленные, но продавец может внести в демо свои закупочные цены.
- **Исправление:** `expo-crypto` `getRandomBytes(16)` или `randomUUID()`. На сервере принимать только hex/UUID длиной ≥ 32.

### QA-SEC-10 (P3). Идентификатор покупки подставляется в URL API магазинов без проверки
- **Где:** `server/app/store_billing.py:173` (`/inApps/v1/subscriptions/{transaction_id}`), `:246` (`…/tokens/{purchase_token}`); вход: `PurchaseVerifyIn.purchase_id` до 1024 знаков.
- **Суть:** символы `../`, `?`, `#` меняют путь или запрос к `api.storekit.itunes.apple.com` и `androidpublisher.googleapis.com`, а запрос уходит с нашими ключами. Хост фиксирован, ответ проходит разбор подписки. Опасность низкая, но это лишняя поверхность SSRF.
- **Исправление:** Apple — только `^\d{1,32}$`. Google — `^[A-Za-z0-9._-]{1,512}$` и `urllib.parse.quote(…, safe="")`.

### QA-SEC-11 (P3). `/v1/store/apple/notifications` без проверки подписи и без лимита
- **Где:** `server/app/api.py:921-925`, `server/app/store_billing.py:128-138, 365-375`, `server/app/iplimit.py:194` (`/v1/store/` исключён из лимита).
- **Суть:** решения о доступе принимаются по повторному запросу к Apple, это правильно. Но любой может слать поддельные уведомления со случайным `notificationUUID`: каждое порождает запрос к App Store API (расход квоты Apple) и строку в `store_notifications`.
- **Исправление:** проверять JWS уведомления (цепочка x5c до Apple Root CA G3 или библиотека `app-store-server-library`) до любых действий. Ввести лимит по адресу для `/v1/store/apple/*`.

### QA-SEC-12 (P3). Чужой push-токен можно переписать на себя
- **Где:** `server/app/api.py:1999-2012`.
- **Суть:** POST с известным Expo push-токеном другого пользователя переносит его на текущий аккаунт. После этого жертва перестаёт получать свои уведомления, а уведомления злоумышленника приходят на её телефон: тексты с цифрами его магазина, ПДн жертвы не раскрываются. Push-токены не публичны, поэтому опасность низкая.
- **Исправление:** не переносить токен, привязанный к другому пользователю. Либо требовать отвязки при выходе (это уже есть) и разрешать перенос только после повторного входа на том же устройстве (метка установки).

### QA-SEC-13 (P3). «Выйти» в веб-админке не отзывает сессию на сервере
- **Где:** `server/app/static/admin.js:203`.
- **Суть:** очищается `sessionStorage`, но `POST /v1/auth/logout` не вызывается. Токен доступа живёт ещё до 15 минут, refresh-токен админке не выдаётся (используется только access).
- **Исправление:** перед `location.reload()` вызывать `/auth/logout`.

### QA-SEC-14 (P3). Журнал: номера заказов Kaspi и тело ошибки Kaspi; сравнение кода не за постоянное время
- **Где:** `server/app/kaspi_client.py:217` (до 300 знаков `resp.text` ответа Kaspi с ошибкой), `server/app/kaspi.py:252, 413` (номер и код заказа), `server/app/api.py:236`, `server/app/accounts.py:157` (`!=` для HMAC кода).
- **Суть:**
  - Номера заказов — не ПДн покупателя. Но тело ответа Kaspi с ошибкой теоретически может содержать данные заказа: правило «в логах нет данных покупателей» держится на допущении о формате ответов Kaspi.
  - Сравнение HMAC-хешей через `!=` даёт пренебрежимую утечку по времени.
  - Любой может израсходовать 5 запросов кода в час на чужой адрес, и владелец не сможет войти по коду. В продакшене вход по коду открыт только для адреса администратора.
- **Исправление:** пропускать тело через `privacy.mask_text` и обрезать до кода ошибки JSON:API; сравнивать через `hmac.compare_digest`.

### QA-SEC-15 (P3, информация). После удаления аккаунта в `audit_events` остаются `actor_id` и `shop_id`
- **Где:** `server/app/accounts.py:38-72`, `server/app/models.py:370-380`.
- **Суть:** это псевдонимные id без email и имени. Других строк, ссылающихся на пользователя или магазин, после удаления нет: проверено обходом всех таблиц в `test_account_deletion_leaves_no_rows_referencing_user_or_shop`. Также остаются `seller_numbers` (номер и хеш ID продавца с `user_id = NULL`) и `billing_marks` (хеши), как задумано и описано в политике.
- **Предложение:** при удалении обнулять `actor_id` в `audit_events` или указать срок хранения журнала в политике. Отдельно: в модели `ProductDraft` нет FK на магазин, но строки этой модели в коде не создаются. Таблицу стоит удалить или добавить в `delete_user_account`.

### QA-SEC-16 (P3, информация). Блокировки и квоты в памяти процесса
- **Где:** `server/app/quotalock.py`, `server/app/iplimit.py`.
- **Суть:** корректны при одном процессе uvicorn, а Dockerfile сейчас запускает его без `--workers`. При масштабировании квота ИИ (AUD-17) и входной лимит по адресу перестанут быть общими.
- **Предложение:** зафиксировать «один процесс» в ADR или перенести их в PostgreSQL или Redis вместе с `ratelimit`.

### QA-SEC-17 (P3). Известные уязвимости в зависимостях окружения и тестов
- **pip-audit:** `filelock 4.2.12` (30 GHSA, исправлено в 4.3.0) и `pip 25.0.1` (6 PYSEC). Обоих пакетов нет в `server/requirements.txt`, это инструменты `.venv`. В образе продакшена `pip` тоже есть.
- **npm audit --omit=dev:** 18 moderate (`glob ≤ 14.0.5`, `minimatch 7.0.0–11.0.7`) через `expo-router → @testing-library/react-native → jest`. В бандл приложения не попадают.
- **Предложение:** обновить `pip` в Dockerfile (`pip install -U pip`). Зависимости в рамках аудита не менялись.

### Прочее, проверено ревью без находок
- Демо-сессия может подключить токен Kaspi без аккаунта (`api.py:2153`, `bind` пропускается для демо). Магазин Kaspi, уже занятый другим аккаунтом, при этом отклоняется (`check_can_connect`). Обход «один аккаунт — один магазин» невозможен, но стоит решить, нужно ли подключение Kaspi в демо вообще.
- В `app.json` не задан `android.allowBackup`. По умолчанию резервная копия включена, но значения SecureStore зашифрованы ключом Keystore, который в копию не попадает. Рекомендуется `"allowBackup": false`.
- В CORS по умолчанию только localhost без credentials, в продакшене localhost запрещён (`config.py:44-46`).

## Новые файлы тестов

| Файл | Прошли | xfail |
|---|---|---|
| `server/tests/test_qa_sec_idor.py` | 10 | 0 |
| `server/tests/test_qa_sec_authn.py` | 31 | 3 (QA-SEC-2, -3, -4) |
| `server/tests/test_qa_sec_kaspi_data.py` | 8 | 0 |
| `server/tests/test_qa_sec_web.py` | 21 | 3 (QA-SEC-1, -5, -6) |
| **Итого** | **70** | **6** |

Доказательства: `QA_AUDIT/evidence/sec/` (`gitleaks.txt`, `gitleaks.json`, `bandit.txt`, `pip_audit.txt`, `npm_audit.txt`, `pytest_qa_sec.txt`).

## BLOCKED / NOT TESTED
- Пробный период «один на телефон» в режиме `store` (DeviceCheck, Play Integrity): нужны ключи и устройства.
- Настоящие JWKS Apple/Google и отзыв токена Apple: нужны аккаунты владельца и сеть, проверено на своих ключах.
- TLS/HSTS/Caddy на сервере: нет Docker, домена и сервера.
- Гонка параллельных refresh на PostgreSQL: не воспроизводится на SQLite.
