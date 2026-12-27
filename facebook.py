"""Facebook Page client: posts a local video file as a Reel on a Page, now or at a set time (Python standard library only).
Uses the token in instagram_settings.json, or the one under "facebook" there. Errors are raised as IGError."""
import json, os, re, time, uuid
import config, instagram
from instagram import IGError

NEEDED = ("pages_show_list", "pages_read_engagement", "pages_manage_posts")
GUIDE = "Create a new token with the Facebook permissions (see README, Set up Facebook posting)."


def _call(*args, **kw):
    try:
        return instagram.call(*args, who="Facebook", **kw)
    except IGError as e:
        if e.code in (3, 10) or 200 <= e.code <= 299:
            raise IGError("%s\nThe token is missing a permission. %s" % (e, GUIDE), e.code)
        if e.code == 190:
            raise IGError("%s\nThe token no longer works. %s" % (e, GUIDE), e.code)
        raise


class Page:
    def __init__(self):
        cfg = instagram.load_settings()
        own = cfg.get("facebook") or {}
        if not isinstance(own, dict):
            raise IGError('"facebook" in instagram_settings.json must look like {"page_id": "...", "access_token": "..."}')
        self.token = str(own.get("access_token") or cfg.get("access_token") or "").strip()
        if not self.token or self.token.startswith("PASTE"):
            raise IGError("No Facebook token yet. " + GUIDE)
        if self.token.startswith("IG"):
            raise IGError("Your token is an Instagram Login token, which cannot post to Facebook. " + GUIDE)
        self.host = str(own.get("api_host") or "https://graph.facebook.com").rstrip("/")
        self.base = self.host + "/" + str(config.get("META_API_VERSION") or cfg.get("api_version") or instagram.DEFAULT_VERSION)
        self.id, self.name = str(own.get("page_id") or "").strip(), ""
        self._find(str(cfg.get("ig_user_id") or ""))

    def _find(self, ig_user):
        """The token may belong to a Page, or to a person who manages Pages. End up with the Page and its own token."""
        try:
            pages = self.get("/me/accounts", fields="id,name,access_token,instagram_business_account", limit=100).get("data") or []
        except IGError as e:
            if e.code in (0, 190):                 # no connection, or a dead token
                raise
            pages = None                           # a Page token has no list of Pages
        if pages is None:
            me = self.get("/me", fields="id,name")
            if self.id and self.id != me.get("id"):
                raise IGError('The token belongs to the Page "%s" (%s), not to "page_id" %s.' % (me.get("name"), me.get("id"), self.id))
        else:
            have = [p.get("permission") for p in self.get("/me/permissions").get("data") or [] if p.get("status") == "granted"]
            lack = [p for p in NEEDED if p not in have]
            if lack:
                raise IGError("The token cannot post to Facebook yet. Missing: %s. %s" % (", ".join(lack), GUIDE))
            if not pages or (self.id and self.id not in [p["id"] for p in pages]):
                pages = self._granted_pages()          # Pages of a business portfolio may be missing from the list
            linked = [p for p in pages if (p.get("instagram_business_account") or {}).get("id") == ig_user and ig_user]
            match = [p for p in pages if p["id"] == self.id] if self.id else linked or (pages if len(pages) == 1 else [])
            if len(match) != 1 or not match[0].get("access_token"):
                raise IGError("Could not tell which Facebook Page to use. Put the Page's own token in the settings, or add its \"page_id\". " + GUIDE)
            me = match[0]
            self.token = me["access_token"]
        self.id, self.name = str(me["id"]), me.get("name", "")

    def _granted_pages(self):
        ids = [self.id] if self.id else next((s.get("target_ids") or [] for s in self._debug().get("granular_scopes") or []
                                              if s.get("scope") == "pages_manage_posts"), [])
        return [self.get("/" + i, fields="id,name,access_token,instagram_business_account") for i in ids]

    def _debug(self):
        """What Facebook tells about the token; {} if it does not say."""
        try:
            return self.get("/debug_token", input_token=self.token).get("data") or {}
        except IGError:
            return {}

    def get(self, path, timeout=60, **params):
        return _call("GET", self.base + path, dict(params, access_token=self.token), timeout=timeout)

    def check(self):
        """(missing permissions, Unix time when the token stops working or 0), as far as Facebook will tell."""
        d = self._debug()
        have = d.get("scopes")
        return [p for p in NEEDED if have and p not in have], int(d.get("expires_at") or 0)

    def reels(self, limit=300):
        """The Page's newest Reels: [{id, description, link, created}]"""
        out, after = [], ""
        while len(out) < limit:
            d = self.get("/%s/video_reels" % self.id, fields="id,description,permalink_url,created_time", limit=50, **({"after": after} if after else {}))
            for r in d.get("data") or []:
                out.append({"id": r["id"], "description": r.get("description", ""), "link": link(r), "created": r.get("created_time", "")})
            page = d.get("paging") or {}
            after = (page.get("cursors") or {}).get("after", "")
            if not d.get("data") or not page.get("next") or not after:
                break
        return out

    def upload(self, mp4, progress=lambda s: None):
        """Send the file. Publishes nothing yet."""
        size = os.path.getsize(mp4)
        progress("2/4 Uploading video (%.1f MB) ..." % (size / 1e6))
        s = _call("POST", "%s/%s/video_reels" % (self.base, self.id), {"upload_phase": "start", "access_token": self.token})
        vid = s.get("video_id")
        if not vid or not s.get("upload_url"):
            raise IGError("Facebook did not start the upload: %s" % s)
        with open(mp4, "rb") as f:
            blob = f.read()
        r = _call("POST", s["upload_url"], data=blob, headers={
            "Authorization": "OAuth " + self.token, "offset": "0", "file_size": str(size), "Content-Type": "application/octet-stream"})
        if not r.get("success"):
            raise IGError("Upload failed: %s" % r)
        return str(vid)

    def finish(self, video_id, caption, publish_at=0):
        """Publish now, or at publish_at (Unix time)."""
        p = {"upload_phase": "finish", "video_id": video_id, "description": caption, "access_token": self.token,
             "video_state": "SCHEDULED" if publish_at else "PUBLISHED"}
        if publish_at:
            p["scheduled_publish_time"] = int(publish_at)
        unsure = "\nThe Reel may still have been accepted: check your Page and its scheduled posts before you try again."
        try:
            r = _call("POST", "%s/%s/video_reels" % (self.base, self.id), p)
        except IGError as e:
            raise IGError(str(e) + unsure, e.code)
        if not r.get("success"):
            raise IGError("Facebook did not accept the Reel: %s" % r + unsure)

    def wait_processed(self, video_id, seconds=300, every=6):
        """True once Facebook has processed the video, False if that takes too long."""
        end = time.time() + seconds
        while True:
            s = self.get("/" + video_id, fields="status").get("status") or {}
            bad = [p for p in (s.get(k) or {} for k in ("uploading_phase", "processing_phase", "publishing_phase")) if p.get("status") == "error"]
            if bad or s.get("video_status") in ("error", "expired", "upload_failed"):
                why = next((p.get("error") or p.get("errors") for p in bad if p.get("error") or p.get("errors")), s.get("video_status"))
                raise IGError("Facebook could not process the video: %s" % (why.get("message", why) if isinstance(why, dict) else why))
            if s.get("video_status") == "ready" or (s.get("processing_phase") or {}).get("status") == "complete":
                return True
            if time.time() > end:
                return False
            time.sleep(every)

    def link(self, video_id):
        try:
            return link(self.get("/" + video_id, fields="id,permalink_url"))
        except IGError:
            return link({"id": video_id})

    def set_cover(self, video_id, image):
        with open(image, "rb") as f:
            blob = f.read()
        kind = "png" if blob[:4] == b"\x89PNG" else "jpeg"
        mark = uuid.uuid4().hex
        part = '--%s\r\nContent-Disposition: form-data; name="%s"%s\r\n\r\n'
        body = (part % (mark, "is_preferred", "")).encode() + b"true\r\n" \
            + (part % (mark, "source", '; filename="cover.%s"\r\nContent-Type: image/%s' % (kind, kind))).encode() \
            + blob + ("\r\n--%s--\r\n" % mark).encode()
        r = _call("POST", "%s/%s/thumbnails" % (self.base, video_id), {"access_token": self.token}, body,
                  {"Content-Type": "multipart/form-data; boundary=" + mark})
        if not r.get("success"):
            raise IGError("Facebook did not accept the cover: %s" % json.dumps(r)[:200])


def link(r):
    u = r.get("permalink_url") or "/reel/%s" % r["id"]
    return u if re.match(r"https?://", u) else "https://www.facebook.com" + u
