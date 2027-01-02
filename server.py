#!/usr/bin/env python3
"""Reel Publisher: a local web panel that posts the videos in ready/ to Instagram, YouTube and a Facebook Page.
Run start.bat (Windows), ./start.sh (macOS/Linux) or: python server.py"""
import http.server, json, os, re, socketserver, sys, threading, time, urllib.parse, webbrowser
import config, covers, facebook, instagram, library, youtube
from datetime import datetime, timedelta, timezone
from instagram import IGError
from youtube import YTError

HERE = os.path.dirname(os.path.abspath(__file__))
POST_LOCK = threading.Lock()
JOB = {"base": "", "platform": "", "n": 0, "total": 0, "steps": [], "results": [], "done": True, "ok": False, "stop": False, "error": "", "link": ""}
ACCOUNT = {"username": "", "error": "", "checked": "", "covers": ""}
YOUTUBE = {"channel": "", "error": "", "checked": ""}
FACEBOOK = {"page": "", "error": "", "warning": "", "checked": ""}
TABLES = {"instagram": "videos", "youtube": "youtube", "facebook": "facebook"}


def run_tasks(tasks):
    """Post one video after another. After a failure, the remaining videos for that platform are left in the queue."""
    broken = set()
    try:
        for n, t in enumerate(tasks, 1):
            base, platform = t["base"], t["platform"]
            if JOB["stop"] or platform in broken:
                continue
            if n > 1:                                 # it may have been held or skipped in the meantime
                if library.one(base, TABLES[platform])["status"] not in ("waiting", "failed") or not library.claim(base, TABLES[platform]):
                    continue
            steps = ["Starting ..."]
            JOB.update(base=base, platform=platform, n=n, steps=steps)
            ok, error, link = True, "", ""
            try:
                if platform == "youtube":
                    _, link = library.yt_post_claimed(base, t["privacy"], t["publish_at"], steps.append)
                elif platform == "facebook":
                    _, link = library.fb_post_claimed(base, t["publish_at"], steps.append)
                else:
                    _, link = library.post_claimed(base, library.one(base)["caption"], steps.append)
                steps.append("DONE.")
            except (IGError, YTError) as e:
                ok, error = False, str(e)
                broken.add(platform)
                steps.append("FAILED: " + error)
            JOB["results"].append({"base": base, "platform": platform, "ok": ok, "error": error, "link": link, "publish_at": t.get("publish_at", "")})
    finally:
        res = JOB["results"]
        bad = next((r for r in res if not r["ok"]), None)
        JOB.update(ok=bool(res) and not bad, error=bad["error"] if bad else "", link=res[-1]["link"] if res else "")
        JOB["done"] = True
        POST_LOCK.release()


def start_tasks(tasks):
    """Check the whole list, reserve the first video, then post in the background."""
    if not tasks:
        return 400, {"error": "nothing to post"}
    for t in tasks:
        if t["platform"] not in TABLES:
            return 400, {"error": "unknown platform"}
        v = library.one(t["base"], TABLES[t["platform"]])
        if not v:
            return 404, {"error": "unknown video"}
        if t["platform"] == "youtube":
            t["privacy"] = t.get("privacy")
            if t["privacy"] not in ("public", "unlisted", "private"):
                return 400, {"error": "choose who can see the video"}
            if library.yt_problem(v):
                return 200, {"error": "%s: %s" % (v["title"] or t["base"], library.yt_problem(v))}
        t["publish_at"] = "" if t["platform"] == "instagram" else t.get("publish_at") or ""     # Instagram cannot schedule
        if t["publish_at"]:
            when = library.parse_time(t["publish_at"])
            if not when:
                return 400, {"error": "bad publishing time"}
            t["publish_at"] = library.utc(when)
    if any(t["platform"] == "youtube" for t in tasks) and not youtube.connected():
        return 200, {"error": "Sign in to YouTube first."}
    if not POST_LOCK.acquire(blocking=False):
        return 409, {"error": "another post is running"}
    try:
        if not library.claim(tasks[0]["base"], TABLES[tasks[0]["platform"]]):
            POST_LOCK.release()
            return 409, {"error": "already posted, or being posted right now"}
        JOB.update(base=tasks[0]["base"], platform=tasks[0]["platform"], n=1, total=len(tasks), steps=["Starting ..."], results=[],
                   done=False, ok=False, stop=False, error="", link="")
        threading.Thread(target=run_tasks, args=(tasks,), daemon=True).start()
    except Exception:
        if POST_LOCK.locked():
            POST_LOCK.release()
        raise
    return 200, {"ok": True}


