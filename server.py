#!/usr/bin/env python3
"""Reel Publisher: a local web panel that posts the videos in ready/ to Instagram as Reels.
Run start.bat (Windows), ./start.sh (macOS/Linux) or: python server.py"""
import http.server, json, os, re, socketserver, sys, threading, time, urllib.parse, webbrowser
import covers, instagram, library
from instagram import IGError

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get("PANEL_PORT", "8000"))
POST_LOCK = threading.Lock()
JOB = {"base": "", "steps": [], "done": True, "ok": False, "error": "", "link": ""}
ACCOUNT = {"username": "", "error": "", "checked": "", "covers": ""}


def do_post(base, caption):
    say = JOB["steps"].append
    try:
        _, link = library.post_claimed(base, caption, say)
        JOB.update(ok=True, link=link)
        say("DONE. Posted as a Reel.")
    except IGError as e:
        JOB.update(ok=False, error=str(e))
        say("FAILED: " + str(e))
    finally:
        JOB["done"] = True
        POST_LOCK.release()


def start_post(base, caption):
    v = library.one(base)
    if not v:
        return 404, {"error": "unknown video"}
    if not POST_LOCK.acquire(blocking=False):
        return 409, {"error": "another post is running"}
    try:
        if not library.claim(base):
            POST_LOCK.release()
            return 409, {"error": "already posted, or being posted right now"}
        if caption is None:
            caption = v["caption"]
        else:
            library.update(base, caption=caption)
        JOB.update(base=base, steps=["Starting ..."], done=False, ok=False, error="", link="")
        threading.Thread(target=do_post, args=(base, caption), daemon=True).start()
    except Exception:
        if POST_LOCK.locked():
            POST_LOCK.release()
        raise
    return 200, {"ok": True}


def state():
    rs, found, counts = library.rows(), library.files(), {}
    for r in rs:
        f = found.get(r["base"])
        r["has_video"], r["has_thumb"] = bool(f), bool(f and f["thumb"])
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    nxt = next((r["base"] for r in rs if r["status"] in ("waiting", "failed") and r["has_video"]), "")
    return {"videos": rs, "counts": counts, "next": nxt, "account": ACCOUNT, "ready_dir": library.ready_dir()}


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
        except IGError as e:
            code, out = 200, {"error": str(e)}
        except (KeyError, ValueError, AttributeError) as e:
            code, out = 400, {"error": "bad request: %s" % e}
        self.send_json(code, out)

    def action(self, p, d):
        if p == "/api/scan":
            return 200, {"added": library.scan()}
        if p == "/api/post":
            return start_post(d["base"], d.get("caption"))
        if p == "/api/caption":
            library.update(d["base"], caption=d["caption"])
            return 200, {"ok": True}
        if p == "/api/status":
            st = d["status"]
            if st not in ("waiting", "hold", "skipped", "posted"):
                return 400, {"error": "bad status"}
            v = library.one(d["base"])
            if v and v["status"] == "posting":
                return 409, {"error": "this video is being posted right now"}
            kw = {"status": st, "error": "", "note": ""}
            if st == "posted":
                kw.update(note="marked as posted by hand", posted_at=library.now())
                if re.match(r"https?://", d.get("link") or ""):
                    kw["link"] = d["link"]
            library.update(d["base"], **kw)
            library.log(d["base"], "status -> " + st)
            return 200, {"ok": True}
        if p == "/api/mark_upto":
            return 200, {"marked": library.mark_upto(d["base"])}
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
        return 404, {"error": "unknown"}


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"      # on Windows this option would let two panels share one port


def main():
    try:
        srv = Server(("127.0.0.1", PORT), Handler)
    except OSError:
        sys.exit("Port %d is already in use. Is the panel already running? To use another port, set PANEL_PORT, e.g. PANEL_PORT=8010" % PORT)
    os.makedirs(library.ready_dir(), exist_ok=True)
    library.init()
    library.recover()
    print("Videos folder:", library.ready_dir())
    print("New videos added to the queue:", library.scan())
    url = "http://localhost:%d" % PORT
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
