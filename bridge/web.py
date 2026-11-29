"""HTTP for the company edition: sessions, CSRF, German UI. No trust math here."""
from __future__ import annotations

import json
import os
import time
from collections import deque
from email.parser import BytesParser
from email.policy import default
from urllib.parse import quote

from . import avatars, company, company_ui
from .crypto_box import consteq
from .sessions import SessionStore
from .store import ApiError, iso

STORE = None
CFG = None
SESSIONS = None
_LOGIN_HITS = {}
_LOGIN_LOCK = __import__("threading").Lock()

COMPANY_ROOTS = {
    "anmelden", "abmelden", "einladung", "einrichten", "fragen", "teams", "projekte", "profil",
    "suche", "benachrichtigungen", "verwaltung", "medien", "sprache", "zuruecksetzen", "beitraege",
    "helfer", "personen",
}


def configure(store, cfg):
    global STORE, CFG, SESSIONS
    STORE = store
    CFG = cfg
    SESSIONS = SessionStore()
    company_ui.STORE = store


def is_company(path, parts):
    if path in ("/", "/static/company.css"):
        return True
    return bool(parts) and parts[0] in COMPANY_ROOTS


def dispatch(handler, method, path, parts, qs):
    handler.cookies = _cookies(handler.headers.get("Cookie"))
    handler.pending = []
    lang = "en" if handler.cookies.get("bridge_lang") == "en" else "de"
    try:
        if method in ("GET", "HEAD"):
            _get(handler, path, parts, qs, lang)
        elif method == "POST":
            _post(handler, path, parts, lang)
        else:
            raise ApiError(405, _msg(lang, "Diese Aktion gibt es nicht.", "That action does not exist."))
    except ApiError as exc:
        _send(handler, exc.status, company_ui.error_page(lang, exc.status, _local_error(lang, exc)), "text/html; charset=utf-8")
    return True


def _local_error(lang, exc):
    # API messages stay English; company pages prefer a short German sentence when we raised one.
    if lang != "en" and exc.message and any(ord(c) > 127 or c.isalpha() and c.islower() for c in exc.message[:1]):
        return exc.message
    return exc.message


def _msg(lang, de, en):
    return en if lang == "en" else de


def _cookies(header):
    out = {}
    for part in (header or "").split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def _set_cookie(handler, name, value, max_age, http_only=True):
    bits = ["%s=%s" % (name, value), "Path=/", "SameSite=Strict", "Max-Age=%d" % int(max_age)]
    if http_only:
        bits.append("HttpOnly")
    if CFG.get("tls"):
        bits.append("Secure")
    handler.pending.append(("Set-Cookie", "; ".join(bits)))


def _origin(handler):
    """Reject a real cross-origin form post. 'null' is what a browser sends for an
    opaque page (for example the first visit past a certificate warning); the CSRF
    token still has to match."""
    origin = handler.headers.get("Origin")
    if not origin or origin == "null":
        return
    host = handler.headers.get("Host") or ""
    scheme = "https" if CFG.get("tls") else "http"
    if origin.rstrip("/") != "%s://%s" % (scheme, host):
        raise ApiError(403, "Bitte lade die Seite neu und versuche es noch einmal.")


def _csrf_value(handler):
    token = handler.cookies.get("bridge_csrf") or ""
    if len(token) < 16:
        from secrets import token_urlsafe
        token = token_urlsafe(32)
        _set_cookie(handler, "bridge_csrf", token, 12 * 3600)
        handler.cookies["bridge_csrf"] = token
    return token


def _check_csrf(handler, form, user):
    token = _one(form, "csrf")
    cookie = handler.cookies.get("bridge_csrf") or ""
    expected = user["csrf"] if user else cookie
    if not consteq(token, expected) or not consteq(token, cookie):
        raise ApiError(403, "Bitte lade die Seite neu und versuche es noch einmal.")


