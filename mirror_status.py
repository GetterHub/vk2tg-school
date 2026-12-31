import os, json, datetime, urllib.request

MSK = datetime.timezone(datetime.timedelta(hours=3))
REPO = os.environ.get("GITHUB_REPOSITORY", "GetterHub/vk2tg-school")
GH_TOKEN = os.environ.get("GH_TOKEN", "")


def last_run():
    url = "https://api.github.com/repos/%s/actions/workflows/vk2tg.yml/runs?per_page=1&status=completed" % REPO
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json",
                                               "User-Agent": "vk2tg-notify"})
    if GH_TOKEN:
        req.add_header("Authorization", "Bearer " + GH_TOKEN)
    with urllib.request.urlopen(req, timeout=30) as r:
        runs = json.load(r).get("workflow_runs") or []
    return runs[0] if runs else None


def line(state):
    today = datetime.datetime.now(MSK).strftime("%Y-%m-%d")
    try:
        run = last_run()
    except Exception:
        run = None
    if run:
        ts = datetime.datetime.fromisoformat(run["run_started_at"].replace("Z", "+00:00")).astimezone(MSK)
        c = run.get("conclusion")
        mark = "✅" if c == "success" else ("❌" if c == "failure" else "⚠️ " + str(c))
        return ("Последний запуск зеркала: %s (МСК) %s" % (ts.strftime("%d.%m %H:%M"), mark),
                ts.strftime("%Y-%m-%d") == today)
    return ("Последний запуск зеркала: %s" % (state.get("beat") or "нет данных"),
            state.get("beat") == today)
