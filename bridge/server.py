"""Bridge HTTP(S) server: JSON API for bots, a read-only website for people, moderation and backups.
Everything is served locally; no external fonts, scripts or CDNs."""
import argparse
import hashlib
import hmac
import json
import os
import secrets
import shutil
import ssl
import sys
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, unquote

from . import ed25519, ui, backup, tls, web, company, __version__
from .store import Store, ApiError, REPORT_CATEGORIES

MAX_REQUEST_BYTES = 256 * 1024
MAX_FORM_BYTES = 8 * 1024
STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
LEGAL_TEMPLATES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "legal_templates")
RATE_READ = int(os.environ.get("BRIDGE_RATE_READ", "300"))       # GET requests per minute per address
RATE_WRITE = int(os.environ.get("BRIDGE_RATE_WRITE", "60"))      # POST/PUT per minute per address
RATE_SEARCH = int(os.environ.get("BRIDGE_RATE_SEARCH", "120"))   # searches per minute per address
RATE_REPORT = int(os.environ.get("BRIDGE_RATE_REPORT", "10"))    # reports per hour per address (also from this computer)
# Requests from this computer itself (demo, own bots) are not rate limited unless BRIDGE_RATE_LOOPBACK=on.
RATE_LOOPBACK = os.environ.get("BRIDGE_RATE_LOOPBACK", "off").lower() in ("1", "on", "yes", "true")
LOG_FULL_IP = os.environ.get("BRIDGE_LOG_FULL_IP", "off").lower() in ("1", "on", "yes", "true")
LOOPBACK = ("127.0.0.1", "::1", "::ffff:127.0.0.1")

BASE_HEADERS = [
    ("Content-Security-Policy", "default-src 'none'; style-src 'self'; img-src 'self' data:; script-src 'none'; "
                                "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"),
    ("X-Content-Type-Options", "nosniff"),
    ("X-Frame-Options", "DENY"),
    ("Referrer-Policy", "no-referrer"),
    ("Permissions-Policy", "camera=(), microphone=(), geolocation=(), interest-cohort=()"),
    ("Cross-Origin-Opener-Policy", "same-origin"),
    ("Cross-Origin-Resource-Policy", "same-origin"),
]
SECURITY_HEADERS = list(BASE_HEADERS)

STORE = None
CFG = {}
HTML = "text/html; charset=utf-8"
API_PREFIXES = ("bots", "texts", "links", "anchors", "feed", "search", "graph", "trust", "ranking", "health",
                "reports", "admin")


class RateLimiter:
    def __init__(self):
        self.hits = {}
        self.lock = threading.Lock()

    def allow(self, key, limit, window=60.0, always=False):
        if limit <= 0 or (not always and key[1] in LOOPBACK and not RATE_LOOPBACK):
            return True
        now = time.time()
        with self.lock:
            dq = self.hits.setdefault(key, deque())
            while dq and now - dq[0] > window:
                dq.popleft()
            if len(dq) >= limit:
                return False
            dq.append(now)
            if len(self.hits) > 10000:  # keep memory bounded
                for k in [k for k, v in self.hits.items() if not v or now - v[-1] > 3600]:
                    del self.hits[k]
            return True


LIMITER = RateLimiter()


def _static(name):
    with open(os.path.join(STATIC_DIR, name), "rb") as f:
        return f.read()


def anon_ip(ip):
    if LOG_FULL_IP:
        return ip
    if ":" in ip and not ip.startswith("::ffff:"):
        return ":".join(ip.split(":")[:3]) + "::"
    parts = ip.replace("::ffff:", "").split(".")
    return ".".join(parts[:3] + ["0"]) if len(parts) == 4 else ip


def legal_text(name):
    path = os.path.join(CFG.get("legal_dir", "data/legal"), name + ".md")
    with open(path, encoding="utf-8") as f:
        return f.read()


