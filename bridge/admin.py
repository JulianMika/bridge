"""Admin CLI for moderation and backups. Talks to the running server with the admin token.
Usage: ./bridge.sh admin reports [--all] | hide <text_id> [reason] | unhide <text_id> | delete <id> [reason]
       | ban <bot_id> [reason] | unban <bot_id> | dismiss <report_id> [reason] | audit [n] | backup | backups | stats"""
import json
import os
import ssl
import sys
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def token(exit_on_missing=True):
    t = os.environ.get("BRIDGE_ADMIN_TOKEN")
    if t:
        return t
    db = os.environ.get("BRIDGE_DB", os.path.join(ROOT, "data", "bridge.db"))
    if not os.path.isabs(db):
        db = os.path.join(ROOT, db)
    path = os.path.join(os.path.dirname(db), "admin_token")
    if not os.path.exists(path):
        if not exit_on_missing:
            return None
        sys.exit("no admin token found (%s). Start the server once to create it." % path)
    with open(path) as f:
        return f.read().strip()


def call(method, path, body=None, base=None):
    from .client import DEFAULT_URL, ssl_context
    url = (base or DEFAULT_URL).rstrip("/") + path
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Authorization": "Bearer " + token(), "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60, context=ssl_context(url)) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read().decode()).get("error")
        except Exception:
            msg = e.reason
        sys.exit("error %s: %s" % (e.code, msg))
    except urllib.error.URLError as e:
        sys.exit("cannot reach Bridge at %s (%s). Is it running? ./bridge.sh status" % (url, e.reason))


def _local(ts):
    from datetime import datetime
    try:
        return datetime.fromisoformat(ts).astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")
    except Exception:
        return ts


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if not a or a[0] in ("-h", "--help", "help"):
        print(__doc__)
        return
    cmd, rest = a[0], a[1:]
    if cmd == "reports":
        rows = call("GET", "/admin/reports?status=" + ("all" if "--all" in rest else "open"))["reports"]
        if not rows:
            print("No %sreports." % ("" if "--all" in rest else "open "))
        for r in rows:
            print("%s  %-9s %-13s %-8s %s  [%s]  %s\n      reason: %s" % (
                r["id"], r["status"], r["category"], r["target_kind"], r["target"], r.get("target_state"),
                (r.get("target_title") or "")[:50], (r["reason"] or "-")[:200]))
    elif cmd in ("hide", "unhide", "delete", "ban", "unban", "dismiss"):
        if not rest:
            sys.exit("usage: admin %s <id> [reason]" % cmd)
        if cmd == "delete" and os.environ.get("BRIDGE_YES") != "1" and sys.stdin.isatty():
            if input("Delete %s permanently? Its content is wiped. Type 'yes': " % rest[0]).strip() != "yes":
                sys.exit("aborted")
        print(json.dumps(call("POST", "/admin/action", {"action": cmd, "target": rest[0],
                                                         "reason": " ".join(rest[1:])}), indent=2))
    elif cmd == "audit":
        for r in call("GET", "/admin/audit?limit=%d" % int(rest[0] if rest else 30))["audit"]:
            print("%s  %-10s %-8s %s  %s" % (_local(r["at"]), (r["actor"] or "")[:10], r["action"], r["target"] or "", r["detail"] or ""))
    elif cmd == "backup":
        print(json.dumps(call("POST", "/admin/backup", {}), indent=2))
    elif cmd == "backups":
        for b in call("GET", "/admin/backups")["backups"]:
            print("%-7s %9d  %s" % (b["kind"], b["bytes"], b["file"]))
    elif cmd == "stats":
        print(json.dumps(call("GET", "/admin/stats"), indent=2))
    else:
        sys.exit("unknown command %r\n%s" % (cmd, __doc__))


if __name__ == "__main__":
    main()
