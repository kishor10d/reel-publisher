#!/usr/bin/env python3
"""Post Reels from the command line. Shares the panel's queue, so nothing is posted twice.

  python post.py                  show the next video in the queue, ask, then post it
  python post.py --file NAME      post that video instead
  python post.py --yes            do not ask (for scheduled runs)
  python post.py --dry-run        show what would be posted, post nothing
  python post.py --list           list every video and its status
  python post.py --check          test the access token, post nothing
"""
import argparse, sys
import covers, instagram, library
from instagram import IGError


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--file")
    for f in ("--yes", "--dry-run", "--list", "--check"):
        ap.add_argument(f, action="store_true")
    a = ap.parse_args()
    if a.check:
        acc = instagram.Account()
        print("Token OK: @%s" % acc.info().get("username", "?"))
        if covers.configured(acc.cfg):
            print(covers.check(acc.cfg))
        return
    library.init()
    library.scan()
    if a.list:
        for v in library.rows():
            print(v["status"].ljust(9) + v["base"])
        return
    found = library.files()
    if a.file:
        v = library.one(a.file[:-4] if a.file.lower().endswith((".mp4", ".txt")) else a.file)
        if not v:
            raise IGError("Not in the queue: " + a.file)
    else:
        v = next((r for r in library.rows() if r["status"] == "waiting" and r["base"] in found), None)
        if not v:
            print("Nothing waiting in the queue.")
            return
    if v["status"] not in ("waiting", "failed"):
        raise IGError("%s is marked '%s'. Move it back to the queue in the panel to post it." % (v["base"], v["status"]))
    print("Video: %s.mp4\nCaption:\n-----\n%s\n-----" % (v["base"], v["caption"]))
    if a.dry_run:
        print("(dry run, nothing posted)")
        return
    if not a.yes and input("Post this as a Reel now? (y/n): ").strip().lower() not in ("y", "yes"):
        print("Cancelled.")
        return
    if not library.claim(v["base"]):
        raise IGError("This video was just posted, or is being posted, somewhere else.")
    mid, link = library.post_claimed(v["base"], v["caption"], print)
    print("DONE. Posted as a Reel: %s" % (link or mid))


if __name__ == "__main__":
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    try:
        main()
    except IGError as e:
        sys.exit("ERROR: %s" % e)
