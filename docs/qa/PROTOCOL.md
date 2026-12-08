# Протокол ручного прогона ИИ-тестировщиками

Общие правила для агентов из `.claude/agents/` (tester-novice, tester-pro, tester-small-android,
tester-breaker, design-reviewer) и команды `/test-all`.

## Жёсткие правила

1. **Код не меняем.** Никаких правок в `mobile/`, `server/`, `docs/` (кроме своего отчёта и скриншотов
   в `docs/qa/`). Нельзя: `git commit`, `git checkout`, `npm install`, миграции, удаление файлов.
2. **Только тестовая база** `server/qa_test.db` (копия `demo_phone.db`). `demo_phone.db` и
   `kaspi_test.db` не трогаем — это демо и реальный магазин владельца.
3. Никаких настоящих логинов Kaspi, почт и кодов. Вход — кнопка «Попробовать на примере» (демо).
4. **После каждого шага — скриншот** (`mobile_save_screenshot`) в
   `docs/qa/screenshots/<прогон>/<агент>/NN-короткое-имя.png`, где `<прогон>` — `before` или `after`
   (передаётся в задании; по умолчанию `before`). NN — номер шага с нулём: 01, 02…
5. Один эмулятор на всех — агенты работают **по очереди**, не параллельно.
6. В конце агент **возвращает** устройство в исходное состояние: размер и плотность экрана
   (`adb shell wm size reset`, `adb shell wm density reset`), шрифт
   (`adb shell settings put system font_scale 1.0`), сеть (`adb shell svc wifi enable`,
   `adb shell svc data enable`, `adb emu network speed full`, `adb emu network delay none`).

## Стенд (поднимает `/test-all`, агенты только проверяют)

| Что | Где |
|---|---|
| Сервер API | `http://127.0.0.1:8010/v1`, база `server/qa_test.db` |
| Metro (Expo) | порт 8090; в эмуляторе — через `adb reverse tcp:8090 tcp:8090` |
| Адрес API в приложении | `http://10.0.2.2:8010/v1` — через сеть эмулятора, поэтому отключение Wi-Fi/данных в эмуляторе действительно отрезает сервер, а Metro (через adb) остаётся |
| Устройство | Android-эмулятор `satti_small` (AVD), Expo Go |
| Открыть приложение | `mobile_open_url` → `exp://127.0.0.1:8090` |
| Maestro | `C:\Users\user\tools\maestro\bin\maestro.bat`, сценарии — `mobile/.maestro/` |

Стенд поднимает `scripts\qa-stand.ps1` (эмулятор, сервер, Metro, `adb reverse`); `-Web` — ещё Expo web :8091.
Синяя круглая кнопка-шестерёнка Expo в правом верхнем углу — инструмент разработчика Expo Go, а не часть
приложения: не считать её проблемой, но если она перекрывает элемент — сдвинуть свайпом.
Первая сборка Metro ~2 мин: если Expo Go показал «Failed to download remote update» — подождать и открыть ссылку снова.

### Если инструментов mobile-mcp в сессии нет — те же действия через adb

mobile-mcp подключается из `.mcp.json` в корне репозитория (сессия должна стартовать в `satti-seller`).
Иначе работай через Bash (Git Bash; **всегда** `export MSYS_NO_PATHCONV=1`, иначе пути `/sdcard` портятся):

| Действие | Команда (`ADB="$LOCALAPPDATA/Android/Sdk/platform-tools/adb.exe"`) |
|---|---|
| Скриншот | `"$ADB" exec-out screencap -p > docs/qa/screenshots/…/NN-имя.png`, затем посмотреть его через Read |
| Элементы экрана (текст, подписи, координаты) | `"$ADB" exec-out uiautomator dump /dev/tty` → искать `text=`, `content-desc=`, `bounds="[x1,y1][x2,y2]"`; нажимать в центр |
| Нажать | `"$ADB" shell input tap X Y` |
| Ввести текст | `"$ADB" shell input text 'abc'` (пробел — `%s`; кириллицу adb не вводит — вставь через буфер: `"$ADB" shell cmd clipboard set-text 'текст'` не везде есть, тогда латиницей и отметь это) |
| Стереть поле | `"$ADB" shell input keyevent KEYCODE_MOVE_END` + 40× `KEYCODE_DEL` (`input keyevent --longpress 67` или цикл) |
| Свайп / прокрутка | `"$ADB" shell input swipe 540 1800 540 600 300` |
| Назад / Домой | `"$ADB" shell input keyevent KEYCODE_BACK` / `KEYCODE_HOME` |
| Открыть приложение | `"$ADB" shell am start -a android.intent.action.VIEW -d exp://127.0.0.1:8090` |
| Перезапустить | `"$ADB" shell am force-stop host.exp.exponent` и снова открыть |
| Скрыть клавиатуру | `KEYCODE_BACK` (один раз; второй — уйдёт назад по экрану) |

Проверка стенда перед началом: `mobile_list_available_devices` видит эмулятор; `curl http://127.0.0.1:8010/v1/health` → 200.
Если стенд не поднят — агент не чинит его сам, а пишет в отчёт «стенд недоступен» и завершает работу.

## Профили экранов (adb, без перезапуска эмулятора)

| Профиль | Команды |
|---|---|
| iPhone SE (маленький) | `adb shell wm size 750x1334` + `adb shell wm density 326` |
| iPhone 15 (обычный) | `adb shell wm size 1179x2556` + `adb shell wm density 460` |
| iPhone 15 Pro Max | `adb shell wm size 1290x2796` + `adb shell wm density 460` |
| Маленький Android | `adb shell wm size 720x1280` + `adb shell wm density 320` |
| Планшет | `adb shell wm size 1600x2560` + `adb shell wm density 320` |
| Крупный шрифт | `adb shell settings put system font_scale 1.3` (максимум 2.0) |

Вырез/«чёлку» на Android включает `adb shell cmd overlay enable com.android.internal.display.cutout.emulation.tall`
(выключить: `... disable ...`). Настоящая чёлка и Dynamic Island iPhone на Windows недоступны: для iPhone-размеров
дизайнер дополнительно смотрит веб-версию (см. design-reviewer).

## Формат отчёта агента

Файл `docs/qa/reports/<прогон>/<агент>.md`:

```markdown
# <агент> — <дата>, прогон <before|after>
Устройство и настройки: …
Пройдено шагов: N. Найдено проблем: M (высокая X, средняя Y, низкая Z).

| # | Проблема | Шаг | Скриншот | Критичность | Тип |
|---|---|---|---|---|---|
| 1 | Кнопка «Применить» уходит под клавиатуру | 7. Открыл календарь, нажал поле «По» | screenshots/before/tester-novice/07-calendar-keyboard.png | высокая | дизайн |
```

**Критичность:** высокая — нельзя выполнить задачу, теряются данные, падение, неверные деньги;
средняя — задачу можно выполнить, но с трудом / непонятно / выглядит сломанным;
низкая — косметика.
**Тип:** `дизайн` (вёрстка, отступы, обрезка, safe area, клавиатура) или `логика` (всё остальное).

Пиши по-русски, коротко, без догадок о причинах в коде — только что видно на экране.
