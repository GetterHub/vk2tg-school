# Уведомления о комментариях MAX (школьный сервер, Linux)

Скрипт comments_watch.py постоянно опрашивает MAX (long polling) и мгновенно пересылает вам в MAX каждый новый комментарий к постам канала. Нужен только исходящий интернет; домен, сертификат и открытые порты не требуются.

## Подготовка в MAX (один раз)

1. В настройках канала включите комментарии.
2. Добавьте бота «Центр ИнТех — новости» в канал и назначьте администратором с правом чтения сообщений.

## Установка на сервере

Шаг 1. Каталог и скрипт:

```bash
sudo mkdir -p /opt/max-comments
sudo curl -fsSL -o /opt/max-comments/comments_watch.py \
  https://raw.githubusercontent.com/GetterHub/vk2tg-school/main/server/comments_watch.py
```

Шаг 2. Пользователь службы:

```bash
sudo useradd -r -s /usr/sbin/nologin maxwatch || true
```

Шаг 3. Файл настроек. Откройте редактором:

```bash
sudo nano /opt/max-comments/env
```

Впишите две строки: первой — имя MAX_TOKEN, знак равенства и токен бота (тот же, что в секрете GitHub); второй — имя MAX_USER, знак равенства и ваш user_id из секрета MAX_USER. Сохраните и закройте доступ посторонним:

```bash
sudo chmod 600 /opt/max-comments/env
sudo chown -R maxwatch:maxwatch /opt/max-comments
```

Шаг 4. Служба systemd:

```bash
sudo curl -fsSL -o /etc/systemd/system/comments-watch.service \
  https://raw.githubusercontent.com/GetterHub/vk2tg-school/main/server/comments-watch.service
sudo systemctl daemon-reload
sudo systemctl enable --now comments-watch
```

## Проверка и наблюдение

```bash
systemctl status comments-watch
journalctl -u comments-watch -f
```

Напишите комментарий к любому посту канала от другого аккаунта — уведомление должно прийти в MAX за 1-3 секунды. Разовая проверка без службы: ключи --once --dry-run у скрипта (запускать от пользователя maxwatch с переменными из файла env).

## Важно

- Пока служба работает, НЕ запускайте workflow «MAX: узнать мой ID»: один бот не может отдавать события двум опрашивающим. Ежедневный отчёт в 18:00 не затрагивается.
- При перезапуске сервера служба стартует сама; точка чтения хранится в /opt/max-comments/marker.json, повторных уведомлений не будет.
- Если сервер выключён долго, комментарии за время простоя могут не доставиться (MAX хранит события ограниченное время) — это ограничение long polling.
- Ошибки сети скрипт переживает сам (пауза и повтор); при 401 (отозванный токен) завершается — видно в journalctl.
