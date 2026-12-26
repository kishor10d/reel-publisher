"""The video queue: files in ready/ plus their status in data/queue.db. Shared by the panel and post.py."""
import os, re, sqlite3, time
from contextlib import contextmanager
import covers, instagram
from instagram import IGError

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "data", "queue.db")
KEYS = "TITLE|DESCRIPTION|TAGS|CATEGORY|AUDIENCE|LANGUAGE|SOURCES"
OPEN = ("waiting", "failed", "hold", "skipped")      # statuses that may be posted
MAX_CAPTION = 2200


def ready_dir():
    """ready/ in this project, unless "ready_dir" in instagram_settings.json names another folder."""
    try:
        custom = instagram.load_settings().get("ready_dir")
    except IGError:
        custom = None
    return os.path.join(HERE, os.path.expanduser(custom)) if custom else os.path.join(HERE, "ready")


def now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


# ---------- files ----------
def files():
    """{video name without extension: {lower-case extension or thumb suffix: path}}"""
    d = ready_dir()
    names = [n for n in os.listdir(d) if not n.startswith(".")] if os.path.isdir(d) else []
    lower = {n.lower(): os.path.join(d, n) for n in names}
    out = {}
    for n in names:
        base, ext = os.path.splitext(n)
        if ext.lower() != ".mp4":
            continue
        k = base.lower()
        thumb = next((lower[k + s] for s in ("_thumb_vertical.jpg", ".jpg", ".jpeg", ".png") if k + s in lower), None)
        out[base] = {"mp4": os.path.join(d, n), "txt": lower.get(k + ".txt"), "thumb": thumb}
    return out


def read_text(path):
    with open(path, "rb") as f:
        raw = f.read()
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        s = raw.decode("utf-16", "replace")
    else:
        try:
            s = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            s = raw.decode("cp1252", "replace")
    return s.replace("\r\n", "\n").strip()


def parse_txt(path):
    """Return (title, caption). A .txt is either just the caption, or has TITLE: / DESCRIPTION: sections."""
    txt = read_text(path)

    def section(key):
        m = re.search(r"^%s:[ \t]*(.*?)(?=^(?:%s):|\Z)" % (key, KEYS), txt, re.M | re.S)
        return m.group(1).strip() if m else ""

    if not re.search(r"^(TITLE|DESCRIPTION):", txt, re.M):
        return (txt.split("\n")[0][:100] if txt else ""), txt[:MAX_CAPTION]
    title = " ".join(section("TITLE").split())
    return title, make_caption(title, section("DESCRIPTION"))


def make_caption(title, desc):
    clean = lambda s: re.sub(r"(?i)#shorts\b", "", s)      # a YouTube tag, no use on Instagram
    desc = re.sub(r"[ \t]{2,}", " ", clean(desc))
    desc = re.sub(r" ?\n ?", "\n", desc).strip()
    hook = clean(title).split(" - ")[0].strip()
    cap = (hook + "\n\n" if hook and hook not in desc else "") + desc
    if not re.search(r"(?i)#reels\b", cap):
        cap += " #reels"
    return cap.strip()[:MAX_CAPTION]


# ---------- database ----------
@contextmanager
def db():
    c = sqlite3.connect(DB, timeout=30)
    c.row_factory = sqlite3.Row
    try:
        with c:
            yield c
    finally:
        c.close()


