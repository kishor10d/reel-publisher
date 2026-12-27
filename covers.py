"""Optional: host cover images in a public GitHub repository, because Instagram only accepts a cover as a public link.
Off unless "github_covers" is in instagram_settings.json."""
import base64, hashlib, json, os, re, time, urllib.error, urllib.request

MAX_BYTES = 8 * 1000 * 1000          # Instagram's limit for a cover


class CoverError(Exception):
    pass


def _open(req, timeout=60):
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.headers.get("Content-Type", ""), r.read()
    except urllib.error.HTTPError as e:
        return e.code, "", e.read()
    except OSError as e:
        raise CoverError("could not reach GitHub: %s" % getattr(e, "reason", e))


class GitHubCovers:
    def __init__(self, cfg):
        cfg = cfg if isinstance(cfg, dict) else {}
        self.repo = str(cfg.get("repo") or "").strip()
        self.token = str(cfg.get("token") or "").strip()
        self.api = str(cfg.get("api_host") or "https://api.github.com").rstrip("/")
        if not re.match(r"^[\w.-]+/[\w.-]+$", self.repo):
            raise CoverError('"repo" in github_covers must look like "your-name/reel-covers"')
        if not self.token:
            raise CoverError('"token" is missing in github_covers')

    def _api(self, method, path, body=None):
        req = urllib.request.Request(
            "%s/repos/%s%s" % (self.api, self.repo, path), method=method,
            data=None if body is None else json.dumps(body).encode(),
            headers={"Authorization": "Bearer " + self.token, "Accept": "application/vnd.github+json",
                     "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "reel-publisher"})
        code, _, raw = _open(req)
        try:
            out = json.loads(raw)
        except ValueError:
            out = {}
        return code, out if isinstance(out, dict) else {}

    def check(self):
        """Return the repository's details, or raise CoverError if it cannot be used."""
        code, r = self._api("GET", "")
        if code == 401:
            raise CoverError("GitHub did not accept the token (wrong or expired)")
        if code != 200:
            raise CoverError("GitHub cannot open %s with this token (HTTP %s)" % (self.repo, code))
        if r.get("private"):
            raise CoverError("%s is private; Instagram can only read covers from a public repository" % self.repo)
        return r

    def upload(self, path):
        """Upload a JPEG and return a public link to it."""
        if os.path.getsize(path) > MAX_BYTES:
            raise CoverError("the image is larger than 8 MB")
        with open(path, "rb") as f:
            blob = f.read()
        if blob[:3] != b"\xff\xd8\xff":
            raise CoverError("the image is not a JPEG")
        owner = self.check().get("owner") or {}
        # Name an author ourselves: otherwise GitHub may put the account's real email address in the public history.
        email = "%s+%s@users.noreply.github.com" % (owner["id"], owner["login"]) if owner.get("id") and owner.get("login") else "reel-publisher@example.invalid"
        who = {"name": "Reel Publisher", "email": email}
        name = "/contents/covers/%s.jpg" % hashlib.sha256(blob).hexdigest()[:20]     # same image, same link
        code, r = self._api("GET", name)
        if code == 200:
            url = r.get("download_url")
        else:
            code, r = self._api("PUT", name, {"message": "Add cover", "content": base64.b64encode(blob).decode(),
                                              "author": who, "committer": who})
            if code in (403, 404):
                raise CoverError('GitHub refused the upload; the token needs "Contents: Read and write" on %s' % self.repo)
            if code not in (200, 201):
                raise CoverError("GitHub refused the upload (HTTP %s: %s)" % (code, r.get("message", "")))
            url = (r.get("content") or {}).get("download_url")
        if not url:
            raise CoverError("GitHub returned no link for the image")
        for _ in range(5):                    # make sure anyone can read it before Instagram tries
            code, ctype, got = _open(urllib.request.Request(url, headers={"User-Agent": "reel-publisher"}))
            if code == 200 and ctype.startswith("image/jpeg") and got == blob:
                return url
            time.sleep(2)
        raise CoverError("the uploaded image is not publicly readable yet")


def configured(settings):
    c = settings.get("github_covers")
    return any(c.values()) if isinstance(c, dict) else bool(c)          # left empty, as in the example file, means off


def cover_url(settings, image, progress=lambda s: None):
    """Public link for this cover, or "" to use a frame of the video. Never raises: a cover must not stop a post."""
    if not configured(settings):
        return ""
    if not image:
        progress("Cover: no image for this video, using a video frame.")
        return ""
    try:
        progress("Cover: uploading %s to GitHub ..." % os.path.basename(image))
        return GitHubCovers(settings["github_covers"]).upload(image)
    except Exception as e:                    # noqa: any cover problem falls back to a video frame
        progress("Cover: %s. Using a video frame instead." % e)
        return ""


def check(settings):
    """Short status text for "Check token", or "" when covers are not set up."""
    if not configured(settings):
        return ""
    try:
        c = GitHubCovers(settings["github_covers"])
        c.check()
        return "covers: " + c.repo
    except CoverError as e:
        return "covers problem: %s" % e
