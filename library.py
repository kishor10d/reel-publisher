"""The video queue: files in ready/ plus their status in data/queue.db. Shared by the panel and post.py.
Table videos holds the order and the Instagram side; tables youtube and facebook hold the other sides of the same videos."""
import os, re, sqlite3, time, unicodedata
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import config, covers, facebook, instagram, youtube
from instagram import IGError
from youtube import YTError

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "data", "queue.db")
READY = os.path.join(HERE, "ready")                  # unless READY_DIR is set
KEYS = "TITLE|DESCRIPTION|TAGS|CATEGORY|AUDIENCE|LANGUAGE|SOURCES"
OPEN = ("waiting", "failed", "hold", "skipped")      # statuses that may be posted
MAX_CAPTION = 2200
SLOTS = ["08:00", "12:30", "17:30", "20:00"]         # YouTube and Facebook publishing times, unless .env has others
PREFIX = {"youtube": "YouTube: ", "facebook": "Facebook: "}          # in the history
YT_FIELDS = ("title", "description", "tags", "category", "language", "kids", "synthetic")
LANGUAGES = {"hindi": "hi", "english": "en", "spanish": "es", "portuguese": "pt", "french": "fr", "german": "de", "italian": "it",
             "arabic": "ar", "bengali": "bn", "gujarati": "gu", "marathi": "mr", "punjabi": "pa", "tamil": "ta", "telugu": "te",
             "kannada": "kn", "malayalam": "ml", "urdu": "ur", "indonesian": "id", "japanese": "ja", "korean": "ko", "russian": "ru"}


def ready_dir():
    """READY_DIR in .env, or "ready_dir" in instagram_settings.json (older way), or ready/ in this project."""
    if config.get("READY_DIR"):
        return config.path("READY_DIR", READY)
    try:
        custom = instagram.load_settings().get("ready_dir")
    except IGError:
        custom = None
    return os.path.join(os.path.dirname(READY), os.path.expanduser(custom)) if custom else READY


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


def section(txt, key):
    m = re.search(r"^%s:[ \t]*(.*?)(?=^(?:%s):|\Z)" % (key, KEYS), txt, re.M | re.S)
    return m.group(1).strip() if m else ""


def has_sections(txt):
    return bool(re.search(r"^(TITLE|DESCRIPTION):", txt, re.M))


def parse_txt(path):
    """Return (title, caption). A .txt is either just the caption, or has TITLE: / DESCRIPTION: sections."""
    txt = read_text(path)
    if not has_sections(txt):
        return (txt.split("\n")[0][:100] if txt else ""), txt[:MAX_CAPTION]
    title = " ".join(section(txt, "TITLE").split())
    return title, make_caption(title, section(txt, "DESCRIPTION"))


def category(name, default="22"):
    """The number of a YouTube category, from its name or number."""
    name = name.strip().casefold()
    return next((k for k, n in youtube.CATEGORIES.items() if name in (k, n.casefold())), default)


def last_hashtag():
    return "#" + config.get("LAST_HASHTAG", "#reels").lstrip("#")


def parse_youtube(path):
    """The YouTube details in a .txt, as columns of the youtube table."""
    txt = read_text(path)
    out = {"title": txt.split("\n")[0], "description": txt, "tags": "", "category": category(config.get("YOUTUBE_CATEGORY")), "language": "", "kids": 0, "synthetic": 0}
    if has_sections(txt):
        lang = section(txt, "LANGUAGE").strip()
        out.update(title=section(txt, "TITLE"), description=section(txt, "DESCRIPTION"),
                   tags=", ".join(t.strip().lstrip("#") for t in re.split(r"[,\n]", section(txt, "TAGS")) if t.strip()),
                   category=category(section(txt, "CATEGORY"), out["category"]),
                   language=LANGUAGES.get(lang.casefold()) or (lang if re.match(r"^[a-z]{2,3}(-[A-Za-z]{2,4})?$", lang) else ""),
                   kids=int(section(txt, "AUDIENCE").casefold().startswith("made for kids")))
    out["title"] = " ".join(out["title"].split())[:100]
    return out


def make_caption(title, desc):
    clean = lambda s: re.sub(r"(?i)#shorts\b", "", s)      # a YouTube tag, no use on Instagram
    desc = re.sub(r"[ \t]{2,}", " ", clean(desc))
    desc = re.sub(r" ?\n ?", "\n", desc).strip()
    hook = clean(title).split(" - ")[0].strip()
    cap = (hook + "\n\n" if hook and hook not in desc else "") + desc
    if last_hashtag().lower() not in [h.lower() for h in re.findall(HASHTAG, cap)]:
        cap += " " + last_hashtag()
    return cap.strip()[:MAX_CAPTION]