def _current(handler):
    sess = SESSIONS.get(handler.cookies.get("bridge_session"))
    if not sess:
        return None
    acc = company.account_of(STORE, sess["participant_id"])
    if not acc or acc["epoch"] != sess["epoch"] or acc.get("mod_state") != "active":
        SESSIONS.drop(handler.cookies.get("bridge_session"))
        return None
    acc["csrf"] = sess["csrf"]
    acc["secret"] = sess["secret"]
    acc["_sid"] = handler.cookies.get("bridge_session")
    return acc


def _view_user(user):
    return {k: v for k, v in user.items() if k != "secret"}


def _login_as(handler, payload):
    SESSIONS.drop_participant(payload["id"])
    sid, csrf = SESSIONS.start(payload["id"], payload["secret"], payload["epoch"])
    _set_cookie(handler, "bridge_session", sid, 12 * 3600)
    _set_cookie(handler, "bridge_csrf", csrf, 12 * 3600)
    handler.cookies["bridge_csrf"] = csrf
    handler.cookies["bridge_session"] = sid


def _send(handler, status, body, ctype="text/html; charset=utf-8", extra=()):
    handler._send(status, body, ctype, extra=tuple(handler.pending) + tuple(extra))


def _redirect(handler, location):
    handler._redirect(location, 303, extra=tuple(handler.pending))


def _one(form, key, default=""):
    vals = form.get(key) or []
    return vals[0] if vals else default


def _many(form, key):
    return form.get(key) or []


def _form(handler, limit):
    ctype = handler.headers.get("Content-Type") or ""
    raw = handler._read(limit)
    if "multipart/form-data" in ctype.lower():
        return _multipart(raw, ctype)
    from urllib.parse import parse_qs
    parsed = parse_qs(raw.decode("utf-8", "replace"), keep_blank_values=True)
    return parsed, {}


def _multipart(body, content_type):
    header = ("MIME-Version: 1.0\r\nContent-Type: %s\r\n\r\n" % content_type).encode("utf-8", "replace")
    msg = BytesParser(policy=default).parsebytes(header + body)
    fields, files = {}, {}
    if not msg.is_multipart():
        raise ApiError(400, "bad form")
    for part in msg.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if not name:
            continue
        filename = part.get_filename()
        data = part.get_payload(decode=True) or b""
        if filename:
            files.setdefault(name, []).append({"filename": filename, "content": data, "type": part.get_content_type()})
        else:
            fields.setdefault(name, []).append(data.decode("utf-8", "replace"))
    return fields, files


def _ip_login_ok(ip):
    now = time.time()
    with _LOGIN_LOCK:
        dq = _LOGIN_HITS.setdefault(ip, deque())
        while dq and now - dq[0] > 900:
            dq.popleft()
        if len(dq) >= 30:
            return False
        dq.append(now)
        return True


def _safe_next(value, default="/"):
    if value and value.startswith("/") and not value.startswith("//") and "\\" not in value:
        return value
    return default


def _hint(lang, code):
    de = {"saved": "Gespeichert.", "asked": "Deine Frage ist draußen.", "joined": "Anfrage ist raus.",
          "team": "Team ist angelegt.", "answer": "Antwort ist draußen."}
    en = {"saved": "Saved.", "asked": "Your question is up.", "joined": "Request sent.",
          "team": "Team created.", "answer": "Reply is up."}
    return (en if lang == "en" else de).get(code or "", "")


def _need(handler, lang):
    user = _current(handler)
    if not user:
        _redirect(handler, "/anmelden")
        return None
    return user


def _setup_blocks(user, path):
    if int(user.get("setup_step") or 0) >= 5:
        return False
    allowed = ("/einrichten", "/abmelden", "/sprache", "/medien", "/profil/bild", "/zuruecksetzen",
               "/teams", "/fragen/neu")
    if user.get("is_admin") and path.startswith("/verwaltung"):
        return False
    return not any(path == a or path.startswith(a + "/") or path.startswith(a) for a in allowed)


