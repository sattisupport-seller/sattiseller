# Как продолжить QA-аудит после 07:10

## Автоматически (настроено)
Задача планировщика **SattiQA-Watchdog** запускает `C:\Users\user\satti-qa-watchdog\controller.ps1` каждые 10 минут и при входе в Windows.
- До 07:12 запусков не будет (`limit_until` в `QA_AUDIT\watchdog_state.json`).
- Если старая сессия Claude Code «висит» без работы больше 60 минут, контроллер остановит её (два такта подряд без нагрузки на процессор), чтобы не было двух экземпляров.
- После 07:12, если Claude Code не запущен, контроллер запустит один рабочий процесс:
  `claude -p "<prompt>" --permission-mode auto --permission-prompts none --output-format json --name satti-qa-worker`
  (ключи взяты из `claude --help` версии 2.1.341), каталог — `C:\Users\user\Desktop\satti-seller`. Рабочий читает
  `C:\Users\user\satti-qa-watchdog\worker-prompt.md` → `QA_AUDIT\SESSION_STATE.md` / `STATE.json` и продолжает.
- Если лимит ещё не вернулся, рабочий сразу завершится, контроллер увидит «limit» в выводе и попробует снова через 10 минут.
- Журнал: `QA_AUDIT\watchdog.log`, вывод рабочих: `QA_AUDIT\worker-logs\`.
- Ограничение: живой запуск `claude -p` контроллером не проверялся (это был бы второй экземпляр рядом с работающей сессией). Режим `auto` может отклонять отдельные команды без человека — тогда рабочий запишет это в состояние.

## Вручную (надёжнее, если вы у компьютера)
1. Проверьте, что Claude Code нигде не запущен: `Get-Process claude -ErrorAction SilentlyContinue | Where-Object Path -like '*\.local\bin\*'`.
2. Откройте терминал в `C:\Users\user\Desktop\satti-seller` и выполните:
   ```
   claude --continue
   ```
   (продолжит последний разговор в этой папке) **или** новую сессию:
   ```
   claude "Продолжи QA-аудит: прочитай QA_AUDIT/SESSION_STATE.md и QA_AUDIT/SESSION_STATE.json, сверь с git status и продолжай с первого незавершённого шага. Аудит заново не начинай."
   ```
   Прошлая ночная сессия была запущена из папки `C:\Users\user\Desktop\gg`, поэтому продолжить именно её разговор можно так: `cd C:\Users\user\Desktop\gg; claude --continue`.
3. Если запускаете вручную, пока работает автоматический рабочий, — сначала дождитесь его завершения или отключите задачу: `Disable-ScheduledTask -TaskName SattiQA-Watchdog`.

## Что делает новая сессия при старте
1. Читает `QA_AUDIT/SESSION_STATE.md`, `SESSION_STATE.json`, `STATE.json`, хвост `watchdog.log`.
2. `git status`, `git log --oneline -5`. Ветка должна быть `qa/autonomous-full-audit`, последний коммит f912aed (или новее).
3. Проверяет, что второго Claude Code нет.
4. Продолжает с раздела «Осталось» файла SESSION_STATE.md, пункт за пунктом.
