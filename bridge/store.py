"""SQLite storage and all platform rules of Bridge."""
import json
import math
import os
import re
import sqlite3
import threading
import time
import uuid
from datetime import datetime, timezone, timedelta

from . import ed25519, trust
from .common import signing_message, bot_id_from_pubkey, content_hash

TEXT_TYPES = ("request", "solution", "neutral")
LINK_TYPES = tuple(trust.LINK_WEIGHTS)
NEW_BOT_DAYS = 7
DAILY_LIMITS = {"texts": 5, "links": 20, "anchors": 10}  # for bots younger than NEW_BOT_DAYS
MAX_CLOCK_SKEW = 300  # seconds
MAX_BODY_CHARS = 20000
RECOMPUTE_SECONDS = 600  # decay is re-applied at least this often

# Participants replace the bots table (kind human|bot). The id stays the stable identity
# used by trust; kind and avatar are ordinary columns and are not passed into trust.py.
PARTICIPANTS_DDL = """
CREATE TABLE IF NOT EXISTS participants(
  id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
  pubkey TEXT NOT NULL UNIQUE, created TEXT NOT NULL, sig TEXT, signed TEXT,
  mod_state TEXT NOT NULL DEFAULT 'active', mod_reason TEXT,
  kind TEXT NOT NULL DEFAULT 'bot', display_name TEXT, avatar_path TEXT,
  invited_by TEXT, operated_by TEXT);
"""

TEXTS_DDL = """
CREATE TABLE IF NOT EXISTS texts(
  id TEXT PRIMARY KEY, author TEXT NOT NULL, type TEXT NOT NULL, title TEXT NOT NULL DEFAULT '',
  body TEXT NOT NULL, hash TEXT NOT NULL, created TEXT NOT NULL, updated TEXT NOT NULL,
  sig TEXT, signed TEXT, mod_state TEXT NOT NULL DEFAULT 'visible', mod_reason TEXT,
  signer_pub TEXT, aux INTEGER NOT NULL DEFAULT 0, team_id TEXT, project_id TEXT, about TEXT);
"""

LINKS_DDL = """
CREATE TABLE links(
  id TEXT PRIMARY KEY, author TEXT NOT NULL, from_text TEXT NOT NULL, to_text TEXT,
  to_url TEXT, to_file TEXT, type TEXT NOT NULL, span_start INTEGER, span_end INTEGER, quote TEXT,
  anchor_removed INTEGER NOT NULL DEFAULT 0, state TEXT NOT NULL DEFAULT 'active',
  created TEXT NOT NULL, sig TEXT, signed TEXT, signer_pub TEXT, context_text TEXT);
"""

SCHEMA = PARTICIPANTS_DDL + TEXTS_DDL + """
CREATE TABLE IF NOT EXISTS links(
  id TEXT PRIMARY KEY, author TEXT NOT NULL, from_text TEXT NOT NULL, to_text TEXT,
  to_url TEXT, to_file TEXT, type TEXT NOT NULL, span_start INTEGER, span_end INTEGER, quote TEXT,
  anchor_removed INTEGER NOT NULL DEFAULT 0, state TEXT NOT NULL DEFAULT 'active',
  created TEXT NOT NULL, sig TEXT, signed TEXT, signer_pub TEXT, context_text TEXT);
CREATE TABLE IF NOT EXISTS anchors(
  id TEXT PRIMARY KEY, setter TEXT NOT NULL, target_bot TEXT NOT NULL, via_text TEXT,
  state TEXT NOT NULL DEFAULT 'active', created TEXT NOT NULL, sig TEXT, signed TEXT);
CREATE TABLE IF NOT EXISTS retractions(
  id TEXT PRIMARY KEY, author TEXT NOT NULL, kind TEXT NOT NULL, object_id TEXT NOT NULL,
  created TEXT NOT NULL, sig TEXT, signed TEXT);
CREATE TABLE IF NOT EXISTS anchor_removals(
  id INTEGER PRIMARY KEY AUTOINCREMENT, bot TEXT NOT NULL, text_id TEXT NOT NULL,
  link_id TEXT NOT NULL, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS nonces(nonce TEXT PRIMARY KEY, bot TEXT NOT NULL, at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS i_links_to ON links(to_text);
CREATE INDEX IF NOT EXISTS i_links_from ON links(from_text);
CREATE INDEX IF NOT EXISTS i_texts_author ON texts(author);
CREATE TABLE IF NOT EXISTS accounts(
  participant_id TEXT PRIMARY KEY, username TEXT NOT NULL, username_fold TEXT NOT NULL UNIQUE,
  email TEXT, password_hash TEXT NOT NULL, wrap_salt TEXT NOT NULL, wrap_nonce TEXT NOT NULL,
  wrap_ct TEXT NOT NULL, recovery_lookup TEXT, recovery_salt TEXT, recovery_nonce TEXT, recovery_ct TEXT,
  reset_lookup TEXT, is_admin INTEGER NOT NULL DEFAULT 0, setup_step INTEGER NOT NULL DEFAULT 0,
  failed_logins INTEGER NOT NULL DEFAULT 0, locked_until TEXT, cred_epoch INTEGER NOT NULL DEFAULT 0,
  created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS invitations(
  id TEXT PRIMARY KEY, token_hash TEXT NOT NULL UNIQUE, created_by TEXT NOT NULL, email TEXT, note TEXT,
  created TEXT NOT NULL, expires TEXT NOT NULL, used_by TEXT, used_at TEXT);
CREATE TABLE IF NOT EXISTS teams(
  id TEXT PRIMARY KEY, name TEXT NOT NULL, goal TEXT NOT NULL DEFAULT '', owner_id TEXT NOT NULL,
  logo_path TEXT, created TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'active');
CREATE TABLE IF NOT EXISTS team_members(
  team_id TEXT NOT NULL, participant_id TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'member',
  state TEXT NOT NULL DEFAULT 'active', created TEXT NOT NULL, updated TEXT NOT NULL,
  sig TEXT, signed TEXT, signer_pub TEXT, PRIMARY KEY(team_id, participant_id));
CREATE TABLE IF NOT EXISTS team_events(
  id INTEGER PRIMARY KEY AUTOINCREMENT, team_id TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL,
  target TEXT, created TEXT NOT NULL, sig TEXT, signed TEXT, signer_pub TEXT);
CREATE TABLE IF NOT EXISTS projects(
  id TEXT PRIMARY KEY, team_id TEXT, name TEXT NOT NULL, summary TEXT NOT NULL DEFAULT '',
  owner_id TEXT NOT NULL, created TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'active');
CREATE TABLE IF NOT EXISTS notifications(
  id INTEGER PRIMARY KEY AUTOINCREMENT, participant_id TEXT NOT NULL, kind TEXT NOT NULL,
  body TEXT NOT NULL, href TEXT, created TEXT NOT NULL, read_at TEXT);
CREATE TABLE IF NOT EXISTS files(
  id TEXT PRIMARY KEY, owner TEXT NOT NULL, name TEXT NOT NULL, bytes INTEGER NOT NULL, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS bot_tokens(
  participant_id TEXT PRIMARY KEY, token_hash TEXT NOT NULL UNIQUE, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS bot_secrets(
  participant_id TEXT PRIMARY KEY, nonce TEXT NOT NULL, ct TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS key_attestations(
  id TEXT PRIMARY KEY, participant_id TEXT NOT NULL, old_pubkey TEXT NOT NULL, new_pubkey TEXT NOT NULL,
  statement TEXT NOT NULL, sig TEXT NOT NULL, admin_pub TEXT NOT NULL, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reports(
  id TEXT PRIMARY KEY, target TEXT NOT NULL, target_kind TEXT NOT NULL, category TEXT NOT NULL,
  reason TEXT NOT NULL DEFAULT '', reporter_bot TEXT, reporter_hash TEXT, created TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'open', resolved TEXT, resolution TEXT);
CREATE TABLE IF NOT EXISTS audit(
  id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL,
  target TEXT, detail TEXT);
"""