def _get(handler, path, parts, qs, lang):
    if path == "/static/company.css":
        css_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "company.css")
        with open(css_path, "rb") as f:
            css = f.read()
        _send(handler, 200, css, "text/css; charset=utf-8",
              extra=(("Cache-Control", "public, max-age=300"),))
        return
    if path == "/sprache":
        choice = (qs.get("lang") or ["de"])[0]
        _set_cookie(handler, "bridge_lang", "en" if choice == "en" else "de", 3600 * 24 * 400, http_only=False)
        _redirect(handler, _safe_next((qs.get("next") or ["/"])[0]))
        return
    csrf = _csrf_value(handler)
    if path == "/anmelden":
        if _current(handler):
            _redirect(handler, "/")
            return
        _send(handler, 200, company_ui.login_page(lang, csrf))
        return
    if parts[:1] == ["einladung"] and len(parts) == 2:
        _send(handler, 200, company_ui.signup_page(lang, csrf))
        return
    if path == "/zuruecksetzen":
        _send(handler, 200, company_ui.reset_page(lang, csrf))
        return
    user = _need(handler, lang)
    if not user:
        return
    notice = _hint(lang, (qs.get("hinweis") or [""])[0])
    if path == "/" or path == "/einrichten":
        if int(user["setup_step"]) >= 5 and path == "/einrichten":
            _redirect(handler, "/")
            return
        if int(user["setup_step"]) < 5:
            if int(user["setup_step"]) <= 0:
                _send(handler, 200, company_ui.recovery_page(lang, user["csrf"], "", warn_only=True))
                return
            teams = STORE.q("SELECT * FROM teams WHERE state='active' ORDER BY name")
            _send(handler, 200, company_ui.wizard(lang, _view_user(user), teams))
            return
        _send(handler, 200, company_ui.home(lang, _view_user(user), notice=notice))
        return
    if _setup_blocks(user, path):
        _redirect(handler, "/einrichten")
        return
    view = _view_user(user)
    if path == "/fragen":
        _send(handler, 200, company_ui.questions(lang, view))
    elif parts[0] == "fragen" and len(parts) == 2:
        try:
            _send(handler, 200, company_ui.thread(lang, view, parts[1], notice=notice))
        except ApiError as exc:
            _send(handler, exc.status, company_ui.error_page(lang, exc.status, exc.message))
    elif path == "/teams":
        _send(handler, 200, company_ui.teams_page(lang, view, notice=notice))
    elif parts[0] == "teams" and len(parts) == 2:
        _send(handler, 200, company_ui.team_page(lang, view, parts[1], notice=notice))
    elif path == "/projekte":
        _send(handler, 200, company_ui.projects_page(lang, view, notice=notice))
    elif path == "/profil":
        _send(handler, 200, company_ui.profile(lang, view, notice=notice))
    elif parts[0] == "personen" and len(parts) == 2:
        _send(handler, 200, company_ui.person_page(lang, view, parts[1]))
    elif path == "/benachrichtigungen":
        _send(handler, 200, company_ui.notifications_page(lang, view))
    elif path == "/suche":
        _send(handler, 200, company_ui.search_page(lang, view, (qs.get("q") or [""])[0][:200]))
    elif path == "/verwaltung":
        if not user.get("is_admin"):
            raise ApiError(403, _msg(lang, "Nur die Verwaltung kann das öffnen.", "Only an admin can open this."))
        _send(handler, 200, company_ui.admin_page(lang, view, notice=notice))
    elif parts[:2] == ["medien", "avatar"] and len(parts) == 3:
        _avatar(handler, parts[2], kind="person")
    elif parts[:2] == ["medien", "team"] and len(parts) == 3:
        _avatar(handler, parts[2], kind="team")
    elif parts[:2] == ["medien", "datei"] and len(parts) == 3:
        _file(handler, parts[2])
    else:
        raise ApiError(404, _msg(lang, "Diese Seite gibt es nicht.", "There is no page here."))


