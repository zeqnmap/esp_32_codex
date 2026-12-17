# MATRIX PET

**GLITCH** — цифровой робот для ESP32 Cheap Yellow Display и Mac с Apple Silicon. Глаза, частицы, заставку Matrix и эмоции рисует сама плата. Прежний MATRIX-дашборд доступен на TFT и в браузере.

## Управление

Держите плату как в проверенном MATRIX-дашборде, USB-разъёмом влево.

| Жест | Действие |
| --- | --- |
| Касание | GLITCH радуется |
| Поглаживание | LOVE и сердечки |
| Двойное касание | Специальная анимация и короткая реплика |
| Удержание | Меню яркости, тем, эффектов и калибровки |
| Свайп влево | Прежний MATRIX-дашборд |
| Свайп вправо | Питомец |

Калибровка сохраняет три точки и учитывает перестановку и разворот осей. Если сенсор смещён настолько, что меню неудобно открыть, выполните `python3 mac/control.py calibrate` и по очереди нажмите три зелёных креста. `python3 mac/control.py status` показывает текущую эмоцию, счётчик касаний и признак `calibrated`. Команды `dashboard`, `pet`, `double` и `name GLITCH` также работают по локальному USB-мосту.

## Установка на macOS

Нужны Python 3 и Xcode Command Line Tools. Запустите из корня репозитория:

```sh
python3 mac/install.py install
```

Установщик собирает нативный помощник macOS, подготавливает pySerial и запускает пользовательский LaunchAgent. При подключении нескольких плат добавьте `--device /dev/cu.usbserial-XXXX`. В источниках используется [macmon](https://github.com/vladkens/macmon) с приложенной лицензией.

Панель доступна на [127.0.0.1:8765](http://127.0.0.1:8765/). LaunchAgent запускается при входе пользователя и переподключается к USB после обрыва. Команды управления:

```sh
python3 mac/install.py status
python3 mac/install.py restart
python3 mac/install.py stop
python3 mac/install.py start
```

Логи находятся в `~/Library/Logs/MatrixPet/`, память питомца и конфигурация — в `~/Library/Application Support/MatrixPet/`. Помощник читает счётчик бездействия, название активного приложения, признаки блокировки и системные уведомления сна и пробуждения. Музыка определяется по активному аудиовыводу известных медиаплееров, включая Music и Spotify. Воспроизведение внутри браузера без отдельного медиаплеера может остаться неопределённым. Содержимое окон, звук и события ввода не записываются.

## Режимы речи

По умолчанию работает `offline`. Питомец использует локальные реплики и сохраняет поведение без интернета. Пока ESP32 получает питание, автономные эмоции и реакции продолжают работать и без Mac. Темы, яркость, настройки эффектов и число касаний сохраняются на ESP32. Имя, дата рождения, настроение, уровень дружбы и предпочтения дублируются в локальном профиле Mac.

Чтобы включить модель, создайте `~/Library/Application Support/MatrixPet/config.json`:

| Режим | Содержимое файла |
| --- | --- |
| Автономный | `{"mode":"offline","name":"GLITCH"}` |
| Ollama | `{"mode":"ollama","model":"qwen2.5:3b","name":"GLITCH"}` |
| OpenAI | `{"mode":"openai","model":"gpt-4.1-mini","name":"GLITCH"}` |

- **Ollama.** Установите [Ollama для macOS](https://docs.ollama.com/macos), запустите её и выполните `ollama pull qwen2.5:3b`. Питомец обращается только к локальному адресу `127.0.0.1:11434`.
- **OpenAI.** Сохраните отдельный API-ключ в macOS Keychain как универсальный пароль с именем сервиса `MatrixPet OpenAI`. При ручном запуске сервис также читает переменную `OPENAI_API_KEY`. У подписки ChatGPT Plus и OpenAI API раздельная оплата. [Справка OpenAI](https://help.openai.com/en/articles/8156019-how-can-i-move-my-chatgpt-subscription-to-the-api)

После изменения режима выполните `python3 mac/install.py restart`. Запросы к модели привязаны к событиям с интервалом не менее 75 секунд. Провайдер получает только категорию события, имя питомца, возраст и уровень дружбы. Ответ с полями `emotion`, `message` и `animation` проверяется до передачи на плату. При ошибке используется короткая локальная реплика.

## Прошивка и обновление

Для первоначальной установки нужна [MicroPython v1.29.0 ESP32_GENERIC](https://micropython.org/download/ESP32_GENERIC/). Проверенный профиль TFT использует SPI1, 320×240, RGB565, MADCTL `0xA8` и отключённую инверсию. Пины TFT совпадают с [исходным MATRIX-дашбордом](https://github.com/zeqnmap/esp_32_matrix). XPT2046 подключён по отдельной шине VSPI. [Схема пинов CYD](https://github.com/alexandrglm/ESP32-2432S028-Factory/blob/master/TOUCH_XPT2046_component.h)

Перед обновлением остановите любой процесс, который держит USB-порт. Подставьте имя устройства, показанное командой `ls /dev/cu.*`.

```sh
python3 mac/install.py stop
python3 -m venv .venv
.venv/bin/python -m pip install esptool==4.9.0 mpremote
port=/dev/cu.usbserial-XXXX

# Полная копия флеш-памяти до обновления.
umask 077
mkdir -p work
.venv/bin/python -m esptool --chip esp32 --port "$port" --baud 921600 \
  read_flash 0 0x400000 work/before-matrix-pet.bin
shasum -a 256 work/before-matrix-pet.bin

# Сначала все зависимости. Загрузчик заменяется в последнюю очередь.
.venv/bin/mpremote connect "$port" fs cp firmware/pet_*.py \
  firmware/matrix_legacy.py firmware/display.py firmware/panel.html :
.venv/bin/mpremote connect "$port" fs cp firmware/main.py :pet-entry.tmp + \
  exec 'import os; os.rename("pet-entry.tmp", "main.py")' + reset
python3 mac/install.py start
```

### Восстановление

Чтобы загрузить прежний дашборд из текущей файловой системы, остановите LaunchAgent, создайте на плате флаг и перезагрузите её:

```sh
.venv/bin/mpremote connect "$port" exec 'open("pet-disabled.flag", "w").close()' + reset
python3 mac/install.py start
```

Для возврата питомца удалите флаг через `mpremote fs rm :pet-disabled.flag` при остановленном мосте и перезапустите устройство. Сервис умеет работать с обоими загрузчиками.

Для полного восстановления запишите свою 4-МБ резервную копию флеш-памяти с адреса `0x0`. Этот способ возвращает исходное содержимое всей флеш-памяти:

```sh
python3 mac/install.py stop
.venv/bin/python -m esptool --chip esp32 --port "$port" --baud 460800 \
  write_flash -z 0x0 work/before-matrix-pet.bin
python3 mac/install.py start
```

## Проверки

```sh
python3 -m unittest discover -s tests -v
```

После копирования модулей на ESP32 доступна аппаратная проверка отрисовки. Остановите мост, выполните `mpremote connect "$port" run tests/device_smoke.py`, затем перезапустите плату и мост.

Проверки покрывают переходы эмоций, гистерезис, жесты, преобразование координат и структурированные ответы обоих провайдеров. USB-протокол подтверждает пакет по идентификатору, проверяет CRC32 и ограничивает длину кадра. TFT рисует глаза и реплики локальными областями с буферизацией. Watchdog ESP32 перезапускает зависший цикл, LaunchAgent перезапускает процесс macOS.
