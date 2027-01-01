# Надёжное расписание через школьный сервер

Планировщик GitHub пропускает запуски и задерживает их на часы. Поэтому расписание задаёт школьный сервер (systemd-таймеры), а GitHub только выполняет задание по команде workflow_dispatch. Зеркало — каждый час в :37, отчёт — ровно в 18:00 МСК.

## 1. GitHub-токен (один раз)

В GitHub: Settings → Developer settings → Fine-grained tokens → Generate new token.
- Repository access: только GetterHub/vk2tg-school.
- Permissions: Actions — Read and write.
- Срок: максимально удобный (до 1 года); по истечении токен нужно перевыпустить и обновить на сервере.

Скопируйте токен (начинается с github_pat_).

## 2. Файл настроек на сервере

Откройте редактором:

```bash
sudo nano /opt/max-comments/gh-env
```

Впишите две строки: первой — имя GH_TOKEN, знак равенства и скопированный токен; второй — имя GH_REPO, знак равенства и GetterHub/vk2tg-school. Сохраните и закройте доступ:

```bash
sudo chmod 600 /opt/max-comments/gh-env
sudo chown maxwatch:maxwatch /opt/max-comments/gh-env
```

## 3. Скрипт и юниты systemd

```bash
cd /opt/max-comments
sudo curl -fsSL -O https://raw.githubusercontent.com/GetterHub/vk2tg-school/main/server/gh_trigger.py
sudo curl -fsSL -o /etc/systemd/system/vk2tg-trigger@.service https://raw.githubusercontent.com/GetterHub/vk2tg-school/main/server/vk2tg-trigger@.service
sudo curl -fsSL -o /etc/systemd/system/vk2tg-mirror.timer https://raw.githubusercontent.com/GetterHub/vk2tg-school/main/server/vk2tg-mirror.timer
sudo curl -fsSL -o /etc/systemd/system/vk2tg-report.timer https://raw.githubusercontent.com/GetterHub/vk2tg-school/main/server/vk2tg-report.timer
sudo chown maxwatch:maxwatch /opt/max-comments/gh_trigger.py
sudo systemctl daemon-reload
sudo systemctl enable --now vk2tg-mirror.timer vk2tg-report.timer
```

## 4. Проверка

```bash
systemctl list-timers vk2tg-*          # ближайшие запуски
sudo systemctl start vk2tg-trigger@daily-report.yml.service   # разовый тест отчёта
journalctl -u vk2tg-trigger@daily-report.yml.service -n 20 --no-pager
```

В логе должно быть OK daily-report.yml 204, а в MAX — прийти отчёт. Таймер отчёта использует часовой пояс Europe/Moscow; проверьте, что система его понимает: systemd-analyze calendar "*-*-* 18:00:00 Europe/Moscow".

## Примечания

- У workflow «MAX: ежедневный отчёт» cron убран — запускается только сервером (без дублей). У зеркала cron оставлен как резервный: если сервер выключен, GitHub иногда всё же запустит зеркало сам.
- Таймеры с Persistent=true: если сервер был выключен в момент запуска, задание выполнится один раз после включения.
- Токен GitHub лежит только в /opt/max-comments/gh-env (права 600). В чат и в репозиторий его не помещайте.