def _avatar(handler, ident, kind):
    if kind == "team":
        row = STORE.q1("SELECT logo_path AS avatar_path, name FROM teams WHERE id=?", (ident,))
        seed = ident
        label = (row or {}).get("name") or "Team"
    else:
        row = STORE.q1("SELECT avatar_path, display_name, name, pubkey FROM participants WHERE id=?", (ident,))
        seed = (row or {}).get("pubkey") or ident
        label = (row or {}).get("display_name") or (row or {}).get("name") or ""
    path = company.avatar_file(STORE, (row or {}).get("avatar_path"))
    if path:
        with open(path, "rb") as f:
            data = f.read()
        _send(handler, 200, data, "image/png", extra=(("Cache-Control", "private, max-age=60"),))
        return
    svg = avatars.identicon_svg(seed, label).encode("utf-8")
    _send(handler, 200, svg, "image/svg+xml", extra=(("Cache-Control", "private, max-age=300"),))


def _file(handler, file_id):
    found = company.file_path(STORE, file_id)
    if not found:
        raise ApiError(404, "unknown file")
    row, path = found
    with open(path, "rb") as f:
        data = f.read()
    name = row["name"].replace('"', "")
    _send(handler, 200, data, "application/octet-stream", extra=(
        ("Content-Disposition", "attachment; filename=\"%s\"" % name),
        ("Cache-Control", "private, no-store"),
    ))