SHORTS = r"(?i)#(?:yt|youtube)?_?shorts?(?:_?(?:video|videos|feed|viral))?(?![^\s#.,!?])"      # #short, #shorts, #ytshorts ...
HASHTAG = r"#[^\s#]+"


def facebook_caption(caption, tags="", reels=True):
    """The caption without #shorts, then its hashtags (filled up from the TAGS line), then #reels (LAST_HASHTAG)."""
    end_tag, want = last_hashtag(), config.number("FACEBOOK_HASHTAGS", 5)
    text = re.sub(SHORTS, "", caption or "").strip()
    end = re.search(r"(?:\s*%s)*\s*$" % HASHTAG, text)      # only the hashtags at the end move; those inside a sentence stay
    body, last = text[:end.start()].strip(), re.findall(HASHTAG, end.group())
    if not body and not last:
        return ""
    reels = reels or any(h.lower() == end_tag.lower() for h in last)
    seen, out = {h.lower() for h in re.findall(HASHTAG, body)} | {end_tag.lower()}, []
    extra = []
    for t in tags.split(","):
        words = re.sub(r"[^\w\s\u0900-\u0dff]", "", t).split()
        if 1 <= len(words) <= 3 and len("".join(words)) <= 24:     # a search phrase makes no useful hashtag
            extra.append("#" + "".join(words).lower())
    for n, h in enumerate(last + extra):
        if h.lower() in seen or re.fullmatch(SHORTS, h) or (n >= len(last) and len(seen) > want):
            continue
        seen.add(h.lower())
        out.append(h)
    line = " ".join(out + ([end_tag] if reels else []))
    return (body[:MAX_CAPTION - len(line) - 2] + "\n\n" + line).strip()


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
        c.execute("""CREATE TABLE IF NOT EXISTS youtube(
            base TEXT PRIMARY KEY, status TEXT DEFAULT 'waiting', title TEXT DEFAULT '', description TEXT DEFAULT '', tags TEXT DEFAULT '',
            category TEXT DEFAULT '22', language TEXT DEFAULT '', kids INTEGER DEFAULT 0, synthetic INTEGER DEFAULT 0,
            privacy TEXT DEFAULT '', publish_at TEXT DEFAULT '', link TEXT DEFAULT '', video_id TEXT DEFAULT '',
            posted_at TEXT DEFAULT '', error TEXT DEFAULT '', note TEXT DEFAULT '')""")
        c.execute("""CREATE TABLE IF NOT EXISTS facebook(
            base TEXT PRIMARY KEY, status TEXT DEFAULT 'waiting', caption TEXT DEFAULT '', publish_at TEXT DEFAULT '', link TEXT DEFAULT '',
            video_id TEXT DEFAULT '', posted_at TEXT DEFAULT '', error TEXT DEFAULT '', note TEXT DEFAULT '')""")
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
        # The YouTube side of every video, also for queues made before YouTube was added.
        have = {r["base"]: r for r in c.execute("SELECT base,status,title,description FROM youtube").fetchall()}
        for base, f in found.items():
            old = have.get(base)
            if old and (old["title"] or old["description"] or old["status"] not in OPEN or not f["txt"]):
                continue
            if not old:
                c.execute("INSERT OR IGNORE INTO youtube(base,category) VALUES(?,?)", (base, category(config.get("YOUTUBE_CATEGORY"))))
            try:
                d = parse_youtube(f["txt"]) if f["txt"] else {}
            except OSError:
                d = {}
            if d.get("title"):
                c.execute("UPDATE youtube SET " + ",".join(k + "=?" for k in d) + " WHERE base=?", list(d.values()) + [base])
        # The Facebook side starts with the Instagram caption, with its own hashtag rules.
        c.execute("INSERT OR IGNORE INTO facebook(base) SELECT base FROM videos")
        for r in c.execute("SELECT v.base, v.caption, y.tags FROM facebook f JOIN videos v ON v.base=f.base LEFT JOIN youtube y ON y.base=f.base "
                           "WHERE f.caption='' AND f.status='waiting' AND v.caption!=''").fetchall():
            txt = (found.get(r["base"]) or {}).get("txt")
            try:
                own = bool(txt) and not has_sections(read_text(txt))       # a plain caption is used as you wrote it
            except OSError:
                continue
            c.execute("UPDATE facebook SET caption=? WHERE base=?",
                      (facebook_caption(r["caption"], "" if own else r["tags"] or "", not own), r["base"]))
    return added


