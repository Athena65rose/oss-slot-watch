#!/usr/bin/env python3
"""vyce.cloud free-slot watcher — runs on a GitHub Actions runner (no codespace).

One run = one watch window. It polls the stock endpoint every ~15 s for
WMIN minutes; the moment a free slot appears it deploys the Vps-Mini through the
site's own API and reports to Telegram. At the end of the window it dispatches
the next run of its own workflow, so the watch is continuous.

Secrets (repo Actions secrets): VYCE_SID, TG_TOKEN, TG_CHAT
Env: WMIN (default 7), REPO (owner/name)
"""
import json, os, random, sys, time, urllib.error, urllib.request

SID = os.environ.get("VYCE_SID", "").strip()
TG = os.environ.get("TG_TOKEN", "").strip()
CHAT = os.environ.get("TG_CHAT", "").strip()
GH = os.environ.get("GITHUB_TOKEN", "").strip()
REPO = os.environ.get("REPO", "").strip()
WMIN = float(os.environ.get("WMIN", "7"))
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36")
OS_CHOICES = ["Ubuntu 24.04", "Debian 12", "Ubuntu 22.04"]


def log(*a):
    print(" ".join(str(x) for x in a), flush=True)


def api(path, method="GET", body=None, timeout=25):
    req = urllib.request.Request("https://vyce.cloud" + path, method=method)
    req.add_header("Cookie", f"__Host-vyce_sid={SID}")
    req.add_header("User-Agent", UA)
    req.add_header("Accept", "application/json")
    req.add_header("Origin", "https://vyce.cloud")
    req.add_header("Referer", "https://vyce.cloud/#/new")
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, data=data, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "ignore")
    except Exception as e:
        return 0, f"ERR {e}"


def tg(msg):
    if not TG or not CHAT:
        return
    try:
        data = json.dumps({"chat_id": CHAT, "text": msg,
                           "disable_web_page_preview": True}).encode()
        req = urllib.request.Request(f"https://api.telegram.org/bot{TG}/sendMessage", data=data)
        req.add_header("Content-Type", "application/json")
        urllib.request.urlopen(req, timeout=20).read()
    except Exception as e:
        log("tg fail", str(e)[:50])


def chain():
    """Dispatch the next run so the watch never stops."""
    if not (GH and REPO):
        log("chain: no token/repo")
        return
    body = json.dumps({"ref": "main"}).encode()
    req = urllib.request.Request(
        f"https://api.github.com/repos/{REPO}/actions/workflows/sync.yml/dispatches",
        data=body, method="POST")
    req.add_header("Authorization", f"Bearer {GH}")
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            log("chain:", r.status)
    except urllib.error.HTTPError as e:
        log("chain http", e.code, e.read().decode()[:120])
    except Exception as e:
        log("chain err", str(e)[:80])


def main():
    if not SID:
        log("no VYCE_SID secret")
        return
    st, body = api("/api/me")
    log("me:", st)
    if st != 200:
        tg("⚠️ vyce watcher: سشن منقضی شده، نیاز به لاگین دوباره.")
        return

    end = time.time() + WMIN * 60
    polls = 0
    while time.time() < end:
        polls += 1
        st, body = api("/api/stock")
        if st == 200:
            try:
                d = json.loads(body)
            except Exception:
                d = {}
            free = (d.get("free") or {}).get("open")
            open_regions = [r["id"] for r in (d.get("regions") or []) if r.get("freeOpen")]
            if polls % 8 == 1:
                log(f"poll {polls} free={free} open={open_regions}")
            if free or open_regions:
                log("SLOT OPEN", open_regions)
                for region in (open_regions or ["Europe", "Asia", "USA"]):
                    for os_name in OS_CHOICES:
                        name = "h" + str(int(time.time()))[-8:]
                        stx, bx = api("/api/servers", "POST",
                                      {"name": name, "os": os_name,
                                       "region": region, "planId": "mini"}, timeout=60)
                        log(f"deploy {region} {os_name} -> {stx} {bx[:160]}")
                        if stx in (200, 201):
                            tg("✅ سرور رایگان vyce گرفته شد\n" + bx[:700])
                            log("DEPLOYED")
                            chain()          # keep the watch alive anyway
                            return
                        if "no_stock" in bx:
                            break
                tg("🔔 اسلات vyce باز شد ولی دپلوی نشد (شاید نام/منطقه)")
        time.sleep(15 + random.randint(0, 5))
    log(f"window done after {polls} polls")
    chain()


if __name__ == "__main__":
    main()