def _post(handler, path, parts, lang):
    limit = 9 * 1024 * 1024 if path.endswith("/bild") or "/aktion" in path or path.endswith("/antworten") else 256 * 1024
    if path.endswith("/bild") or (len(parts) >= 2 and parts[-1] in ("aktion", "bild")):
        limit = 9 * 1024 * 1024
    form, files = _form(handler, limit)
    _origin(handler)
    if path == "/abmelden":
        user = _current(handler)
        _check_csrf(handler, form, user)
        if user:
            SESSIONS.drop(user.get("_sid"))
        _set_cookie(handler, "bridge_session", "gone", 0)
        _redirect(handler, "/anmelden")
        return
    if path == "/anmelden":
        _check_csrf(handler, form, None)
        if not _ip_login_ok(handler.client_address[0]):
            _send(handler, 429, company_ui.login_page(lang, handler.cookies.get("bridge_csrf", ""),
                                                      _msg(lang, company.FAIL_MSG, "Sign-in failed.")))
            return
        try:
            payload = company.authenticate(STORE, _one(form, "username"), _one(form, "password"))
        except ApiError:
            _send(handler, 401, company_ui.login_page(lang, handler.cookies.get("bridge_csrf", ""),
                                                      _msg(lang, company.FAIL_MSG, "Sign-in failed.")))
            return
        _login_as(handler, payload)
        _redirect(handler, "/")
        return
    if parts[:1] == ["einladung"] and len(parts) == 2:
        _check_csrf(handler, form, None)
        if _one(form, "password") != _one(form, "password2"):
            _send(handler, 400, company_ui.signup_page(lang, handler.cookies.get("bridge_csrf", ""),
                                                       _msg(lang, "Die Passwörter stimmen nicht überein.", "The passwords do not match.")))
            return
        human = company.redeem_invitation(STORE, parts[1], _one(form, "username"), _one(form, "password"),
                                          _one(form, "display_name"), _one(form, "email"))
        _login_as(handler, human)
        _send(handler, 200, company_ui.recovery_page(lang, handler.cookies.get("bridge_csrf", ""), human["recovery_code"]))
        return
    if path == "/zuruecksetzen":
        _check_csrf(handler, form, _current(handler))
        if _one(form, "password") != _one(form, "password2"):
            raise ApiError(400, _msg(lang, "Die Passwörter stimmen nicht überein.", "The passwords do not match."))
        payload = company.use_recovery_or_reset(STORE, _one(form, "code"), _one(form, "password"))
        _login_as(handler, payload)
        _send(handler, 200, company_ui.recovery_page(lang, handler.cookies.get("bridge_csrf", ""), payload["recovery_code"]))
        return
    user = _need(handler, lang)
    if not user:
        return
    _check_csrf(handler, form, user)
    if _setup_blocks(user, path):
        _redirect(handler, "/einrichten")
        return
    if path == "/einrichten":
        _setup_post(handler, user, form, lang)
        return
    if path == "/fragen/neu":
        _ask(handler, user, form, lang)
        return
    if parts[:1] == ["fragen"] and len(parts) == 3 and parts[2] == "antworten":
        _answer(handler, user, parts[1], form, lang)
        return
    if parts[:1] == ["beitraege"] and len(parts) == 3 and parts[2] == "aktion":
        _act(handler, user, parts[1], form, files, lang)
        return
    if path == "/teams/neu":
        tid = company.create_team(STORE, user["id"], user["secret"], _one(form, "name"), _one(form, "goal"))
        if _one(form, "next") == "wizard":
            company.set_step(STORE, user["id"], 4)
            _redirect(handler, "/einrichten")
            return
        _redirect(handler, "/teams/" + quote(tid, safe=""))
        return
    if parts[:1] == ["teams"] and len(parts) == 3 and parts[2] == "beitreten":
        company.request_join(STORE, user["id"], user["secret"], parts[1])
        _redirect(handler, "/teams/" + quote(parts[1], safe="") + "?hinweis=joined")
        return
    if parts[:1] == ["teams"] and len(parts) == 3 and parts[2] == "mitglied":
        company.set_member(STORE, user["id"], user["secret"], parts[1], _one(form, "member"), _one(form, "action"))
        _redirect(handler, "/teams/" + quote(parts[1], safe="") + "?hinweis=saved")
        return
    if parts[:1] == ["teams"] and len(parts) == 3 and parts[2] == "bild":
        pic = (files.get("picture") or [{}])[0]
        try:
            png = avatars.reencode(pic.get("content") or b"")
        except avatars.AvatarError as exc:
            raise ApiError(400, exc.message)
        company.save_team_logo(STORE, parts[1], user["id"], png)
        _redirect(handler, "/teams/" + quote(parts[1], safe="") + "?hinweis=saved")
        return
    if not parts:
        raise ApiError(404, _msg(lang, "Diese Aktion gibt es nicht.", "That action does not exist."))
    if path == "/projekte/neu":
        company.create_project(STORE, user["id"], _one(form, "name"), _one(form, "summary"), _one(form, "team_id") or None)
        _redirect(handler, "/projekte?hinweis=saved")
        return
    if path == "/profil":
        company.update_profile(STORE, user["id"], _one(form, "display_name"), _one(form, "email"))
        _redirect(handler, "/profil?hinweis=saved")
        return
    if path == "/profil/bild":
        pic = (files.get("picture") or [{}])[0]
        try:
            png = avatars.reencode(pic.get("content") or b"")
        except avatars.AvatarError as exc:
            raise ApiError(400, exc.message)
        company.save_avatar(STORE, user["id"], png)
        nxt = _safe_next(_one(form, "next"), "/profil?hinweis=saved")
        if "einrichten" in nxt:
            company.set_step(STORE, user["id"], 3)
            _redirect(handler, "/einrichten")
            return
        _redirect(handler, nxt if "hinweis" in nxt else "/profil?hinweis=saved")
        return
    if path == "/profil/passwort":
        if _one(form, "password") != _one(form, "password2"):
            raise ApiError(400, _msg(lang, "Die Passwörter stimmen nicht überein.", "The passwords do not match."))
        company.change_password(STORE, user["id"], user["secret"], _one(form, "password"), user["username"])
        acc = company.account_of(STORE, user["id"])
        acc["secret"] = user["secret"]
        _login_as(handler, acc)
        _redirect(handler, "/profil?hinweis=saved")
        return
    if path == "/profil/bot":
        bot = company.register_owned_bot(STORE, user["id"], _one(form, "name"), _one(form, "description"))
        _send(handler, 200, company_ui.profile(lang, _view_user(user), token_once=bot["token"],
                                               notice=_msg(lang, "Bot angelegt. Lade die Zugangsdatei auf der Bot-Seite herunter.",
                                                           "Bot added. Download the access file from the bot's page.")))
        return
    if parts[0] == "helfer" and len(parts) == 3 and parts[2] == "schluessel":
        bot = STORE.participant(parts[1])
        if bot.get("operated_by") != user["id"]:
            raise ApiError(403, _msg(lang, "Das ist nicht dein Bot.", "That bot is not yours."))
        secret = company.bot_secret(STORE, parts[1])
        body = company_ui.bot_download({"name": bot["name"], "id": bot["id"], "secret": secret, "pubkey": bot["pubkey"]})
        _send(handler, 200, body, "application/json", extra=(
            ("Content-Disposition", "attachment; filename=\"bot.json\""),
            ("Cache-Control", "no-store"),
        ))
        return
    if parts[0] == "helfer" and len(parts) == 3 and parts[2] == "token":
        token = company.rotate_bot_token(STORE, user["id"], parts[1])
        _send(handler, 200, company_ui.profile(lang, _view_user(user), token_once=token))
        return
    if path == "/verwaltung/einladung":
        _admin(user)
        inv = company.create_invitation(STORE, user["id"], email=_one(form, "email"), note=_one(form, "note"))
        url = "%s://%s/einladung/%s" % ("https" if CFG.get("tls") else "http", handler.headers.get("Host"), inv["token"])
        _send(handler, 200, company_ui.admin_page(lang, _view_user(user), fresh_invite=url))
        return
    if path == "/verwaltung/zuruecksetzen":
        _admin(user)
        result = company.admin_reset(STORE, _one(form, "username"), _one(form, "reason"), actor=user["id"])
        SESSIONS.drop_participant(result["participant_id"])
        _send(handler, 200, company_ui.admin_page(lang, _view_user(user), fresh_reset=result))
        return
    if path == "/verwaltung/moderation":
        _admin(user)
        action = _one(form, "action")
        target = _one(form, "report") if action == "dismiss" else _one(form, "target")
        STORE.moderate(action, target, _one(form, "reason"), actor=user["username"])
        _redirect(handler, "/verwaltung?hinweis=saved")
        return
    if path == "/verwaltung/backup":
        _admin(user)
        from .server import BACKUPS
        if BACKUPS:
            saved = BACKUPS.run_now()
            STORE.audit(user["username"], "backup", saved.get("file") if isinstance(saved, dict) else None)
        _redirect(handler, "/verwaltung?hinweis=saved")
        return
    raise ApiError(404, _msg(lang, "Diese Aktion gibt es nicht.", "That action does not exist."))


