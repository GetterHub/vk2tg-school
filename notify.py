import os, sys, json, time, datetime, pathlib, ssl, urllib.request, urllib.parse, urllib.error

MAX_TOKEN = os.environ.get("MAX_TOKEN", "")
MAX_USER  = os.environ.get("MAX_USER", "")
MAX_CHAT  = os.environ.get("MAX_CHAT", "")
STATE     = pathlib.Path("state.json")
MSK       = datetime.timezone(datetime.timedelta(hours=3))
HOSTS     = ("platform-api2.max.ru", "botapi.max.ru")
CA_URLS   = ("https://gu-st.ru/content/lending/russian_trusted_root_ca_pem.crt",
             "https://gu-st.ru/content/lending/russian_trusted_sub_ca_pem.crt")


class HttpError(RuntimeError):
    pass


class NetError(RuntimeError):
    pass


def safe(s):
    s = str(s)
    return s.replace(MAX_TOKEN, "***") if MAX_TOKEN else s


def ssl_context():
    # MAX API подписан сертификатом Минцифры, которого нет в системном хранилище раннера
    ctx = ssl.create_default_context()
    for url in CA_URLS:
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                ctx.load_verify_locations(cadata=r.read().decode("utf-8"))
        except Exception as e:
            print("сертификат Минцифры не загружен (%s): %s" % (url, safe(e)))
    return ctx


CTX = ssl_context()


def request(host, method, path, params, body, tries=3):
    url = "https://%s%s" % (host, path)
    if params:
        url += "?" + urllib.parse.urlencode(params)
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    err = "неизвестная ошибка"
    for attempt in range(tries):
        req = urllib.request.Request(url, data=data, method=method,
                                     headers={"Authorization": MAX_TOKEN,
                                              "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60, context=CTX) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            try:
                payload = json.load(e)
            except Exception:
                payload = {}
            if e.code == 429 and attempt < tries - 1:
                err = "429 после %d попыток" % (attempt + 1)
                time.sleep(5 * (attempt + 1))
                continue
            raise HttpError("MAX HTTP %s: %s" % (e.code, safe(payload or e.reason)))
        except (urllib.error.URLError, TimeoutError) as e:
            err = safe(getattr(e, "reason", e))
            if attempt < tries - 1:
                time.sleep(3 * (attempt + 1))
    raise NetError(err)


def api(method, path, params=None, body=None):
    err = "неизвестная ошибка"
    for host in HOSTS:
        try:
            return request(host, method, path, params, body)
        except NetError as e:
            err = e
            print("хост %s не сработал (%s), пробую следующий" % (host, safe(err)))
    raise NetError("MAX недоступен: %s" % safe(err))


def whoami():
    me = api("GET", "/me")
    print("Бот: %s (@%s), user_id=%s" % (me.get("name"), me.get("username"), me.get("user_id")))
    upd = api("GET", "/updates", {"limit": 100})
    found = set()
    for u in upd.get("updates") or []:
        m = u.get("message") or {}
        s = m.get("sender") or {}
        r = m.get("recipient") or {}
        if s.get("is_bot") or not s.get("user_id") or s["user_id"] in found:
            continue
        found.add(s["user_id"])
        print("user_id=%s | %s %s | chat_id=%s (%s)" % (
            s["user_id"], s.get("first_name", ""), s.get("last_name") or "",
            r.get("chat_id"), r.get("chat_type")))
    if not found:
        print("Входящих сообщений пока нет. Напишите боту в MAX любое сообщение и запустите этот workflow ещё раз.")


def report(dry=False):
    if not (MAX_CHAT or MAX_USER):
        raise SystemExit("Не задан получатель: добавьте секрет MAX_USER (или MAX_CHAT). "
                         "Узнать ID поможет workflow «MAX: узнать мой ID».")
    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    now = int(time.time())
    since = state.get("report_ts") or now - 86400
    entries = [e for e in state.get("log") or [] if since < e.get("ts", 0) <= now]
    sent = sum(e.get("sent", 0) for e in entries)
    failed = sum(e.get("failed", 0) for e in entries)

    def fmt(ts):
        return datetime.datetime.fromtimestamp(ts, MSK).strftime("%d.%m %H:%M")

    lines = ["📋 VK → Telegram: отчёт за сутки",
             "Период: %s — %s (МСК)" % (fmt(since), fmt(now)),
             "Перенесено публикаций: %d" % sent,
             "Ошибок переноса: %d" % failed]
    if state.get("fails"):
        lines.append("Проблемных записей в очереди: %d" % len(state["fails"]))
    lines.append("Последний запуск зеркала: %s" % (state.get("beat") or "нет данных"))
    alive = state.get("beat") == datetime.datetime.now(MSK).strftime("%Y-%m-%d")
    if not alive:
        lines.append("⚠️ Зеркало сегодня не запускалось — проверьте workflow «VK -> Telegram»!")
    if sent == 0 and failed == 0 and alive:
        lines.append("Новых публикаций не было — зеркало работает в штатном режиме.")
    text = "\n".join(lines)[:4000]

    if dry:
        print("DRY RUN, отчёт не отправлен:\n" + text)
        return
    params = {"chat_id": int(MAX_CHAT)} if MAX_CHAT else {"user_id": int(MAX_USER)}
    api("POST", "/messages", params, {"text": text, "notify": True})
    state["report_ts"] = now
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Отчёт отправлен:\n" + text)


if __name__ == "__main__":
    if not MAX_TOKEN:
        raise SystemExit("Нет переменной MAX_TOKEN (секрет репозитория).")
    if "--whoami" in sys.argv:
        whoami()
    else:
        report(dry="--dry-run" in sys.argv)
