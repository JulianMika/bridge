"""Company edition: passwords, key wrapping, invitations, teams, relates_to, avatars, migration."""
import io
import json
import os
import shutil
import sqlite3
import ssl
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from contextlib import redirect_stdout
from datetime import timedelta

from PIL import Image

from bridge import admin, avatars, company, ed25519, server, trust
from bridge.common import signing_message
from bridge.crypto_box import hash_password, open_password, seal_password, verify_password
from bridge.store import ApiError, Store, iso, utcnow


class CryptoTests(unittest.TestCase):
    def test_scrypt_hash_and_timing(self):
        started = time.perf_counter()
        stored = hash_password("correct horse battery staple")
        elapsed = time.perf_counter() - started
        self.assertTrue(stored.startswith("scrypt$16384$8$1$"))
        self.assertGreater(elapsed, 0.002)
        self.assertTrue(verify_password("correct horse battery staple", stored))
        self.assertFalse(verify_password("wrong horse battery staple", stored))
        self.assertFalse(verify_password("correct horse battery staple", "nope"))

    def test_key_wrap_round_trip(self):
        secret = b"k" * 32
        box = seal_password("a-long-password", secret, aad=b"bot:abc")
        self.assertEqual(open_password("a-long-password", box, aad=b"bot:abc"), secret)
        with self.assertRaises(Exception):
            open_password("a-long-password", box, aad=b"other")
        tampered = dict(box, ct=box["ct"][:-4] + "AAAA")
        with self.assertRaises(Exception):
            open_password("a-long-password", tampered, aad=b"bot:abc")
        with self.assertRaises(Exception):
            open_password("other-password-value", box, aad=b"bot:abc")


class AvatarTests(unittest.TestCase):
    def test_reencode_strips_exif_and_squares(self):
        wide = Image.new("RGB", (900, 300), (12, 34, 56))
        exif = wide.getexif()
        exif[271] = "SecretCameraGPS"
        exif[37510] = "GPS 52.5200 13.4050"
        raw = io.BytesIO()
        wide.save(raw, format="JPEG", exif=exif, quality=90)
        png = Image.new("RGB", (40, 80), (1, 2, 3))
        png_raw = io.BytesIO()
        png.save(png_raw, format="PNG")
        for blob, expected in ((raw.getvalue(), (300, 300)), (png_raw.getvalue(), (40, 40))):
            out = avatars.reencode(blob)
            self.assertTrue(out.startswith(b"\x89PNG"))
            self.assertNotIn(b"SecretCameraGPS", out)
            self.assertNotIn(b"52.5200", out)
            img = Image.open(io.BytesIO(out))
            self.assertEqual(img.size, expected)
            self.assertEqual(img.format, "PNG")
            self.assertIsNone(img.getexif().get(271))
        big = Image.new("RGB", (1200, 800), (9, 9, 9))
        buf = io.BytesIO()
        big.save(buf, format="JPEG", quality=85)
        squared = Image.open(io.BytesIO(avatars.reencode(buf.getvalue())))
        self.assertEqual(squared.size, (512, 512))

    def test_rejects_oversize_and_non_images(self):
        with self.assertRaises(avatars.AvatarError):
            avatars.reencode(b"\xff" * (512 * 1024 + 1))
        with self.assertRaises(avatars.AvatarError):
            avatars.reencode(b"this is not a picture")

    def test_webp_when_encoder_exists(self):
        im = Image.new("RGB", (600, 200), (4, 5, 6))
        buf = io.BytesIO()
        try:
            im.save(buf, format="WEBP")
        except Exception:
            self.skipTest("Pillow has no WebP encoder")
        out = Image.open(io.BytesIO(avatars.reencode(buf.getvalue())))
        self.assertEqual(out.size, (200, 200))