def _admin(user):
    if not user.get("is_admin"):
        raise ApiError(403, "Nur die Verwaltung kann das.")


def _setup_post(handler, user, form, lang):
    step = int(_one(form, "step") or "0")
    if step == 1 and _one(form, "display_name"):
        company.update_profile(STORE, user["id"], _one(form, "display_name"), _one(form, "email"))
        company.set_step(STORE, user["id"], 2)
    elif step == 1:
        company.set_step(STORE, user["id"], 1)
    elif step == 2:
        company.set_step(STORE, user["id"], 3)
    elif step == 3:
        company.set_step(STORE, user["id"], 4)
    elif step >= 4:
        company.set_step(STORE, user["id"], 5)
        _redirect(handler, "/")
        return
    _redirect(handler, "/einrichten")


def _title_body(raw):
    text = (raw or "").strip()
    if not text:
        raise ApiError(400, "Bitte einen Text eingeben.")
    first = text.splitlines()[0].strip()[:200] or text[:80]
    return first, text


def _mentions(user, body, href):
    company.notify_mentions(STORE, user["id"], body, [], href, user.get("display_name") or user.get("username"))


def _ask(handler, user, form, lang):
    title, body = _title_body(_one(form, "body"))
    team = _one(form, "team_id") or None
    data = {"type": "request", "title": title, "body": body, "team_id": team}
    made = company.publish(STORE, user["id"], user["secret"], data)
    _mentions(user, body, "/fragen/" + made["id"])
    if _one(form, "next") == "wizard":
        company.set_step(STORE, user["id"], 5)
    _redirect(handler, "/fragen/" + quote(made["id"], safe=":") + "?hinweis=asked")


