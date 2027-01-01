import os, sys, json, time, urllib.request, urllib.error

GH_TOKEN = os.environ.get("GH_TOKEN", "")
REPO = os.environ.get("GH_REPO", "GetterHub/vk2tg-school")
WF = sys.argv[1] if len(sys.argv) > 1 else ""
if not GH_TOKEN or not WF:
    raise SystemExit("Нужны GH_TOKEN и имя workflow (аргумент).")
url = "https://api.github.com/repos/%s/actions/workflows/%s/dispatches" % (REPO, WF)
body = json.dumps({"ref": "main"}).encode()
err = ""
for attempt in range(3):
    req = urllib.request.Request(url, data=body, method="POST",
        headers={"Authorization": "Bearer " + GH_TOKEN,
                 "Accept": "application/vnd.github+json",
                 "User-Agent": "vk2tg-trigger",
                 "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            print("OK", WF, r.status)
            break
    except urllib.error.HTTPError as e:
        raise SystemExit("HTTP %s: %s" % (e.code, e.read().decode()[:200]))
    except urllib.error.URLError as e:
        err = str(e.reason)
        time.sleep(5 * (attempt + 1))
else:
    raise SystemExit("Сеть: %s" % err)
