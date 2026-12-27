"""Instagram Graph API client: posts a local video file as a Reel (Python standard library only)."""
import json, os, time, urllib.error, urllib.parse, urllib.request
import config

HERE = os.path.dirname(os.path.abspath(__file__))
SETTINGS = os.path.join(HERE, "instagram_settings.json")
DEFAULT_VERSION = "v23.0"


class IGError(Exception):
    def __init__(self, msg, code=0):
        super().__init__(msg)
        self.code = code                       # Meta's own error number, 0 if there was no answer


def load_settings():
    try:
        with open(SETTINGS, encoding="utf-8-sig") as f:
            cfg = json.load(f)
    except FileNotFoundError:
        return {}
    except (ValueError, OSError) as e:
        raise IGError("instagram_settings.json could not be read: %s" % e)
    if not isinstance(cfg, dict):
        raise IGError('instagram_settings.json must look like {"access_token": "..."}')
    return cfg


def save_settings(cfg):
    tmp = SETTINGS + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
    os.replace(tmp, SETTINGS)


def call(method, url, params=None, data=None, headers=None, timeout=300, who="Instagram"):
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        try:
            err = json.loads(body)["error"]
            msg, code = err["message"], int(err.get("code") or -1)
            if err.get("error_user_msg"):
                msg += " (%s)" % err["error_user_msg"]
        except Exception:
            msg, code = body, -1
        raise IGError("%s said (HTTP %s): %s" % (who, e.code, msg), code)
    except OSError as e:
        raise IGError("Could not reach %s: %s (check your internet connection)" % (who, getattr(e, "reason", e)))
    try:
        return json.loads(body)
    except ValueError:
        return {"raw": body}


class Account:
    def __init__(self):
        self.cfg = load_settings()
        self.token = str(self.cfg.get("access_token") or "").strip()
        if not self.token or self.token.startswith("PASTE"):
            raise IGError("No access token yet. Copy instagram_settings.example.json to instagram_settings.json and put your token in it (see README).")
        self.ig_login = self.token.startswith("IG")
        host = self.cfg.get("api_host") or ("https://graph.instagram.com" if self.ig_login else "https://graph.facebook.com")
        self.host = host.rstrip("/")
        self.version = config.get("META_API_VERSION") or self.cfg.get("api_version") or DEFAULT_VERSION
        self.base = self.host + "/" + self.version
        self.uid = str(self.cfg.get("ig_user_id") or "").strip()
        if not self.uid:
            if not self.ig_login:
                raise IGError('This token needs "ig_user_id" in instagram_settings.json (see README).')
            self.uid = str(self.get("/me", fields="user_id").get("user_id") or "")
            if not self.uid:
                raise IGError('Could not find your account ID. Add "ig_user_id" to instagram_settings.json.')

    def get(self, path, timeout=60, **params):
        return call("GET", self.base + path, dict(params, access_token=self.token), timeout=timeout)

    def info(self):
        return self.get("/" + self.uid, fields="username", timeout=30)

    def recent_media(self, limit=100):
        return self.get("/%s/media" % self.uid, fields="id,caption,permalink,timestamp", limit=limit).get("data", [])

    def publish_reel(self, mp4, caption, progress=lambda s: None, cover_url=""):
        try:
            cid = self._prepare(mp4, caption, progress, cover_url)
        except IGError as e:
            if not cover_url:
                raise
            progress("Failed with the cover image: %s\nNothing was published. Trying again with a video frame as the cover ..." % e)
            cid = self._prepare(mp4, caption, progress)
        return self._publish(cid, progress)

    def _prepare(self, mp4, caption, progress, cover_url=""):
        """Upload the video and wait until it is ready. Publishes nothing."""
        size = os.path.getsize(mp4)
        progress("1/4 Creating upload container ...")
        params = {"media_type": "REELS", "upload_type": "resumable", "caption": caption,
                  "thumb_offset": config.number("COVER_MOMENT_MS", int(self.cfg.get("thumb_offset_ms", 1500))), "access_token": self.token}
        if cover_url:
            params["cover_url"] = cover_url      # Instagram then ignores thumb_offset
        c = call("POST", self.base + "/%s/media" % self.uid, params)
        cid = c.get("id")
        if not cid:
            raise IGError("No container id returned: %s" % c)
        uri = c.get("uri") or "https://rupload.facebook.com/ig-api-upload/%s/%s" % (self.version, cid)
        progress("2/4 Uploading video (%.1f MB) ..." % (size / 1e6))
        with open(mp4, "rb") as f:
            blob = f.read()
        r = call("POST", uri, data=blob, headers={
            "Authorization": "OAuth " + self.token, "offset": "0", "file_size": str(size),
            "Content-Type": "application/octet-stream"})
        if r.get("success") is False:
            raise IGError("Upload failed: %s" % r)
        progress("3/4 Waiting for Instagram to process the video ...")
        for _ in range(72):
            s = self.get("/" + cid, fields="status_code,status")
            code = s.get("status_code")
            progress("    status: %s" % code)
            if code == "FINISHED":
                return cid
            if code in ("ERROR", "EXPIRED"):
                raise IGError("Instagram could not process the video: %s" % s)
            time.sleep(5)
        raise IGError("Timed out waiting for processing. Nothing was published; try again later.")

    def _publish(self, cid, progress):
        progress("4/4 Publishing ...")
        try:
            p = call("POST", self.base + "/%s/media_publish" % self.uid, {"creation_id": cid, "access_token": self.token})
        except IGError as e:
            raise IGError("%s\nThe Reel may still have gone live: check Instagram before you try again." % e)
        mid = p.get("id")
        if not mid:
            raise IGError("Publish failed: %s\nCheck Instagram before you try again." % p)
        link = ""
        try:
            link = self.get("/" + mid, fields="permalink").get("permalink", "")
        except IGError:
            pass
        return mid, link

    def refresh_token(self):
        """Extend an Instagram Login token for another 60 days. Returns True if it was renewed."""
        if not self.ig_login:
            return False
        try:
            r = call("GET", self.host + "/refresh_access_token",
                     {"grant_type": "ig_refresh_token", "access_token": self.token}, timeout=60)
            if not r.get("access_token"):
                return False
            self.cfg["access_token"] = self.token = r["access_token"]
            save_settings(self.cfg)
            return True
        except (IGError, OSError):
            return False
