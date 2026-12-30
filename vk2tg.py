import os, json, time, datetime, pathlib, urllib.request, urllib.parse, urllib.error

VK_TOKEN   = os.environ["VK_TOKEN"]
OWNER_ID   = os.environ["VK_OWNER_ID"]            # ID паблика со знаком минус: -123456789
TG_TOKEN   = os.environ["TG_TOKEN"]
TG_CHAT    = os.environ["TG_CHAT"]                # @username канала
ALERT_CHAT = os.environ.get("ALERT_CHAT", "")     # личный chat_id для ошибок, можно пусто
API_V      = "5.199"
STATE      = pathlib.Path("state.json")
SITE       = "https://shkola5rasskazovo-r68.gosweb.gosuslugi.ru/"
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
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=body), timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            payload = {}
            try:
                payload = json.load(e)
            except Exception:
                pass
            if e.code == 429:
                wait = int(payload.get("parameters", {}).get("retry_after", 5)) + 1
                print("429, пауза", wait, "с")
                time.sleep(wait)
                continue
            raise RuntimeError("HTTP %s: %s" % (e.code, safe(payload or e.reason)))
        except urllib.error.URLError as e:
            if attempt == tries - 1:
                raise RuntimeError(safe(e.reason))
            time.sleep(5 * (attempt + 1))
    raise RuntimeError("запрос не выполнен")


def vk(method, **p):
    p.update(v=API_V, access_token=VK_TOKEN)
    res = api("https://api.vk.com/method/" + method, p)
    if "error" in res:
        raise RuntimeError("VK: " + safe(res["error"].get("error_msg")))
    return res["response"]


def tg(method, **p):
    res = api("https://api.telegram.org/bot%s/%s" % (TG_TOKEN, method), p)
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


def chunks(text, limit):
    out, cur = [], ""
    for line in text.split("\n"):
        piece = line + "\n"
        if len(cur) + len(piece) <= limit:
            cur += piece
        else:
            if cur.strip():
                out.append(cur.rstrip())
            while len(piece) > limit:
                out.append(piece[:limit].rstrip())
                piece = piece[limit:]
            cur = piece
    if cur.strip():
        out.append(cur.rstrip())
    return out or [""]


def parse(p):
    text, atts = p.get("text") or "", list(p.get("attachments") or [])
    link = "https://vk.com/wall%s_%s" % (p["owner_id"], p["id"])
    if p.get("copy_history"):
        o = p["copy_history"][0]
        text = (text + "\n\n" + (o.get("text") or "")).strip()
        atts += o.get("attachments") or []
        link = "https://vk.com/wall%s_%s" % (o["owner_id"], o["id"])
    photos, docs, extra = [], [], []
    for a in atts:
        t = a.get("type")
        if t == "photo":
            sizes = a["photo"].get("sizes") or []
            if sizes:
                photos.append(max(sizes, key=lambda s: s.get("width", 0))["url"])
        elif t == "doc":
            d = a["doc"]
            if d.get("url"):
                docs.append((d["url"], d.get("title") or "Файл"))
        elif t == "video":
            v = a["video"]
            extra.append("Видео: https://vk.com/video%s_%s" % (v["owner_id"], v["id"]))
        elif t == "poll":
            pl = a["poll"]
            extra.append("Опрос: " + pl.get("question", "") + "\n" +
                         "\n".join("• " + x.get("text", "") for x in pl.get("answers", [])))
        elif t == "link":
            extra.append(a["link"].get("url", ""))
        elif t == "article":
            art = a["article"]
            extra.append("%s: %s" % (art.get("title", "Статья"),
                                     art.get("view_url") or art.get("url") or link))
    return text, photos[:10], docs[:5], [e for e in extra if e], link


def send_photos(photos, caption):
    if len(photos) == 1:
        tg("sendPhoto", chat_id=TG_CHAT, photo=photos[0], caption=caption)
    else:
        media = [{"type": "photo", "media": u} for u in photos]
        if caption:
            media[0]["caption"] = caption
        tg("sendMediaGroup", chat_id=TG_CHAT, media=json.dumps(media, ensure_ascii=False))
    time.sleep(PAUSE)


def publish(p):
    text, photos, docs, extra, link = parse(p)
    body = (text + ("\n\n" + "\n".join(extra) if extra else "")).strip()
    tail = "\n\n" + link + "\n" + SITE
    if photos and len(body + tail) <= 1024:
        send_photos(photos, body + tail)
    else:
        for part in chunks((body + tail).strip(), 4096):
            tg("sendMessage", chat_id=TG_CHAT, text=part,
               link_preview_options=json.dumps({"is_disabled": True}))
            time.sleep(PAUSE)
        if photos:
            send_photos(photos, "")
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
    fresh = sorted([p for p in items if p["id"] not in seen], key=lambda x: (x.get("date", 0), x["id"]))

    if not state.get("seen"):                      # первый запуск — архив не выливаем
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
            break                                  # порядок сохраняем, повторим позже

    state["seen"] = sorted(seen, reverse=True)[:SEEN_KEEP]
    state["fails"] = fails
    save(state)
    print("Отправлено:", sent, "| в очереди осталось:", max(0, len(fresh) - sent))


try:
    main()
except Exception as e:
    alert("сбой запуска: %s" % e)
    raise
