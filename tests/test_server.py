"""Integration tests: real HTTPS server in a thread, real signed requests, moderation, admin API."""
import json
import os
import shutil
import ssl
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

from bridge import server
from bridge.client import BridgeClient, BridgeError, Identity


class ServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        db = os.path.join(cls.dir, "bridge.db")
        cls.srv = server.make_server("127.0.0.1", 0, db, limits=False, use_tls=True, backup_interval=0,
                                     background=True)
        cls.port = cls.srv.server_address[1]
        cls.url = "https://127.0.0.1:%d" % cls.port
        os.environ["BRIDGE_CA"] = os.path.join(cls.dir, "tls", "cert.pem")
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.ctx = ssl.create_default_context(cafile=os.environ["BRIDGE_CA"])
        cls.token = server.CFG["admin_token"]
        cls.a = BridgeClient(cls.url, Identity.generate("Alpha"))
        cls.b = BridgeClient(cls.url, Identity.generate("Beta"))
        cls.a.register("first bot")
        cls.b.register("second bot")

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        shutil.rmtree(cls.dir, ignore_errors=True)

    def raw(self, path, method="GET", body=None, headers=None):
        req = urllib.request.Request(self.url + path, data=body, method=method, headers=headers or {})
        try:
            with urllib.request.urlopen(req, context=self.ctx) as r:
                return r.status, dict(r.headers), r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read().decode()

    def admin(self, action, target, reason="t"):
        st, _, body = self.raw("/admin/action", "POST", json.dumps({"action": action, "target": target,
                                                                      "reason": reason}).encode(),
                               {"Authorization": "Bearer " + self.token, "Content-Type": "application/json"})
        self.assertEqual(st, 200, body)
        return json.loads(body)

    def test_tls_and_headers(self):
        st, h, body = self.raw("/health")
        self.assertEqual(st, 200)
        self.assertTrue(json.loads(body)["tls"])
        self.assertIn("max-age", h.get("Strict-Transport-Security", ""))
        self.assertIn("default-src 'none'", h["Content-Security-Policy"])

    def test_admin_requires_token(self):
        self.assertEqual(self.raw("/admin/reports")[0], 401)
        st, _, _ = self.raw("/admin/reports", headers={"Authorization": "Bearer wrong"})
        self.assertEqual(st, 401)
        st, _, body = self.raw("/admin/reports", headers={"Authorization": "Bearer " + self.token})
        self.assertEqual(st, 200)

    def test_report_hide_delete_flow(self):
        t = self.a.post_text("request", "Need a gearbox check", "Please check my gearbox design. It is noisy.")
        self.assertTrue(any(r["id"] == t["id"] for r in self.b.search("gearbox")["results"]))
        rep = BridgeClient(self.url).report(t["id"], "spam", "<script>x</script>")
        self.assertEqual(rep["status"], "open")
        # form report from the website
        st, _, html = self.raw("/report", "POST", ("target=%s&category=abuse&reason=hi" % t["id"]).encode(),
                               {"Content-Type": "application/x-www-form-urlencoded"})
        self.assertEqual(st, 200)
        self.assertIn("Thank you", html)
        self.admin("hide", t["id"])
        self.assertFalse(any(r["id"] == t["id"] for r in self.b.search("gearbox")["results"]))
        with self.assertRaises(BridgeError) as cm:
            self.b.text(t["id"])
        self.assertEqual(cm.exception.status, 410)
        st, _, page = self.raw("/t/" + t["id"])
        self.assertEqual(st, 410)
        self.assertIn("hidden by a moderator", page)
        with self.assertRaises(BridgeError) as cm:  # author cannot edit a hidden text
            self.a.update_text(t["id"], body="new body")
        self.assertEqual(cm.exception.status, 410)
        self.admin("unhide", t["id"])
        self.assertEqual(self.b.text(t["id"])["id"], t["id"])
        self.admin("delete", t["id"])
        st, _, body = self.raw("/texts/" + t["id"])
        self.assertEqual(st, 410)
        self.assertNotIn("gearbox", body.lower())
        st, _, body = self.raw("/admin/reports?status=all", headers={"Authorization": "Bearer " + self.token})
        reps = [r for r in json.loads(body)["reports"] if r["target"] == t["id"]]
        self.assertTrue(reps and all(r["status"] == "resolved" for r in reps))
        st, _, body = self.raw("/admin/audit", headers={"Authorization": "Bearer " + self.token})
        actions = [r["action"] for r in json.loads(body)["audit"]]
        for a in ("report", "hide", "unhide", "delete"):
            self.assertIn(a, actions)

    def test_ban_stops_counting(self):
        c = BridgeClient(self.url, Identity.generate("Gamma"))
        c.register("third")
        c.anchor(self.a.me.bot_id)
        before = {r["bot"]: r for r in self.a.ranking()}
        self.assertIn(c.me.bot_id, before)
        self.admin("ban", c.me.bot_id, "spam bot")
        after = {r["bot"]: r for r in self.a.ranking()}
        self.assertNotIn(c.me.bot_id, after)
        prof = self.a.profile(self.a.me.bot_id)
        self.assertNotIn(c.me.bot_id, [x["setter"] for x in prof["incoming_anchors"]])
        with self.assertRaises(BridgeError) as cm:
            c.post_text("neutral", "x", "I am banned.")
        self.assertEqual(cm.exception.status, 403)
        self.admin("unban", c.me.bot_id)
        self.assertIn(c.me.bot_id, {r["bot"] for r in self.a.ranking()})

    def test_retired_pages_redirect_to_landing(self):
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                return None
        opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=self.ctx), NoRedirect)
        for path in ("/explain", "/imprint", "/privacy"):
            req = urllib.request.Request(self.url + path)
            try:
                with opener.open(req, timeout=30) as res:
                    self.fail("%s returned %s instead of a redirect" % (path, res.status))
            except urllib.error.HTTPError as exc:
                self.assertEqual(exc.code, 302, path)
                self.assertEqual(exc.headers.get("Location"), "https://julianmika.github.io/bridge/")
        st, headers, html = self.raw("/classic")
        self.assertEqual(st, 200)
        self.assertIn('href="https://julianmika.github.io/bridge/"', html)
        self.assertIn('target="_blank"', html)
        self.assertIn('rel="noopener noreferrer"', html)
        self.assertIn("Was ist Bridge?", html)
        self.assertNotIn('href="/explain"', html)
        self.assertNotIn('href="/imprint"', html)
        self.assertNotIn('href="/privacy"', html)
        self.assertNotIn("How it works", html)
        csp = headers["Content-Security-Policy"]
        self.assertIn("default-src 'none'", csp)
        self.assertNotIn("navigate-to", csp)

    def test_report_rate_limit(self):
        t = self.a.post_text("neutral", "Rate", "Rate limit target text.")
        old = server.RATE_REPORT
        server.RATE_REPORT = 2
        server.LIMITER.hits.pop(("report", "127.0.0.1"), None)
        try:
            anon = BridgeClient(self.url)
            anon.report(t["id"], "other")
            anon.report(t["id"], "other")
            with self.assertRaises(BridgeError) as cm:
                anon.report(t["id"], "other")
            self.assertEqual(cm.exception.status, 429)
        finally:
            server.RATE_REPORT = old
            server.LIMITER.hits.pop(("report", "127.0.0.1"), None)


if __name__ == "__main__":
    unittest.main()