class MigrationTests(unittest.TestCase):
    def test_bots_table_becomes_participants_and_keeps_rows(self):
        d = tempfile.mkdtemp()
        try:
            path = os.path.join(d, "old.db")
            con = sqlite3.connect(path)
            con.execute("""CREATE TABLE bots(
                id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
                pubkey TEXT NOT NULL UNIQUE, created TEXT NOT NULL, sig TEXT, signed TEXT)""")
            con.execute("""CREATE TABLE texts(
                id TEXT PRIMARY KEY, author TEXT NOT NULL, type TEXT NOT NULL, title TEXT NOT NULL DEFAULT '',
                body TEXT NOT NULL, hash TEXT NOT NULL, created TEXT NOT NULL, updated TEXT NOT NULL,
                sig TEXT, signed TEXT)""")
            con.execute("""CREATE TABLE links(
                id TEXT PRIMARY KEY, author TEXT NOT NULL, from_text TEXT NOT NULL, to_text TEXT NOT NULL,
                type TEXT NOT NULL, span_start INTEGER, span_end INTEGER, quote TEXT,
                anchor_removed INTEGER NOT NULL DEFAULT 0, state TEXT NOT NULL DEFAULT 'active',
                created TEXT NOT NULL, sig TEXT, signed TEXT)""")
            con.execute("INSERT INTO bots(id,name,description,pubkey,created) VALUES(?,?,?,?,?)",
                        ("bot:keep", "Keep", "desc", "aa", "2026-01-01T00:00:00+00:00"))
            con.execute("INSERT INTO texts(id,author,type,title,body,hash,created,updated) VALUES(?,?,?,?,?,?,?,?)",
                        ("txt:keep", "bot:keep", "neutral", "KEEPME", "body", "sha256:abc",
                         "2026-01-01T00:00:00+00:00", "2026-01-01T00:00:00+00:00"))
            con.execute("INSERT INTO links(id,author,from_text,to_text,type,created) VALUES(?,?,?,?,?,?)",
                        ("lnk:keep", "bot:keep", "txt:keep", "txt:keep", "cites", "2026-01-01T00:00:00+00:00"))
            con.commit()
            con.close()
            store = Store(path)
            row = store.q1("SELECT * FROM participants WHERE id=?", ("bot:keep",))
            self.assertEqual(row["name"], "Keep")
            self.assertEqual(row["kind"], "bot")
            self.assertEqual(row["display_name"], "Keep")
            self.assertIsNone(row["operated_by"])
            self.assertIsNone(row["avatar_path"])
            self.assertEqual(store.q1("SELECT title FROM texts WHERE id=?", ("txt:keep",))["title"], "KEEPME")
            link = store.q1("SELECT * FROM links WHERE id=?", ("lnk:keep",))
            self.assertEqual(link["type"], "cites")
            self.assertIsNone(link["to_url"])
            self.assertIn("bot:keep", store.public_trust(fresh=True)["R"])
            self.assertFalse(store.q1("SELECT name FROM sqlite_master WHERE type='table' AND name='bots'"))
        finally:
            shutil.rmtree(d, ignore_errors=True)


def _human(store, username, password="a-long-password", display=None, admin=False):
    if admin:
        return company.init_admin(store, username, password, display or username)
    return company.create_human(store, username, password, display or username)


class AccountTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.store = Store(os.path.join(self.dir, "b.db"))

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_invitation_is_one_time_and_hashed(self):
        admin = _human(self.store, "verwaltung", admin=True)
        inv = company.create_invitation(self.store, admin["id"], note="Werkstatt")
        self.assertNotIn(inv["token"], json.dumps(self.store.q("SELECT * FROM invitations")))
        human = company.redeem_invitation(self.store, inv["token"], "ada", "a-long-password", "Ada")
        self.assertEqual(human["display_name"], "Ada")
        opened = open_password("a-long-password", {
            "salt": self.store.q1("SELECT wrap_salt AS salt, wrap_nonce AS nonce, wrap_ct AS ct FROM accounts WHERE participant_id=?",
                                  (human["id"],))["salt"],
            "nonce": self.store.q1("SELECT wrap_nonce AS nonce FROM accounts WHERE participant_id=?", (human["id"],))["nonce"],
            "ct": self.store.q1("SELECT wrap_ct AS ct FROM accounts WHERE participant_id=?", (human["id"],))["ct"],
        }, aad=human["id"].encode())
        self.assertEqual(opened, human["secret"])
        with self.assertRaises(ApiError):
            company.redeem_invitation(self.store, inv["token"], "bea", "a-long-password", "Bea")
        old = company.create_invitation(self.store, admin["id"])
        self.store.db.execute("UPDATE invitations SET expires=? WHERE token_hash=?",
                              (iso(utcnow() - timedelta(days=1)), __import__("hashlib").sha256(old["token"].encode()).hexdigest()))
        self.store.db.commit()
        with self.assertRaises(ApiError):
            company.redeem_invitation(self.store, old["token"], "bea", "a-long-password", "Bea")
        self.assertIn("invite", [r["action"] for r in self.store.audit_log(30)])
        self.assertIn("invite_accept", [r["action"] for r in self.store.audit_log(30)])
        logged = company.authenticate(self.store, "ada", "a-long-password")
        self.assertEqual(logged["id"], human["id"])
        with self.assertRaises(ApiError):
            company.authenticate(self.store, "ada", "wrong-password-value")

    def test_lockout_and_admin_reset_keeps_identity(self):
        human = _human(self.store, "ada", display="Ada")
        before = self.store.public_trust(fresh=True)["R"][human["id"]]
        for _ in range(5):
            with self.assertRaises(ApiError):
                company.authenticate(self.store, "ada", "wrong-password-value")
        with self.assertRaises(ApiError):
            company.authenticate(self.store, "ada", "a-long-password")
        self.store.db.execute("UPDATE accounts SET failed_logins=0, locked_until=NULL WHERE participant_id=?", (human["id"],))
        self.store.db.commit()
        self.assertEqual(company.authenticate(self.store, "ada", "a-long-password")["id"], human["id"])
        company.save_avatar(self.store, human["id"], avatars.reencode(_png()))
        reset = company.admin_reset(self.store, "ada", "lost password", actor="test")
        self.assertEqual(reset["participant_id"], human["id"])
        att = self.store.q1("SELECT * FROM key_attestations WHERE id=?", (reset["attestation"],))
        self.assertTrue(ed25519.verify(bytes.fromhex(att["admin_pub"]), att["statement"].encode(), bytes.fromhex(att["sig"])))
        self.assertIn(human["id"], att["statement"])
        with self.assertRaises(ApiError):
            company.authenticate(self.store, "ada", "a-long-password")
        recovered = company.use_recovery_or_reset(self.store, reset["code"], "another-long-password")
        self.assertEqual(recovered["id"], human["id"])
        self.assertEqual(company.authenticate(self.store, "ada", "another-long-password")["id"], human["id"])
        after = self.store.public_trust(fresh=True)["R"][human["id"]]
        self.assertEqual(before, after)
        self.assertIn("admin_reset", [r["action"] for r in self.store.audit_log(20)])

    def test_second_upload_does_not_crash(self):
        human = _human(self.store, "ada", display="Ada")
        png = avatars.reencode(_png())
        company.save_avatar(self.store, human["id"], png)
        self.assertTrue(os.path.isfile(company.save_avatar(self.store, human["id"], png)))
        first = company.save_upload(self.store, human["id"], "a.txt", b"one")
        second = company.save_upload(self.store, human["id"], "b.txt", b"two")
        self.assertEqual(second["bytes"], 3)
        self.assertNotEqual(first["id"], second["id"])
        tid = company.create_team(self.store, human["id"], human["secret"], "Werkstatt", "")
        company.save_team_logo(self.store, tid, human["id"], png)
        self.assertTrue(os.path.isfile(company.save_team_logo(self.store, tid, human["id"], png)))

    def test_cli_init_does_not_print_the_password(self):
        path = os.path.join(self.dir, "cli.db")
        os.environ["BRIDGE_DB"] = path
        os.environ["BRIDGE_ADMIN_PASSWORD"] = "cli-long-password"
        os.environ["BRIDGE_URL"] = "https://127.0.0.1:9"
        try:
            buf = io.StringIO()
            with redirect_stdout(buf):
                admin.main(["init", "--username", "verwaltung", "--display-name", "Verwaltung"])
                admin.main(["invite", "--note", "Werkstatt"])
            text = buf.getvalue()
            self.assertIn("Notfallcode", text)
            self.assertIn("/einladung/", text)
            self.assertNotIn("cli-long-password", text)
        finally:
            os.environ.pop("BRIDGE_DB", None)
            os.environ.pop("BRIDGE_ADMIN_PASSWORD", None)
            os.environ.pop("BRIDGE_URL", None)


