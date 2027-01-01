import os, sys, json, time, datetime, pathlib, ssl, urllib.request, urllib.parse, urllib.error

MAX_TOKEN = os.environ.get("MAX_TOKEN", "")
MAX_USER  = os.environ.get("MAX_USER", "")
MAX_CHAT  = os.environ.get("MAX_CHAT", "")
MARKER    = pathlib.Path(os.environ.get("MARKER_FILE", "marker.json"))
MSK       = datetime.timezone(datetime.timedelta(hours=3))
HOSTS     = ("platform-api2.max.ru", "botapi.max.ru")
CA_URLS   = ("https://gu-st.ru/content/lending/russian_trusted_root_ca_pem.crt",
             "https://gu-st.ru/content/lending/russian_trusted_sub_ca_pem.crt")
DRY  = "--dry-run" in sys.argv
ONCE = "--once" in sys.argv


class HttpError(RuntimeError):
    pass


class NetError(RuntimeError):
    pass


def log(msg):
    print(datetime.datetime.now(MSK).strftime("%d.%m %H:%M:%S"), msg, flush=True)


def safe(s):
    s = str(s)
    return s.replace(MAX_TOKEN, "***") if MAX_TOKEN else s


def ssl_context():
    # сертификат Минцифры для MAX API
    ctx = ssl.create_default_context()
    for url in CA_URLS:
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                ctx.load_verify_locations(cadata=r.read().decode("utf-8"))
        except Exception as e:
            log("сертификат Минцифры не загружен (%s): %s" % (url, safe(e)))
    return ctx


CTX = ssl_context()


def request(host, method, path, params, body, timeout, tries=3):
    url = "https://%s%s" % (host, path)
    if params:
        url += "?" + urllib.parse.urlencode(params, doseq=True)
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    err = "неизвестная ошибка"
    for attempt in range(tries):
        req = urllib.request.Request(url, data=data, method=method,
                                     headers={"Authorization": MAX_TOKEN,
                                              "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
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


def api(method, path, params=None, body=None, timeout=60):
    err = "неизвестная ошибка"
    for host in HOSTS:
        try:
            return request(host, method, path, params, body, timeout)
        except NetError as e:
            err = e
            log("хост %s не сработал (%s), пробую следующий" % (host, safe(err)))
    raise NetError("MAX недоступен: %s" % safe(err))


def recipient():
    return {"chat_id": int(MAX_CHAT)} if MAX_CHAT else {"user_id": int(MAX_USER)}


URLS = {}


def post_url(pid):
    # ссылка на пост, а не на комментарий
    if not pid:
        return ""
    if pid not in URLS:
        try:
            m = (api("GET", "/messages", {"message_ids": pid}).get("messages") or [{}])[0]
            URLS[pid] = m.get("url") or ""
        except (HttpError, NetError):
            URLS[pid] = ""
    return URLS[pid]


def notify_text(u):
    m = u.get("message") or {}
    s = m.get("sender") or {}
    body = m.get("body") or {}
    r = m.get("recipient") or {}
    name = ("%s %s" % (s.get("first_name", ""), s.get("last_name") or "")).strip() or "Без имени"
    text = (body.get("text") or "").strip() or "[без текста — вложение]"
    pid = r.get("post_id") or ""
    lines = ["💬 Новый комментарий в канале",
             "Автор: %s" % name,
             "Текст: %s" % text[:1500],
             "Пост: %s" % (pid or "?")]
    link = post_url(pid)
    if link:
        lines.append(link)
    return "\n".join(lines)[:4000]


def main():
    if not MAX_TOKEN:
        raise SystemExit("Нет переменной MAX_TOKEN.")
    if not (MAX_USER or MAX_CHAT):
        raise SystemExit("Нет получателя: задайте MAX_USER (или MAX_CHAT).")
    marker = json.loads(MARKER.read_text()).get("marker") if MARKER.exists() else None
    first = marker is None and not ONCE
    log("Старт опроса комментариев")
    log("Получатель: %s" % recipient())
    while True:
        params = {"timeout": 0 if ONCE else 30, "limit": 100, "types": "comment_created"}
        if marker is not None:
            params["marker"] = marker
        try:
            res = api("GET", "/updates", params, timeout=60)
        except HttpError as e:
            if "401" in str(e):
                raise SystemExit("Токен не принят (401): %s" % e)
            log("Ошибка API: %s — пауза 30 с" % e)
            time.sleep(30)
            continue
        except NetError as e:
            log("Сеть: %s — пауза 10 с" % e)
            time.sleep(10)
            continue
        for u in res.get("updates") or []:
            if u.get("update_type") != "comment_created" or first:
                continue
            m = u.get("message") or {}
            if (m.get("sender") or {}).get("is_bot"):
                continue
            text = notify_text(u)
            if DRY:
                log("DRY: " + text.replace("\n", " | "))
            else:
                try:
                    api("POST", "/messages", recipient(), {"text": text, "notify": True})
                    log("Уведомление отправлено (пост %s)" % ((m.get("recipient") or {}).get("post_id") or "?"))
                except (HttpError, NetError) as e:
                    hint = " — проверьте MAX_USER/MAX_CHAT в env" if "404" in str(e) else ""
                    log("Не доставлено: %s%s" % (safe(e), hint))
            time.sleep(0.6)
        new_marker = res.get("marker")
        if new_marker is not None and new_marker != marker:
            marker = new_marker
            MARKER.write_text(json.dumps({"marker": marker}))
        if first:
            first = False
            log("Первый запуск: точка отсчёта запомнена")
        if ONCE:
            log("Опрос выполнен (--once)")
            break


if __name__ == "__main__":
    main()
