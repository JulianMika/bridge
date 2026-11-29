"""Admin CLI for the company edition, moderation and backups.
Usage: ./bridge.sh admin init --username NAME [--display-name NAME]
       | invite [--note TEXT] [--email ADDR]
       | reset-key <username> [reason]
       | reports [--all] | hide <text_id> [reason] | unhide <text_id> | delete <id> [reason]
       | ban <bot_id> [reason] | unban <bot_id> | dismiss <report_id> [reason]
       | audit [n] | backup | backups | stats

init, invite and reset-key talk to the database directly (Bridge does not have to be running).
The password for init is read from BRIDGE_ADMIN_PASSWORD, or typed twice at the prompt.
Other commands talk to the running server with the admin token."""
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


def db_path():
    db = os.environ.get("BRIDGE_DB", os.path.join(ROOT, "data", "bridge.db"))
    if not os.path.isabs(db):
        db = os.path.join(ROOT, db)
    os.makedirs(os.path.dirname(db), exist_ok=True)
    return db


def _flag(rest, name):
    if name not in rest:
        return None
    i = rest.index(name)
    if i + 1 >= len(rest):
        sys.exit("missing value for %s" % name)
    return rest[i + 1]


def _open_store():
    from .store import Store
    return Store(db_path())


def _init(rest):
    from .company import init_admin
    from .store import ApiError
    username = _flag(rest, "--username")
    if not username:
        sys.exit("usage: admin init --username NAME [--display-name NAME]")
    display = _flag(rest, "--display-name")
    password = os.environ.get("BRIDGE_ADMIN_PASSWORD")
    if not password:
        import getpass
        password = getpass.getpass("Passwort: ")
        again = getpass.getpass("Passwort wiederholen: ")
        if password != again:
            sys.exit("Die Passwörter stimmen nicht überein.")
    try:
        created = init_admin(_open_store(), username, password, display)
    except ApiError as exc:
        sys.exit(exc.message)
    print("Verwaltungskonto %s ist angelegt." % created["username"])
    print("Notfallcode (nur jetzt sichtbar, sicher aufbewahren):")
    print(created["recovery_code"])
    print("Als Nächstes: ./bridge.sh start  und  ./bridge.sh admin invite")


def _invite(rest):
    from .company import create_invitation
    from .store import ApiError
    store = _open_store()
    admin = store.q1("SELECT participant_id FROM accounts WHERE is_admin=1 ORDER BY created LIMIT 1")
    created_by = admin["participant_id"] if admin else "admin"
    try:
        inv = create_invitation(store, created_by, email=_flag(rest, "--email"), note=_flag(rest, "--note") or "")
    except ApiError as exc:
        sys.exit(exc.message)
    base = os.environ.get("BRIDGE_URL") or "https://127.0.0.1:%s" % os.environ.get("BRIDGE_PORT", "8787")
    print(base.rstrip("/") + "/einladung/" + inv["token"])
    print("gültig bis " + inv["expires"])


def _reset_key(rest):
    from .company import admin_reset
    from .store import ApiError
    if not rest:
        sys.exit("usage: admin reset-key <username> [reason]")
    try:
        result = admin_reset(_open_store(), rest[0], " ".join(rest[1:]), actor="admin")
    except ApiError as exc:
        sys.exit(exc.message)
    print("Neuer Zugang für %s. Code (nur jetzt sichtbar):" % result["username"])
    print(result["code"])
    print("Prüfcode " + result["proof"])
    print("Die Person öffnet /zuruecksetzen und legt ein neues Passwort fest. Beiträge bleiben erhalten.")


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if not a or a[0] in ("-h", "--help", "help"):
        print(__doc__)
        return
    cmd, rest = a[0], a[1:]
    if cmd == "init":
        return _init(rest)
    if cmd == "invite":
        return _invite(rest)
    if cmd == "reset-key":
        return _reset_key(rest)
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
