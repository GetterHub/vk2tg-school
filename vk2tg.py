import os, json, time, datetime, pathlib, urllib.request, urllib.parse, urllib.error
from vk2tg_lib import chunks, split_caption, parse, noise

VK_TOKEN   = os.environ.get("VK_TOKEN", "")
OWNER_ID   = os.environ.get("VK_OWNER_ID", "")
TG_TOKEN   = os.environ.get("TG_TOKEN", "")
TG_CHAT    = os.environ.get("TG_CHAT", "")
ALERT_CHAT = os.environ.get("ALERT_CHAT", "")
TG_API     = "https://api.telegram.org/bot"
API_V      = "5.199"
STATE      = pathlib.Path("state.json")
SITE       = "https://sosh5rsk.gosuslugi.ru/"
MAX_PER_RUN, PAUSE, SEEN_KEEP = 25, 3.2, 400
MSK = datetime.timezone(datetime.timedelta(hours=3))


def safe(s):
    s = str(s)
    for t in (VK_TOKEN, TG_TOKEN):
        if t:
            s = s.replace(t, "***")
    return s


def api(url, data, tries=4):
    body = urllib.parse.urlencode(data, doseq=True).encode()
    err = "неизвестная ошибка"
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=body), timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            payload = {}
            try:
                payload = json.load(e)
            except Exception:
                payload = {}
            if e.code == 429:
                wait = int((payload.get("parameters") or {}).get("retry_after", 5)) + 1
                print("429, пауза %d с" % wait)
                err = "429 после %d попыток" % (attempt + 1)
                time.sleep(wait)
                continue
            raise RuntimeError("HTTP %s: %s" % (e.code, safe(payload or e.reason)))
        except urllib.error.URLError as e:
            err = safe(e.reason)
            if attempt < tries - 1:
                time.sleep(5 * (attempt + 1))
    raise RuntimeError(err)


def vk(method, **p):
    p["v"] = API_V
    p["access_token"] = VK_TOKEN
    res = api("https://api.vk.com/method/" + method, p)
    if "error" in res:
        raise RuntimeError("VK: " + safe(res["error"].get("error_msg")))
    return res["response"]


def tg(method, **p):
    res = api(TG_API + TG_TOKEN + "/" + method, p)
    if not res.get("ok"):
        raise RuntimeError("TG: " + safe(res.get("description")))
    return res["result"]


def alert(msg):
    print("ALERT:", safe(msg))
    if ALERT_CHAT:
        try:
            tg("sendMessage", chat_id=ALERT_CHAT, text="vk2tg: " + safe(msg)[:3500])
        except Exception as e:
            print("алерт не доставлен:", safe(e))


def send_photos(photos, caption):
    if len(photos) == 1:
        tg("sendPhoto", chat_id=TG_CHAT, photo=photos[0], caption=caption)
    else:
        media = [{"type": "photo", "media": u} for u in photos]
        if caption:
            media[0]["caption"] = caption
        tg("sendMediaGroup", chat_id=TG_CHAT, media=json.dumps(media, ensure_ascii=False))
    time.sleep(PAUSE)


def send_text(full):
    for part in chunks(full, 4096):
        if noise(part):
            continue
        tg("sendMessage", chat_id=TG_CHAT, text=part, disable_web_page_preview="true")
        time.sleep(PAUSE)


def publish(p):
    text, photos, docs, extra, link = parse(p)
    body = (text + ("\n\n" + "\n".join(extra) if extra else "")).strip()
    full = (body + "\n\n" + link + "\n" + SITE).strip()
    if photos:
        head, rest = split_caption(full)
        send_photos(photos, head)
        if rest:
            send_text(rest)
    else:
        send_text(full)
    for url, title in docs:
        try:
            tg("sendDocument", chat_id=TG_CHAT, document=url, caption=title[:1024])
        except RuntimeError:
            tg("sendMessage", chat_id=TG_CHAT, text="%s: %s" % (title, url))
        time.sleep(PAUSE)


def save(state):
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def main():
    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    seen = set(state.get("seen") or [])
    fails = state.get("fails") or {}
    state["beat"] = datetime.datetime.now(MSK).strftime("%Y-%m-%d")

    items = vk("wall.get", owner_id=OWNER_ID, count=100, filter="owner")["items"]
    fresh = sorted([p for p in items if p["id"] not in seen],
                   key=lambda x: (x.get("date", 0), x["id"]))

    if not state.get("seen"):
        state["seen"] = sorted([p["id"] for p in items], reverse=True)[:SEEN_KEEP]
        save(state)
        print("Инициализация: запомнено", len(items), "записей без публикации")
        return

    sent = 0
    for p in fresh[:MAX_PER_RUN]:
        pid = str(p["id"])
        if fails.get(pid, 0) >= 3:
            print("пропуск проблемной записи", pid)
            seen.add(p["id"])
            continue
        try:
            publish(p)
            seen.add(p["id"])
            fails.pop(pid, None)
            sent += 1
            print("опубликована запись", pid)
        except Exception as e:
            fails[pid] = fails.get(pid, 0) + 1
            alert("запись %s не перенесена (попытка %d): %s" % (pid, fails[pid], e))
            break

    state["seen"] = sorted(seen, reverse=True)[:SEEN_KEEP]
    state["fails"] = fails
    save(state)
    print("Отправлено:", sent, "| в очереди осталось:", max(0, len(fresh) - sent))


try:
    main()
except Exception as e:
    alert("сбой запуска: %s" % e)
    raise