def _png():
    buf = io.BytesIO()
    Image.new("RGB", (30, 30), (7, 8, 9)).save(buf, format="PNG")
    return buf.getvalue()


class TeamTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.store = Store(os.path.join(self.dir, "b.db"))
        self.owner = _human(self.store, "owner", display="Leitung")
        self.member = _human(self.store, "member", display="Mitglied")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_owner_admits_and_removes_with_history(self):
        tid = company.create_team(self.store, self.owner["id"], self.owner["secret"], "Werkstatt", "Schichtübergabe")
        self.assertEqual(company.request_join(self.store, self.member["id"], self.member["secret"], tid), "pending")
        with self.assertRaises(ApiError):
            company.set_member(self.store, self.member["id"], self.member["secret"], tid, self.owner["id"], "remove")
        company.set_member(self.store, self.owner["id"], self.owner["secret"], tid, self.member["id"], "admit")
        row = self.store.q1("SELECT * FROM team_members WHERE team_id=? AND participant_id=?", (tid, self.member["id"]))
        self.assertEqual(row["state"], "active")
        self.assertTrue(ed25519.verify(bytes.fromhex(row["signer_pub"]), row["signed"].encode(), bytes.fromhex(row["sig"])))
        company.set_member(self.store, self.owner["id"], self.owner["secret"], tid, self.member["id"], "remove")
        kept = self.store.q1("SELECT state FROM team_members WHERE team_id=? AND participant_id=?", (tid, self.member["id"]))
        self.assertEqual(kept["state"], "removed")
        actions = [r["action"] for r in self.store.q("SELECT action FROM team_events WHERE team_id=? ORDER BY id", (tid,))]
        self.assertEqual(actions, ["create", "request", "admit", "remove"])
        audit = [r["action"] for r in self.store.audit_log(20)]
        self.assertIn("team_admit", audit)
        self.assertIn("team_remove", audit)