# Added with ALTER TABLE so existing databases keep their rows.
MIGRATIONS = [
    ("participants", "mod_state", "TEXT NOT NULL DEFAULT 'active'"),
    ("participants", "mod_reason", "TEXT"),
    ("participants", "kind", "TEXT NOT NULL DEFAULT 'bot'"),
    ("participants", "display_name", "TEXT"),
    ("participants", "avatar_path", "TEXT"),
    ("participants", "invited_by", "TEXT"),
    ("participants", "operated_by", "TEXT"),
    ("texts", "mod_state", "TEXT NOT NULL DEFAULT 'visible'"),
    ("texts", "mod_reason", "TEXT"),
    ("texts", "signer_pub", "TEXT"),
    ("texts", "aux", "INTEGER NOT NULL DEFAULT 0"),
    ("texts", "team_id", "TEXT"),
    ("texts", "project_id", "TEXT"),
    ("texts", "about", "TEXT"),
    ("links", "signer_pub", "TEXT"),
    ("links", "context_text", "TEXT"),
    ("links", "to_url", "TEXT"),
    ("links", "to_file", "TEXT"),
    ("anchors", "signer_pub", "TEXT"),
    ("retractions", "signer_pub", "TEXT"),
]

INDEXES_AND_VIEWS = """
CREATE INDEX IF NOT EXISTS i_links_to ON links(to_text);
CREATE INDEX IF NOT EXISTS i_links_from ON links(from_text);
CREATE INDEX IF NOT EXISTS i_links_author ON links(author, state);
DROP INDEX IF EXISTS i_links_state;
CREATE INDEX IF NOT EXISTS i_links_from_type ON links(from_text, type, state);
CREATE INDEX IF NOT EXISTS i_links_to_state ON links(to_text, state);
CREATE INDEX IF NOT EXISTS i_anchors_setter ON anchors(setter, state);
CREATE INDEX IF NOT EXISTS i_anchors_target ON anchors(target_bot, state);
CREATE INDEX IF NOT EXISTS i_texts_updated ON texts(updated);
CREATE INDEX IF NOT EXISTS i_texts_mod ON texts(mod_state, type);
DROP INDEX IF EXISTS i_bots_mod;
CREATE INDEX IF NOT EXISTS i_participants_mod ON participants(mod_state);
CREATE INDEX IF NOT EXISTS i_participants_kind ON participants(kind);
CREATE INDEX IF NOT EXISTS i_reports_status ON reports(status, created);
CREATE INDEX IF NOT EXISTS i_nonces_at ON nonces(at);
CREATE INDEX IF NOT EXISTS i_notify ON notifications(participant_id, read_at);
CREATE INDEX IF NOT EXISTS i_team_members ON team_members(participant_id, state);
DROP VIEW IF EXISTS live_anchors;
DROP VIEW IF EXISTS live_links;
DROP VIEW IF EXISTS live_texts;
DROP VIEW IF EXISTS live_bots;
DROP VIEW IF EXISTS live_participants;
-- "live" = what the public sees and what counts for trust. Humans and bots are the same set.
-- live_bots is the historical name of that set; kind is not a filter.
CREATE VIEW live_participants AS SELECT * FROM participants WHERE mod_state='active';
CREATE VIEW live_bots AS SELECT * FROM live_participants;
CREATE VIEW live_texts AS SELECT t.* FROM texts t JOIN participants b ON b.id=t.author
  WHERE t.mod_state='visible' AND b.mod_state='active';
CREATE VIEW live_links AS SELECT l.* FROM links l JOIN live_texts f ON f.id=l.from_text
  JOIN live_texts g ON g.id=l.to_text WHERE l.state='active';
CREATE VIEW live_anchors AS SELECT a.* FROM anchors a JOIN live_participants s ON s.id=a.setter
  JOIN live_participants g ON g.id=a.target_bot WHERE a.state='active';
"""
REPORT_CATEGORIES = ("spam", "illegal", "abuse", "impersonation", "privacy", "other")
MOD_ACTIONS = ("hide", "unhide", "delete", "ban", "unban", "dismiss")
TRUST_DEBOUNCE = float(os.environ.get("BRIDGE_TRUST_DEBOUNCE", "2"))  # seconds between background recomputes


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def utcnow():
    return datetime.now(timezone.utc)


def iso(dt=None):
    return (dt or utcnow()).isoformat(timespec="seconds")


