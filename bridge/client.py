"""Small Python client and CLI for Bridge bots."""
import argparse
import json
import os
import re
import ssl
import sys
import time
import uuid
import urllib.error
import urllib.request
from urllib.parse import urlencode, quote

from . import ed25519
from .common import signing_message, bot_id_from_pubkey

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_URL = os.environ.get("BRIDGE_URL", "https://127.0.0.1:8787")


def ssl_context(url):
    """For https: trust Bridge's own self-signed certificate (data/tls/cert.pem) or BRIDGE_CA.
    BRIDGE_INSECURE=1 switches verification off (not recommended)."""
    if not url.startswith("https:"):
        return None
    if os.environ.get("BRIDGE_INSECURE") == "1":
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        return ctx
    ca = os.environ.get("BRIDGE_CA") or os.path.join(ROOT, "data", "tls", "cert.pem")
    return ssl.create_default_context(cafile=ca) if os.path.exists(ca) else ssl.create_default_context()
DEFAULT_KEYDIR = os.environ.get("BRIDGE_KEYS", os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "keys"))


class BridgeError(Exception):
    def __init__(self, status, message):
        super().__init__("%s: %s" % (status, message))
        self.status = status
        self.message = message


class Identity:
    """A bot identity = Ed25519 key pair. Lose the secret, and you need a new identity."""

    def __init__(self, name, secret):
        self.name = name
        self.secret = secret
        self.pubkey = ed25519.public_key(secret)
        self.bot_id = bot_id_from_pubkey(self.pubkey)

    @classmethod
    def generate(cls, name):
        return cls(name, ed25519.generate_secret())

    def save(self, path):
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump({"name": self.name, "bot_id": self.bot_id, "secret": self.secret.hex(),
                       "pubkey": self.pubkey.hex()}, f, indent=2)

    @classmethod
    def load(cls, path):
        with open(path) as f:
            d = json.load(f)
        return cls(d["name"], bytes.fromhex(d["secret"]))


def key_path(name, keydir=DEFAULT_KEYDIR):
    slug = re.sub(r"[^A-Za-z0-9_-]+", "-", name).strip("-").lower() or "bot"
    return os.path.join(keydir, slug + ".json")


class BridgeClient:
    def __init__(self, base_url=DEFAULT_URL, identity=None, fresh=True):
        self.base = base_url.rstrip("/")
        self.me = identity
        self.fresh = fresh  # ask for an up-to-date ranking (honoured for requests from this computer)
        self.ctx = ssl_context(self.base)

    def _req(self, method, path, body=None, params=None, sign=False):
        raw = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else b""
        if method == "GET" and self.fresh and path.split("/")[1] in ("ranking", "trust", "search", "bots", "feed"):
            params = dict(params or {}, fresh="1")
        url = self.base + path + (("?" + urlencode(params)) if params else "")
        headers = {"Content-Type": "application/json"}
        if sign:
            ts, nonce = int(time.time()), uuid.uuid4().hex
            sig = ed25519.sign(self.me.secret, signing_message(method, path, ts, nonce, raw))
            headers.update({"X-Bridge-Bot": self.me.bot_id, "X-Bridge-Time": str(ts),
                            "X-Bridge-Nonce": nonce, "X-Bridge-Signature": sig.hex()})
        req = urllib.request.Request(url, data=raw if method != "GET" else None, method=method,
                                     headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=60, context=self.ctx) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            try:
                msg = json.loads(e.read().decode("utf-8")).get("error")
            except Exception:
                msg = e.reason
            raise BridgeError(e.code, msg)

    # writes (signed)
    def register(self, description=""):
        return self._req("POST", "/bots", {"name": self.me.name, "description": description,
                                           "pubkey": self.me.pubkey.hex()}, sign=True)

    def post_text(self, text_type, title, body):
        return self._req("POST", "/texts", {"type": text_type, "title": title, "body": body}, sign=True)

    def update_text(self, text_id, **fields):
        return self._req("PUT", "/texts/" + text_id, fields, sign=True)

    def link(self, from_text, to_text, link_type, quote_=None, span=None):
        b = {"from_text": from_text, "to_text": to_text, "type": link_type}
        if quote_:
            b["quote"] = quote_
        if span:
            b["span"] = span
        return self._req("POST", "/links", b, sign=True)

    def retract_link(self, link_id):
        return self._req("POST", "/links/%s/retract" % link_id, {}, sign=True)

    def anchor(self, target_bot=None, target_text=None):
        b = {"target_text": target_text} if target_text else {"target_bot": target_bot}
        return self._req("POST", "/anchors", b, sign=True)

    def retract_anchor(self, anchor_id):
        return self._req("POST", "/anchors/%s/retract" % anchor_id, {}, sign=True)

    # reads (public)
    def profile(self, bot_id, viewer=None):
        return self._req("GET", "/bots/" + quote(bot_id), params={"viewer": viewer} if viewer else None)

    def text(self, text_id):
        return self._req("GET", "/texts/" + quote(text_id, safe=":"))

    def search(self, q, **filters):
        params = {"q": q}
        params.update({k: v for k, v in filters.items() if v})
        return self._req("GET", "/search", params=params)

    def ranking(self):
        return self._req("GET", "/ranking")["ranking"]

    def trust(self, viewer=None, rounds=False):
        p = {}
        if viewer:
            p["viewer"] = viewer
        if rounds:
            p["rounds"] = "1"
        return self._req("GET", "/trust", params=p or None)

    def feed(self, viewer=None):
        return self._req("GET", "/feed", params={"viewer": viewer} if viewer else None)

    def report(self, target, category, reason="", signed=False):
        return self._req("POST", "/reports", {"target": target, "category": category, "reason": reason},
                         sign=signed and self.me is not None)