def rows(table="videos"):
    with db() as c:
        return [dict(r) for r in c.execute("SELECT t.* FROM %s t JOIN videos v ON v.base=t.base ORDER BY v.pos" % table)]


def one(base, table="videos"):
    with db() as c:
        r = c.execute("SELECT * FROM %s WHERE base=?" % table, (base,)).fetchone()
        return dict(r) if r else None


def update(base, table="videos", **kw):
    with db() as c:
        c.execute("UPDATE " + table + " SET " + ",".join(k + "=?" for k in kw) + " WHERE base=?", list(kw.values()) + [base])


def claim(base, table="videos"):
    """Atomically reserve a video for posting. False if it is already posted or being posted elsewhere."""
    with db() as c:
        return c.execute("UPDATE %s SET status='posting', error='' WHERE base=? AND status IN (%s)" % (table, ",".join("?" * len(OPEN))),
                         (base,) + OPEN).rowcount == 1


def recover():
    """Videos left in 'posting' by a crash. The caller decides when this is safe (panel start)."""
    with db() as c:
        c.execute("UPDATE videos SET status='failed', error=? WHERE status='posting'",
                  ("Posting was interrupted. Check Instagram before you try again: the Reel may already be live.",))
        c.execute("UPDATE youtube SET status='failed', error=? WHERE status='posting'",
                  ("The upload was interrupted. Check YouTube Studio before you try again: the video may already be there.",))
        c.execute("UPDATE facebook SET status='failed', error=? WHERE status='posting'",
                  ("Posting was interrupted. Check your Page and its scheduled posts before you try again: the Reel may already be there.",))


def mark_upto(base, table="videos"):
    v = one(base)
    if not v:
        return 0
    with db() as c:
        n = c.execute("UPDATE %s SET status='posted', note='marked as already posted', error='' WHERE base IN "
                      "(SELECT base FROM videos WHERE pos<=?) AND status IN (%s)" % (table, ",".join("?" * len(OPEN))), (v["pos"],) + OPEN).rowcount
    log(base, "%smarked %d videos as posted (up to this one)" % (PREFIX.get(table, ""), n))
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
        progress("Checking your recent Instagram posts ...")
        same = next((m for m in acc.recent_media(100) if same_text(caption) and same_text(m.get("caption")) == same_text(caption)), None)
        if same:
            raise IGError("A post with this caption is already on your Instagram: %s\nPress Sync Instagram to mark it as posted, "
                          "or change the caption if you really want a second one." % same.get("permalink", ""))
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
    live = {same_text(m.get("caption")): m for m in reversed(media) if same_text(m.get("caption"))}
    found = []
    for v in rows():
        m = live.get(same_text(v["caption"]))
        if m and v["status"] in OPEN:
            update(v["base"], status="posted", link=m.get("permalink", ""), media_id=m.get("id", ""),
                   posted_at=(m.get("timestamp") or "").replace("T", " ")[:19], note="found on Instagram", error="")
            found.append(v["base"])
    return {"checked": len(media), "found": found}