def youtube_state():
    out = dict(YOUTUBE, configured=False, connected=False, slots=[], sign_in_error=youtube.SIGN_IN["error"],
               signing_in=bool(youtube.SIGN_IN["server"]), folder=youtube.FOLDER, categories=youtube.CATEGORIES)
    try:
        out.update(configured=bool(youtube.client()), connected=youtube.connected(), slots=library.free_slots())
    except YTError as e:
        out["error"] = str(e)
    return out


def facebook_state():
    out = dict(FACEBOOK, connected=bool(FACEBOOK["page"] and not FACEBOOK["error"]), slots=[])
    try:
        last = library.utc(datetime.now(timezone.utc) + timedelta(days=28))
        out["slots"] = [s for s in library.free_slots(table="facebook", ahead=30) if s < last]
    except YTError as e:
        out["error"] = str(e)
    return out


def check_facebook():
    try:
        page = facebook.Page()
        lack, ends = page.check()
        FACEBOOK["warning"] = "This Facebook token stops working on %s. Replace it with a long-lived Page token." % time.strftime(
            "%d %b %Y at %H:%M", time.localtime(ends)) if ends else ""
        FACEBOOK.update(page=page.name or page.id, error="The token is missing a permission: %s. %s" % (", ".join(lack), facebook.GUIDE) if lack else "")
    except IGError as e:
        FACEBOOK.update(page="", error=str(e), warning="")
    FACEBOOK["checked"] = time.strftime("%H:%M")
    return facebook_state()


def state():
    rs, found = library.rows(), library.files()
    yt, fb = ({r["base"]: r for r in library.rows(t)} for t in ("youtube", "facebook"))
    for r in rs:
        f = found.get(r["base"])
        r["has_video"], r["has_thumb"] = bool(f), bool(f and f["thumb"])
        r["yt"], r["fb"] = yt.get(r["base"]), fb.get(r["base"])
    return {"videos": rs, "account": ACCOUNT, "youtube": youtube_state(), "facebook": facebook_state(), "ready_dir": library.ready_dir()}