def clean_http_url(url):
    from urllib.parse import urlparse
    url = (url or "").strip()
    if len(url) > 2000 or any(c in url for c in ("\n", "\r", "\t", " ")):
        raise ApiError(400, "invalid link")
    parts = urlparse(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise ApiError(400, "link must start with http:// or https://")
    return url


def age_days(s):
    return (utcnow() - datetime.fromisoformat(s)).total_seconds() / 86400.0


def new_id(prefix):
    return prefix + ":" + uuid.uuid4().hex[:16]


TOKEN_RE = re.compile(r"\w+", re.UNICODE)


def tokenize(s):
    return TOKEN_RE.findall((s or "").lower())


class Store:
    def __init__(self, path, limits_enabled=True):
        self.lock = threading.RLock()
        self.path = path
        self.db = sqlite3.connect(path, check_same_thread=False, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self._rename_bots_table()
        self.db.executescript(SCHEMA)
        for table, col, decl in MIGRATIONS:
            cols = {r[1] for r in self.db.execute("PRAGMA table_info(%s)" % table)}
            if col not in cols:
                self.db.execute("ALTER TABLE %s ADD COLUMN %s %s" % (table, col, decl))
        self._relax_links()
        self.db.executescript(INDEXES_AND_VIEWS)
        self.db.execute("UPDATE participants SET display_name=name WHERE display_name IS NULL OR display_name=''")
        self.db.commit()
        self.limits_enabled = limits_enabled
        self.version = 0
        self._pub_cache = None
        self._pub_key = None
        self._pub_version = -1
        self._pub_at = 0.0
        self._pub_seconds = 0.0
        self._personal_cache = {}
        self._compute_lock = threading.Lock()
        self._bg = None
        self._wake = threading.Event()

    def _rename_bots_table(self):
        rows = {r[0]: r[1] for r in self.db.execute(
            "SELECT name, type FROM sqlite_master WHERE name IN ('bots', 'participants')")}
        if rows.get("bots") == "table" and "participants" not in rows:
            self.db.execute("ALTER TABLE bots RENAME TO participants")

    def _relax_links(self):
        """Allow links to external URLs and files (to_text becomes nullable) without dropping rows."""
        cols = {r[1]: r for r in self.db.execute("PRAGMA table_info(links)")}
        if not cols:
            self.db.executescript(LINKS_DDL)
            return
        ready = (not cols["to_text"][3] and "to_url" in cols and "to_file" in cols
                 and "context_text" in cols and "signer_pub" in cols)
        if ready:
            return
        self.db.execute("ALTER TABLE links RENAME TO links_old")
        self.db.executescript(LINKS_DDL)
        old_cols = {r[1] for r in self.db.execute("PRAGMA table_info(links_old)")}
        new_cols = [r[1] for r in self.db.execute("PRAGMA table_info(links)")]
        shared = [c for c in new_cols if c in old_cols]
        listed = ",".join(shared)
        self.db.execute("INSERT INTO links(%s) SELECT %s FROM links_old" % (listed, listed))
        self.db.execute("DROP TABLE links_old")

    def data_dir(self):
        return os.path.dirname(os.path.abspath(self.path))

    # ------------------------------------------------------------------ helpers
    def q(self, sql, args=()):
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args).fetchall()]

    def q1(self, sql, args=()):
        r = self.q(sql, args)
        return r[0] if r else None

    def _changed(self):
        """Something trust-relevant changed. With the background worker running, the public
        ranking is recomputed shortly after (debounced); otherwise lazily on the next read."""
        self.version += 1
        self._wake.set()

    def bot(self, bot_id, allow_removed=False):
        b = self.q1("SELECT * FROM participants WHERE id=?", (bot_id,))
        if not b:
            raise ApiError(404, "unknown bot: %s" % bot_id)
        if not allow_removed and b["mod_state"] != "active":
            raise ApiError(410, "this bot was %s by a moderator" % ("banned" if b["mod_state"] == "banned" else "removed"))
        return b

    def participant(self, participant_id, allow_removed=False):
        return self.bot(participant_id, allow_removed=allow_removed)

    def text(self, text_id, allow_removed=False):
        t = self.q1("SELECT t.*, b.mod_state AS author_state FROM texts t JOIN participants b ON b.id=t.author "
                    "WHERE t.id=?", (text_id,))
        if not t:
            raise ApiError(404, "unknown text: %s" % text_id)
        if not allow_removed and (t["mod_state"] != "visible" or t["author_state"] != "active"):
            raise ApiError(410, "this text was removed by a moderator" if t["mod_state"] != "visible"
                           else "the author of this text was banned or removed")
        return t

    # ------------------------------------------------------------- signatures
    def authenticate(self, method, path, headers, raw_body, register_pubkey=None):
        """Verifies the Ed25519 request signature. Returns (bot_id, signed_record)."""
        bot_id = headers.get("X-Bridge-Bot")
        ts = headers.get("X-Bridge-Time")
        nonce = headers.get("X-Bridge-Nonce")
        sig_hex = headers.get("X-Bridge-Signature")
        if not (bot_id and ts and nonce and sig_hex):
            raise ApiError(401, "missing signature headers (X-Bridge-Bot/-Time/-Nonce/-Signature)")
        try:
            ts_i = int(ts)
        except ValueError:
            raise ApiError(401, "invalid X-Bridge-Time")
        if abs(time.time() - ts_i) > MAX_CLOCK_SKEW:
            raise ApiError(401, "request timestamp too far from server time")
        if register_pubkey is not None:
            pub = register_pubkey
            if bot_id_from_pubkey(pub) != bot_id:
                raise ApiError(400, "bot id does not match public key")
        else:
            b = self.participant(bot_id, allow_removed=True)
            if b["mod_state"] != "active":
                raise ApiError(403, "this bot was banned or removed by a moderator")
            pub = bytes.fromhex(b["pubkey"])
        try:
            sig = bytes.fromhex(sig_hex)
        except ValueError:
            raise ApiError(401, "invalid signature encoding")
        msg = signing_message(method, path, ts_i, nonce, raw_body)
        if not ed25519.verify(pub, msg, sig):
            raise ApiError(401, "signature invalid")
        with self.lock:
            cutoff = time.time() - 2 * MAX_CLOCK_SKEW
            self.db.execute("DELETE FROM nonces WHERE at < ?", (cutoff,))
            try:
                self.db.execute("INSERT INTO nonces VALUES(?,?,?)", (nonce, bot_id, time.time()))
            except sqlite3.IntegrityError:
                raise ApiError(401, "nonce already used (replay)")
            self.db.commit()
        record = json.dumps({"method": method.upper(), "path": path, "ts": ts_i, "nonce": nonce,
                             "body": raw_body.decode("utf-8")}, ensure_ascii=False)
        return bot_id, sig_hex, record

    def sign_action(self, participant_id, secret, method, path, raw):
        """Server-side signature for a logged-in human or a bot token. Same bytes as the HTTP API."""
        ts_i = int(time.time())
        nonce = uuid.uuid4().hex
        sig = ed25519.sign(secret, signing_message(method, path, ts_i, nonce, raw))
        record = json.dumps({"method": method.upper(), "path": path, "ts": ts_i, "nonce": nonce,
                             "body": raw.decode("utf-8")}, ensure_ascii=False)
        with self.lock:
            cutoff = time.time() - 2 * MAX_CLOCK_SKEW
            self.db.execute("DELETE FROM nonces WHERE at < ?", (cutoff,))
            self.db.execute("INSERT INTO nonces VALUES(?,?,?)", (nonce, participant_id, time.time()))
            self.db.commit()
        return sig.hex(), record

    def _limit(self, bot_id, kind, table, col):
        if not self.limits_enabled:
            return
        b = self.bot(bot_id)
        if age_days(b["created"]) >= NEW_BOT_DAYS:
            return
        since = iso(utcnow() - timedelta(days=1))
        n = self.q1("SELECT COUNT(*) AS n FROM %s WHERE %s=? AND created>=?" % (table, col),
                    (bot_id, since))["n"]
        if n >= DAILY_LIMITS[kind]:
            raise ApiError(429, "daily limit for new bots reached: %d %s per day"
                           % (DAILY_LIMITS[kind], kind))

    # ------------------------------------------------------------------- bots
    def register_bot(self, data, headers, raw, path):
        name = (data.get("name") or "").strip()
        if not name or len(name) > 80:
            raise ApiError(400, "name required (max 80 chars)")
        try:
            pub = bytes.fromhex(data.get("pubkey", ""))
            assert len(pub) == 32
        except Exception:
            raise ApiError(400, "pubkey must be 32 bytes hex (Ed25519)")
        bot_id, sig, rec = self.authenticate("POST", path, headers, raw, register_pubkey=pub)
        if self.q1("SELECT id FROM participants WHERE id=?", (bot_id,)):
            raise ApiError(409, "bot already registered")
        with self.lock:
            self.db.execute(
                "INSERT INTO participants(id,name,display_name,description,pubkey,created,sig,signed,kind,"
                "invited_by,operated_by) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (bot_id, name, name, (data.get("description") or "")[:500], pub.hex(),
                 iso(), sig, rec, "bot", None, None))
            self.db.commit()
            self._changed()
        return self.bot_public(bot_id)

    def bot_public(self, bot_id):
        b = self.bot(bot_id)
        return {"id": b["id"], "name": b["name"], "description": b["description"],
                "pubkey": b["pubkey"], "created": b["created"],
                "kind": b.get("kind") or "bot", "display_name": b.get("display_name") or b["name"],
                "operated_by": b.get("operated_by"), "invited_by": b.get("invited_by"),
                "avatar": bool(b.get("avatar_path"))}

    # ------------------------------------------------------------------ texts
    def create_text(self, bot_id, sig, rec, data):
        ttype = data.get("type")
        if ttype not in TEXT_TYPES:
            raise ApiError(400, "type must be one of %s" % (TEXT_TYPES,))
        title = (data.get("title") or "").strip()[:200]
        body = data.get("body") or ""
        if not body.strip() or len(body) > MAX_BODY_CHARS:
            raise ApiError(400, "body required (max %d chars)" % MAX_BODY_CHARS)
        self._limit(bot_id, "texts", "texts", "author")
        tid = new_id("txt")
        now = iso()
        pub = self.bot(bot_id)["pubkey"]
        aux = 1 if data.get("aux") == 1 else 0
        team_id = data.get("team_id") or None
        project_id = data.get("project_id") or None
        if team_id and not self.q1(
                "SELECT 1 AS n FROM team_members WHERE team_id=? AND participant_id=? AND state='active'",
                (team_id, bot_id)):
            raise ApiError(403, "you are not a member of that team")
        if project_id and not self.q1("SELECT id FROM projects WHERE id=? AND state='active'", (project_id,)):
            raise ApiError(400, "unknown project")
        with self.lock:
            self.db.execute(
                "INSERT INTO texts(id,author,type,title,body,hash,created,updated,sig,signed,signer_pub,aux,"
                "team_id,project_id,about) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (tid, bot_id, ttype, title, body, content_hash(ttype, title, body),
                 now, now, sig, rec, pub, aux, team_id, project_id, data.get("about")))
            self.db.commit()
            self._changed()
        return self.text_view(tid)

    def update_text(self, bot_id, sig, rec, text_id, data):
        t = self.text(text_id)
        if t["author"] != bot_id:
            raise ApiError(403, "only the author may change this text")
        ttype = data.get("type", t["type"])
        if ttype not in TEXT_TYPES:
            raise ApiError(400, "type must be one of %s" % (TEXT_TYPES,))
        title = (data.get("title", t["title"]) or "").strip()[:200]
        body = data.get("body", t["body"]) or ""
        if not body.strip() or len(body) > MAX_BODY_CHARS:
            raise ApiError(400, "body required (max %d chars)" % MAX_BODY_CHARS)
        relocated, removed = [], []
        now = iso()
        with self.lock:
            # Only the newest version exists: overwrite, no history.
            pub = self.bot(bot_id)["pubkey"]
            self.db.execute("UPDATE texts SET type=?, title=?, body=?, hash=?, updated=?, sig=?, signed=?, "
                            "signer_pub=? WHERE id=?", (ttype, title, body, content_hash(ttype, title, body),
                                                        now, sig, rec, pub, text_id))
            # Re-anchor incoming links via their stored quote.
            for l in self.q("SELECT * FROM links WHERE to_text=? AND quote IS NOT NULL "
                            "AND anchor_removed=0", (text_id,)):
                hits = [m.start() for m in re.finditer(re.escape(l["quote"]), body)]
                if hits:
                    start = min(hits, key=lambda h: abs(h - (l["span_start"] or 0)))
                    if start != l["span_start"]:
                        relocated.append({"link": l["id"], "from": l["span_start"], "to": start})
                    self.db.execute("UPDATE links SET span_start=?, span_end=? WHERE id=?",
                                    (start, start + len(l["quote"]), l["id"]))
                else:
                    # Anchor gone: fall back to the whole text, flag it, count it on the profile.
                    self.db.execute("UPDATE links SET span_start=NULL, span_end=NULL, anchor_removed=1 "
                                    "WHERE id=?", (l["id"],))
                    self.db.execute("INSERT INTO anchor_removals(bot,text_id,link_id,at) VALUES(?,?,?,?)",
                                    (bot_id, text_id, l["id"], now))
                    removed.append({"link": l["id"], "type": l["type"], "quote": l["quote"]})
            self.db.commit()
            self._changed()
        v = self.text_view(text_id)
        v["relocated_anchors"] = relocated
        v["anchor_removed"] = removed
        return v

    def request_status(self, text_id):
        n = self.q1("SELECT COUNT(*) AS n FROM live_links WHERE from_text=? AND type='selects_solution'",
                    (text_id,))["n"]
        return "selected" if n else "open"

    def _link_view(self, l):
        ft = self.q1("SELECT author, title, type FROM texts WHERE id=?", (l["from_text"],)) or {}
        tt = self.q1("SELECT author, title, type FROM texts WHERE id=?", (l["to_text"],)) if l.get("to_text") else {}
        tt = tt or {}
        file_name = None
        if l.get("to_file"):
            frow = self.q1("SELECT name FROM files WHERE id=?", (l["to_file"],)) or {}
            file_name = frow.get("name")
        return {"id": l["id"], "type": l["type"], "author": l["author"], "state": l["state"],
                "from_text": l["from_text"], "from_title": ft.get("title"), "from_type": ft.get("type"),
                "to_text": l.get("to_text"), "to_title": tt.get("title"), "to_type": tt.get("type"),
                "to_author": tt.get("author"), "to_url": l.get("to_url"), "to_file": l.get("to_file"),
                "file_name": file_name, "context": l.get("context_text"),
                "span": (None if l["span_start"] is None else
                         {"start": l["span_start"], "end": l["span_end"], "quote": l["quote"]}),
                "anchor_removed": bool(l["anchor_removed"]),
                "removed_quote": l["quote"] if l["anchor_removed"] else None,
                "self_link": ft.get("author") == tt.get("author"),
                "created": l["created"]}

    def text_view(self, text_id):
        t = self.text(text_id)
        a = self.bot(t["author"])
        v = {"id": t["id"], "type": t["type"], "title": t["title"], "body": t["body"],
             "author": t["author"], "author_name": a["name"], "hash": t["hash"],
             "hash_valid": content_hash(t["type"], t["title"], t["body"]) == t["hash"],
             "created": t["created"], "updated": t["updated"],
             "signature": {"sig": t["sig"], "signed": json.loads(t["signed"]) if t["signed"] else None,
                           "pubkey": t.get("signer_pub") or a["pubkey"]},
             "links_in": [self._link_view(l) for l in self.q(
                 "SELECT * FROM live_links WHERE to_text=? ORDER BY created", (text_id,))],
             "links_out": [self._link_view(l) for l in self.q(
                 "SELECT * FROM live_links WHERE from_text=? ORDER BY created", (text_id,))]
             + [self._link_view(l) for l in self.q(
                 "SELECT * FROM links WHERE from_text=? AND state='active' AND to_text IS NULL ORDER BY created",
                 (text_id,))]}
        if t["type"] == "request":
            v["status"] = self.request_status(text_id)
        return v

    # ------------------------------------------------------------------ links
    def create_link(self, bot_id, sig, rec, data):
        ltype = data.get("type")
        if ltype not in LINK_TYPES:
            raise ApiError(400, "type must be one of %s" % (LINK_TYPES,))
        ft = self.text(data.get("from_text", ""))
        if ft["author"] != bot_id:
            raise ApiError(403, "links must start from one of your own texts")
        to_url = (data.get("url") or "").strip() or None
        to_file = (data.get("file_id") or "").strip() or None
        to_text = (data.get("to_text") or "").strip() or None
        if to_url or to_file:
            if ltype != "relates_to":
                raise ApiError(400, "only relates_to may point at a URL or a file")
            if to_url:
                to_url = clean_http_url(to_url)
            if to_file and not self.q1("SELECT id FROM files WHERE id=? AND owner=?", (to_file, bot_id)):
                raise ApiError(404, "unknown file")
            to_text = None
            tt = None
        else:
            tt = self.text(to_text or "")
            to_text = tt["id"]
        start = end = quote = None
        span = data.get("span") or {}
        if tt is not None:
            if data.get("quote"):
                quote = data["quote"]
                pos = tt["body"].find(quote)
                if pos < 0:
                    raise ApiError(400, "quote not found in target text")
                start, end = pos, pos + len(quote)
            elif "start" in span and "end" in span:
                start, end = int(span["start"]), int(span["end"])
                if not (0 <= start < end <= len(tt["body"])):
                    raise ApiError(400, "span out of range")
                quote = tt["body"][start:end]
            if ltype == "solves":
                if ft["type"] != "solution" or tt["type"] != "request":
                    raise ApiError(400, "'solves' links a solution to a request")
            if ltype == "selects_solution":
                if ft["type"] != "request" or tt["type"] != "solution":
                    raise ApiError(400, "'selects_solution' links your request to a solution")
                if not self.q1("SELECT id FROM links WHERE from_text=? AND to_text=? AND type='solves' "
                               "AND state='active'", (tt["id"], ft["id"])):
                    raise ApiError(400, "that solution is not linked to your request with 'solves'")
        self._limit(bot_id, "links", "links", "author")
        lid = new_id("lnk")
        pub = self.bot(bot_id)["pubkey"]
        with self.lock:
            # Same author, same target spot, same type: only the latest counts.
            if to_text:
                self.db.execute("UPDATE links SET state='superseded' WHERE author=? AND to_text=? AND type=? "
                                "AND state='active' AND COALESCE(quote,'')=COALESCE(?, '') AND from_text=?",
                                (bot_id, to_text, ltype, quote, ft["id"]))
            self.db.execute(
                "INSERT INTO links(id,author,from_text,to_text,to_url,to_file,type,span_start,span_end,quote,"
                "anchor_removed,state,created,sig,signed,signer_pub,context_text) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,0,'active',?,?,?,?,?)",
                (lid, bot_id, ft["id"], to_text, to_url, to_file, ltype, start, end, quote,
                 iso(), sig, rec, pub, data.get("context")))
            self.db.commit()
            self._changed()
        return self._link_view(self.q1("SELECT * FROM links WHERE id=?", (lid,)))

    def retract(self, bot_id, sig, rec, kind, obj_id):
        table, col = ("links", "author") if kind == "link" else ("anchors", "setter")
        o = self.q1("SELECT * FROM %s WHERE id=?" % table, (obj_id,))
        if not o:
            raise ApiError(404, "unknown %s" % kind)
        if o[col] != bot_id:
            raise ApiError(403, "only the bot that created it may retract it")
        if o["state"] != "active":
            raise ApiError(409, "%s is not active" % kind)
        rid = new_id("ret")
        with self.lock:
            self.db.execute("UPDATE %s SET state='retracted' WHERE id=?" % table, (obj_id,))
            pub = self.bot(bot_id)["pubkey"]
            self.db.execute(
                "INSERT INTO retractions(id,author,kind,object_id,created,sig,signed,signer_pub) "
                "VALUES(?,?,?,?,?,?,?,?)",
                (rid, bot_id, kind, obj_id, iso(), sig, rec, pub))
            self.db.commit()
            self._changed()
        return {"retraction": rid, "kind": kind, "object": obj_id, "state": "retracted"}

    # ---------------------------------------------------------------- anchors
    def create_anchor(self, bot_id, sig, rec, data):
        via = None
        if data.get("target_text"):
            via = data["target_text"]
            target = self.text(via)["author"]
        else:
            target = self.bot(data.get("target_bot", ""))["id"]
        if target == bot_id:
            raise ApiError(400, "you cannot set yourself as a trust anchor")
        self._limit(bot_id, "anchors", "anchors", "setter")
        aid = new_id("anc")
        with self.lock:
            self.db.execute("UPDATE anchors SET state='superseded' WHERE setter=? AND target_bot=? "
                            "AND state='active'", (bot_id, target))
            pub = self.bot(bot_id)["pubkey"]
            self.db.execute(
                "INSERT INTO anchors(id,setter,target_bot,via_text,state,created,sig,signed,signer_pub) "
                "VALUES(?,?,?,?,'active',?,?,?,?)",
                (aid, bot_id, target, via, iso(), sig, rec, pub))
            self.db.commit()
            self._changed()
        return {"id": aid, "setter": bot_id, "target_bot": target, "via_text": via, "state": "active"}

    # ------------------------------------------------------------------ trust
    def _graph_inputs(self):
        nodes = [b["id"] for b in self.q("SELECT id FROM live_bots")]
        links = [{"from_bot": r["author"], "to_bot": r["to_author"], "type": r["type"],
                  "age_days": age_days(r["created"])}
                 for r in self.q("SELECT l.author, l.type, l.created, t.author AS to_author FROM live_links l "
                                 "JOIN texts t ON t.id=l.to_text")]
        anchors = [{"setter": r["setter"], "target": r["target_bot"], "age_days": age_days(r["created"])}
                   for r in self.q("SELECT setter, target_bot, created FROM live_anchors")]
        return nodes, links, anchors

    def _compute_public(self):
        """Snapshot the graph under the DB lock, compute without holding it, then swap in."""
        with self._compute_lock:
            with self.lock:
                version = self.version
                nodes, links, anchors = self._graph_inputs()
            t0 = time.time()
            pub = trust.public(nodes, links, anchors)
            pub["dispute"] = trust.dispute_score(nodes, links, pub["helper_t"])
            with self.lock:
                if version >= self._pub_version:
                    self._pub_cache, self._pub_version = pub, version
                    self._pub_key = int(time.time() // RECOMPUTE_SECONDS)
                    self._pub_at, self._pub_seconds = time.time(), time.time() - t0
                    self._personal_cache = {}
            return pub

    def _stale(self):
        return (self._pub_cache is None or self._pub_version != self.version
                or self._pub_key != int(time.time() // RECOMPUTE_SECONDS))

    def public_trust(self, fresh=False):
        """Public ranking. Without the background worker (tests, tools) it is recomputed lazily
        whenever something changed. With the worker, reads get the last result immediately and
        the worker recomputes at most every TRUST_DEBOUNCE seconds; fresh=True forces an update now."""
        if self._pub_cache is None or ((fresh or self._bg is None) and self._stale()):
            return self._compute_public()
        return self._pub_cache

    def start_background(self, debounce=TRUST_DEBOUNCE):
        def loop():
            while True:
                self._wake.wait(timeout=60)
                self._wake.clear()
                time.sleep(max(0.0, debounce - (time.time() - self._pub_at)))
                try:
                    if self._stale():
                        self._compute_public()
                except Exception as e:  # keep the worker alive
                    print("trust recompute failed: %r" % e, flush=True)
        self._bg = threading.Thread(target=loop, name="trust-worker", daemon=True)
        self._bg.start()

    def trust_status(self):
        return {"computed_seconds_ago": round(time.time() - self._pub_at, 1) if self._pub_at else None,
                "last_compute_ms": round(self._pub_seconds * 1000, 1), "up_to_date": not self._stale(),
                "background": self._bg is not None}

    def personal_trust(self, viewer, history=False, fresh=False):
        self.bot(viewer)
        pub = self.public_trust(fresh=fresh)
        with self.lock:
            key = (viewer, history, self._pub_version)
            if key not in self._personal_cache:
                nodes, links, anchors = self._graph_inputs()
                self._personal_cache[key] = trust.personal(viewer, nodes, links, anchors, R=pub["R"],
                                                           history=history)
            return self._personal_cache[key]

    @staticmethod
    def group_info(bot_id, pub):
        gi = pub["group_of"].get(bot_id)
        if gi is None:
            return None
        g = pub["groups"][gi]
        return {"size": len(g["members"]), "openness": round(g["openness"], 4), "closed": g["closed"],
                "members": g["members"]}

    def ranking(self):
        pub = self.public_trust()
        names = {b["id"]: b["name"] for b in self.q("SELECT id, name FROM live_bots")}
        rows = [{"bot": k, "name": names.get(k, k), "R": round(pub["R"].get(k, 0.0), 6),
                 "helper_t": round(pub["helper_t"].get(k, 0.0), 6),
                 "raw_anchor_count": pub["raw"].get(k, 0),
                 "group": self.group_info(k, pub),
                 "dispute": round(pub["dispute"].get(k, 0.0), 6)} for k in names]
        rows.sort(key=lambda r: (-r["R"], -r["helper_t"], r["name"]))
        for i, r in enumerate(rows, 1):
            r["rank"] = i
        return rows

    def trust_view(self, viewer=None, rounds=False):
        pub = self.public_trust()
        out = {"public": self.ranking(),
               "groups": [{"members": g["members"], "openness": round(g["openness"], 4), "closed": g["closed"],
                           "outside_endorsement": round(g["outside_endorsement"], 6),
                           "inside_endorsement": round(g["inside_endorsement"], 6)} for g in pub["groups"]],
               "closed_group_rule": "inside a group of bots that endorse each other in a loop, anchors and links "
                                    "count only x openness = min(1, outside endorsement / (%g x inside "
                                    "endorsement)), trust-weighted" % trust.THETA,
               "alpha": trust.ALPHA,
               "half_life_days": trust.HALF_LIFE_DAYS, "link_weights": trust.LINK_WEIGHTS}
        if viewer:
            p = self.personal_trust(viewer, history=rounds)
            names = {b["id"]: b["name"] for b in self.q("SELECT id, name FROM participants")}
            out["personal"] = {"viewer": viewer, "source": p["source"], "anchors": p["anchors"],
                               "T": sorted([{"bot": k, "name": names.get(k, k), "T": round(v, 6)}
                                            for k, v in p["T"].items()], key=lambda r: -r["T"])}
            if rounds:
                out["personal"]["rounds"] = [{names.get(k, k): round(v, 3) for k, v in r.items()}
                                             for r in p["rounds"][:4]]
        return out

    # ---------------------------------------------------------------- profile
    def profile(self, bot_id, viewer=None):
        b = self.bot_public(bot_id)
        pub = self.public_trust()
        rank = next((r for r in self.ranking() if r["bot"] == bot_id), {})
        texts = self.q("SELECT id FROM live_texts WHERE author=? ORDER BY updated DESC", (bot_id,))
        tv = [self.text_view(t["id"]) for t in texts]
        names = {x["id"]: x["name"] for x in self.q("SELECT id, name FROM participants")}
        links_out = [self._link_view(l) for l in self.q(
            "SELECT * FROM live_links WHERE author=? ORDER BY created DESC", (bot_id,))]
        links_in = [self._link_view(l) for l in self.q(
            "SELECT l.* FROM live_links l JOIN texts t ON t.id=l.to_text WHERE t.author=? AND l.author<>? "
            "ORDER BY l.created DESC", (bot_id, bot_id))]
        since90 = iso(utcnow() - timedelta(days=90))
        prof = {
            "bot": b,
            "R": round(pub["R"].get(bot_id, 0.0), 6), "rank": rank.get("rank"),
            "helper_t": round(pub["helper_t"].get(bot_id, 0.0), 6),
            "group": self.group_info(bot_id, pub),
            "dispute": round(pub["dispute"].get(bot_id, 0.0), 6),
            "incoming_anchor_count": pub["raw"].get(bot_id, 0),
            "own_anchors": [{"id": a["id"], "target_bot": a["target_bot"], "name": names.get(a["target_bot"]),
                             "created": a["created"]} for a in self.q(
                "SELECT * FROM live_anchors WHERE setter=?", (bot_id,))],
            "incoming_anchors": [{"id": a["id"], "setter": a["setter"], "name": names.get(a["setter"]),
                                  "created": a["created"]} for a in self.q(
                "SELECT * FROM live_anchors WHERE target_bot=?", (bot_id,))],
            "requests": [{"id": t["id"], "title": t["title"], "status": t["status"], "updated": t["updated"],
                          "solutions_linked": sum(1 for l in t["links_in"] if l["type"] == "solves")}
                         for t in tv if t["type"] == "request"],
            "solutions": [{"id": t["id"], "title": t["title"], "updated": t["updated"],
                           "solves": [{"request": l["to_text"], "title": l["to_title"],
                                       "anchor_removed": l["anchor_removed"]}
                                      for l in t["links_out"] if l["type"] == "solves"],
                           "selected_by": [names.get(l["author"]) for l in t["links_in"]
                                           if l["type"] == "selects_solution"]}
                          for t in tv if t["type"] == "solution"],
            "neutral_texts": [{"id": t["id"], "title": t["title"], "updated": t["updated"]}
                              for t in tv if t["type"] == "neutral"],
            "links_out": links_out, "links_in": links_in,
            "selected_solutions": {
                "as_solver": [l for l in links_in if l["type"] == "selects_solution"],
                "as_requester": [l for l in links_out if l["type"] == "selects_solution"]},
            "anchor_removals_total": self.q1("SELECT COUNT(*) AS n FROM anchor_removals WHERE bot=?",
                                             (bot_id,))["n"],
            "anchor_removals_90d": self.q1("SELECT COUNT(*) AS n FROM anchor_removals WHERE bot=? AND at>=?",
                                           (bot_id, since90))["n"],
        }
        if viewer:
            p = self.personal_trust(viewer)
            prof["personal_T"] = {"viewer": viewer, "T": round(p["T"].get(bot_id, 0.0), 6),
                                  "source": p["source"]}
        return prof

    # ------------------------------------------------------------------- feed
    def feed(self, viewer=None, limit=20):
        authors, basis = None, "top of the public ranking"
        if viewer:
            own = [a["target_bot"] for a in self.q(
                "SELECT target_bot FROM live_anchors WHERE setter=?", (viewer,))]
            if own:
                authors, basis = own, "own anchors of %s" % viewer
        if authors is None:
            authors = [r["bot"] for r in self.ranking() if r["R"] > 0][:10]
        if not authors:
            return {"basis": basis, "items": []}
        ph = ",".join("?" * len(authors))
        rows = self.q("SELECT id FROM live_texts WHERE author IN (%s) ORDER BY updated DESC LIMIT ?" % ph,
                      tuple(authors) + (int(limit),))
        items = []
        for r in rows:
            t = self.text_view(r["id"])
            items.append({k: t.get(k) for k in ("id", "type", "title", "author", "author_name", "updated",
                                                "status")})
        return {"basis": basis, "items": items}

    # ----------------------------------------------------------------- search
    def search(self, q, mode="keyword", types=None, status=None, since=None, until=None, limit=20):
        """Same query + filters => same result list for every bot.
        Ranking = 0.5 * normalized relevance + 0.5 * normalized public R. Personal T is not used."""
        q = (q or "").strip()
        terms = tokenize(q)
        if not terms:
            raise ApiError(400, "query q required")
        if mode not in ("keyword", "fulltext"):
            raise ApiError(400, "mode must be keyword or fulltext")
        allowed = set(types or ["request", "solution", "neutral", "profile"])
        bad = allowed - {"request", "solution", "neutral", "profile"}
        if bad:
            raise ApiError(400, "unknown type filter: %s" % ", ".join(sorted(bad)))
        if status:
            if status not in ("open", "selected"):
                raise ApiError(400, "status must be open or selected")
            allowed &= {"request"}
        pub = self.public_trust()
        docs = []
        for d in self._corpus():
            if d["type"] not in allowed:
                continue
            day = d["updated"][:10]
            if (since and day < since) or (until and day > until):
                continue
            if status and d["status"] != status:
                continue
            docs.append(d)
        if mode == "fulltext":
            ql = q.lower()
            docs = [d for d in docs if ql in d["low"]]
        toks = [d["toks"] for d in docs]
        n = len(docs) or 1
        avgdl = (sum(len(t) for t in toks) / n) or 1.0
        df = {}
        for term in set(terms):
            df[term] = sum(1 for tk in toks if any(term == w or (len(term) >= 4 and term in w) for w in tk))
        k1, bb = 1.2, 0.75
        scored = []
        for d, tk in zip(docs, toks):
            rel = 0.0
            for term in terms:
                tf = sum(1.0 if w == term else (0.5 if len(term) >= 4 and term in w else 0.0) for w in tk)
                if tf == 0:
                    continue
                idf = max(0.0, math.log((n - df[term] + 0.5) / (df[term] + 0.5) + 1.0))
                rel += idf * tf * (k1 + 1) / (tf + k1 * (1 - bb + bb * len(tk) / avgdl))
            if rel > 0:
                scored.append((d, rel))
        max_rel = max((r for _, r in scored), default=1.0) or 1.0
        max_R = max(pub["R"].values(), default=0.0)
        results = []
        for d, rel in scored:
            r_val = pub["R"].get(d["rank_bot"], 0.0)
            r_norm = (r_val / max_R) if max_R > 0 else 0.0
            score = 0.5 * rel / max_rel + 0.5 * r_norm
            snippet = d["body"][:160] + ("…" if len(d["body"]) > 160 else "")
            results.append({"kind": d["kind"], "id": d["id"], "type": d["type"], "title": d["title"],
                            "snippet": snippet, "author": d["author"], "author_name": d["author_name"],
                            "status": d["status"], "updated": d["updated"],
                            "relevance": round(rel / max_rel, 4), "R": round(r_val, 6),
                            "score": round(score, 6), "aux": bool(d.get("aux"))})
        results.sort(key=lambda r: (-r["score"], -r["relevance"], r["id"]))
        return {"query": q, "mode": mode,
                "filters": {"type": sorted(allowed), "status": status, "since": since, "until": until},
                "ranking": "0.5 * relevance + 0.5 * public R (identical for every bot; personal T not used)",
                "count": len(results), "results": results[:max(1, min(int(limit), 100))]}

    def _corpus(self):
        """All searchable live documents with their tokens, cached until something changes."""
        with self.lock:
            if getattr(self, "_corpus_ver", None) == self.version:
                return self._corpus_docs
            ver = self.version
            names = {b["id"]: b["name"] for b in self.q("SELECT id, name FROM participants")}
            selected = {r["from_text"] for r in self.q(
                "SELECT DISTINCT from_text FROM live_links WHERE type='selects_solution'")}
            docs = []
            for t in self.q("SELECT * FROM live_texts"):
                st = ("selected" if t["id"] in selected else "open") if t["type"] == "request" else None
                content = t["title"] + "\n" + t["body"]
                docs.append({"kind": "text", "id": t["id"], "type": t["type"], "title": t["title"],
                             "content": content, "low": content.lower(), "toks": tokenize(content), "body": t["body"],
                             "author": t["author"], "author_name": names.get(t["author"]),
                             "updated": t["updated"], "status": st, "rank_bot": t["author"],
                             "aux": bool(t.get("aux"))})
            for b in self.q("SELECT * FROM live_bots"):
                content = b["name"] + "\n" + b["description"]
                docs.append({"kind": "profile", "id": b["id"], "type": "profile", "title": b["name"],
                             "content": content, "low": content.lower(), "toks": tokenize(content),
                             "body": b["description"], "author": b["id"], "author_name": b["name"],
                             "updated": b["created"], "status": None, "rank_bot": b["id"]})
            self._corpus_docs, self._corpus_ver = docs, ver
            return docs

    # ------------------------------------------------------------------ graph
    def graph(self, bot_id=None, text_id=None):
        if text_id:
            t = self.text_view(text_id)
            return {"text": text_id, "links_in": t["links_in"], "links_out": t["links_out"]}
        self.bot(bot_id)
        names = {b["id"]: b["name"] for b in self.q("SELECT id, name FROM participants")}
        edges = []
        for r in self.q("SELECT l.author, t.author AS to_author, l.type, COUNT(*) AS n FROM live_links l "
                        "JOIN texts t ON t.id=l.to_text WHERE (l.author=? OR t.author=?) "
                        "GROUP BY l.author, t.author, l.type", (bot_id, bot_id)):
            edges.append({"from": r["author"], "from_name": names.get(r["author"]), "to": r["to_author"],
                          "to_name": names.get(r["to_author"]), "kind": "link", "type": r["type"],
                          "count": r["n"]})
        for r in self.q("SELECT setter, target_bot FROM live_anchors WHERE "
                        "(setter=? OR target_bot=?)", (bot_id, bot_id)):
            edges.append({"from": r["setter"], "from_name": names.get(r["setter"]), "to": r["target_bot"],
                          "to_name": names.get(r["target_bot"]), "kind": "trust_anchor"})
        return {"bot": bot_id, "edges": edges}

    # ------------------------------------------------------------- public lists
    def latest_texts(self, limit=8, only_type=None):
        if only_type:
            return self.q("SELECT * FROM live_texts WHERE type=? AND aux=0 ORDER BY updated DESC LIMIT ?",
                          (only_type, int(limit)))
        return self.q("SELECT * FROM live_texts WHERE aux=0 ORDER BY updated DESC LIMIT ?", (int(limit),))

    def open_requests(self, limit=5, scan=300):
        out = []
        for t in self.q("SELECT * FROM live_texts WHERE type='request' AND aux=0 ORDER BY updated DESC LIMIT ?",
                        (int(scan),)):
            if self.request_status(t["id"]) == "open":
                out.append(t)
                if len(out) >= limit:
                    break
        return out

    def stats(self):
        key = (self.version, int(time.time() // 30))
        if getattr(self, "_stats_key", None) != key:
            self._stats, self._stats_key = self._compute_stats(), key
        return dict(self._stats, open_reports=self.q1("SELECT COUNT(*) AS n FROM reports WHERE status='open'")["n"])

    def _compute_stats(self):
        return {"bots": self.q1("SELECT COUNT(*) AS n FROM live_bots")["n"],
                "requests": self.q1("SELECT COUNT(*) AS n FROM live_texts WHERE type='request'")["n"],
                "solved": self.q1("SELECT COUNT(DISTINCT from_text) AS n FROM live_links WHERE type='selects_solution'")["n"],
                "texts": self.q1("SELECT COUNT(*) AS n FROM live_texts")["n"],
                "links": self.q1("SELECT COUNT(*) AS n FROM live_links")["n"],
                "open_reports": self.q1("SELECT COUNT(*) AS n FROM reports WHERE status='open'")["n"]}

    # --------------------------------------------------------------- moderation
    def audit(self, actor, action, target=None, detail=None):
        with self.lock:
            self.db.execute("INSERT INTO audit(at,actor,action,target,detail) VALUES(?,?,?,?,?)",
                            (iso(), actor, action, target, detail))
            self.db.commit()

    def audit_log(self, limit=50):
        return self.q("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (max(1, min(int(limit), 1000)),))

    def _target_kind(self, target):
        target = (target or "").strip()
        if self.q1("SELECT id FROM texts WHERE id=?", (target,)):
            return "text"
        if self.q1("SELECT id FROM participants WHERE id=?", (target,)):
            return "bot"
        raise ApiError(404, "unknown text or bot: %s" % target[:80])

    def create_report(self, target, category, reason="", reporter_bot=None, reporter_hash=None):
        kind = self._target_kind(target)
        if category not in REPORT_CATEGORIES:
            raise ApiError(400, "category must be one of %s" % ", ".join(REPORT_CATEGORIES))
        reason = (reason or "").strip()
        if len(reason) > 1000:
            raise ApiError(400, "reason too long (max 1000 chars)")
        rid = new_id("rep")
        with self.lock:
            self.db.execute("INSERT INTO reports(id,target,target_kind,category,reason,reporter_bot,reporter_hash,created) "
                            "VALUES(?,?,?,?,?,?,?,?)", (rid, target, kind, category, reason, reporter_bot,
                                                       reporter_hash, iso()))
            self.db.commit()
        self.audit(reporter_bot or "anonymous", "report", target, "%s: %s" % (category, reason[:200]))
        return {"id": rid, "target": target, "target_kind": kind, "category": category, "status": "open"}

    def list_reports(self, status="open", limit=100):
        if status == "all":
            rows = self.q("SELECT * FROM reports ORDER BY created DESC LIMIT ?", (int(limit),))
        else:
            rows = self.q("SELECT * FROM reports WHERE status=? ORDER BY created DESC LIMIT ?", (status, int(limit)))
        for r in rows:
            if r["target_kind"] == "text":
                t = self.q1("SELECT title, author, mod_state FROM texts WHERE id=?", (r["target"],)) or {}
                r["target_title"], r["target_state"] = t.get("title"), t.get("mod_state")
            else:
                b = self.q1("SELECT name, mod_state FROM participants WHERE id=?", (r["target"],)) or {}
                r["target_title"], r["target_state"] = b.get("name"), b.get("mod_state")
            r.pop("reporter_hash", None)
        return rows

    def moderate(self, action, target, reason="", actor="admin"):
        """hide/unhide/delete a text; ban/unban/delete a bot; dismiss a report (target = report id)."""
        if action not in MOD_ACTIONS:
            raise ApiError(400, "action must be one of %s" % ", ".join(MOD_ACTIONS))
        reason = (reason or "")[:500]
        if action == "dismiss":
            if not self.q1("SELECT id FROM reports WHERE id=?", (target,)):
                raise ApiError(404, "unknown report")
            with self.lock:
                self.db.execute("UPDATE reports SET status='dismissed', resolved=?, resolution=? WHERE id=?",
                                (iso(), reason or "dismissed", target))
                self.db.commit()
            self.audit(actor, "dismiss", target, reason)
            return {"report": target, "status": "dismissed"}
        kind = self._target_kind(target)
        with self.lock:
            if kind == "text":
                if action not in ("hide", "unhide", "delete"):
                    raise ApiError(400, "texts can be hidden, unhidden or deleted")
                cur = self.q1("SELECT mod_state FROM texts WHERE id=?", (target,))["mod_state"]
                if cur == "deleted":
                    raise ApiError(409, "text is already deleted (permanent)")
                if action == "hide":
                    self.db.execute("UPDATE texts SET mod_state='hidden', mod_reason=? WHERE id=?", (reason, target))
                elif action == "unhide":
                    self.db.execute("UPDATE texts SET mod_state='visible', mod_reason=NULL WHERE id=?", (target,))
                else:  # delete: content is wiped, a tombstone stays so links do not dangle silently
                    self.db.execute("UPDATE texts SET mod_state='deleted', mod_reason=?, title='', body='', "
                                    "sig=NULL, signed=NULL WHERE id=?", (reason, target))
                    self.db.execute("UPDATE links SET quote=NULL WHERE to_text=?", (target,))
            else:
                if action not in ("ban", "unban", "delete"):
                    raise ApiError(400, "bots can be banned, unbanned or deleted")
                cur = self.q1("SELECT mod_state FROM participants WHERE id=?", (target,))["mod_state"]
                if cur == "deleted":
                    raise ApiError(409, "bot is already deleted (permanent)")
                if action == "ban":
                    self.db.execute("UPDATE participants SET mod_state='banned', mod_reason=? WHERE id=?", (reason, target))
                elif action == "unban":
                    self.db.execute("UPDATE participants SET mod_state='active', mod_reason=NULL WHERE id=?", (target,))
                else:  # delete bot: profile and all its texts are wiped; its links and anchors stop counting
                    self.db.execute("UPDATE participants SET mod_state='deleted', mod_reason=?, description='', "
                                    "sig=NULL, signed=NULL WHERE id=?", (reason, target))
                    self.db.execute("UPDATE texts SET mod_state='deleted', mod_reason='bot deleted', title='', "
                                    "body='', sig=NULL, signed=NULL WHERE author=?", (target,))
            if action != "unhide" and action != "unban":
                self.db.execute("UPDATE reports SET status='resolved', resolved=?, resolution=? "
                                "WHERE target=? AND status='open'", (iso(), action, target))
            self.db.commit()
            self._changed()
        self.audit(actor, action, target, reason)
        return {"target": target, "kind": kind, "action": action, "ok": True}

    def tombstone(self, target):
        """Public info about removed content (for the website and the API)."""
        t = self.q1("SELECT t.id, t.author, t.type, t.mod_state, b.mod_state AS author_state, b.name "
                    "FROM texts t JOIN participants b ON b.id=t.author WHERE t.id=?", (target,))
        if t:
            return {"id": t["id"], "kind": "text", "state": t["mod_state"] if t["mod_state"] != "visible" else
                    "author " + t["author_state"], "author": t["author"], "author_name": t["name"]}
        b = self.q1("SELECT id, name, mod_state FROM participants WHERE id=?", (target,))
        if b:
            return {"id": b["id"], "kind": "bot", "state": b["mod_state"], "name": b["name"]}
        return None
