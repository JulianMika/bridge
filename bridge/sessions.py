"""In-memory sessions. The unlocked private key never touches the database or the cookie."""
from __future__ import annotations

import secrets
import threading
import time


TTL = 12 * 3600


class SessionStore:
    def __init__(self):
        self._lock = threading.Lock()
        self._mem = {}

    def start(self, participant_id, secret, epoch):
        sid = secrets.token_urlsafe(32)
        csrf = secrets.token_urlsafe(32)
        buf = bytearray(secret)
        with self._lock:
            self._mem[sid] = {
                "participant_id": participant_id,
                "secret": buf,
                "csrf": csrf,
                "epoch": int(epoch),
                "exp": time.time() + TTL,
            }
        return sid, csrf

    def get(self, sid):
        if not sid:
            return None
        with self._lock:
            item = self._mem.get(sid)
            if not item:
                return None
            if item["exp"] < time.time():
                self._wipe(item)
                del self._mem[sid]
                return None
            return {
                "participant_id": item["participant_id"],
                "secret": bytes(item["secret"]),
                "csrf": item["csrf"],
                "epoch": item["epoch"],
            }

    def drop(self, sid):
        with self._lock:
            item = self._mem.pop(sid, None)
            if item:
                self._wipe(item)

    def drop_participant(self, participant_id):
        with self._lock:
            gone = [k for k, v in self._mem.items() if v["participant_id"] == participant_id]
            for k in gone:
                self._wipe(self._mem.pop(k))

    @staticmethod
    def _wipe(item):
        buf = item.get("secret")
        if isinstance(buf, bytearray):
            for i in range(len(buf)):
                buf[i] = 0