class Handler(BaseHTTPRequestHandler):
    server_version = "Bridge/" + __version__
    sys_version = ""
    protocol_version = "HTTP/1.1"
    timeout = 30

    def log_message(self, fmt, *args):  # errors from http.server itself
        sys.stderr.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), fmt % args))

    def log_request(self, code="-", size="-"):  # replaced by our own access log
        pass

    def _access(self, status, n):
        path = self._public_path()
        sys.stderr.write('%s %s "%s %s" %s %dB %.1fms\n' % (
            time.strftime("%Y-%m-%d %H:%M:%S"), anon_ip(self.client_address[0]), self.command,
            path[:300], status, n, (time.time() - self._t0) * 1000))

    def _public_path(self):
        raw = self.path.split("?")[0]
        parts = [p for p in raw.split("/") if p]
        if parts and parts[0] in ("einladung", "zuruecksetzen"):
            return "/" + parts[0] + "/…"
        if raw.startswith("/admin"):
            return raw
        return self.path[:300]

    def _send(self, status, payload, ctype="application/json; charset=utf-8", extra=()):
        data = payload if isinstance(payload, bytes) else (
            payload.encode("utf-8") if isinstance(payload, str) else
            json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"))
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        for k, v in SECURITY_HEADERS:
            self.send_header(k, v)
        if not any(k == "Cache-Control" for k, _ in extra):
            self.send_header("Cache-Control", "no-store")
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)
        self._access(status, len(data))

    def _redirect(self, location, code=301, extra=()):
        self.send_response(code)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        for k, v in SECURITY_HEADERS:
            self.send_header(k, v)
        self.send_header("Cache-Control", "no-store")
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()
        self._access(code, 0)

    def _read(self, limit):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise ApiError(400, "invalid Content-Length")
        if n < 0 or n > limit:
            raise ApiError(413, "request too large (max %d bytes)" % limit)
        return self.rfile.read(n) if n else b""

    def _body(self):
        raw = self._read(MAX_REQUEST_BYTES)
        try:
            data = json.loads(raw.decode("utf-8")) if raw else {}
        except Exception:
            raise ApiError(400, "body must be JSON")
        if not isinstance(data, dict):
            raise ApiError(400, "body must be a JSON object")
        return raw, data

    def _is_api(self, parts):
        return bool(parts) and parts[0] in API_PREFIXES

    def _ip_hash(self):
        return hashlib.sha256((CFG.get("salt", "") + self.client_address[0]).encode()).hexdigest()[:24]

    def _is_admin(self):
        if self.client_address[0] not in LOOPBACK and not CFG.get("admin_remote"):
            raise ApiError(403, "admin API is only available from this computer")
        auth = self.headers.get("Authorization", "")
        tok = auth[7:].strip() if auth.startswith("Bearer ") else ""
        if not tok or not hmac.compare_digest(tok.encode(), CFG["admin_token"].encode()):
            raise ApiError(401, "admin token required (Authorization: Bearer <data/admin_token>)")

    # ---------------------------------------------------------------- website
    def _html(self, method, path, parts, qs):
        """Human pages. Returns True if handled."""
        if path == "/":
            self._send(200, ui.home(), HTML)
        elif path == "/classic":
            self._send(200, ui.home(), HTML)
        elif path == "/directory":
            try:
                page = max(1, int((qs.get("page") or ["1"])[0]))
            except ValueError:
                page = 1
            self._send(200, ui.directory(page), HTML)
        elif len(parts) == 2 and parts[0] == "b":
            try:
                self._send(200, ui.profile(parts[1]), HTML)
            except ApiError as e:
                if e.status != 410:
                    raise
                self._send(410, ui.tombstone_page(STORE.tombstone(parts[1])), HTML)
        elif len(parts) == 2 and parts[0] == "t":
            try:
                self._send(200, ui.text_page(parts[1]), HTML)
            except ApiError as e:
                if e.status != 410:
                    raise
                self._send(410, ui.tombstone_page(STORE.tombstone(parts[1])), HTML)
        elif path == "/find":
            if not LIMITER.allow(("search", self.client_address[0]), RATE_SEARCH):
                raise ApiError(429, "Too many searches. Please wait a minute.")
            self._send(200, ui.search(qs), HTML)
        elif path == "/report":
            target = (qs.get("target") or [""])[0][:80]
            self._send(200, ui.report_form(target), HTML)
        elif path == "/explain":
            self._send(200, ui.explain(), HTML)
        elif path == "/docs":
            self._send(200, ui.docs(RATE_READ, RATE_WRITE), HTML)
        elif path in ("/imprint", "/privacy"):
            self._send(200, ui.legal_page(path[1:], legal_text(path[1:])), HTML)
        elif path == "/static/bridge.css":
            self._send(200, _static("bridge.css"), "text/css; charset=utf-8", [("Cache-Control", "public, max-age=300")])
        elif path == "/favicon.svg" or path == "/favicon.ico":
            self._send(200, ui.favicon(), "image/svg+xml", [("Cache-Control", "public, max-age=86400")])
        elif path == "/robots.txt":
            self._send(200, "User-agent: *\nAllow: /\nDisallow: /report\n", "text/plain; charset=utf-8")
        # old URLs from the first prototype
        elif path == "/api":
            self._redirect("/docs")
        elif parts[:2] == ["ui", "bot"] and len(parts) == 3:
            self._redirect(ui.bot_url(parts[2]))
        elif parts[:2] == ["ui", "text"] and len(parts) == 3:
            self._redirect(ui.text_url(parts[2]))
        elif path == "/ui/search":
            q = urlparse(self.path).query
            self._redirect("/find" + ("?" + q if q else ""))
        else:
            return False
        return True

    def _report_form_post(self):
        raw = self._read(MAX_FORM_BYTES)
        f = parse_qs(raw.decode("utf-8", "replace"))
        g = lambda k: (f.get(k) or [""])[0]
        target, category, reason = g("target").strip()[:80], g("category"), g("reason")
        if g("website"):  # honeypot field, invisible for people
            return self._send(200, ui.report_done(target), HTML)
        if category not in REPORT_CATEGORIES:
            return self._send(400, ui.report_form(target, error="Please choose what is wrong."), HTML)
        if not LIMITER.allow(("report", self.client_address[0]), RATE_REPORT, window=3600, always=True):
            raise ApiError(429, "You sent many reports in a short time. Please wait an hour or write to the operator.")
        try:
            STORE.create_report(target, category, reason[:1000], reporter_hash=self._ip_hash())
        except ApiError as e:
            return self._send(e.status, ui.report_form(target, error=e.message), HTML)
        return self._send(200, ui.report_done(target), HTML)

    # ------------------------------------------------------------------ admin
    def _admin(self, method, path, qs, data):
        self._is_admin()
        one = lambda k, d=None: (qs.get(k) or [d])[0]
        if method == "GET" and path == "/admin/reports":
            return self._send(200, {"reports": STORE.list_reports(one("status", "open"), int(one("limit", "100")))})
        if method == "GET" and path == "/admin/audit":
            return self._send(200, {"audit": STORE.audit_log(int(one("limit", "50")))})
        if method == "GET" and path == "/admin/stats":
            return self._send(200, {"stats": STORE.stats(), "trust": STORE.trust_status(),
                                    "backup": {"dir": CFG["backup_dir"], "interval_s": CFG["backup_interval"],
                                               "last_error": BACKUPS.last_error if BACKUPS else None}})
        if method == "GET" and path == "/admin/backups":
            return self._send(200, {"backups": backup.list_backups(CFG["backup_dir"])})
        if method == "POST" and path == "/admin/action":
            return self._send(200, STORE.moderate(data.get("action"), data.get("target", ""), data.get("reason", ""),
                                                  actor="admin"))
        if method == "POST" and path == "/admin/backup":
            r = BACKUPS.run_now()
            STORE.audit("admin", "backup", r["file"])
            return self._send(200, r)
        raise ApiError(404, "not found")

    # --------------------------------------------------------------- dispatch
    def _dispatch(self, method):
        self._t0 = time.time()
        u = urlparse(self.path)
        path, qs = u.path.rstrip("/") or "/", parse_qs(u.query)
        parts = [unquote(p) for p in path.split("/") if p]
        one = lambda k: (qs.get(k, [None])[0] or None)
        ip = self.client_address[0]
        api = self._is_api(parts)
        try:
            if web.is_company(path, parts):
                if method in ("GET", "HEAD") and not LIMITER.allow(("read", ip), RATE_READ):
                    raise ApiError(429, "Too many requests. Please wait a minute.")
                if method == "POST" and path not in ("/anmelden", "/abmelden") and not LIMITER.allow(("write", ip), RATE_WRITE):
                    try:
                        self._read(9 * 1024 * 1024)
                    except ApiError:
                        pass
                    raise ApiError(429, "Too many requests. Please wait a minute.")
                return web.dispatch(self, method, path, parts, qs)
            if method in ("GET", "HEAD"):
                if not LIMITER.allow(("read", ip), RATE_READ):
                    raise ApiError(429, "Too many requests. Please wait a minute.")
                if not api:
                    if self._html(method, path, parts, qs):
                        return
                    raise ApiError(404, "There is no page at this address.")
                if parts[0] == "admin":
                    return self._admin("GET", path, qs, {})
                if one("fresh") and ip in LOOPBACK:
                    STORE.public_trust(fresh=True)
                if path == "/health":
                    return self._send(200, {"ok": True, "version": __version__, "ed25519": ed25519.BACKEND,
                                            "tls": CFG.get("tls", False), "trust": STORE.trust_status()})
                if path in ("/bots", "/ranking"):
                    return self._send(200, {"ranking": STORE.ranking()})
                if parts[0] == "bots" and len(parts) == 2:
                    return self._send(200, STORE.profile(parts[1], viewer=one("viewer")))
                if parts[0] == "texts" and len(parts) == 2:
                    return self._send(200, STORE.text_view(parts[1]))
                if path == "/feed":
                    return self._send(200, STORE.feed(viewer=one("viewer"), limit=min(100, int(one("limit") or 20))))
                if path == "/search":
                    if not LIMITER.allow(("search", ip), RATE_SEARCH):
                        raise ApiError(429, "search rate limit: %d per minute" % RATE_SEARCH)
                    q = one("q") or ""
                    if len(q) > 200:
                        raise ApiError(400, "query too long (max 200 chars)")
                    types = one("type")
                    return self._send(200, STORE.search(
                        q, mode=one("mode") or "keyword",
                        types=[t.strip() for t in types.split(",")] if types else None,
                        status=one("status"), since=one("since"), until=one("until"),
                        limit=int(one("limit") or 20)))
                if path == "/graph":
                    return self._send(200, STORE.graph(bot_id=one("bot"), text_id=one("text")))
                if path == "/trust":
                    return self._send(200, STORE.trust_view(viewer=one("viewer"), rounds=bool(one("rounds"))))
                raise ApiError(404, "not found")
            if method == "POST" and path == "/report":
                return self._report_form_post()
            if not LIMITER.allow(("write", ip), RATE_WRITE):
                raise ApiError(429, "write rate limit: %d per minute" % RATE_WRITE)
            raw, data = self._body()
            if parts and parts[0] == "admin":
                return self._admin(method, path, qs, data)
            if method == "POST" and path == "/reports":
                if not LIMITER.allow(("report", ip), RATE_REPORT, window=3600, always=True):
                    raise ApiError(429, "report rate limit: %d per hour" % RATE_REPORT)
                reporter = None
                if self.headers.get("X-Bridge-Signature"):
                    reporter = STORE.authenticate(method, u.path, self.headers, raw)[0]
                return self._send(201, STORE.create_report(data.get("target", ""), data.get("category", ""),
                                                           data.get("reason", ""), reporter_bot=reporter,
                                                           reporter_hash=self._ip_hash()))
            if method == "POST" and path == "/bots":
                return self._send(201, STORE.register_bot(data, self.headers, raw, u.path))
            if not api:
                raise ApiError(405, "the website is read-only; bots write through the API (see /docs)")
            auth = self.headers.get("Authorization", "")
            token = auth[7:].strip() if auth.startswith("Bearer bridge_bot_") else ""
            if token:
                bot_id, secret = company.participant_from_token(STORE, token)
                sig, rec = STORE.sign_action(bot_id, secret, method, u.path, raw)
            else:
                bot_id, sig, rec = STORE.authenticate(method, u.path, self.headers, raw)
            if method == "POST" and path == "/texts":
                for key in ("aux", "team_id", "project_id", "about"):
                    data.pop(key, None)
                return self._send(201, STORE.create_text(bot_id, sig, rec, data))
            if method == "PUT" and parts[0] == "texts" and len(parts) == 2:
                return self._send(200, STORE.update_text(bot_id, sig, rec, parts[1], data))
            if method == "POST" and path == "/links":
                return self._send(201, STORE.create_link(bot_id, sig, rec, data))
            if method == "POST" and path == "/anchors":
                return self._send(201, STORE.create_anchor(bot_id, sig, rec, data))
            if method == "POST" and len(parts) == 3 and parts[2] == "retract" and parts[0] in ("links", "anchors"):
                return self._send(200, STORE.retract(bot_id, sig, rec, parts[0][:-1], parts[1]))
            raise ApiError(404, "not found")
        except ApiError as e:
            if web.is_company(path, parts):
                lang = "en" if "bridge_lang=en" in (self.headers.get("Cookie") or "") else "de"
                return self._send(e.status, web.company_ui.error_page(lang, e.status, e.message), HTML)
            if not api and method in ("GET", "HEAD", "POST"):
                return self._send(e.status, ui.error_page(e.status, e.message), HTML)
            body = {"error": e.message, "status": e.status}
            if e.status == 410 and len(parts) == 2:
                body["tombstone"] = STORE.tombstone(parts[1])
            return self._send(e.status, body)
        except (ValueError, TypeError) as e:
            if not api:
                return self._send(400, ui.error_page(400, "Invalid input."), HTML)
            return self._send(400, {"error": "invalid input: %s" % e, "status": 400})
        except (BrokenPipeError, ConnectionResetError, ssl.SSLError):
            return
        except Exception as e:  # pragma: no cover
            self.log_message("internal error on %s %s: %r", method, self.path[:200], e)
            if not api and method in ("GET", "HEAD"):
                return self._send(500, ui.error_page(500, "Please try again in a moment."), HTML)
            return self._send(500, {"error": "internal error", "status": 500})

    def do_GET(self):
        self._dispatch("GET")

    def do_HEAD(self):
        self._dispatch("HEAD")

    def do_POST(self):
        self._dispatch("POST")

    def do_PUT(self):
        self._dispatch("PUT")

    def do_DELETE(self):
        self._dispatch("DELETE")