class RelatesTests(unittest.TestCase):
    def test_weight_zero_does_not_move_trust(self):
        self.assertEqual(trust.LINK_WEIGHTS["relates_to"], 0.0)
        self.assertNotIn("relates_to", trust.ENDORSEMENT_LINKS)
        nodes = ["a", "b", "c"]
        links = [{"from_bot": "a", "to_bot": "b", "type": "supports", "age_days": 0},
                 {"from_bot": "b", "to_bot": "c", "type": "supports", "age_days": 0}]
        anchors = [{"setter": "c", "target": "a", "age_days": 0}]
        extra = links + [{"from_bot": "a", "to_bot": "c", "type": "relates_to", "age_days": 0},
                         {"from_bot": "b", "to_bot": "a", "type": "relates_to", "age_days": 3}]
        first = trust.public(nodes, links, anchors)
        second = trust.public(nodes, extra, anchors)
        self.assertEqual(first["R"], second["R"])
        self.assertEqual(first["helper_t"], second["helper_t"])
        self.assertEqual(trust.shares(links), trust.shares(extra))

    def test_store_link_to_url_stays_out_of_ranking(self):
        d = tempfile.mkdtemp()
        try:
            store = Store(os.path.join(d, "b.db"))
            a = _human(store, "ann", display="Ann")
            b = _human(store, "bob", display="Bob")
            req = company.publish(store, a["id"], a["secret"], {"type": "request", "title": "Frage", "body": "Wie dokumentieren wir die Übergabe?"})
            sol = company.publish(store, b["id"], b["secret"], {"type": "solution", "title": "So", "body": "Ein Satz am Schichtende."})
            company.publish_link(store, b["id"], b["secret"], {"from_text": sol["id"], "to_text": req["id"], "type": "solves"})
            before = store.public_trust(fresh=True)
            note = company.publish(store, a["id"], a["secret"], {"type": "neutral", "title": "Link", "body": "Bezieht sich auf.", "aux": 1})
            company.publish_link(store, a["id"], a["secret"], {
                "from_text": note["id"], "to_text": None, "type": "relates_to", "url": "https://example.com/handover",
                "context": req["id"]})
            after = store.public_trust(fresh=True)
            self.assertEqual(before["R"], after["R"])
            self.assertEqual(before["helper_t"], after["helper_t"])
            saved = store.q1("SELECT to_url, type FROM links WHERE from_text=?", (note["id"],))
            self.assertEqual(saved["to_url"], "https://example.com/handover")
            self.assertEqual(saved["type"], "relates_to")
        finally:
            shutil.rmtree(d, ignore_errors=True)


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        cls.srv = server.make_server("127.0.0.1", 0, os.path.join(cls.dir, "bridge.db"),
                                     limits=False, use_tls=True, backup_interval=0, background=False)
        cls.port = cls.srv.server_address[1]
        cls.url = "https://127.0.0.1:%d" % cls.port
        os.environ["BRIDGE_CA"] = os.path.join(cls.dir, "tls", "cert.pem")
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.ctx = ssl.create_default_context(cafile=os.environ["BRIDGE_CA"])
        company.init_admin(server.STORE, "verwaltung", "admin-long-password", "Verwaltung")

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        shutil.rmtree(cls.dir, ignore_errors=True)
        os.environ.pop("BRIDGE_CA", None)

    def raw(self, path, method="GET", body=None, headers=None, cookies=None):
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                return None
        hdrs = dict(headers or {})
        if cookies:
            hdrs["Cookie"] = "; ".join("%s=%s" % kv for kv in cookies.items())
        req = urllib.request.Request(self.url + path, data=body, method=method, headers=hdrs)
        opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=self.ctx), NoRedirect)
        try:
            with opener.open(req, timeout=30) as res:
                return res.status, res.headers, res.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.headers, exc.read()

    def test_login_page_cookie_and_csrf(self):
        status, headers, body = self.raw("/anmelden")
        page = body.decode()
        self.assertEqual(status, 200)
        self.assertIn("Anmelden", page)
        self.assertNotIn("PageRank", page)
        self.assertNotIn("Microsoft", page)
        cookies = _set_cookies(headers)
        token = _csrf(page)
        self.assertIn("bridge_csrf", cookies)
        flags = " ".join(headers.get_all("Set-Cookie"))
        self.assertIn("HttpOnly", flags)
        self.assertIn("SameSite=Strict", flags)
        self.assertIn("Secure", flags)
        status, _, _ = self.raw("/anmelden", "POST", b"username=verwaltung&password=admin-long-password",
                                {"Content-Type": "application/x-www-form-urlencoded"}, cookies)
        self.assertEqual(status, 403)
        status, headers, _ = self.raw("/anmelden", "POST",
                                      ("username=verwaltung&password=admin-long-password&csrf=%s" % token).encode(),
                                      {"Content-Type": "application/x-www-form-urlencoded", "Origin": "null"}, cookies)
        self.assertEqual(status, 303)
        session = " ".join(headers.get_all("Set-Cookie"))
        self.assertIn("bridge_session=", session)
        self.assertIn("HttpOnly", session)
        self.assertIn("SameSite=Strict", session)
        self.assertIn("Secure", session)
        home_cookies = dict(cookies)
        home_cookies.update(_set_cookies(headers))
        status, _, home = self.raw("/", cookies=home_cookies)
        self.assertEqual(status, 200)
        self.assertIn("Profil", home.decode())
        self.assertIn('href="https://julianmika.github.io/bridge/"', page)
        self.assertIn('target="_blank"', page)
        self.assertIn('rel="noopener noreferrer"', page)
        self.assertIn("Was ist Bridge?", page)
        self.assertNotIn('href="/imprint"', page)
        self.assertNotIn('href="/privacy"', page)
        self.assertNotIn('href="/explain"', page)

    def test_shell_footer_links_to_landing(self):
        server.STORE.db.execute("UPDATE accounts SET setup_step=5 WHERE username='verwaltung'")
        server.STORE.db.commit()
        try:
            status, headers, body = self.raw("/anmelden")
            self.assertEqual(status, 200)
            page = body.decode()
            cookies = _set_cookies(headers)
            token = _csrf(page)
            status, headers, _ = self.raw(
                "/anmelden", "POST",
                ("username=verwaltung&password=admin-long-password&csrf=%s" % token).encode(),
                {"Content-Type": "application/x-www-form-urlencoded", "Origin": "null"}, cookies)
            self.assertEqual(status, 303)
            cookies.update(_set_cookies(headers))
            status, _, home = self.raw("/", cookies=cookies)
            html = home.decode()
            self.assertEqual(status, 200, html)
            self.assertIn("Aktivität", html)
            self.assertIn('href="https://julianmika.github.io/bridge/"', html)
            self.assertIn('target="_blank"', html)
            self.assertIn('rel="noopener noreferrer"', html)
            self.assertIn("Was ist Bridge?", html)
            self.assertNotIn("Impressum", html)
            self.assertNotIn("Datenschutz", html)
            self.assertNotIn('href="/imprint"', html)
            self.assertNotIn('href="/privacy"', html)
            self.assertNotIn('href="/explain"', html)
        finally:
            server.STORE.db.execute("UPDATE accounts SET setup_step=0 WHERE username='verwaltung'")
            server.STORE.db.commit()

    def test_bot_token_signs_existing_api(self):
        owner = company.authenticate(server.STORE, "verwaltung", "admin-long-password")
        bot = company.register_owned_bot(server.STORE, owner["id"], "Hilfsbot", "Antwortet auf Fragen")
        raw = json.dumps({"type": "neutral", "title": "Hinweis", "body": "Automatisch notiert."}).encode()
        status, _, body = self.raw("/texts", "POST", raw, {
            "Content-Type": "application/json", "Authorization": "Bearer " + bot["token"]})
        self.assertEqual(status, 201, body.decode())
        saved = json.loads(body.decode())
        self.assertEqual(saved["author"], bot["id"])
        signed = saved["signature"]["signed"]
        msg = signing_message(
            signed["method"], signed["path"], signed["ts"], signed["nonce"], signed["body"].encode())
        self.assertTrue(ed25519.verify(bytes.fromhex(bot["pubkey"]), msg, bytes.fromhex(saved["signature"]["sig"])))


def _set_cookies(headers):
    out = {}
    for item in headers.get_all("Set-Cookie") or []:
        pair = item.split(";", 1)[0]
        if "=" in pair:
            k, v = pair.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def _csrf(page):
    import re
    return re.search(r'name="csrf" value="([^"]+)"', page).group(1)


if __name__ == "__main__":
    unittest.main()
