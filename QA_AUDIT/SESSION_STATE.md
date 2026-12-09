# Состояние сессии QA-аудита — 10.12.2026, 03:32 (перед окончанием лимита в ~03:40, доступ вернётся ~07:10)

## Текущая задача
Полный автономный QA-аудит Satti Seller (задание владельца от 10.12 ночью): аудит → исправления → регрессия → release_check → перемотка main → итоговые отчёты.
Ветка: `qa/autonomous-full-audit` (от fix-all-2026-12-09 eb12a33 + слияние origin/main 05dfa2f). Отправлена на GitHub. **main не трогали** (= 05dfa2f).

## Последний коммит
`f912aed` — QA-API-1/2/3, QA-FIN-12, QA-SEC-1 (синхронизация Kaspi, доверенный прокси). Перед ним: e0423b5 (QA-FIN-2/8), ae39c22, 7164260, f9b506c (P0 сторож).

## Выполнено
- P0: сторож + задача планировщика SattiQA-Watchdog, проверено на практике (падение / зависание / лимит / запуск планировщиком) — `QA_AUDIT/WATCHDOG.md`.
- P1: базовый прогон — pytest 1116 passed / 4 skipped; jest 390 passed; tsc чисто (`QA_AUDIT/evidence/P1-*.txt`).
- P2 (аудиты агентами), готовы и закоммичены: FINANCIAL_AUDIT.md, ANALYTICS_AUDIT.md, WAREHOUSE_AUDIT.md, API_AUDIT.md, SECURITY_AUDIT.md + тесты `server/tests/test_qa_*.py`, `mobile/src/__qa__/audit-period-calendar.test.ts` (ошибки отмечены `xfail(strict=True)` / `test.failing` с id).
- P4 исправлено (xfail сняты, тесты зелёные):
  - QA-FIN-2 (P1) средняя цена без вычета возвратов; QA-FIN-8 мин. цена «—» вместо 500 — e0423b5.
  - QA-API-1 (P0) обрыв загрузки страниц Kaspi; QA-API-2 курсор магазина без заказов; QA-API-3 = QA-FIN-12 (P0) средневзвешенная цена; QA-SEC-1 (P1) прокси по имени/подсети — f912aed.

## Где остановилась работа (точно)
1. **Полная регрессия pytest по коммиту f912aed была запущена в 03:27** (вывод → `QA_AUDIT/evidence/P4-regress-api123.txt`). Она начиналась до правки ratelimit.py — **после возобновления запустить полный pytest заново** на HEAD и сверить: ожидается 1116+ passed, 0 failed (новые QA-тесты добавляют проходящих).
2. Агенты **производительности** и **мобильного интерфейса** работали и, вероятно, оборвались вместе с сессией. Их файлы НЕ закоммичены: `server/tests/perf_qa/`, `server/tests/test_qa_perf_queries.py`, `QA_AUDIT/screens/`. Если `QA_AUDIT/PERFORMANCE_AUDIT.md` / `MOBILE_UI_AUDIT.md` отсутствуют или неполны — доделать эти аудиты (не с нуля: использовать уже созданные скрипты в этих папках).

## Осталось (по порядку)
1. Проверить, что не запущен другой Claude Code; `git status`; сверить с этим файлом.
2. Остановить процессы, оставшиеся от QA-агентов (если ещё живы): uvicorn `--port 8020` и `--port 8010`, `expo start --web --port 8091`, `tests/perf_qa/bench_inproc.py`, chrome-headless-shell от Playwright. Это процессы аудита, не владельца.
3. Полный pytest (≈5 мин, в фоне, один) → записать результат.
4. Доделать аудиты PERFORMANCE и MOBILE_UI (см. выше), закоммитить.
5. Исправлять открытые ошибки по приоритету (xfail-тесты = готовые проверки; после правки снять xfail скриптом/вручную, прогнать файл + связанные тесты, затем полный pytest/jest):
   - P1: QA-FIN-1 (возврат рассрочки у плательщика НДС −10,65 ₸), QA-FIN-14 (ставка рассрочки на PostgreSQL — проверить на PG), QA-API-17 (отзыв согласия на ИИ — требует решения владельца, не менять логику без него).
   - P2: QA-FIN-4/5/6/7/11/13, QA-AN-1/4/5, QA-WH-1/3, QA-API-4/5/6/8/10/12/15/16/18/19/20/21, QA-SEC-2/3/4.
   - P3: остальные (QA-FIN-3/9/10, QA-AN-2/3/6/7, QA-WH-2/4, QA-SEC-5…16, QA-API-7/9/11/13).
   - «Требует решения владельца» — только описать в BUGS.md, не реализовывать.
6. BUGS.md — сводный список (id, P0–P3, статус OPEN/FIXED/OWNER, коммит).
7. P5: `powershell -ExecutionPolicy Bypass -File scripts\release_check.ps1` (нужно чистое дерево; PostgreSQL C:\Users\user\tools\pgsql порт 55432 — скрипт запустит сам; ≈25 мин).
8. P6: если ЗЕЛЁНЫЙ и нет открытых P0/P1 → `git push origin qa/autonomous-full-audit:main` (только перемотка, без force), затем `git fetch`, повторный pytest+jest на коммите main.
9. P7: MASTER_REPORT.md, FINAL_RELEASE_READINESS.md, STATE.snapshot.json; `qa_state.py set status '"DONE"'`.

## Команды
- Состояние: `python C:\Users\user\satti-qa-watchdog\qa_state.py show | beat "<шаг>" | phase P4 in_progress "<заметка>" | add fixes "id=QA-..." "commit=..."` (в PowerShell — форма ключ=значение).
- pytest: `cd server; .venv\Scripts\python.exe -m pytest -q --no-header -p no:cacheprovider [файлы]`; проверка xfail: `--runxfail`.
- jest: `cd mobile; npx jest --silent --maxWorkers=2`; tsc: `npx tsc --noEmit`.
- Снять xfail по id: `python C:\Users\user\AppData\Local\Temp\claude\s\672907037417\scratchpad\unxfail.py <файл> <ID>` (если scratchpad очищен — удалить декоратор вручную).
- Коммит: `git -c user.name="Satti dev" -c user.email="dev@localhost" commit`, перед ним `C:\Users\user\tools\gitleaks\gitleaks.exe protect --staged --no-banner`.

## Запущенные процессы на 03:32
pytest полный (PID 16288/15976), агентские: uvicorn :8020 (15692/16516), expo web :8091 (16604/16780/5972), perf bench (16984/7676, с timeout 900 с), chrome-headless-shell (Playwright). Сторож: задача планировщика SattiQA-Watchdog каждые 10 мин; в `watchdog_state.json` выставлено `limit_until = 2026-12-10T07:12:00`.

## Нельзя повторять / нельзя делать
- Не пересоздавать ветку, не начинать аудит заново, не перезапускать уже закоммиченные аудиты (финансы, аналитика, склад, API, безопасность).
- Не повторять базовый прогон P1 (есть в evidence).
- Не трогать `server/demo_phone.db`, `server/kaspi_test.db` (данные владельца).
- Не делать force push, не переписывать историю, не сливать в main без зелёного release_check, не деплоить, не мигрировать прод-базу, не публиковать в сторы.
- Не запускать второй Claude Code при живом первом; не создавать второй сторож (он уже есть: SattiQA-Watchdog).
