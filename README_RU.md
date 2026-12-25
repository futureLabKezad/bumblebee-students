# Шмель (Bumblebee) — учимся программировать автономный дрон

[English version](README.md)

Шмель — небольшой учебный квадрокоптер для полётов в помещении. Студенты пишут короткие программы на Python (`takeoff`, `fly_to`,
`land`), проверяют их в симуляторе, а потом запускают на настоящем дроне над полем из ArUco-меток.
(Состояние на декабрь 2026: программы проверены в симуляторе; первый полёт по программе на настоящем дроне ещё впереди.)

- **Дрон:** Raspberry Pi 5 (Ubuntu 24.04, ROS 2 Jazzy, MAVROS) + полётный контроллер Pixhawk 6C (PX4 1.16.1), нижняя и передняя
  камеры, дальномер и оптический поток, светодиодные ленты.
- **Ноутбук:** приложение Bumblebee GCS (Windows и macOS) находит дроны, показывает телеметрию и запускает на дроне проверенную программу.
- **Симулятор:** Gazebo + PX4 SITL с тем же API `drone.py`, и «Студия полёта» в браузере для быстрых проб.

Порядок всегда один: **сначала симулятор, потом настоящий дрон, и только с преподавателем и пилотом на пульте.**

## Скачать

| Что | Ссылка | Размер | Инструкция |
| --- | --- | --- | --- |
| Симулятор Gazebo для **Windows** (WSL2, готовый образ) | [Скачать](https://futurelab-uae.technology/s/fz3gBzbM4ENPH59) | ~3,7 ГБ | [Gazebo Setup (Windows)](https://github.com/futureLabKezad/bumblebee-students/wiki/Gazebo‐Setup‐(Windows)) |
| Наземная станция (GCS) 1.4.1 для **Windows** 10/11 x64 (`BumblebeeGCS-1.4.1-windows-x64.zip`: распаковать, запустить `BumblebeeGcs.exe`) | [Скачать](https://github.com/futureLabKezad/bumblebee-students/releases/tag/gcs-v1.4.1) | ~76 МБ | [Ground Control Station](https://github.com/futureLabKezad/bumblebee-students/wiki/Ground‐Control‐Station) |
| Наземная станция (GCS) 1.4.1 для **macOS** 14+, Apple Silicon и Intel (`BumblebeeGCS-1.4.1-mac.dmg`: перетащить в «Программы») | [Скачать](https://github.com/futureLabKezad/bumblebee-students/releases/tag/gcs-v1.4.1) | ~10,4 МБ | [Ground Control Station](https://github.com/futureLabKezad/bumblebee-students/wiki/Ground‐Control‐Station) |
| Образ SD-карты дрона 1.0.1 (Raspberry Pi 5, `bumblebee-1.0.1-rpi5.img.xz`, карта ≥ 16 ГБ) | [Скачать](https://github.com/futureLabKezad/bumblebee-students/releases/tag/v1.0.1) | ~2,0 ГБ | [SD Card Image](https://github.com/futureLabKezad/bumblebee-students/wiki/SD‐Card‐Image) |
| Обновление дрона 1.0.2 (поверх образа 1.0.1, `bumblebee-update-1.0.2.tgz`: скопировать на дрон, запустить `bb-update/install_on_drone.sh`) | [Скачать](https://github.com/futureLabKezad/bumblebee-students/releases/tag/v1.0.2) | ~115 КБ | [Release v1.0.2](https://github.com/futureLabKezad/bumblebee-students/wiki/Release‐v1.0.2) |

Один образ SD для всех дронов. Запишите его через Raspberry Pi Imager (Device *Raspberry Pi 5* → OS *Use custom* → ваша карта, на
вопрос о настройке ОС ответьте **No**). При первой загрузке дрон называет себя `Bumblebee-XXXX` (по MAC-адресу Wi-Fi). Если знакомой
Wi-Fi-сети рядом нет, он поднимает точку доступа `Bumblebee-XXXX` (пароль `12345678`). Нажмите в GCS **Add drone**, чтобы подключить
дрон к вашей Wi-Fi. Дроны в вашей сети появляются в GCS сами, по имени. Вход на дрон: `lb` / `lb`. После первой загрузки смените пароль
командой `passwd`.

Первый запуск GCS: на Mac — «Системные настройки» → «Конфиденциальность и безопасность» → *Open Anyway*. На Mac и Windows разрешите
доступ к геопозиции, иначе приложение не видит названия Wi-Fi-сетей (новые дроны ищутся по имени их точки доступа).

Несколько дронов могут работать в одной Wi-Fi: у каждого свой ROS-домен. Перед rviz, rqt или `ros2` на ноутбуке выполните
`export ROS_DOMAIN_ID=<n>` с номером этого дрона (см. [drone/README.md](drone/README.md)).

## Какая версия актуальна

Есть две линии. **Выпуск** — то, что скачивают. **Лабораторная линия** — то, что сейчас стоит на дронах лаборатории; её исходники в `main`.

| Часть | Выпуск (скачивание) | Лабораторная линия (исходники в `main`) |
| --- | --- | --- |
| ПО дрона | образ SD **1.0.1** + обновление **1.0.2** | образ 1.0.x + надстройка **r2j**, удержание высоты над полом (**floor_hold**), библиотека полёта `drone.py` **pg1i**, сервер заданий **bb_mission 0.3.1**, детектор ArUco **V1.1m3**, исправление камеры r2m_cam, служба светодиодов led_idle. Эталонный дрон `bumblebee-e6b1`, состояние на 18.12.2026 |
| Наземная станция | приложения **1.4.1** (Windows, macOS) | исходники **1.5.0**: раздел «Полёты» (записи полётов) и плашка «RC controller is operating». Ещё не выпущена; часть для Windows ещё не собиралась и не проверялась |
| Симулятор | образ Gazebo WSL для Windows (ссылка выше) | `simulation/` |
| PX4 | прошивка 1.16.1 (`PX4_bin/`) | группы параметров G1–G6 (`drone/fleet-setup/px4/qgc_groups/`) |

Что делает каждая часть лабораторной линии: [drone/README.md](drone/README.md). Полное описание ПО, API `drone.py` и ограничений
дрона: [docs/SOFTWARE_RU.md](docs/SOFTWARE_RU.md) · [English](docs/SOFTWARE.md). Что менялось: [CHANGELOG.md](CHANGELOG.md).

### Где старые версии

| Где | Что |
| --- | --- |
| Метка [`v1.0.2`](https://github.com/futureLabKezad/bumblebee-students/tree/v1.0.2) (а также `v1.0.1`, `v1.0.0`) | Исходники дрона как в выпуске, включая сборщик обновления (`drone/tools/`) и сборщик образа SD (`drone/image/`) |
| Метка [`gcs-v1.4.1`](https://github.com/futureLabKezad/bumblebee-students/tree/gcs-v1.4.1) (а также `gcs-v1.1.0` … `gcs-v1.4.0`) | Исходники GCS каждого выпущенного приложения |
| Метки `archive/*` | Старые ветки разработки, сохранены для истории |
| История git | Удалённые файлы, например пакет bb_mission 0.3.0 и старые задания под ROS 1 |

Предыдущая версия V1.0.0-beta (июль 2026), оставлена для отката: [образ SD](https://futurelab-uae.technology/s/wXSZisHxTZE6zHg) (~3,4 ГБ) ·
[GCS Windows](https://futurelab-uae.technology/s/PNmQcA7yfLBAY3W) (~291 МБ) · [GCS macOS](https://futurelab-uae.technology/s/4gsYow9JBNACqcG) (~201 МБ).

## Что в каждой папке

| Папка | Что там |
| --- | --- |
| [`lectures/`](lectures/) | Слайды лекций 1–3, тетрадь Python и пособие студента к практике 4 (английский и русский) |
| [`tasks/`](tasks/) | Задания: задачи практики 4, примеры программ, шпаргалки и страница «Студии полёта» |
| [`examples/`](examples/) | Копия для студентов: `drone.py`, `flight_profile.py` и примеры полётных программ (полёт, метки, светодиоды, звуки, камера) |
| [`drone/`](drone/) | Исходники бортового ПО: рабочая область ROS 2, системные файлы и `fleet-setup/` (набор лаборатории для настройки дрона) |
| [`simulation/`](simulation/) | Исходники симулятора (пакет ROS 2, мир Gazebo) и скрипты установки для Windows |
| [`gcs/`](gcs/) | Исходники наземной станции (macOS на Swift, Windows на C#, веб-страница «Студии полёта») |
| [`system-images-for-bumblebee/`](system-images-for-bumblebee/) | Описание и ссылки на образы SD-карты для Raspberry Pi |
| [`PX4_bin/`](PX4_bin/) | Прошивка PX4 для полётного контроллера и что о ней известно |
| [`PX4_parameters/`](PX4_parameters/) | Где лежат текущие группы параметров PX4; старые снимки параметров сохранены как история |
| [`docs/`](docs/) | Описание ПО (английский, русский) |
| [`kezadArucoMap/`](kezadArucoMap/) | Общая тестовая карта из 20 ArUco-меток и формат карты (настоящее поле измеряют на месте) |

## Быстрый старт

### Студентам

1. **Симулятор.** Для первой пробы хватит браузера: откройте [`tasks/practice4/flight.html`](tasks/practice4/) в Chrome. Для полного
   симулятора установите Gazebo: [Windows](https://github.com/futureLabKezad/bumblebee-students/wiki/Gazebo‐Setup‐(Windows)) /
   [macOS](https://github.com/futureLabKezad/bumblebee-students/wiki/Bumblebee‐Gazeba‐Setup‐(macOS)), затем запустите `sim-run flight.py`
   (см. [simulation/README](simulation/README)).
2. **GCS.** Установите приложение GCS 1.4.1 (таблица выше). Его раздел **Flight** — та же «Студия полёта»: редактор карты, редактор
   программы с проверкой кода, 3D-просмотр.
3. **Первая программа.** Начните с [`tasks/practice4/ru/tasks/1_pervyj_polet.py`](tasks/practice4/). Вставьте её в студию, нажмите
   **Simulate** и исправьте то, что покажет проверка. Всегда садитесь в блоке `finally:`. Дальше — [`lectures/`](lectures/) и
   [`tasks/`](tasks/).

На настоящем дроне программа летит только после того, как она работает в симуляторе, и только с преподавателем.

### Преподавателям

1. Запишите образ SD 1.0.1 и поставьте обновление 1.0.2 (таблица выше). Это линия выпуска.
2. Чтобы привести дрон к лабораторной линии, используйте [`drone/fleet-setup/`](drone/fleet-setup/). Это набор лаборатории (пускачи
   для macOS, пакеты, группы PX4 G1–G6, порядок установки для нового дрона). Большая часть текстов в нём на русском.
3. Калибровку датчиков и привязку пульта делайте на каждом дроне вручную. Проверьте переключатели: CH5 — взвод, CH6 — режим,
   CH8 — аварийная остановка моторов.
4. Сборка пакета дрона из исходников: [drone/README.md](drone/README.md). Сборка GCS: [gcs/README.md](gcs/README.md).

## Правила безопасности

- **Винты снимаются при любой проверке на земле:** проверка моторов, новая прошивка, новые параметры, новое ПО на дроне.
- **Пульт всегда у пилота.** Пилот в любой момент может забрать дрон стиками (перехват с пульта), и ПО дрона уступает.
  **CH8 — аварийная остановка:** сразу глушит моторы.
- **Никогда не взводите дрон в помещении рядом с людьми.** Перед взводом все уходят из зоны полёта.
- STOP в GCS сажает дрон и завершает программу. Для программ, запущенных из GCS, защиты дрона ограничивают скорость (0,10 м/с), высоту и время полёта.
  Они помогают, но не заменяют пилота.
- Перед полётом измерьте батарею. Первые полёты на дроне короткие (60–90 с).

## Лицензия

Проект распространяется по лицензии **Apache License 2.0**. Код можно использовать, менять и распространять, если сохранены авторские
права FutureLab и файл `NOTICE`. См. [LICENSE](LICENSE) и [NOTICE](NOTICE). Компоненты, взятые из проекта Clover
(Copter Express Technologies), сохраняют свои исходные уведомления о лицензии MIT.

## Помощь

Установка и частые вопросы описаны в вики: [Bumblebee Students Wiki](https://github.com/futureLabKezad/bumblebee-students/wiki).
Если что-то не работает, спросите преподавателя или откройте Issue в этом репозитории.
