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


def split_caption(full, limit=1024):
    if len(full) <= limit:
        return full, ""
    cut = full[:limit - 2]
    idx = max(cut.rfind("\n\n"), cut.rfind("\n"))
    if idx < limit // 2:
        idx = limit - 3
    head = cut[:idx].rstrip() + " …"
    rest = full[idx:].strip()
    return head, rest


def noise(text):
    # True, если в тексте только подпись, хэштеги, ссылки и пустые строки
    for line in text.split("\n"):
        line = line.strip()
        if not line:
            continue
        if line.startswith(("—", "–", "-")):
            continue
        if all(w.startswith("#") or w.startswith("http") for w in line.split()):
            continue
        return False
    return True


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
            opts = "\n".join("• " + (x.get("text") or "") for x in (pl.get("answers") or []))
            extra.append("Опрос: " + (pl.get("question") or "") + ("\n" + opts if opts else ""))
        elif t == "link":
            extra.append(a["link"].get("url", ""))
        elif t == "article":
            art = a["article"]
            extra.append("%s: %s" % (art.get("title", "Статья"),
                                     art.get("view_url") or art.get("url") or link))
    return text, photos[:10], docs[:5], [e for e in extra if e], link