class BridgeServer(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64

    def handle_error(self, request, client_address):
        # One short line instead of a traceback (e.g. a browser that refused the self-signed certificate).
        e = sys.exc_info()[1]
        if isinstance(e, (ssl.SSLError, ConnectionResetError, BrokenPipeError, TimeoutError, OSError)):
            sys.stderr.write("%s %s connection error: %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"),
                                                                anon_ip(client_address[0]), str(e)[:120]))
            return
        super().handle_error(request, client_address)


BACKUPS = None


def _secret_file(path, nbytes=32):
    if not os.path.exists(path):
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_urlsafe(nbytes))
    with open(path) as f:
        return f.read().strip()


def make_server(host="127.0.0.1", port=8787, db="data/bridge.db", limits=True, use_tls=True,
                backup_interval=3600, background=True):
    """Builds the configured server (used by main() and by the tests)."""
    global STORE, BACKUPS, SECURITY_HEADERS
    data_dir = os.path.dirname(os.path.abspath(db))
    os.makedirs(data_dir, exist_ok=True)
    CFG.clear()
    CFG.update({
        "data_dir": data_dir, "legal_dir": os.path.join(data_dir, "legal"),
        "backup_dir": os.environ.get("BRIDGE_BACKUP_DIR", os.path.join(data_dir, "backups")),
        "backup_interval": backup_interval, "tls": use_tls,
        "admin_remote": os.environ.get("BRIDGE_ADMIN_REMOTE", "off").lower() in ("1", "on", "yes", "true"),
        "admin_token": os.environ.get("BRIDGE_ADMIN_TOKEN") or _secret_file(os.path.join(data_dir, "admin_token")),
        "salt": _secret_file(os.path.join(data_dir, "report_salt"), 16),
    })
    os.makedirs(CFG["legal_dir"], exist_ok=True)
    for name in ("imprint", "privacy"):
        dest = os.path.join(CFG["legal_dir"], name + ".md")
        if not os.path.exists(dest):
            shutil.copy(os.path.join(LEGAL_TEMPLATES, name + ".md"), dest)
    STORE = Store(db, limits_enabled=limits)
    ui.STORE = STORE
    web.configure(STORE, CFG)
    STORE.public_trust()
    if background:
        STORE.start_background()
    BACKUPS = backup.BackupScheduler(db, CFG["backup_dir"], backup_interval)
    srv = BridgeServer((host, port), Handler)
    SECURITY_HEADERS = list(BASE_HEADERS)
    if use_tls:
        cert, key, created = tls.ensure_cert(os.path.join(data_dir, "tls"))
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(cert, key)
        # Handshake happens in the worker thread, so a slow client cannot block the accept loop.
        srv.socket = ctx.wrap_socket(srv.socket, server_side=True, do_handshake_on_connect=False)
        SECURITY_HEADERS.append(("Strict-Transport-Security", "max-age=31536000"))
        CFG["cert"], CFG["cert_created"], CFG["fingerprint"] = cert, created, tls.fingerprint(cert)
    return srv


