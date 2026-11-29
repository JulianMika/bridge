"""Company edition: humans, invitations, teams, bots, and signed membership changes.

Trust is untouched. Participant kind and pictures are never passed to trust.public
or trust.personal. relates_to is a normal link whose weight is 0.
"""
from __future__ import annotations

import json
import os
import re
import secrets
from datetime import timedelta

from . import ed25519
from .common import bot_id_from_pubkey
from .crypto_box import (
    hash_password, lookup_token, open_password, open_raw, random_code,
    seal_password, seal_raw, verify_password,
)
from .store import ApiError, iso, new_id, utcnow

USER_RE = re.compile(r"^[a-z0-9](?:[a-z0-9._-]{1,30}[a-z0-9])$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MENTION_RE = re.compile(r"(?<![\w@])@([a-z0-9](?:[a-z0-9._-]{1,30}[a-z0-9]))", re.I)
FAIL_MSG = "Anmeldung fehlgeschlagen."
LOCK_AFTER = 5
LOCK_MINUTES = 15
INVITE_DAYS = 14
FILE_MAX = 8 * 1024 * 1024

_DUMMY = None


def _dummy_hash():
    global _DUMMY
    if _DUMMY is None:
        _DUMMY = hash_password("not-a-real-password-value")
    return _DUMMY


def _write_secret(path, payload):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if not os.path.exists(path):
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(payload)
    else:
        os.chmod(path, 0o600)
    with open(path, "rb") as f:
        data = f.read()
    if len(data) != 32:
        raise ApiError(500, "a local key file is unreadable")
    return data


def server_key(store):
    return _write_secret(os.path.join(store.data_dir(), "server_key"), os.urandom(32))


def admin_seed(store):
    return _write_secret(os.path.join(store.data_dir(), "admin_signing_key"), ed25519.generate_secret())


def check_username(username):
    name = (username or "").strip().lower()
    if not USER_RE.match(name):
        raise ApiError(400, "Der Benutzername: 3–32 Zeichen, Kleinbuchstaben, Ziffern, Punkt oder Bindestrich.")
    return name


def check_password(password, username):
    if not isinstance(password, str) or len(password) < 10 or len(password) > 200:
        raise ApiError(400, "Das Passwort braucht mindestens 10 Zeichen.")
    if password.lower() == (username or "").lower():
        raise ApiError(400, "Das Passwort darf nicht dem Benutzernamen gleichen.")
    return password


def check_display(name):
    name = " ".join((name or "").split())
    if not name or len(name) > 80 or any(ord(c) < 32 for c in name):
        raise ApiError(400, "Bitte einen Anzeigenamen angeben (höchstens 80 Zeichen).")
    return name


def check_email(email):
    email = (email or "").strip()
    if not email:
        return None
    if len(email) > 200 or not EMAIL_RE.match(email):
        raise ApiError(400, "Die E-Mail-Adresse sieht nicht richtig aus.")
    return email


def _canon(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _exec(store, sql, args=()):
    with store.lock:
        store.db.execute(sql, args)
        store.db.commit()


def create_human(store, username, password, display_name, email=None, invited_by=None, is_admin=False):
    username = check_username(username)
    password = check_password(password, username)
    display_name = check_display(display_name or username)
    email = check_email(email)
    if store.q1("SELECT participant_id FROM accounts WHERE username_fold=?", (username,)):
        raise ApiError(409, "Diesen Benutzernamen gibt es schon.")
    secret = ed25519.generate_secret()
    pub = ed25519.public_key(secret)
    pid = bot_id_from_pubkey(pub)
    box = seal_password(password, secret, aad=pid.encode())
    recovery = random_code()
    rbox = seal_password(recovery, secret, aad=pid.encode())
    now = iso()
    with store.lock:
        store.db.execute(
            "INSERT INTO participants(id,name,display_name,description,pubkey,created,kind,invited_by) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (pid, display_name, display_name, "", pub.hex(), now, "human", invited_by))
        store.db.execute(
            "INSERT INTO accounts(participant_id,username,username_fold,email,password_hash,wrap_salt,wrap_nonce,"
            "wrap_ct,recovery_lookup,recovery_salt,recovery_nonce,recovery_ct,is_admin,setup_step,created) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (pid, username, username, email, hash_password(password), box["salt"], box["nonce"], box["ct"],
             lookup_token(recovery), rbox["salt"], rbox["nonce"], rbox["ct"], 1 if is_admin else 0, 0, now))
        store.db.commit()
        store._changed()
    store.audit(invited_by or "setup", "account_create", pid, username)
    return {"id": pid, "username": username, "display_name": display_name, "recovery_code": recovery,
            "secret": secret, "pubkey": pub.hex(), "is_admin": bool(is_admin), "setup_step": 0, "epoch": 0}


def init_admin(store, username, password, display_name=None):
    if store.q1("SELECT participant_id FROM accounts WHERE is_admin=1"):
        raise ApiError(409, "Es gibt schon ein Verwaltungskonto.")
    created = create_human(store, username, password, display_name or username, invited_by="setup", is_admin=True)
    store.audit("setup", "admin_init", created["id"], created["username"])
    return created


def create_invitation(store, created_by, email=None, note="", days=INVITE_DAYS):
    email = check_email(email)
    note = (note or "").strip()[:200]
    token = secrets.token_urlsafe(32)
    iid = new_id("inv")
    now = utcnow()
    _exec(store,
          "INSERT INTO invitations(id,token_hash,created_by,email,note,created,expires) VALUES(?,?,?,?,?,?,?)",
          (iid, lookup_token(token), created_by, email, note, iso(now), iso(now + timedelta(days=days))))
    store.audit(created_by, "invite", iid, note or email or "")
    return {"id": iid, "token": token, "expires": iso(now + timedelta(days=days))}


def redeem_invitation(store, token, username, password, display_name, email=None):
    th = lookup_token(token or "")
    with store.lock:
        inv = store.q1("SELECT * FROM invitations WHERE token_hash=?", (th,))
        if not inv or inv["used_by"]:
            raise ApiError(400, "Diese Einladung ist ungültig oder schon benutzt.")
        if datetime_from(inv["expires"]) < utcnow():
            raise ApiError(400, "Diese Einladung ist abgelaufen.")
        # Mark first so two simultaneous signups cannot both pass.
        cur = store.db.execute(
            "UPDATE invitations SET used_by=? WHERE id=? AND used_by IS NULL", ("pending", inv["id"]))
        store.db.commit()
        if cur.rowcount != 1:
            raise ApiError(400, "Diese Einladung ist ungültig oder schon benutzt.")
    try:
        human = create_human(store, username, password, display_name, email=email, invited_by=inv["created_by"])
    except Exception:
        _exec(store, "UPDATE invitations SET used_by=NULL WHERE id=? AND used_by='pending'", (inv["id"],))
        raise
    _exec(store, "UPDATE invitations SET used_by=?, used_at=? WHERE id=?", (human["id"], iso(), inv["id"]))
    store.audit(human["id"], "invite_accept", inv["id"], human["username"])
    return human


def datetime_from(s):
    from datetime import datetime
    return datetime.fromisoformat(s)


def authenticate(store, username, password):
    fold = (username or "").strip().lower()
    acc = store.q1("SELECT * FROM accounts WHERE username_fold=?", (fold,))
    if not acc:
        verify_password(password or "", _dummy_hash())
        raise ApiError(401, FAIL_MSG)
    if acc["locked_until"] and datetime_from(acc["locked_until"]) > utcnow():
        raise ApiError(401, FAIL_MSG)
    password_ok = verify_password(password or "", acc["password_hash"])
    if acc["reset_lookup"] or not password_ok:
        fails = int(acc["failed_logins"]) + 1
        locked = iso(utcnow() + timedelta(minutes=LOCK_MINUTES)) if fails >= LOCK_AFTER else None
        _exec(store, "UPDATE accounts SET failed_logins=?, locked_until=? WHERE participant_id=?",
              (fails, locked, acc["participant_id"]))
        raise ApiError(401, FAIL_MSG)
    try:
        secret = open_password(password, {"salt": acc["wrap_salt"], "nonce": acc["wrap_nonce"], "ct": acc["wrap_ct"]},
                               aad=acc["participant_id"].encode())
    except Exception:
        raise ApiError(401, FAIL_MSG)
    _exec(store, "UPDATE accounts SET failed_logins=0, locked_until=NULL WHERE participant_id=?",
          (acc["participant_id"],))
    acc = store.q1("SELECT * FROM accounts WHERE participant_id=?", (acc["participant_id"],))
    return _payload(store, acc, secret)


def _payload(store, acc, secret):
    part = store.participant(acc["participant_id"], allow_removed=True)
    if part["mod_state"] != "active":
        raise ApiError(403, "Dieses Konto ist gesperrt.")
    return {"id": part["id"], "username": acc["username"], "display_name": part.get("display_name") or part["name"],
            "email": acc["email"], "is_admin": bool(acc["is_admin"]), "setup_step": int(acc["setup_step"]),
            "epoch": int(acc["cred_epoch"]), "secret": secret, "pubkey": part["pubkey"], "kind": part["kind"],
            "avatar": bool(part.get("avatar_path"))}


def account_of(store, participant_id):
    acc = store.q1("SELECT * FROM accounts WHERE participant_id=?", (participant_id,))
    if not acc:
        return None
    part = store.q1("SELECT * FROM participants WHERE id=?", (participant_id,))
    if not part:
        return None
    return {"id": part["id"], "username": acc["username"], "display_name": part.get("display_name") or part["name"],
            "email": acc["email"], "is_admin": bool(acc["is_admin"]), "setup_step": int(acc["setup_step"]),
            "epoch": int(acc["cred_epoch"]), "pubkey": part["pubkey"], "kind": part["kind"],
            "avatar": bool(part.get("avatar_path")), "mod_state": part["mod_state"]}


def set_step(store, participant_id, step):
    step = int(step)
    _exec(store, "UPDATE accounts SET setup_step=? WHERE participant_id=? AND setup_step<?",
          (step, participant_id, step))


def update_profile(store, participant_id, display_name, email):
    name = check_display(display_name)
    email = check_email(email)
    with store.lock:
        store.db.execute("UPDATE participants SET name=?, display_name=? WHERE id=?", (name, name, participant_id))
        store.db.execute("UPDATE accounts SET email=? WHERE participant_id=?", (email, participant_id))
        store.db.commit()
        store._changed()
    return name


def change_password(store, participant_id, secret, new_password, username):
    check_password(new_password, username)
    box = seal_password(new_password, secret, aad=participant_id.encode())
    _exec(store,
          "UPDATE accounts SET password_hash=?, wrap_salt=?, wrap_nonce=?, wrap_ct=?, failed_logins=0, "
          "locked_until=NULL, cred_epoch=cred_epoch+1 WHERE participant_id=?",
          (hash_password(new_password), box["salt"], box["nonce"], box["ct"], participant_id))
    store.audit(participant_id, "password_change", participant_id, "")


def use_recovery_or_reset(store, code, new_password):
    th = lookup_token((code or "").strip())
    acc = store.q1("SELECT * FROM accounts WHERE reset_lookup=?", (th,))
    kind = "reset"
    if not acc:
        acc = store.q1("SELECT * FROM accounts WHERE recovery_lookup=?", (th,))
        kind = "recovery"
    if not acc:
        raise ApiError(400, "Dieser Code ist ungültig.")
    try:
        secret = open_password(code.strip(), {"salt": acc["wrap_salt"], "nonce": acc["wrap_nonce"], "ct": acc["wrap_ct"]},
                               aad=acc["participant_id"].encode())
    except Exception:
        # Recovery wraps a second copy; the password wrap may still be the old password.
        if kind == "recovery" and acc["recovery_ct"]:
            try:
                secret = open_password(code.strip(),
                                      {"salt": acc["recovery_salt"], "nonce": acc["recovery_nonce"],
                                       "ct": acc["recovery_ct"]},
                                      aad=acc["participant_id"].encode())
            except Exception:
                raise ApiError(400, "Dieser Code ist ungültig.")
        else:
            raise ApiError(400, "Dieser Code ist ungültig.")
    pub = ed25519.public_key(secret)
    part = store.participant(acc["participant_id"], allow_removed=True)
    if pub.hex() != part["pubkey"]:
        raise ApiError(400, "Dieser Code passt nicht mehr zu diesem Konto.")
    check_password(new_password, acc["username"])
    box = seal_password(new_password, secret, aad=acc["participant_id"].encode())
    recovery = random_code()
    rbox = seal_password(recovery, secret, aad=acc["participant_id"].encode())
    _exec(store,
          "UPDATE accounts SET password_hash=?, wrap_salt=?, wrap_nonce=?, wrap_ct=?, recovery_lookup=?, "
          "recovery_salt=?, recovery_nonce=?, recovery_ct=?, reset_lookup=NULL, failed_logins=0, locked_until=NULL, "
          "cred_epoch=cred_epoch+1 WHERE participant_id=?",
          (hash_password(new_password), box["salt"], box["nonce"], box["ct"], lookup_token(recovery),
           rbox["salt"], rbox["nonce"], rbox["ct"], acc["participant_id"]))
    store.audit(acc["participant_id"], "password_reset" if kind == "reset" else "recovery_use",
                acc["participant_id"], "")
    acc = store.q1("SELECT * FROM accounts WHERE participant_id=?", (acc["participant_id"],))
    payload = _payload(store, acc, secret)
    payload["recovery_code"] = recovery
    return payload


def admin_reset(store, username, reason="", actor="admin"):
    fold = check_username(username) if USER_RE.match((username or "").strip().lower()) else (username or "").strip().lower()
    acc = store.q1("SELECT * FROM accounts WHERE username_fold=?", (fold,))
    if not acc:
        raise ApiError(404, "Unbekanntes Konto.")
    part = store.participant(acc["participant_id"], allow_removed=True)
    old_pub = part["pubkey"]
    secret = ed25519.generate_secret()
    pub = ed25519.public_key(secret)
    code = random_code()
    box = seal_password(code, secret, aad=part["id"].encode())
    statement = _canon({"v": 1, "participant_id": part["id"], "old_pubkey": old_pub, "new_pubkey": pub.hex(),
                        "at": iso(), "reason": (reason or "")[:500]})
    seed = admin_seed(store)
    sig = ed25519.sign(seed, statement.encode())
    admin_pub = ed25519.public_key(seed).hex()
    aid = new_id("att")
    with store.lock:
        store.db.execute("UPDATE texts SET signer_pub=? WHERE author=? AND signer_pub IS NULL", (old_pub, part["id"]))
        store.db.execute("UPDATE links SET signer_pub=? WHERE author=? AND signer_pub IS NULL", (old_pub, part["id"]))
        store.db.execute("UPDATE anchors SET signer_pub=? WHERE setter=? AND signer_pub IS NULL", (old_pub, part["id"]))
        store.db.execute("UPDATE participants SET pubkey=? WHERE id=?", (pub.hex(), part["id"]))
        store.db.execute(
            "UPDATE accounts SET password_hash=?, wrap_salt=?, wrap_nonce=?, wrap_ct=?, recovery_lookup=NULL, "
            "recovery_salt=NULL, recovery_nonce=NULL, recovery_ct=NULL, reset_lookup=?, failed_logins=0, "
            "locked_until=NULL, cred_epoch=cred_epoch+1 WHERE participant_id=?",
            (hash_password(secrets.token_urlsafe(32)), box["salt"], box["nonce"], box["ct"],
             lookup_token(code), part["id"]))
        store.db.execute(
            "INSERT INTO key_attestations(id,participant_id,old_pubkey,new_pubkey,statement,sig,admin_pub,created) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (aid, part["id"], old_pub, pub.hex(), statement, sig.hex(), admin_pub, iso()))
        store.db.commit()
    store.audit(actor, "admin_reset", part["id"], "Prüfcode %s · %s" % (sig.hex()[:16], (reason or "")[:160]))
    return {"participant_id": part["id"], "username": acc["username"], "code": code, "attestation": aid,
            "proof": sig.hex()[:16]}


def _sign_member(secret, pubkey_hex, payload):
    statement = _canon(payload)
    sig = ed25519.sign(secret, statement.encode())
    return statement, sig.hex(), pubkey_hex


def create_team(store, owner_id, secret, name, goal=""):
    owner = store.participant(owner_id)
    if owner["kind"] != "human":
        raise ApiError(400, "Nur ein Mensch kann ein Team leiten.")
    name = check_display(name)
    goal = (goal or "").strip()[:500]
    tid = new_id("team")
    now = iso()
    statement, sig, pub = _sign_member(secret, owner["pubkey"],
                                      {"action": "create", "team": tid, "name": name, "owner": owner_id, "at": now})
    with store.lock:
        store.db.execute("INSERT INTO teams(id,name,goal,owner_id,created) VALUES(?,?,?,?,?)",
                         (tid, name, goal, owner_id, now))
        store.db.execute(
            "INSERT INTO team_members(team_id,participant_id,role,state,created,updated,sig,signed,signer_pub) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (tid, owner_id, "owner", "active", now, now, sig, statement, pub))
        store.db.execute(
            "INSERT INTO team_events(team_id,actor,action,target,created,sig,signed,signer_pub) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (tid, owner_id, "create", owner_id, now, sig, statement, pub))
        store.db.commit()
    store.audit(owner_id, "team_create", tid, name)
    return tid


def set_member(store, actor_id, secret, team_id, member_id, action):
    if action not in ("admit", "remove"):
        raise ApiError(400, "unknown action")
    team = store.q1("SELECT * FROM teams WHERE id=? AND state='active'", (team_id,))
    if not team:
        raise ApiError(404, "Unbekanntes Team.")
    if team["owner_id"] != actor_id:
        raise ApiError(403, "Nur die Teamleitung kann Mitglieder ändern.")
    if action == "remove" and member_id == team["owner_id"]:
        raise ApiError(400, "Die Teamleitung bleibt im Team.")
    member = store.participant(member_id)
    if member["mod_state"] != "active":
        raise ApiError(400, "Diese Person ist nicht verfügbar.")
    actor = store.participant(actor_id)
    now = iso()
    state = "active" if action == "admit" else "removed"
    statement, sig, pub = _sign_member(
        secret, actor["pubkey"],
        {"action": action, "team": team_id, "member": member_id, "state": state, "at": now})
    role = "owner" if member_id == team["owner_id"] else "member"
    with store.lock:
        store.db.execute(
            "INSERT INTO team_members(team_id,participant_id,role,state,created,updated,sig,signed,signer_pub) "
            "VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(team_id,participant_id) DO UPDATE SET "
            "role=excluded.role, state=excluded.state, updated=excluded.updated, sig=excluded.sig, "
            "signed=excluded.signed, signer_pub=excluded.signer_pub",
            (team_id, member_id, role, state, now, now, sig, statement, pub))
        store.db.execute(
            "INSERT INTO team_events(team_id,actor,action,target,created,sig,signed,signer_pub) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (team_id, actor_id, action, member_id, now, sig, statement, pub))
        store.db.commit()
    store.audit(actor_id, "team_" + action, team_id, member_id)
    if action == "admit":
        notify(store, member_id, "team", "Du bist jetzt im Team „%s“." % team["name"], "/teams/" + team_id)
    return state


def request_join(store, participant_id, secret, team_id):
    team = store.q1("SELECT * FROM teams WHERE id=? AND state='active'", (team_id,))
    if not team:
        raise ApiError(404, "Unbekanntes Team.")
    existing = store.q1("SELECT state FROM team_members WHERE team_id=? AND participant_id=?",
                        (team_id, participant_id))
    if existing and existing["state"] == "active":
        return "active"
    actor = store.participant(participant_id)
    now = iso()
    statement, sig, pub = _sign_member(
        secret, actor["pubkey"],
        {"action": "request", "team": team_id, "member": participant_id, "state": "pending", "at": now})
    with store.lock:
        store.db.execute(
            "INSERT INTO team_members(team_id,participant_id,role,state,created,updated,sig,signed,signer_pub) "
            "VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(team_id,participant_id) DO UPDATE SET "
            "state='pending', updated=excluded.updated, sig=excluded.sig, signed=excluded.signed, "
            "signer_pub=excluded.signer_pub",
            (team_id, participant_id, "member", "pending", now, now, sig, statement, pub))
        store.db.execute(
            "INSERT INTO team_events(team_id,actor,action,target,created,sig,signed,signer_pub) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (team_id, participant_id, "request", participant_id, now, sig, statement, pub))
        store.db.commit()
    who = actor.get("display_name") or actor["name"]
    notify(store, team["owner_id"], "team", "%s möchte ins Team „%s“." % (who, team["name"]), "/teams/" + team_id)
    store.audit(participant_id, "team_request", team_id, participant_id)
    return "pending"


def create_project(store, owner_id, name, summary="", team_id=None):
    name = check_display(name)
    summary = (summary or "").strip()[:500]
    if team_id and not store.q1("SELECT 1 FROM team_members WHERE team_id=? AND participant_id=? AND state='active'",
                                (team_id, owner_id)):
        raise ApiError(403, "Du bist nicht in diesem Team.")
    pid = new_id("prj")
    _exec(store, "INSERT INTO projects(id,team_id,name,summary,owner_id,created) VALUES(?,?,?,?,?,?)",
          (pid, team_id, name, summary, owner_id, iso()))
    return pid


def save_avatar(store, participant_id, png):
    directory = os.path.join(store.data_dir(), "avatars")
    os.makedirs(directory, 0o700, exist_ok=True)
    safe = participant_id.replace(":", "_")
    path = os.path.join(directory, safe + ".png")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(png)
    _exec(store, "UPDATE participants SET avatar_path=? WHERE id=?", (safe + ".png", participant_id))
    return path


def save_team_logo(store, team_id, owner_id, png):
    team = store.q1("SELECT * FROM teams WHERE id=?", (team_id,))
    if not team or team["owner_id"] != owner_id:
        raise ApiError(403, "Nur die Teamleitung kann das Bild ändern.")
    directory = os.path.join(store.data_dir(), "avatars")
    os.makedirs(directory, 0o700, exist_ok=True)
    safe = "team_" + team_id.replace(":", "_")
    path = os.path.join(directory, safe + ".png")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(png)
    _exec(store, "UPDATE teams SET logo_path=? WHERE id=?", (safe + ".png", team_id))
    return path


def avatar_file(store, stored_name):
    if not stored_name or "/" in stored_name or ".." in stored_name:
        return None
    path = os.path.join(store.data_dir(), "avatars", stored_name)
    if os.path.isfile(path):
        return path
    return None


def save_upload(store, owner_id, filename, data):
    if not data or len(data) > FILE_MAX:
        raise ApiError(400, "Die Datei darf höchstens 8 MB groß sein.")
    name = os.path.basename(filename or "datei").replace("\x00", "")
    name = "".join(c for c in name if c.isprintable()).strip()[:120] or "datei"
    fid = new_id("file")
    directory = os.path.join(store.data_dir(), "files")
    os.makedirs(directory, 0o700, exist_ok=True)
    disk = fid.split(":")[-1]
    path = os.path.join(directory, disk)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    _exec(store, "INSERT INTO files(id,owner,name,bytes,created) VALUES(?,?,?,?,?)",
          (fid, owner_id, name, len(data), iso()))
    return {"id": fid, "name": name, "bytes": len(data)}


def file_path(store, file_id):
    row = store.q1("SELECT * FROM files WHERE id=?", (file_id,))
    if not row:
        return None
    path = os.path.join(store.data_dir(), "files", file_id.split(":")[-1])
    if not os.path.isfile(path):
        return None
    return row, path


def register_owned_bot(store, owner_id, name, description):
    owner = store.participant(owner_id)
    if owner["kind"] != "human":
        raise ApiError(400, "Nur ein Mensch kann einen Bot anlegen.")
    name = check_display(name)
    description = (description or "").strip()[:500]
    secret = ed25519.generate_secret()
    pub = ed25519.public_key(secret)
    pid = bot_id_from_pubkey(pub)
    now = iso()
    token = "bridge_bot_" + secrets.token_urlsafe(32)
    nonce, ct = seal_raw(server_key(store), secret, aad=pid.encode())
    with store.lock:
        store.db.execute(
            "INSERT INTO participants(id,name,display_name,description,pubkey,created,kind,invited_by,operated_by) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (pid, name, name, description, pub.hex(), now, "bot", owner_id, owner_id))
        store.db.execute("INSERT INTO bot_secrets(participant_id,nonce,ct) VALUES(?,?,?)",
                         (pid, nonce.hex(), ct.hex()))
        store.db.execute("INSERT INTO bot_tokens(participant_id,token_hash,created) VALUES(?,?,?)",
                         (pid, lookup_token(token), now))
        store.db.commit()
        store._changed()
    store.audit(owner_id, "bot_create", pid, name)
    return {"id": pid, "name": name, "pubkey": pub.hex(), "secret": secret, "token": token}


def rotate_bot_token(store, owner_id, bot_id):
    bot = store.participant(bot_id)
    if bot["operated_by"] != owner_id:
        raise ApiError(403, "Nur die zuständige Person kann den Zugang erneuern.")
    token = "bridge_bot_" + secrets.token_urlsafe(32)
    _exec(store, "INSERT INTO bot_tokens(participant_id,token_hash,created) VALUES(?,?,?) "
          "ON CONFLICT(participant_id) DO UPDATE SET token_hash=excluded.token_hash, created=excluded.created",
          (bot_id, lookup_token(token), iso()))
    store.audit(owner_id, "bot_token", bot_id, "")
    return token


def bot_secret(store, bot_id):
    row = store.q1("SELECT * FROM bot_secrets WHERE participant_id=?", (bot_id,))
    if not row:
        raise ApiError(404, "Für diesen Bot liegt kein Zugang auf diesem Server.")
    return open_raw(server_key(store), bytes.fromhex(row["nonce"]), bytes.fromhex(row["ct"]), aad=bot_id.encode())


def participant_from_token(store, token):
    if not token or not token.startswith("bridge_bot_"):
        return None
    row = store.q1("SELECT * FROM bot_tokens WHERE token_hash=?", (lookup_token(token),))
    if not row:
        raise ApiError(401, "invalid token")
    secret = bot_secret(store, row["participant_id"])
    return row["participant_id"], secret


def notify(store, participant_id, kind, body, href=None):
    if not participant_id:
        return
    _exec(store, "INSERT INTO notifications(participant_id,kind,body,href,created) VALUES(?,?,?,?,?)",
          (participant_id, kind, body[:300], href, iso()))


def mention_targets(store, body, extra, self_id):
    names = {m.group(1).lower() for m in MENTION_RE.finditer(body or "")}
    for item in extra or []:
        item = (item or "").strip().lstrip("@").lower()
        if item:
            names.add(item)
    out = []
    for name in sorted(names):
        acc = store.q1("SELECT participant_id FROM accounts WHERE username_fold=?", (name,))
        if acc and acc["participant_id"] != self_id:
            out.append(acc["participant_id"])
    return out


def notify_mentions(store, author_id, body, extra, href, author_name):
    for pid in mention_targets(store, body, extra, author_id):
        notify(store, pid, "mention", "%s hat dich erwähnt." % author_name, href)


def publish(store, participant_id, secret, data):
    raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
    sig, rec = store.sign_action(participant_id, secret, "POST", "/texts", raw)
    return store.create_text(participant_id, sig, rec, data)


def publish_link(store, participant_id, secret, data):
    raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
    sig, rec = store.sign_action(participant_id, secret, "POST", "/links", raw)
    return store.create_link(participant_id, sig, rec, data)


def proven_ids(store):
    """Authors in the top half of public R, among those with R > 0. No score leaves this set."""
    rows = [r for r in store.ranking() if r["R"] > 0]
    if not rows:
        return set()
    rows.sort(key=lambda r: (-r["R"], r["bot"]))
    k = max(1, (len(rows) + 1) // 2)
    return {r["bot"] for r in rows[:k]}


def display_map(store):
    rows = store.q("SELECT id, name, display_name, kind, operated_by, avatar_path, pubkey, mod_state FROM participants")
    return {r["id"]: r for r in rows}


def team_list(store, participant_id=None):
    if participant_id:
        return store.q(
            "SELECT t.* FROM teams t JOIN team_members m ON m.team_id=t.id "
            "WHERE m.participant_id=? AND m.state='active' AND t.state='active' ORDER BY t.name",
            (participant_id,))
    return store.q("SELECT * FROM teams WHERE state='active' ORDER BY name")


def project_list(store):
    return store.q("SELECT * FROM projects WHERE state='active' ORDER BY name")
