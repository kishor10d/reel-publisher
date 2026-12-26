"""YouTube Data API client: Google sign-in and video uploads (Python standard library only)."""
import base64, glob, hashlib, html, http.client, http.server, json, os, re, secrets, threading, time
import urllib.error, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
FOLDER = HERE                                  # holds client_secret*.json, youtube_token.json and youtube_settings.json
AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com"
UPLOAD = "https://www.googleapis.com/auth/youtube.upload"
READ = "https://www.googleapis.com/auth/youtube.readonly"
CHUNK = 4 * 1024 * 1024                        # must be a multiple of 256 KB
RETRY_WAIT = 2                                 # seconds; doubles after each failed attempt
SIGN_IN_SECONDS = 600
CATEGORIES = {"1": "Film & Animation", "2": "Autos & Vehicles", "10": "Music", "15": "Pets & Animals", "17": "Sports",
              "19": "Travel & Events", "20": "Gaming", "22": "People & Blogs", "23": "Comedy", "24": "Entertainment",
              "25": "News & Politics", "26": "Howto & Style", "27": "Education", "28": "Science & Technology",
              "29": "Nonprofits & Activism"}
HINTS = {
    "quotaExceeded": "Today's API limit is used up. It resets at midnight Pacific Time.",
    "uploadLimitExceeded": "YouTube's own daily upload limit for this channel is reached. Try again tomorrow.",
    "youtubeSignupRequired": "This Google account has no YouTube channel. Sign in again and pick the right account.",
    "accessNotConfigured": "Turn on the YouTube Data API v3 in your Google Cloud project, wait a minute and try again.",
    "insufficientPermissions": "Sign in to YouTube again and tick every permission.",
}


class YTError(Exception):
    def __init__(self, msg, code=0, reason=""):
        super().__init__(msg)
        self.code, self.reason = code, reason


# ---------- files ----------
def _path(name):
    return os.path.join(FOLDER, name)


def _load(name):
    try:
        with open(_path(name), encoding="utf-8-sig") as f:
            d = json.load(f)
    except FileNotFoundError:
        return {}
    except (ValueError, OSError) as e:
        raise YTError("%s could not be read: %s" % (name, e))
    if not isinstance(d, dict):
        raise YTError("%s must contain a JSON object" % name)
    return d


def settings():
    return _load("youtube_settings.json")


def client():
    """(client_id, client_secret) from the file downloaded from Google, or None if it is not there yet."""
    found = sorted(glob.glob(os.path.join(glob.escape(FOLDER), "client_secret*.json")))
    if not found:
        return None
    c = _load(os.path.basename(found[0]))
    if "web" in c:
        raise YTError('%s is for a "Web application". Create an OAuth client of type "Desktop app" instead.' % os.path.basename(found[0]))
    c = c.get("installed") or {}
    if not c.get("client_id"):
        raise YTError("%s is not an OAuth client file from Google" % os.path.basename(found[0]))
    return c["client_id"], c.get("client_secret", "")


def connected():
    return bool(_load("youtube_token.json").get("refresh_token"))


def _save_token(refresh):
    tmp = _path("youtube_token.json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"refresh_token": refresh}, f)
    os.replace(tmp, _path("youtube_token.json"))
    ACCESS.update(token="", until=0)


# ---------- HTTP ----------
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):            # 308 means "send the next part" here, not a redirect
        return None


_opener = urllib.request.build_opener(_NoRedirect)


def _send(method, url, data=None, headers=None, timeout=120):
    """(status, headers, body). Raises YTError(code=0) only when there was no answer."""
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    try:
        with _opener.open(req, timeout=timeout) as r:
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        try:
            return e.code, e.headers, e.read()
        except OSError:
            return e.code, e.headers, b""
    except (OSError, http.client.HTTPException) as e:
        raise YTError("Could not reach YouTube: %s (check your internet connection)" % getattr(e, "reason", e))


def _json(body):
    try:
        d = json.loads(body or b"{}")
    except ValueError:
        d = {}
    return d if isinstance(d, dict) else {}


def _fail(code, body):
    err = _json(body).get("error")
    err = err if isinstance(err, dict) else {"message": str(err or "")}
    reason = next((e.get("reason", "") for e in err.get("errors") or [] if isinstance(e, dict)), "")
    msg = html.unescape(re.sub(r"<[^>]+>", "", err.get("message") or "")).strip() or "no details given"
    hint = HINTS.get(reason, "")
    return YTError("YouTube said (HTTP %s): %s%s" % (code, msg, "\n" + hint if hint else ""), code, reason)