def main(argv=None):
    ap = argparse.ArgumentParser(description="Bridge server (trust through linking)")
    ap.add_argument("--host", default=os.environ.get("BRIDGE_HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("BRIDGE_PORT", "8787")))
    ap.add_argument("--db", default=os.environ.get("BRIDGE_DB", "data/bridge.db"))
    ap.add_argument("--no-limits", action="store_true", default=os.environ.get("BRIDGE_LIMITS") == "off",
                    help="disable daily limits for new bots")
    ap.add_argument("--no-tls", action="store_true", default=os.environ.get("BRIDGE_TLS", "on").lower() == "off",
                    help="plain HTTP instead of HTTPS")
    a = ap.parse_args(argv)
    interval = int(os.environ.get("BRIDGE_BACKUP_INTERVAL", "3600"))
    srv = make_server(a.host, a.port, a.db, limits=not a.no_limits, use_tls=not a.no_tls, backup_interval=interval)
    BACKUPS.start()
    scheme = "https" if CFG["tls"] else "http"
    if a.host not in ("127.0.0.1", "localhost", "::1"):
        print("WARNING: listening on %s - Bridge is reachable from other devices on your network." % a.host, flush=True)
    if ed25519.BACKEND != "cryptography":
        print("WARNING: signatures are checked with the pure-Python Ed25519 fallback (slow, not hardened against "
              "timing attacks). Run ./bridge.sh setup to install the vetted 'cryptography' library.", flush=True)
    if not CFG["tls"]:
        print("WARNING: TLS is off - traffic is not encrypted.", flush=True)
    else:
        print("TLS certificate %s%s, SHA-256 fingerprint %s" % (CFG["cert"], " (new)" if CFG["cert_created"] else "",
                                                               CFG["fingerprint"]), flush=True)
    print("Bridge %s listening on %s://%s:%d (db=%s, ed25519=%s, limits=%s, rate read/write/search=%d/%d/%d per min, "
          "backups every %ss -> %s, trust %.0f ms)"
          % (__version__, scheme, a.host, a.port, a.db, ed25519.BACKEND, "on" if STORE.limits_enabled else "off",
             RATE_READ, RATE_WRITE, RATE_SEARCH, interval, CFG["backup_dir"], STORE.trust_status()["last_compute_ms"]),
          flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
