# Вход через Google на Android — что настроить (Б-7)

**Почему сейчас нельзя войти на Android.** Код тут ни при чём: в сборке не задан ни один способ входа.
- Apple есть только на iPhone.
- В `eas.json` (preview, production) вход по почте выключен: `EXPO_PUBLIC_EMAIL_LOGIN=0` (ADR-0004).
- Нет ключа Google `EXPO_PUBLIC_GOOGLE_CLIENT_ID_ANDROID`.

Теперь в этом случае экран показывает «Вход пока недоступен» с объяснением, а не пустое место.
Firebase **не нужен**: приложение входит через Google OAuth (`expo-auth-session`), а сервер проверяет id_token сам (`server/app/social_auth.py`).

## Что сделать (один раз)

### 1. Подготовить проект в Google Cloud Console
1. Создайте проект Google Cloud Console, например `satti-seller`.
2. Заполните экран согласия OAuth: тип External, название и почта поддержки. Ссылки на политику и условия должны совпадать с `privacy_url` и `terms_url` сервера.

### 2. Создать OAuth Client ID (Credentials → Create credentials → OAuth client ID)
| Тип | Что указать |
|---|---|
| Android | Package name `kz.satti.seller` и SHA-1 ключа подписи. Нужны оба SHA-1: ключа EAS (`eas credentials` → Android → keystore) и ключа Play App Signing (Play Console → Целостность приложения). Для каждого SHA-1 — отдельный клиент. |
| iOS | Bundle ID `kz.satti.seller`. |
| Web | Без адресов; этот ID нужен `expo-auth-session` для обмена на id_token. |

### 3. Передать ID в сборку и на сервер
1. В сборку: в `mobile/eas.json`, в `env` профилей preview и production, добавьте
   ```
   EXPO_PUBLIC_GOOGLE_CLIENT_ID_ANDROID=<Android client ID>
   EXPO_PUBLIC_GOOGLE_CLIENT_ID_IOS=<iOS client ID>
   EXPO_PUBLIC_GOOGLE_CLIENT_ID_WEB=<Web client ID>
   ```
   Для разработки задайте те же три переменные в `mobile/.env.local`.
2. На сервер: `SATTI_GOOGLE_CLIENT_IDS=<android>,<ios>,<web>`, через запятую. Сервер принимает токен, только если его `aud` есть в этом списке. Без этой переменной сервер при выпуске предупреждает: `config.py:86`.
3. Пересоберите приложение (`eas build`). Ключи `EXPO_PUBLIC_*` попадают в сборку при её создании, обновление OTA их не меняет.

### 4. Проверить
1. Проверяйте на сборке, установленной на телефон: Expo Go вход через Google на Android не поддерживает.
2. Установите APK (preview).
3. Отметьте галочку и нажмите «Войти через Google».
4. После входа должен открыться выбор магазина.

## Для тестов и QA без Google
Стенд QA собирается с `EXPO_PUBLIC_EMAIL_LOGIN=1`, на сервере `SATTI_EMAIL_LOGIN_ENABLED=1`. Так тестеры входят по коду на почту. В сборку для магазинов это не попадает.