def check_youtube():
    try:
        YOUTUBE.update(channel=youtube.channel()["title"], error="")
    except YTError as e:
        YOUTUBE.update(channel="", error=str(e))
    YOUTUBE["checked"] = time.strftime("%H:%M")
    return youtube_state()


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "ReelPublisher"

    def log_message(self, *a):
        pass

    def allowed(self, post=False):
        """Only this computer, and only this page, may use the panel."""
        local = ("localhost", "127.0.0.1")
        ok = (self.headers.get("Host") or "").split(":")[0] in local
        if post:
            org = self.headers.get("Origin")
            ok = ok and self.headers.get("X-Admin") == "1" and (not org or urllib.parse.urlparse(org).hostname in local)
        if not ok:
            self.send_error(403)
        return ok

    def send_json(self, code, obj):
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def send_path(self, path, ctype, cache="no-store"):
        if not path or not os.path.isfile(path):
            return self.send_error(404)
        size = os.path.getsize(path)
        start, end, code = 0, size - 1, 200
        m = re.match(r"bytes=(\d*)-(\d*)$", self.headers.get("Range") or "")
        if m and (m.group(1) or m.group(2)):
            if m.group(1):
                start = int(m.group(1))
                end = min(int(m.group(2)), end) if m.group(2) else end
            else:
                start = max(0, size - int(m.group(2)))
            if start > end:
                return self.send_error(416)
            code = 206
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if code == 206:
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        try:
            with open(path, "rb") as f:
                f.seek(start)
                left = end - start + 1
                while left > 0:
                    d = f.read(min(1 << 20, left))
                    if not d:
                        break
                    self.wfile.write(d)
                    left -= len(d)
        except ConnectionError:
            pass

    def do_GET(self):
        if not self.allowed():
            return
        p = urllib.parse.unquote(urllib.parse.urlparse(self.path).path)
        if p in ("/", "/index.html"):
            return self.send_path(os.path.join(HERE, "web", "index.html"), "text/html; charset=utf-8")
        if p == "/api/state":
            return self.send_json(200, state())
        if p == "/api/job":
            return self.send_json(200, JOB)
        if p == "/api/log":
            return self.send_json(200, library.history())
        m = re.match(r"^/(thumb|video)/(.+)$", p)
        if m:
            f = library.files().get(m.group(2)) or {}     # only files listed in the ready folder can be served
            if m.group(1) == "video":
                return self.send_path(f.get("mp4"), "video/mp4")
            t = f.get("thumb") or ""
            return self.send_path(t, "image/png" if t.lower().endswith(".png") else "image/jpeg", "max-age=3600")
        self.send_error(404)

    def do_POST(self):
        if not self.allowed(post=True):
            return
        try:
            d = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            code, out = self.action(urllib.parse.urlparse(self.path).path, d)
        except (IGError, YTError) as e:
            code, out = 200, {"error": str(e)}
        except (KeyError, ValueError, AttributeError, TypeError) as e:
            code, out = 400, {"error": "bad request: %s" % e}
        self.send_json(code, out)

    def action(self, p, d):
        if p == "/api/scan":
            return 200, {"added": library.scan()}
        table = TABLES[d.get("platform") or "instagram"]
        if p == "/api/post":
            return start_tasks([dict(t) for t in d["tasks"]])
        if p == "/api/stop":
            JOB["stop"] = True
            return 200, {"ok": True}
        if p == "/api/caption":
            if table == "youtube":
                return 400, {"error": "YouTube has no caption"}
            library.update(d["base"], table, caption=str(d["caption"]))
            return 200, {"ok": True}
        if p == "/api/youtube_details":
            kw = {k: d[k] for k in library.YT_FIELDS if k in d}
            for k, v in kw.items():
                kw[k] = int(bool(v)) if k in ("kids", "synthetic") else str(v)
            if kw.get("category", "22") not in youtube.CATEGORIES:
                return 400, {"error": "unknown category"}
            if "title" in kw:
                kw["title"] = " ".join(kw["title"].split())
            if kw:
                library.update(d["base"], "youtube", **kw)
            return 200, {"ok": True}
        if p == "/api/status":
            st = d["status"]
            if st not in ("waiting", "hold", "skipped", "posted"):
                return 400, {"error": "bad status"}
            v = library.one(d["base"], table)
            if not v:
                return 404, {"error": "unknown video"}
            if v["status"] == "posting":
                return 409, {"error": "this video is being posted right now"}
            kw = {"status": st, "error": "", "note": ""}
            if st == "posted":
                kw.update(note="marked as posted by hand", posted_at=library.now())
                if re.match(r"https?://", d.get("link") or ""):
                    kw["link"] = d["link"]
            if table != "videos":
                kw["publish_at"] = ""
            library.update(d["base"], table, **kw)
            library.log(d["base"], library.PREFIX.get(table, "") + "status -> " + st)
            return 200, {"ok": True}
        if p == "/api/mark_upto":
            return 200, {"marked": library.mark_upto(d["base"], table)}
        if p == "/api/reorder":
            library.reorder(d["order"])
            return 200, {"ok": True}
        if p == "/api/check":
            try:
                acc = instagram.Account()
                ACCOUNT.update(username=acc.info().get("username", "?"), error="", covers=covers.check(acc.cfg))
            except IGError as e:
                ACCOUNT.update(username="", error=str(e), covers="")
            ACCOUNT["checked"] = time.strftime("%H:%M")
            return 200, ACCOUNT
        if p == "/api/sync_instagram":
            return 200, library.sync_instagram()
        if p == "/api/check_youtube":
            return 200, check_youtube()
        if p == "/api/youtube_sign_in":
            return 200, {"url": youtube.start_sign_in()}
        if p == "/api/check_facebook":
            return 200, check_facebook()
        if p == "/api/sync_facebook":
            return 200, library.sync_facebook()
        if p == "/api/sync_youtube":
            return 200, library.sync_youtube()
        return 404, {"error": "unknown"}


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"      # on Windows this option would let two panels share one port

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], ConnectionError):      # the browser closed the page before the answer: nothing is wrong
            super().handle_error(request, client_address)


def main():
    port = config.number("PANEL_PORT", 8000)
    try:
        srv = Server(("127.0.0.1", port), Handler)
    except OSError:
        sys.exit("Port %d is already in use. Is the panel already running? To use another port, put for example PANEL_PORT=8010 in .env" % port)
    os.makedirs(library.ready_dir(), exist_ok=True)
    library.init()
    library.recover()
    print("Settings file:", config.FILE if os.path.isfile(config.FILE) else "none, using the defaults (see .env.example)")
    print("Videos folder:", library.ready_dir())
    print("New videos added to the queue:", library.scan())
    url = "http://localhost:%d" % port
    print("Reel Publisher is running at", url, "(close this window or press Ctrl+C to stop)", flush=True)
    if not os.environ.get("PANEL_NO_BROWSER"):
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    main()