# ---------- YouTube ----------
def utc(d):
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_time(s):
    """An aware datetime from an ISO time such as 2026-12-28T02:30:00Z, or None."""
    try:
        d = datetime.fromisoformat(re.sub(r"\.\d+", "", str(s or "")).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else None


def free_slots(count=60, table="youtube", ahead=15):
    """The next publishing times (UTC) that no scheduled video uses yet."""
    name = table.upper() + "_TIMES"
    slots = config.get(name).split(",") if config.get(name) else youtube.settings().get("slots", SLOTS)      # "slots": older way
    try:
        times = sorted({datetime.strptime(str(s).strip(), "%H:%M").time() for s in slots})
    except (ValueError, TypeError):
        raise YTError("%s in .env must look like 08:00,20:00" % name if config.get(name) else
                      '"slots" in youtube_settings.json must look like ["08:00", "20:00"]')
    taken = {r["publish_at"] for r in rows(table) if r["publish_at"] and r["status"] in ("posted", "posting")}
    day, soon, out = datetime.now().date(), datetime.now(timezone.utc) + timedelta(minutes=ahead), []
    while times and len(out) < count:
        for t in times:
            d = datetime.combine(day, t).astimezone()
            if d > soon and utc(d) not in taken:
                out.append(utc(d))
        day += timedelta(days=1)
    return out[:count]


def full_title(s):
    s = re.sub(r"#[^\s#]+", " ", unicodedata.normalize("NFC", s or ""))
    return " ".join(s.split()).casefold()


def yt_problem(v):
    """Why these details cannot be uploaded, or ""."""
    tags = [t.strip() for t in v["tags"].split(",") if t.strip()]
    if not v["title"].strip():
        return "The video needs a title."
    if len(v["title"]) > 100:
        return "The title is too long. YouTube allows 100 characters."
    if len(v["description"]) > 5000:
        return "The description is too long. YouTube allows 5,000 characters."
    if re.search(r"[<>]", v["title"] + v["description"]):
        return "YouTube does not allow < or > in the title or description."
    if sum(len(t) + (2 if " " in t else 0) for t in tags) + max(0, len(tags) - 1) > 500:
        return "The tags are too long. YouTube allows 500 characters in total."
    return ""


def yt_post_claimed(base, privacy, publish_at="", progress=lambda s: None):
    """Upload a video already reserved with claim(base, "youtube"). Records the result; raises YTError on failure.
    privacy is public, unlisted or private; with publish_at (UTC) the video stays private until then."""
    try:
        progress("1/4 Checking the video and your channel ...")
        v, f = one(base, "youtube"), files().get(base)
        if not f:
            raise YTError("Video file not found in the ready folder: %s.mp4" % base)
        if yt_problem(v):
            raise YTError(yt_problem(v))
        if privacy not in ("public", "unlisted", "private"):
            raise YTError("Unknown visibility: %s" % privacy)
        if publish_at:
            t = parse_time(publish_at)
            if not t or t < datetime.now(timezone.utc) + timedelta(minutes=5):
                raise YTError("The publishing time must be at least 5 minutes from now.")
            privacy, publish_at = "private", utc(t)
        same = next((u for u in youtube.uploads() if full_title(u["title"]) == full_title(v["title"])), None)
        if same:
            raise YTError("A video with this title is already on your channel: %s\nPress Sync YouTube to mark it as uploaded, "
                          "or change the title if you really want a second one." % youtube.link(same["id"]))
        snippet = {"title": v["title"].strip(), "description": v["description"].strip(), "categoryId": v["category"],
                   "tags": [t.strip() for t in v["tags"].split(",") if t.strip()]}
        if v["language"]:
            snippet.update(defaultLanguage=v["language"], defaultAudioLanguage=v["language"])
        status = {"privacyStatus": privacy, "selfDeclaredMadeForKids": bool(v["kids"]), "containsSyntheticMedia": bool(v["synthetic"])}
        if publish_at:
            status["publishAt"] = publish_at
        vid = youtube.upload(f["mp4"], {"snippet": snippet, "status": status}, progress)
    except Exception as e:
        msg = str(e) if isinstance(e, YTError) else "Unexpected error: %r" % e
        update(base, "youtube", status="failed", error=msg)
        log(base, "YouTube FAILED " + msg)
        raise YTError(msg, reason=getattr(e, "reason", ""))
    link = youtube.link(vid)
    update(base, "youtube", status="posted", video_id=vid, link=link, privacy=privacy, publish_at=publish_at, posted_at=now(), error="", note="")
    log(base, "YouTube: uploaded (%s) %s" % ("publishes " + publish_at if publish_at else privacy, link))
    if f["thumb"]:                                    # the video is safe by now: a cover problem is only a note
        progress("3/4 Waiting for YouTube to process the video, then setting the cover ...")
        try:
            if not youtube.wait_processed(vid):
                raise YTError("YouTube is still processing the video")
            youtube.set_thumbnail(vid, f["thumb"])
            progress("    cover set")
        except Exception as e:
            note = "Cover not set: %s" % e
            update(base, "youtube", note=note)
            log(base, "YouTube: " + note)
            progress("    " + note)
    progress("4/4 Done.")
    return vid, link


def sync_youtube():
    """Mark queued videos as uploaded when the channel has a video with the same title."""
    live = youtube.uploads()
    by_title, by_hook = {}, {}
    hook = lambda s: full_title(re.split(r" - | \| ", s or "")[0])
    for u in live:
        by_title.setdefault(full_title(u["title"]), u)
        by_hook.setdefault(hook(u["title"]), []).append(u)
    queue = rows("youtube")
    hooks = [hook(v["title"]) for v in queue]
    found = []
    for v in queue:
        if v["status"] not in OPEN or not full_title(v["title"]):
            continue
        u, h = by_title.get(full_title(v["title"])), hook(v["title"])
        if not u and len(h) >= 8 and hooks.count(h) == 1 and len(by_hook.get(h, [])) == 1:
            u = by_hook[h][0]                         # same title without the part after " - "
        if u:
            t = parse_time(u["published"])
            update(v["base"], "youtube", status="posted", link=youtube.link(u["id"]), video_id=u["id"], privacy=u["privacy"],
                   publish_at=utc(parse_time(u["publish_at"])) if parse_time(u["publish_at"]) else "",
                   posted_at=t.astimezone().strftime("%Y-%m-%d %H:%M:%S") if t else "", note="found on YouTube", error="")
            found.append(v["base"])
    return {"checked": len(live), "found": found}


# ---------- Facebook ----------
def same_text(s):
    """For comparing captions: hashtags differ between platforms, so they do not count, unless there is nothing else."""
    s = unicodedata.normalize("NFC", s or "")
    return " ".join((re.sub(HASHTAG, " ", s).strip() or s).split()).casefold()


def fb_post_claimed(base, publish_at="", progress=lambda s: None):
    """Post a video already reserved with claim(base, "facebook") on the Page, now or at publish_at (UTC).
    Records the result; raises IGError on failure."""
    try:
        progress("1/4 Checking the video and your Page ...")
        v, f = one(base, "facebook"), files().get(base)
        if not f:
            raise IGError("Video file not found in the ready folder: %s.mp4" % base)
        when = None
        if publish_at:
            when = parse_time(publish_at)
            wait = when - datetime.now(timezone.utc) if when else timedelta(0)
            if not timedelta(minutes=15) <= wait <= timedelta(days=28, hours=23):
                raise IGError("Facebook needs a publishing time between 15 minutes and 29 days from now.")
            publish_at = utc(when)
        v["caption"] = facebook_caption(v["caption"], reels=False)          # also after editing by hand
        page = facebook.Page()
        same = next((r for r in page.reels() if same_text(v["caption"]) and same_text(r["description"]) == same_text(v["caption"])), None)
        if same:
            raise IGError("A Reel with this caption is already on your Page: %s\nPress Sync Facebook to mark it as posted, "
                          "or change the caption if you really want a second one." % same["link"])
        vid = page.upload(f["mp4"], progress)
        page.finish(vid, v["caption"], when.timestamp() if when else 0)
        progress("3/4 Waiting for Facebook to process the video ...")
        update(base, "facebook", video_id=vid)
        note = ""
        try:
            if not page.wait_processed(vid):
                note = "Facebook was still processing the video. Check your Page."
        except IGError as e:
            if str(e).startswith("Facebook could not process"):
                raise
            note = "Could not check the result: %s" % e       # accepted already, so it must not be posted again
    except Exception as e:
        msg = str(e) if isinstance(e, IGError) else "Unexpected error: %r" % e
        update(base, "facebook", status="failed", error=msg)
        log(base, "Facebook FAILED " + msg)
        raise IGError(msg)
    link = page.link(vid)
    update(base, "facebook", status="posted", link=link, publish_at=publish_at, posted_at=now(), error="", note=note)
    log(base, "Facebook: %s %s" % ("scheduled for " + publish_at if publish_at else "posted", link))
    if f["thumb"] and not note:
        try:
            page.set_cover(vid, f["thumb"])
            progress("    cover set")
        except Exception as e:
            note = "Cover not set: %s" % e
            update(base, "facebook", note=note)
            log(base, "Facebook: " + note)
    if note:
        progress("    " + note)
    progress("4/4 Done.")
    return vid, link


def sync_facebook():
    """Mark queued videos as posted when the Page has a Reel with the same caption (or the Instagram one)."""
    live = facebook.Page().reels()
    by = {same_text(r["description"]): r for r in reversed(live) if same_text(r["description"])}
    insta, found = {r["base"]: r["caption"] for r in rows()}, []
    for v in rows("facebook"):
        r = by.get(same_text(v["caption"])) or by.get(same_text(insta.get(v["base"])))
        if r and v["status"] in OPEN:
            t = parse_time(re.sub(r"([+-]\d\d)(\d\d)$", r"\1:\2", r["created"]))
            update(v["base"], "facebook", status="posted", link=r["link"], video_id=r["id"], publish_at="",
                   posted_at=t.astimezone().strftime("%Y-%m-%d %H:%M:%S") if t else "", note="found on Facebook", error="")
            found.append(v["base"])
    return {"checked": len(live), "found": found}
