# ani365 для iPhone и iPad

Первая версия нативного приложения. Главная задача — скачать серию и смотреть её без сети.

Интерфейс на русском. Плеер встроенный, на VLCKit: сервер отдаёт MKV со стилизованными ASS-субтитрами, без перевода в MP4.

## Плеер и лицензия

Используется **MobileVLCKit 3.7.5** — последняя стабильная линейка VLCKit 3 на декабрь 2026. Ветка 4.x ещё в beta (`4.0.0-b1`).

Лицензия VLCKit: **LGPL-2.1-or-later**. Бинарники в репозиторий не кладутся: их скачивает CocoaPods при `pod install`.

Почему 3.7.5:

- стабильный релиз, а не alpha/beta;
- умеет MKV и ASS через libass;
- ставится через CocoaPods без коммита больших файлов.

На симуляторе iOS 27 эта сборка VLC падает в `AURemoteIO`, поэтому там звук отключён. На устройстве звук включён.

Прямой `media_url` CDN открывается без нашего заголовка. `proxy_url` и `subtitle_url` требуют `Authorization`. Субтитры приложение скачивает само и передаёт плееру файлом. Для запасного потока на нашем сервере заголовок добавляет локальный прокси на `127.0.0.1`: токен не попадает в URL и не уходит на CDN.

## Сборка

Нужны Xcode, CocoaPods и [XcodeGen](https://github.com/yonaskolb/XcodeGen).

```sh
cd ios
xcodegen generate
pod install
open Ani365.xcworkspace
```

Схема: `Ani365`. Симулятор iPhone или iPad. Для Keychain симулятору нужна локальная подпись (`Sign to Run Locally`). Сборка без подписи по-прежнему проверяет, что проект компилируется.

Сборка без подписи:

```sh
xcodebuild -workspace Ani365.xcworkspace -scheme Ani365 \
  -destination 'generic/platform=iOS Simulator' \
  CODE_SIGNING_ALLOWED=NO build

xcodebuild -workspace Ani365.xcworkspace -scheme Ani365 \
  -destination 'generic/platform=iOS' \
  CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO CODE_SIGN_IDENTITY="" build
```

Тесты:

```sh
xcodebuild -workspace Ani365.xcworkspace -scheme Ani365 \
  -destination 'platform=iOS Simulator,name=iPhone 27.2' \
  CODE_SIGNING_ALLOWED=NO test
```

Адрес сервера в коде не зашит. Его вводят на экране входа и в Настройках. Для запуска из Xcode можно передать аргумент `-serverURL http://127.0.0.1:8765`.

Токен устройства хранится в Keychain. В URL и в логи он не пишется. Заголовок `Authorization` уходит только на выбранный сервер.

## Локальная заглушка

Боевой сервер и настоящие аккаунты не нужны.

```sh
cd ios/Stub
chmod +x generate_media.sh
./generate_media.sh
python3 server.py
```

Заглушка печатает одноразовый код, по умолчанию `TEST2345`. В приложении укажите `http://127.0.0.1:8765` и этот код.

Ролик — свой сгенерированный MKV с дорожкой ASS, не чужой релиз.

## Вход

1. В боте команда `/app` выдаёт 8 символов на 10 минут.
2. Приложение меняет код на токен через `POST /api/app/pair`.
3. Выход: `DELETE /api/app/session`.

Ответ `401` возвращает на экран входа. Ответ `403` объясняет, что доступ снят. Скачанные серии при этом не удаляются.

## Загрузки

Приложение ставит задачу на сервер, ждёт статус `ready`, берёт билет на 5 минут и качает файл фоновой `URLSession`. Если билет истёк, запрашивается новый. После перезапуска очередь читается с диска.

Прогресс, сделанный без сети, хранится локально и отправляется позже. Если другое устройство уже записало более новый прогресс, локальная позиция его не затирает.