# ---------- sign-in ----------
ACCESS = {"token": "", "until": 0}
ACCESS_LOCK = threading.Lock()
SIGN_IN = {"server": None, "error": ""}


def _token_request(**params):
    c = client()
    if not c:
        raise YTError("YouTube is not set up yet: the client_secret file from Google is missing.")
    params.update(client_id=c[0], client_secret=c[1])
    code, _, body = _send("POST", TOKEN, urllib.parse.urlencode(params).encode(),
                          {"Content-Type": "application/x-www-form-urlencoded"}, 60)
    d = _json(body)
    if code != 200:
        if d.get("error") == "invalid_grant":
            raise YTError("Your YouTube sign-in has expired or was removed. Sign in again.", code, "invalid_grant")
        raise YTError("Google refused the sign-in (HTTP %s): %s" % (code, d.get("error_description") or d.get("error") or "no details"), code)
    return d


def access_token(fresh=False):
    with ACCESS_LOCK:
        if fresh or time.time() > ACCESS["until"] - 60:
            refresh = _load("youtube_token.json").get("refresh_token")
            if not refresh:
                raise YTError("Not signed in to YouTube yet.")
            d = _token_request(grant_type="refresh_token", refresh_token=refresh)
            ACCESS.update(token=d["access_token"], until=time.time() + int(d.get("expires_in", 3600)))
        return ACCESS["token"]


def start_sign_in():
    """Wait on a private local port for Google's answer; return the address the user must open."""
    c = client()
    if not c:
        raise YTError("YouTube is not set up yet: put the client_secret file from Google into %s" % FOLDER)
    old = SIGN_IN["server"]
    if old:
        old.finished.set()
    state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(64)

    class Answer(http.server.BaseHTTPRequestHandler):
        timeout = 10

        def log_message(self, *a):
            pass

        def do_GET(self):
            q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).items()}
            if not secrets.compare_digest(q.get("state", "").encode(), state.encode()):
                return self.send_error(404)
            try:
                if "code" not in q:
                    raise YTError("Google sign-in was cancelled." if q.get("error") == "access_denied" else "Google sign-in failed: %s" % q.get("error"))
                d = _token_request(grant_type="authorization_code", code=q["code"], code_verifier=verifier, redirect_uri=redirect)
                if not {UPLOAD, READ} <= set(d.get("scope", "").split()):
                    raise YTError("Some permissions were not ticked. Sign in again and tick every box.")
                if not d.get("refresh_token"):
                    raise YTError("Google gave no lasting sign-in. Please sign in again.")
                _save_token(d["refresh_token"])
                msg = "YouTube is connected. You can close this tab and go back to the panel."
                SIGN_IN["error"] = ""
            except YTError as e:
                msg = SIGN_IN["error"] = str(e)
            page = ("<!doctype html><meta charset=utf-8><title>Reel Publisher</title>"
                    "<p style='font:18px system-ui;margin:20vh auto;max-width:480px;text-align:center'>%s" % html.escape(msg)).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)
            srv.finished.set()

    srv = http.server.HTTPServer(("127.0.0.1", 0), Answer)
    srv.timeout, srv.finished = 1, threading.Event()
    redirect = "http://127.0.0.1:%d" % srv.server_port
    SIGN_IN.update(server=srv, error="")

    def wait():
        end = time.time() + SIGN_IN_SECONDS
        while not srv.finished.is_set() and time.time() < end:
            srv.handle_request()
        srv.server_close()
        if SIGN_IN["server"] is srv:
            SIGN_IN["server"] = None

    threading.Thread(target=wait, daemon=True).start()
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return AUTH + "?" + urllib.parse.urlencode({
        "client_id": c[0], "redirect_uri": redirect, "response_type": "code", "scope": UPLOAD + " " + READ, "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256", "access_type": "offline", "prompt": "consent select_account"})


# ---------- API ----------
def _authed(method, url, data=None, headers=None, timeout=120):
    """Like _send, signed in. Renews the access token once if YouTube no longer accepts it."""
    for fresh in (False, True):
        r = _send(method, url, data, dict(headers or {}, Authorization="Bearer " + access_token(fresh)), timeout)
        if r[0] != 401:
            break
    return r


def get(path, **params):
    code, _, body = _authed("GET", "%s/youtube/v3/%s?%s" % (API, path, urllib.parse.urlencode(params)), timeout=60)
    if code != 200:
        raise _fail(code, body)
    return _json(body)


