# Сторож (watchdog) аудита — устройство и проверка на практике

Скрипты: `C:\Users\user\satti-qa-watchdog\` (копии — в `QA_AUDIT/watchdog/`). Задача планировщика **SattiQA-Watchdog**: при входе в Windows и каждые 10 минут, без прав администратора, «не запускать второй экземпляр», 5 минут на такт.

Один такт контроллера: нагрузка и температура → флаг `QA_AUDIT/PAUSE` при перегреве (≥90 °C) или нехватке памяти (<350 МБ), остановка тяжёлых тестов при ≥95 °C → чтение STATE.json (status DONE — ничего не делать) → поиск процесса Claude Code CLI (`.local\bin\claude.exe`; приложение Claude Desktop не считается) → если жив и пульс свежий — ничего; если пульс старше 60 мин и процесс два такта подряд не тратит CPU и нет тестов — остановить и возобновить; если CLI нет — один раз запустить `claude -p … --permission-mode auto --permission-prompts none` с инструкцией `worker-prompt.md`, которая продолжает с `next_step`. Лимит использования в выводе рабочего → пауза 10 мин; ошибки → нарастающая пауза 10/20/40/60 мин. Перед запуском — повторная проверка, что CLI не появился.

Датчик температуры — ACPI thermal zone (`Win32_PerfFormattedData_Counters_ThermalZoneInformation`). Он показывает постоянные 27,9 °C — это не температура процессора; **достоверного датчика CPU на этой машине нет**, защита от перегрева по нему условная. Нагрузка (CPU, свободная память) пишется в журнал каждый такт.

## Проверка 1 — падение рабочего посреди фазы (PASS)
Фаза p1 заранее «выполнена». Рабочий убит вручную во время p3; следующий такт его не нашёл и запустил новый, который продолжил с p3, не повторив p1 и p2 (у каждой фазы `runs = 1`).
```
2026-12-10 03:01:51 [test] RESUME: no CLI running and status=IN_PROGRESS; started worker pid=11888 (launch #1) from step 'p2'; output C:\Users\user\satti-qa-watchdog\demo\worker-logs\worker-20261210-030151.json
2026-12-10 03:01:52 [test-worker pid=11888] started; 1 phase(s) already done (not repeated); resuming at 'p2'
2026-12-10 03:01:52 [test-worker pid=11888] working on 'p2'
2026-12-10 03:02:17 [test-worker pid=11888] finished 'p2'
2026-12-10 03:02:17 [test-worker pid=11888] working on 'p3'
2026-12-10 03:02:25 [demo] worker pid 11888 KILLED by hand mid-phase (simulated crash)
2026-12-10 03:02:29 [test] worker 11888 exited normally; log C:\Users\user\satti-qa-watchdog\demo\worker-logs\worker-20261210-030151.json
2026-12-10 03:02:29 [test] RESUME: no CLI running and status=IN_PROGRESS; started worker pid=5284 (launch #2) from step 'p3'; output C:\Users\user\satti-qa-watchdog\demo\worker-logs\worker-20261210-030229.json
2026-12-10 03:02:31 [test-worker pid=5284] started; 2 phase(s) already done (not repeated); resuming at 'p3'
2026-12-10 03:02:31 [test-worker pid=5284] working on 'p3'
2026-12-10 03:02:56 [test-worker pid=5284] finished 'p3'
2026-12-10 03:02:56 [test-worker pid=5284] all phases done -> status DONE
2026-12-10 03:03:22 [test] STATE.status=DONE - audit finished, nothing to do
```

## Проверка 2 — зависание: процесс жив, но не работает (PASS)
```
2026-12-10 03:04:04 [test] RESUME: no CLI running and status=IN_PROGRESS; started worker pid=10712 (launch #1) from step 'p1'; output C:\Users\user\satti-qa-watchdog\demo-hang\worker-logs\worker-20261210-030404.json
2026-12-10 03:04:04 [test-worker pid=10712] started; 0 phase(s) already done (not repeated); resuming at 'p1'
2026-12-10 03:04:04 [test-worker pid=10712] working on 'p1'
2026-12-10 03:04:13 [test] busy: pid=10712 heartbeat 0 min old but cpu delta 999s / test processes 0 - waiting
2026-12-10 03:04:21 [test] SUSPECT HANG: pid=10712 heartbeat 0 min old, cpu delta 0s, no test processes (idle tick 1/2)
2026-12-10 03:04:31 [test] SUSPECT HANG: pid=10712 heartbeat 0 min old, cpu delta 0s, no test processes (idle tick 2/2)
2026-12-10 03:04:31 [test] RECOVERY: stopping stuck process 10712; a worker will resume from STATE.json
2026-12-10 03:04:34 [test] worker 10712 is gone (finished its run or crashed, no limit/auth error in its output); log C:\Users\user\satti-qa-watchdog\demo-hang\worker-logs\worker-20261210-030404.json
2026-12-10 03:04:34 [test] RESUME: no CLI running and status=IN_PROGRESS; started worker pid=11880 (launch #2) from step 'p1'; output C:\Users\user\satti-qa-watchdog\demo-hang\worker-logs\worker-20261210-030434.json
2026-12-10 03:04:34 [test-worker pid=11880] started; 0 phase(s) already done (not repeated); resuming at 'p1'
2026-12-10 03:04:35 [test-worker pid=11880] working on 'p1'
```

## Проверка 3 — лимит использования (PASS)
```
2026-12-10 03:04:40 [test] LIMIT: worker 99999 ended on a usage/rate limit - next attempt not before 2026-12-10T03:14:40
2026-12-10 03:04:40 [test] no CLI running; waiting (limit/backoff) until 2026-12-10T03:14:40
2026-12-10 03:04:49 [test] no CLI running; waiting (limit/backoff) until 2026-12-10T03:14:40
```

## Проверка 4 — запуск самим планировщиком при работающей сессии (PASS)
`Start-ScheduledTask SattiQA-Watchdog` → LastTaskResult 0:
```
﻿2026-12-10 03:06:03 [claude] load: cpu=18% freeRAM=1665MB temp=27.9 C (ACPI thermal zone)
2026-12-10 03:06:04 [claude] alive: pid=15908 heartbeat 0 min ago, step='P0: verifying scheduled task' - no action
```

## Не проверено
- **Настоящая перезагрузка Windows — NOT TESTED** (перезагружать машину ночью не стал). Задача имеет триггер «при входе» и повтор каждые 10 минут; после перезагрузки она сработает только после входа пользователя в Windows (без входа нет доступа к учётной записи Claude).
- **Настоящий запуск `claude -p` контроллером — NOT TESTED вживую**: это создало бы второй экземпляр рядом с работающей сессией. Ключи проверены по `claude --help` версии 2.1.341.