def init():
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    with db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS videos(
            base TEXT PRIMARY KEY, pos INTEGER, status TEXT, title TEXT, caption TEXT,
            link TEXT DEFAULT '', media_id TEXT DEFAULT '', posted_at TEXT DEFAULT '', error TEXT DEFAULT '', note TEXT DEFAULT '')""")
        c.execute("CREATE TABLE IF NOT EXISTS log(id INTEGER PRIMARY KEY AUTOINCREMENT, t TEXT, base TEXT, msg TEXT)")


def log(base, msg):
    with db() as c:
        c.execute("INSERT INTO log(t,base,msg) VALUES(?,?,?)", (now(), base, msg))


def history(limit=100):
    with db() as c:
        return [dict(r) for r in c.execute("SELECT t,base,msg FROM log ORDER BY id DESC LIMIT ?", (limit,))]


def scan():
    """Add new videos to the end of the queue, and fill in captions whose .txt arrived after the video."""
    added = 0
    found = files()
    with db() as c:
        have = {r["base"]: r for r in c.execute("SELECT base,status,caption FROM videos").fetchall()}
        pos = c.execute("SELECT COALESCE(MAX(pos),0) FROM videos").fetchone()[0]
        for base in sorted(found):
            old, txt = have.get(base), found[base]["txt"]
            if old and (old["caption"] or old["status"] not in OPEN or not txt):
                continue
            try:
                title, cap = parse_txt(txt) if txt else ("", "")
            except OSError:                                 # still being copied; the next scan picks it up
                title, cap = "", ""
            if old:
                if cap:
                    c.execute("UPDATE videos SET title=?, caption=? WHERE base=?", (title, cap, base))
                    added += 1
            else:
                pos += 1
                added += c.execute("INSERT OR IGNORE INTO videos(base,pos,status,title,caption) VALUES(?,?,'waiting',?,?)",
                                   (base, pos, title, cap)).rowcount
    return added


def rows():
    with db() as c:
        return [dict(r) for r in c.execute("SELECT * FROM videos ORDER BY pos")]


def one(base):
    with db() as c:
        r = c.execute("SELECT * FROM videos WHERE base=?", (base,)).fetchone()
        return dict(r) if r else None


def update(base, **kw):
    with db() as c:
        c.execute("UPDATE videos SET " + ",".join(k + "=?" for k in kw) + " WHERE base=?", list(kw.values()) + [base])


def claim(base):
    """Atomically reserve a video for posting. False if it is already posted or being posted elsewhere."""
    with db() as c:
        return c.execute("UPDATE videos SET status='posting', error='' WHERE base=? AND status IN (%s)" % ",".join("?" * len(OPEN)),
                         (base,) + OPEN).rowcount == 1


def recover():
    """Videos left in 'posting' by a crash. The caller decides when this is safe (panel start)."""
    with db() as c:
        c.execute("UPDATE videos SET status='failed', error=? WHERE status='posting'",
                  ("Posting was interrupted. Check Instagram before you try again: the Reel may already be live.",))


def mark_upto(base):
    v = one(base)
    if not v:
        return 0
    with db() as c:
        n = c.execute("UPDATE videos SET status='posted', note='marked as already posted', error='' WHERE pos<=? AND status IN (%s)"
                      % ",".join("?" * len(OPEN)), (v["pos"],) + OPEN).rowcount
    log(base, "marked %d videos as posted (up to this one)" % n)
    return n


def reorder(order):
    with db() as c:
        pos = {r["base"]: r["pos"] for r in c.execute("SELECT base,pos FROM videos")}
        order = [b for b in dict.fromkeys(order) if b in pos]
        for b, p in zip(order, sorted(pos[b] for b in order)):
            c.execute("UPDATE videos SET pos=? WHERE base=?", (p, b))


# ---------- Instagram ----------
def post_claimed(base, caption, progress=lambda s: None):
    """Post a video already reserved with claim(). Records the result; raises IGError on failure."""
    try:
        f = files().get(base)
        if not f:
            raise IGError("Video file not found in the ready folder: %s.mp4" % base)
        acc = instagram.Account()
        cover = covers.cover_url(acc.cfg, f["thumb"], progress)
        mid, link = acc.publish_reel(f["mp4"], caption, progress, cover)
    except Exception as e:
        msg = str(e) if isinstance(e, IGError) else "Unexpected error: %r" % e
        update(base, status="failed", error=msg)
        log(base, "FAILED " + msg)
        raise IGError(msg)
    update(base, status="posted", media_id=mid, link=link, posted_at=now(), error="", note="")
    log(base, "posted " + (link or mid))
    if acc.refresh_token():
        progress("Access token renewed.")
    return mid, link


def sync_instagram():
    """Mark queued videos as posted when a recent Instagram post has the same caption."""
    media = instagram.Account().recent_media(100)
    norm = lambda s: re.sub(r"\s+", " ", s or "").strip()
    live = {norm(m.get("caption")): m for m in media if norm(m.get("caption"))}
    found = []
    for v in rows():
        m = live.get(norm(v["caption"]))
        if m and v["status"] in OPEN:
            update(v["base"], status="posted", link=m.get("permalink", ""), media_id=m.get("id", ""),
                   posted_at=(m.get("timestamp") or "").replace("T", " ")[:19], note="found on Instagram", error="")
            found.append(v["base"])
    return {"checked": len(media), "found": found}