def channel():
    items = get("channels", part="snippet,contentDetails", mine="true").get("items") or []
    if not items:
        raise YTError(HINTS["youtubeSignupRequired"])
    c = items[0]
    return {"id": c["id"], "title": c["snippet"]["title"], "uploads": c["contentDetails"]["relatedPlaylists"]["uploads"]}


def uploads(limit=500):
    """The channel's newest videos, private and scheduled ones included: [{id, title, published, publish_at, privacy}]"""
    playlist, out, page = channel()["uploads"], [], ""
    while len(out) < limit:
        try:
            d = get("playlistItems", part="contentDetails", playlistId=playlist, maxResults=50, **({"pageToken": page} if page else {}))
        except YTError as e:
            if e.reason == "playlistNotFound":         # a channel without any video
                break
            raise
        ids = [i["contentDetails"]["videoId"] for i in d.get("items", [])]
        if ids:
            for v in get("videos", part="snippet,status", id=",".join(ids), maxResults=50).get("items", []):
                out.append({"id": v["id"], "title": v["snippet"]["title"], "published": v["snippet"].get("publishedAt", ""),
                            "publish_at": v["status"].get("publishAt", ""), "privacy": v["status"].get("privacyStatus", "")})
        page = d.get("nextPageToken")
        if not page:
            break
    return out


def link(video_id):
    return "https://www.youtube.com/watch?v=" + video_id


def upload(mp4, meta, progress=lambda s: None):
    """Upload one video in parts and return its ID. Continues after a dropped connection."""
    size = os.path.getsize(mp4)
    progress("2/4 Uploading video (%.1f MB) ..." % (size / 1e6))
    code, head, body = _authed("POST", API + "/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
                               json.dumps(meta).encode(),
                               {"Content-Type": "application/json; charset=UTF-8", "X-Upload-Content-Length": str(size),
                                "X-Upload-Content-Type": "video/mp4"})
    if code != 200 or not head.get("Location"):
        raise _fail(code, body)
    session, sent, tries, ask = head["Location"], 0, 0, False
    unsure = "\nThe video may still have arrived: check YouTube Studio before you try again."
    with open(mp4, "rb") as f:
        while True:
            if tries:
                time.sleep(RETRY_WAIT * 2 ** (tries - 1))
            if ask:                                    # after a problem: how much arrived?
                data, span = b"", "bytes */%d" % size
            else:
                f.seek(sent)
                data = f.read(CHUNK)
                span = "bytes %d-%d/%d" % (sent, sent + len(data) - 1, size)
            try:
                code, head, body = _authed("PUT", session, data, {"Content-Type": "video/mp4", "Content-Range": span}, 300)
            except YTError as e:
                if e.code:
                    raise
                code, body = 0, str(e).encode()
            if code in (200, 201):
                vid = _json(body).get("id")
                if not vid:
                    raise YTError("YouTube returned no video ID." + unsure)
                return vid
            if code == 308:
                m = re.match(r"bytes=0-(\d+)", head.get("Range") or "")
                got = int(m.group(1)) + 1 if m else 0
                tries = 0 if got > sent else tries if ask else tries + 1
                sent, ask = got, False
                if not tries:
                    progress("    %d%% uploaded" % (100 * sent // size))
            elif code == 0 or code >= 500:
                tries, ask = tries + 1, True
                progress("    connection problem, trying to continue ...")
            else:
                e = _fail(code, body)
                raise YTError(str(e) + (unsure if sent else ""), code, e.reason)
            if tries > 5:
                raise YTError("The upload kept getting interrupted." + unsure)


def wait_processed(video_id, seconds=240, every=8):
    """True once YouTube has processed the video, False if that takes too long."""
    end = time.time() + seconds
    while True:
        items = get("videos", part="processingDetails,status", id=video_id).get("items") or []
        if items:
            st = items[0].get("status", {})
            if st.get("uploadStatus") in ("failed", "rejected"):
                raise YTError("YouTube did not accept the video: %s" % (st.get("failureReason") or st.get("rejectionReason") or st["uploadStatus"]))
            p = items[0].get("processingDetails", {}).get("processingStatus")
            if p in ("succeeded", "failed", "terminated"):
                return p == "succeeded"
        if time.time() > end:
            return False
        time.sleep(every)


def set_thumbnail(video_id, image):
    with open(image, "rb") as f:
        blob = f.read()
    code, _, body = _authed("POST", API + "/upload/youtube/v3/thumbnails/set?uploadType=media&videoId=" + urllib.parse.quote(video_id), blob,
                            {"Content-Type": "image/png" if blob[:4] == b"\x89PNG" else "image/jpeg"})
    if code != 200:
        raise _fail(code, body)
