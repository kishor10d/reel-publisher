"""Settings from the .env file, for everything that is not a sign-in. See .env.example.
A real environment variable wins over the file. The file is read each time, so most changes work without a restart."""
import os, re

FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")


def _file():
    try:
        with open(FILE, encoding="utf-8-sig") as f:
            lines = f.read().splitlines()
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError) as e:
        print("Could not read %s: %s" % (FILE, e))
        return {}
    out = {}
    for line in lines:
        m = re.match(r"\s*(?:export\s+)?([A-Za-z_]\w*)\s*=\s*(.*?)\s*$", line)
        if m:
            v = m.group(2)
            q = re.match(r"([\"'])(.*?)\1\s*(?:#.*)?$", v)
            out[m.group(1)] = q.group(2) if q else re.sub(r"(^|\s+)#(\s.*|$)", "", v)      # "# comment" goes, "#reels" stays
    return out


def get(name, default=""):
    """The setting as text; the default if it is missing or empty."""
    return (os.environ.get(name) or _file().get(name) or "").strip() or default


def number(name, default):
    v = get(name)
    if v and not v.isdecimal():
        print('%s in .env must be a whole number, not "%s". Using %s.' % (name, v, default))
    return int(v) if v.isdecimal() else default


def path(name, default):
    """A file or folder. A relative one starts at the folder of the .env file."""
    v = get(name)
    return os.path.normpath(os.path.join(os.path.dirname(FILE), os.path.expanduser(v))) if v else default