def _answer(handler, user, question_id, form, lang):
    question = STORE.text(question_id)
    if question["type"] != "request":
        raise ApiError(400, _msg(lang, "Antworten gehören zu einer Frage.", "Replies belong to a question."))
    title, body = _title_body(_one(form, "body"))
    made = company.publish(STORE, user["id"], user["secret"], {
        "type": "solution", "title": title, "body": body, "about": question_id})
    company.publish_link(STORE, user["id"], user["secret"], {
        "from_text": made["id"], "to_text": question_id, "type": "solves", "context": question_id})
    if question["author"] != user["id"]:
        company.notify(STORE, question["author"], "answer",
                       "%s hat geantwortet." % (user.get("display_name") or user.get("username")),
                       "/fragen/" + question_id)
    _mentions(user, body, "/fragen/" + question_id)
    _redirect(handler, "/fragen/" + quote(question_id, safe=":") + "?hinweis=answer")


def _act(handler, user, target_id, form, files, lang):
    target = STORE.text(target_id)
    kind = _one(form, "type")
    url = _one(form, "url").strip()
    upload = (files.get("file") or [None])[0]
    if kind == "selects_solution":
        question_id = _one(form, "question") or target_id
        question = STORE.text(question_id)
        if question["author"] != user["id"]:
            raise ApiError(403, _msg(lang, "Nur wer gefragt hat, kann die Lösung wählen.",
                                      "Only the person who asked can choose the solution."))
        company.publish_link(STORE, user["id"], user["secret"], {
            "from_text": question_id, "to_text": target_id, "type": "selects_solution", "context": question_id})
        _redirect(handler, "/fragen/" + quote(question_id, safe=":"))
        return
    if kind not in ("supports", "complements", "relates_to"):
        raise ApiError(400, "unknown link")
    if target["author"] == user["id"] and not url and not upload:
        raise ApiError(400, _msg(lang, "Das ist dein eigener Beitrag.", "That is your own post."))
    note = {"supports": "Unterstützt.", "complements": "Ergänzt.", "relates_to": url or "Bezieht sich auf."}[kind]
    aux = company.publish(STORE, user["id"], user["secret"], {
        "type": "neutral", "title": note[:80], "body": note, "aux": 1, "about": target_id})
    link = {"from_text": aux["id"], "to_text": target_id, "type": kind, "context": target_id}
    if url:
        link["url"] = url
        link["to_text"] = None
    if upload and upload.get("content"):
        saved = company.save_upload(STORE, user["id"], upload.get("filename") or "datei", upload["content"])
        link["file_id"] = saved["id"]
        link["to_text"] = None
        link["type"] = "relates_to"
    if link.get("to_text") is None and link["type"] != "relates_to":
        raise ApiError(400, _msg(lang, "Ein Link oder eine Datei gehört zu „Bezieht sich auf“.",
                                  "A link or file belongs with “relates to”."))
    company.publish_link(STORE, user["id"], user["secret"], link)
    back = target_id
    if target["type"] == "solution":
        parent = STORE.q1("SELECT to_text FROM links WHERE from_text=? AND type='solves' AND state='active'", (target_id,))
        if parent:
            back = parent["to_text"]
    _redirect(handler, "/fragen/" + quote(back, safe=":"))