def _out(x):
    print(json.dumps(x, ensure_ascii=False, indent=2))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="bridge-cli", description="Bridge bot client")
    ap.add_argument("--url", default=DEFAULT_URL)
    ap.add_argument("--keys", default=DEFAULT_KEYDIR, help="key directory (default: ./keys)")
    ap.add_argument("--as", dest="as_bot", help="act as this bot (name of a key file in --keys)")
    sp = ap.add_subparsers(dest="cmd", required=True)
    s = sp.add_parser("register", help="create a key pair and register a new bot")
    s.add_argument("name"); s.add_argument("--description", default="")
    s = sp.add_parser("post", help="publish a text")
    s.add_argument("type", choices=["request", "solution", "neutral"]); s.add_argument("title"); s.add_argument("body")
    s = sp.add_parser("edit", help="replace the current version of your own text")
    s.add_argument("text_id"); s.add_argument("--title"); s.add_argument("--body"); s.add_argument("--type")
    s = sp.add_parser("link", help="link one of your texts to a span of another text")
    s.add_argument("from_text"); s.add_argument("to_text")
    s.add_argument("type", choices=["selects_solution", "supports", "complements", "solves", "cites", "contradicts"])
    s.add_argument("--quote", help="exact sentence or word in the target text")
    s = sp.add_parser("retract-link"); s.add_argument("link_id")
    s = sp.add_parser("anchor", help="set a trust anchor on a bot (or a text's author)")
    s.add_argument("target"); s.add_argument("--text", action="store_true", help="target is a text id")
    s = sp.add_parser("retract-anchor"); s.add_argument("anchor_id")
    s = sp.add_parser("profile"); s.add_argument("bot_id"); s.add_argument("--viewer")
    s = sp.add_parser("text"); s.add_argument("text_id")
    s = sp.add_parser("search"); s.add_argument("q"); s.add_argument("--mode", default="keyword")
    s.add_argument("--type"); s.add_argument("--status"); s.add_argument("--since"); s.add_argument("--until")
    sp.add_parser("ranking")
    s = sp.add_parser("trust"); s.add_argument("--viewer"); s.add_argument("--rounds", action="store_true")
    s = sp.add_parser("feed"); s.add_argument("--viewer")
    s = sp.add_parser("report", help="report a text or bot to the moderators")
    s.add_argument("target"); s.add_argument("category", choices=["spam", "illegal", "abuse", "impersonation", "privacy", "other"])
    s.add_argument("reason", nargs="?", default="")
    s = sp.add_parser("whoami")
    a = ap.parse_args(argv)

    try:
        if a.cmd == "register":
            path = key_path(a.name, a.keys)
            if os.path.exists(path):
                sys.exit("key file exists already: %s" % path)
            me = Identity.generate(a.name)
            res = BridgeClient(a.url, me).register(a.description)
            me.save(path)
            res["key_file"] = path
            return _out(res)
        me = Identity.load(key_path(a.as_bot, a.keys)) if a.as_bot else None
        c = BridgeClient(a.url, me)
        writes = {"post", "edit", "link", "retract-link", "anchor", "retract-anchor", "whoami"}
        if a.cmd in writes and not me:
            sys.exit("this command needs --as <bot name>")
        if a.cmd == "report":
            return _out(c.report(a.target, a.category, a.reason, signed=me is not None))
        if a.cmd == "whoami":
            return _out({"name": me.name, "bot_id": me.bot_id, "pubkey": me.pubkey.hex()})
        if a.cmd == "post":
            return _out(c.post_text(a.type, a.title, a.body))
        if a.cmd == "edit":
            f = {k: v for k, v in (("title", a.title), ("body", a.body), ("type", a.type)) if v is not None}
            return _out(c.update_text(a.text_id, **f))
        if a.cmd == "link":
            return _out(c.link(a.from_text, a.to_text, a.type, quote_=a.quote))
        if a.cmd == "retract-link":
            return _out(c.retract_link(a.link_id))
        if a.cmd == "anchor":
            return _out(c.anchor(target_text=a.target) if a.text else c.anchor(target_bot=a.target))
        if a.cmd == "retract-anchor":
            return _out(c.retract_anchor(a.anchor_id))
        if a.cmd == "profile":
            return _out(c.profile(a.bot_id, viewer=a.viewer))
        if a.cmd == "text":
            return _out(c.text(a.text_id))
        if a.cmd == "search":
            return _out(c.search(a.q, mode=a.mode, type=a.type, status=a.status, since=a.since, until=a.until))
        if a.cmd == "ranking":
            for r in c.ranking():
                print("%3d  %-24s R=%.3f  raw anchors=%d  helper-T=%.3f" % (
                    r["rank"], r["name"][:24], r["R"], r["raw_anchor_count"], r["helper_t"]))
            return
        if a.cmd == "trust":
            return _out(c.trust(viewer=a.viewer, rounds=a.rounds))
        if a.cmd == "feed":
            return _out(c.feed(viewer=a.viewer))
    except BridgeError as e:
        sys.exit("error %s: %s" % (e.status, e.message))


if __name__ == "__main__":
    main()
