"""Company UI. German by default, English via the language toggle. No trust jargon."""
from __future__ import annotations

import html
import re
from datetime import datetime
from urllib.parse import quote

from . import company, ui

STORE = None
MENTION = re.compile(r"(?<![\w@])@([a-zA-Z0-9][a-zA-Z0-9._-]{1,30}[a-zA-Z0-9])")


def t(lang, de, en):
    return en if lang == "en" else de


def esc(s):
    return html.escape("" if s is None else str(s), quote=True)


def when(s):
    try:
        return datetime.fromisoformat(s).astimezone().strftime("%d.%m.%Y, %H:%M")
    except Exception:
        return ""


def rich(text):
    s = esc(text).replace("\n", "<br>")
    s = re.sub(r"(https://[^\s&<]+|http://[^\s&<]+)",
               r'<a href="\1" rel="noopener noreferrer">\1</a>', s)
    return MENTION.sub(r'<span class="at">@\1</span>', s)


def face(pid, px=40):
    return '<img class="avatar%s" src="/medien/avatar/%s" alt="" width="%d" height="%d">' % (
        " lg" if px > 48 else "", quote(pid, safe=":"), px, px)


def csrf_input(csrf):
    return '<input type="hidden" name="csrf" value="%s">' % esc(csrf)


def alert(msg):
    if not msg:
        return ""
    return '<p class="alert" role="alert">%s</p>' % esc(msg)


def note(msg):
    if not msg:
        return ""
    return '<p class="note" role="status">%s</p>' % esc(msg)


def lang_links(lang, nxt="/"):
    other = "en" if lang != "en" else "de"
    label = "English" if other == "en" else "Deutsch"
    return '<p class="lang"><a href="/sprache?lang=%s&next=%s">%s</a></p>' % (other, quote(nxt, safe="/"), label)


def page(title, body, lang):
    return ('<!doctype html><html lang="%s"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta name="color-scheme" content="light dark"><title>%s · Bridge</title>'
            '<link rel="icon" href="/favicon.svg" type="image/svg+xml">'
            '<link rel="stylesheet" href="/static/company.css"></head><body>%s</body></html>'
            % ("en" if lang == "en" else "de", esc(title), body))


def _people():
    return {p["id"]: p for p in STORE.q(
        "SELECT id, name, display_name, kind, operated_by, pubkey, avatar_path FROM participants")}


def _name(p):
    if not p:
        return ""
    return p.get("display_name") or p.get("name") or ""


def _unread(pid):
    return STORE.q1("SELECT COUNT(*) AS n FROM notifications WHERE participant_id=? AND read_at IS NULL", (pid,))["n"]


def shell(lang, title, body, user, active="", error=None, notice=None):
    people = _people()
    me = people.get(user["id"], {})
    n = _unread(user["id"])
    badge = '<span class="count">%d</span>' % n if n else ""
    aria_n = t(lang, "%d neue Benachrichtigungen" % n, "%d new notifications" % n) if n else t(
        lang, "Keine neuen Benachrichtigungen", "No new notifications")
    nav = [
        ("activity", "/", t(lang, "Aktivität", "Activity")),
        ("teams", "/teams", t(lang, "Teams", "Teams")),
        ("projects", "/projekte", t(lang, "Projekte", "Projects")),
        ("questions", "/fragen", t(lang, "Fragen", "Questions")),
    ]
    links = "".join('<a href="%s"%s>%s</a>' % (href, ' class="on" aria-current="page"' if key == active else "", label)
                    for key, href, label in nav)
    admin = ""
    if user.get("is_admin"):
        admin = '<a href="/verwaltung"%s>%s</a>' % (
            ' class="on" aria-current="page"' if active == "admin" else "", t(lang, "Verwaltung", "Admin"))
    logout = ('<form method="post" action="/abmelden">%s<button class="btn secondary" type="submit">%s</button></form>'
              % (csrf_input(user["csrf"]), t(lang, "Abmelden", "Sign out")))
    top = ('<a class="skip" href="#main">%s</a><header class="topbar">'
           '<a class="brand" href="/">%s<span>Bridge</span></a>'
           '<form class="search" role="search" method="get" action="/suche"><label class="vis" for="q">%s</label>'
           '<input id="q" type="search" name="q" maxlength="200" placeholder="%s"></form>'
           '<a class="iconbtn" href="/benachrichtigungen" aria-label="%s">%s%s</a>'
           '<a class="me" href="/profil">%s<span>%s</span></a></header>'
           % (t(lang, "Zum Inhalt", "Skip to content"), ui.logo(),
              t(lang, "Suche", "Search"), t(lang, "Suchen", "Search"),
              esc(aria_n), t(lang, "Mitteilungen", "Alerts"), badge,
              face(user["id"]), esc(_name(me) or user.get("display_name") or user.get("username"))))
    side = ('<nav class="side" aria-label="%s">%s<div class="spacer"></div>%s'
            '<div class="quiet">%s</div></nav>' % (
                t(lang, "Bereiche", "Sections"), links, admin, logout))
    landing = '<a href="%s" target="_blank" rel="noopener noreferrer">%s</a>' % (
        ui.LANDING_URL, t(lang, "Was ist Bridge?", "What is Bridge?"))
    fine = ('<footer class="fine">%s · %s · %s</footer>' % (
        t(lang, "Bridge läuft lokal in deinem Unternehmen", "Bridge runs locally in your company"),
        landing, lang_links(lang, "/").replace('<p class="lang">', "").replace("</p>", "")))
    main = '<main id="main">%s%s%s%s</main>' % (alert(error), note(notice), body, fine)
    return page(title, top + '<div class="shell">%s%s</div>' % (side, main), lang)


def login_page(lang, csrf, error=None):
    body = ('<main class="auth" id="main"><div class="auth-card"><a class="brand" href="/anmelden">%s<span>Bridge</span></a>'
            '<h1>%s</h1><p class="lead">%s</p>%s'
            '<form method="post" action="/anmelden">%s'
            '<label class="f"><span>%s</span><input name="username" autocomplete="username" required maxlength="32"></label>'
            '<label class="f"><span>%s</span><input name="password" type="password" autocomplete="current-password" required></label>'
            '<p class="hint">%s</p><p><button class="btn" type="submit">%s</button></p></form><p>%s</p>%s</div></main>'
            % (ui.logo(), t(lang, "Anmelden", "Sign in"),
               t(lang, "Melde dich an, um Fragen zu stellen und mit deinem Team zu arbeiten.",
                 "Sign in to ask questions and work with your team."),
               alert(error), csrf_input(csrf),
               t(lang, "Benutzername", "Username"), t(lang, "Passwort", "Password"),
               t(lang, "Zugang gibt es nur mit einer Einladung.", "You need an invitation to join."),
               t(lang, "Anmelden", "Sign in"),
               '<a href="%s" target="_blank" rel="noopener noreferrer">%s</a>' % (
                   ui.LANDING_URL, t(lang, "Was ist Bridge?", "What is Bridge?")),
               lang_links(lang, "/anmelden")))
    return page(t(lang, "Anmelden", "Sign in"), '<a class="skip" href="#main">%s</a>%s' % (
        t(lang, "Zum Inhalt", "Skip to content"), body), lang)


def signup_page(lang, csrf, error=None):
    body = ('<main class="auth" id="main"><div class="auth-card"><a class="brand" href="/">%s<span>Bridge</span></a>'
            '<h1>%s</h1><p class="lead">%s</p>%s<form method="post">%s'
            '<label class="f"><span>%s</span><input name="username" autocomplete="username" required maxlength="32"></label>'
            '<label class="f"><span>%s</span><input name="display_name" autocomplete="nickname" required maxlength="80"></label>'
            '<p class="hint">%s</p>'
            '<label class="f"><span>%s</span><input name="email" type="email" autocomplete="email" maxlength="200"></label>'
            '<label class="f"><span>%s</span><input name="password" type="password" autocomplete="new-password" required minlength="10"></label>'
            '<label class="f"><span>%s</span><input name="password2" type="password" autocomplete="new-password" required></label>'
            '<p><button class="btn" type="submit">%s</button></p></form>%s</div></main>'
            % (ui.logo(), t(lang, "Konto anlegen", "Create your account"),
               t(lang, "Du wurdest eingeladen. Wähle einen Benutzernamen und ein Passwort.",
                 "You were invited. Choose a username and a password."),
               alert(error), csrf_input(csrf),
               t(lang, "Benutzername", "Username"), t(lang, "Anzeigename", "Display name"),
               t(lang, "Ein Pseudonym ist in Ordnung.", "A pseudonym is fine."),
               t(lang, "E-Mail (optional)", "Email (optional)"),
               t(lang, "Passwort", "Password"), t(lang, "Passwort wiederholen", "Repeat password"),
               t(lang, "Konto anlegen", "Create account"), lang_links(lang, "/")))
    return page(t(lang, "Konto anlegen", "Create your account"), body, lang)


def recovery_page(lang, csrf, code, warn_only=False):
    if warn_only:
        inner = '<p class="lead">%s</p><form method="post" action="/einrichten">%s<input type="hidden" name="step" value="1"><button class="btn" type="submit">%s</button></form>' % (
            t(lang, "Der Notfallcode wurde nur einmal angezeigt. Wenn du ihn nicht notiert hast, bitte die Verwaltung um einen neuen Zugang.",
              "The recovery code was shown only once. If you did not write it down, ask an admin for a new sign-in."),
            csrf_input(csrf), t(lang, "Weiter zum Profil", "Continue to your profile"))
        title = t(lang, "Notfallcode", "Recovery code")
    else:
        inner = ('<p class="lead">%s</p><p class="bigcode">%s</p>'
                 '<form method="post" action="/einrichten">%s<input type="hidden" name="step" value="1">'
                 '<button class="btn" type="submit">%s</button></form>' % (
                     t(lang, "Schreibe diesen Notfallcode auf und bewahre ihn sicher auf. Er wird nur einmal angezeigt. Damit setzt du später ein neues Passwort.",
                       "Write this recovery code down and keep it safe. It is shown only once. You can use it later to set a new password."),
                     esc(code), csrf_input(csrf), t(lang, "Ich habe den Code notiert", "I have written the code down")))
        title = t(lang, "Notfallcode", "Recovery code")
    body = '<main class="auth" id="main"><div class="auth-card"><h1>%s</h1>%s</div></main>' % (title, inner)
    return page(title, body, lang)


def reset_page(lang, csrf, error=None):
    body = ('<main class="auth" id="main"><div class="auth-card"><h1>%s</h1><p class="lead">%s</p>%s'
            '<form method="post" action="/zuruecksetzen">%s'
            '<label class="f"><span>%s</span><input name="code" autocomplete="one-time-code" required></label>'
            '<label class="f"><span>%s</span><input name="password" type="password" autocomplete="new-password" required minlength="10"></label>'
            '<label class="f"><span>%s</span><input name="password2" type="password" autocomplete="new-password" required></label>'
            '<p><button class="btn" type="submit">%s</button></p></form></div></main>'
            % (t(lang, "Neues Passwort", "New password"),
               t(lang, "Gib den Code von der Verwaltung oder deinen Notfallcode ein.",
                 "Enter the code from an admin, or your recovery code."),
               alert(error), csrf_input(csrf), t(lang, "Code", "Code"),
               t(lang, "Neues Passwort", "New password"), t(lang, "Passwort wiederholen", "Repeat password"),
               t(lang, "Passwort setzen", "Set password")))
    return page(t(lang, "Neues Passwort", "New password"), body, lang)


def _steps(lang, current):
    labels = [t(lang, "Profil", "Profile"), t(lang, "Bild", "Picture"),
              t(lang, "Team", "Team"), t(lang, "Frage", "Question")]
    return '<ol class="steps">' + "".join(
        '<li%s>%d. %s</li>' % (' class="on" aria-current="step"' if i + 1 == current else "", i + 1, lab)
        for i, lab in enumerate(labels)) + "</ol>"


def wizard(lang, user, teams, error=None):
    step = max(1, min(4, int(user.get("setup_step") or 1)))
    csrf = user["csrf"]
    if step == 1:
        form = ('<form method="post" action="/einrichten">%s<input type="hidden" name="step" value="1">'
                '<label class="f"><span>%s</span><input name="display_name" value="%s" required maxlength="80"></label>'
                '<p class="hint">%s</p>'
                '<label class="f"><span>%s</span><input name="email" type="email" value="%s" maxlength="200"></label>'
                '<p><button class="btn" type="submit">%s</button></p></form>' % (
                    csrf_input(csrf), t(lang, "Anzeigename", "Display name"), esc(user.get("display_name") or ""),
                    t(lang, "So sehen dich andere. Ein Pseudonym ist in Ordnung.",
                      "This is how others see you. A pseudonym is fine."),
                    t(lang, "E-Mail (optional)", "Email (optional)"), esc(user.get("email") or ""),
                    t(lang, "Weiter", "Continue")))
    elif step == 2:
        form = ('<form method="post" action="/profil/bild" enctype="multipart/form-data">%s'
                '<input type="hidden" name="next" value="/einrichten?bild=1">'
                '<label class="f"><span>%s</span><input type="file" name="picture" accept="image/png,image/jpeg,image/webp"></label>'
                '<p class="hint">%s</p><p class="row"><button class="btn" type="submit">%s</button></p></form>'
                '<form method="post" action="/einrichten">%s<input type="hidden" name="step" value="2">'
                '<button class="btn secondary" type="submit">%s</button></form>' % (
                    csrf_input(csrf), t(lang, "Profilbild", "Profile picture"),
                    t(lang, "PNG, JPEG oder WebP, höchstens 512 KiB. Ohne Bild gibt es ein automatisches Muster.",
                      "PNG, JPEG or WebP, at most 512 KiB. Without a picture you get a generated pattern."),
                    t(lang, "Bild speichern", "Save picture"), csrf_input(csrf),
                    t(lang, "Weiter ohne Bild", "Continue without a picture")))
    elif step == 3:
        cards = []
        for tm in teams:
            cards.append('<li class="card"><strong>%s</strong><p class="meta">%s</p>'
                         '<form method="post" action="/teams/%s/beitreten">%s<button class="btn secondary" type="submit">%s</button></form></li>'
                         % (esc(tm["name"]), esc(tm.get("goal") or ""), quote(tm["id"], safe=":"), csrf_input(csrf),
                            t(lang, "Um Aufnahme bitten", "Ask to join")))
        listing = "<ul class=\"members\">%s</ul>" % "".join(cards) if cards else "<p class=\"meta\">%s</p>" % t(
            lang, "Es gibt noch kein Team. Lege das erste an.", "There is no team yet. Create the first one.")
        form = listing + ('<h2>%s</h2><form method="post" action="/teams/neu">%s<input type="hidden" name="next" value="wizard">'
                          '<label class="f"><span>%s</span><input name="name" required maxlength="80"></label>'
                          '<label class="f"><span>%s</span><textarea name="goal" maxlength="500"></textarea></label>'
                          '<p><button class="btn" type="submit">%s</button></p></form>'
                          '<form method="post" action="/einrichten">%s<input type="hidden" name="step" value="3">'
                          '<button class="btn secondary" type="submit">%s</button></form>' % (
                              t(lang, "Oder ein Team anlegen", "Or create a team"), csrf_input(csrf),
                              t(lang, "Name", "Name"), t(lang, "Ziel des Teams", "What this team is for"),
                              t(lang, "Team anlegen", "Create team"), csrf_input(csrf),
                              t(lang, "Später", "Later")))
    else:
        form = ('<form method="post" action="/fragen/neu">%s<input type="hidden" name="next" value="wizard">'
                '<label class="f"><span>%s</span><textarea name="body" maxlength="20000" placeholder="%s"></textarea></label>'
                '<p><button class="btn" type="submit">%s</button></p></form>'
                '<form method="post" action="/einrichten">%s<input type="hidden" name="step" value="4">'
                '<button class="btn secondary" type="submit">%s</button></form>' % (
                    csrf_input(csrf), t(lang, "Deine Frage", "Your question"),
                    t(lang, "Was möchtest du wissen?", "What do you want to know?"),
                    t(lang, "Frage senden", "Send question"), csrf_input(csrf), t(lang, "Später", "Later")))
    titles = {1: t(lang, "Wie sollen wir dich nennen?", "What should we call you?"),
              2: t(lang, "Ein Bild dazu?", "Add a picture?"),
              3: t(lang, "Dein Team", "Your team"),
              4: t(lang, "Stelle deine erste Frage", "Ask your first question")}
    body = _steps(lang, step) + "<h1>%s</h1>" % titles[step] + form
    return shell(lang, titles[step], body, user, error=error)


def _solution_pill(lang, text, chosen=False):
    if not (chosen or text.get("chosen") or text.get("status") == "selected"):
        return ""
    if text.get("type") == "request":
        label = t(lang, "Gelöst", "Solved")
    else:
        label = t(lang, "Lösung", "Solution")
    return ' <span class="pill sol">%s</span>' % label


def _card(lang, text, people, proven, linked=True):
    author = people.get(text["author"], {})
    name = _name(author) or text.get("author_name") or ""
    bot = ""
    if author.get("kind") == "bot":
        owner = _name(people.get(author.get("operated_by")))
        bot = ' <span class="pill bot">%s%s</span>' % (
            t(lang, "Bot", "Bot"), (" · " + esc(owner)) if owner else "")
    badge = ""
    if text.get("proven") or text["author"] in proven:
        badge = ' <span class="pill ok" title="%s">%s</span>' % (
            esc(t(lang, "Dieser Beitrag hat sich bewährt.", "This contribution has proven itself.")),
            t(lang, "Bewährt", "Proven"))
    badge += _solution_pill(lang, text)
    href = "/fragen/" + quote(text["id"], safe=":")
    title = text.get("title") or ""
    head = '<a class="title" href="%s">%s</a>' % (href, esc(title)) if linked else '<div class="title">%s</div>' % esc(title)
    snippet = text.get("body") or ""
    if linked and len(snippet) > 220:
        snippet = snippet[:220] + "…"
    return ('<article class="card msg">%s<div><div class="who">%s%s%s</div>'
            '%s<div class="body">%s</div><p class="meta">%s</p></div></article>'
            % (face(text["author"]), esc(name), bot, badge, head, rich(snippet) if not linked else esc(snippet),
               when(text.get("updated") or text.get("created"))))


def home(lang, user, error=None, notice=None):
    people = _people()
    proven = company.proven_ids(STORE)
    rows = STORE.q("SELECT * FROM live_texts WHERE aux=0 ORDER BY updated DESC LIMIT 30")
    events = STORE.q("SELECT * FROM team_events ORDER BY id DESC LIMIT 8")
    items = []
    for row in rows:
        view = {"id": row["id"], "author": row["author"], "title": row["title"], "body": row["body"],
                "updated": row["updated"], "type": row["type"]}
        if row["type"] == "request":
            view["status"] = STORE.request_status(row["id"])
        view["proven"] = _is_proven(row["id"], row["author"], proven)
        items.append(_card(lang, view, people, proven))
    feed = "".join(items) or "<p class=\"meta\">%s</p>" % t(
        lang, "Noch keine Beiträge. Stelle die erste Frage.", "No posts yet. Ask the first question.")
    ev = []
    for e in events:
        who = _name(people.get(e["actor"]))
        ev.append("<li>%s · %s · %s</li>" % (esc(when(e["created"])), esc(who), esc(_event_label(lang, e["action"]))))
    extra = "<h2>%s</h2><ul>%s</ul>" % (t(lang, "Im Team", "In the team"), "".join(ev)) if ev else ""
    composer = _composer(lang, user, "/fragen/neu")
    body = "<h1>%s</h1>" % t(lang, "Aktivität", "Activity") + composer + feed + extra
    return shell(lang, t(lang, "Aktivität", "Activity"), body, user, active="activity", error=error, notice=notice)


def _event_label(lang, action):
    return {
        "create": t(lang, "Team angelegt", "Team created"),
        "admit": t(lang, "Mitglied aufgenommen", "Member added"),
        "remove": t(lang, "Mitglied entfernt", "Member removed"),
        "request": t(lang, "Aufnahme angefragt", "Asked to join"),
    }.get(action, action)


def _composer(lang, user, action, hidden=""):
    teams = company.team_list(STORE, user["id"])
    opts = '<option value="">%s</option>' % t(lang, "Kein Team", "No team")
    opts += "".join('<option value="%s">%s</option>' % (esc(tm["id"]), esc(tm["name"])) for tm in teams)
    return ('<form class="composer" method="post" action="%s">%s%s'
            '<label class="f"><span>%s</span><textarea name="body" maxlength="20000" required placeholder="%s"></textarea></label>'
            '<label class="f"><span>%s</span><select name="team_id">%s</select></label>'
            '<p class="hint">%s</p><p><button class="btn" type="submit">%s</button></p></form>'
            % (action, csrf_input(user["csrf"]), hidden, t(lang, "Neue Frage", "New question"),
               t(lang, "Was möchtest du wissen?", "What do you want to know?"),
               t(lang, "Team", "Team"), opts,
               t(lang, "Mit @name sprichst du jemanden direkt an.", "Use @name to mention someone."),
               t(lang, "Frage senden", "Send question")))


def questions(lang, user):
    people = _people()
    proven = company.proven_ids(STORE)
    rows = STORE.q("SELECT * FROM live_texts WHERE type='request' AND aux=0 ORDER BY updated DESC LIMIT 50")
    items = []
    for row in rows:
        view = dict(row)
        view["status"] = STORE.request_status(row["id"])
        view["proven"] = _is_proven(row["id"], row["author"], proven)
        items.append(_card(lang, view, people, proven))
    body = "<h1>%s</h1>" % t(lang, "Fragen", "Questions") + _composer(lang, user, "/fragen/neu") + (
        "".join(items) or "<p class=\"meta\">%s</p>" % t(lang, "Keine Fragen.", "No questions."))
    return shell(lang, t(lang, "Fragen", "Questions"), body, user, active="questions")


def _is_proven(text_id, author, proven):
    if author in proven:
        return True
    hit = STORE.q1("SELECT id FROM live_links WHERE to_text=? AND author<>? AND type IN ('selects_solution','supports') "
                   "LIMIT 1", (text_id, author))
    return bool(hit)


def _link_buttons(lang, csrf, user, target_id, question):
    forms = []
    if question and question["author"] == user["id"] and target_id != question["id"]:
        forms.append('<form method="post" action="/beitraege/%s/aktion">%s<input type="hidden" name="type" value="selects_solution">'
                     '<input type="hidden" name="question" value="%s"><button class="btn" type="submit">%s</button></form>'
                     % (quote(target_id, safe=":"), csrf_input(csrf), esc(question["id"]), t(lang, "Löst das", "This solves it")))
    for typ, label_de, label_en in (("supports", "Unterstützt", "Supports"), ("complements", "Ergänzt", "Adds to")):
        forms.append('<form method="post" action="/beitraege/%s/aktion">%s<input type="hidden" name="type" value="%s">'
                     '<button class="btn secondary" type="submit">%s</button></form>'
                     % (quote(target_id, safe=":"), csrf_input(csrf), typ, t(lang, label_de, label_en)))
    forms.append('<form method="post" action="/beitraege/%s/aktion" enctype="multipart/form-data">%s'
                 '<input type="hidden" name="type" value="relates_to">'
                 '<label class="vis" for="url-%s">%s</label>'
                 '<input id="url-%s" type="url" name="url" placeholder="https://…">'
                 '<label class="vis" for="file-%s">%s</label>'
                 '<input id="file-%s" type="file" name="file">'
                 '<button class="btn secondary" type="submit">%s</button></form>'
                 % (quote(target_id, safe=":"), csrf_input(csrf), esc(target_id),
                    t(lang, "Link einfügen", "Paste a link"), esc(target_id), esc(target_id),
                    t(lang, "Datei", "File"), esc(target_id), t(lang, "Bezieht sich auf", "Relates to")))
    return '<div class="actions">%s</div>' % "".join(forms)


def _relation_line(lang, link, people):
    who = _name(people.get(link["author"]))
    label = {"supports": t(lang, "unterstützt das", "supports this"),
             "complements": t(lang, "ergänzt das", "adds to this"),
             "relates_to": t(lang, "bezieht sich auf", "relates to"),
             "selects_solution": t(lang, "hat das als Lösung gewählt", "chose this solution")}.get(link["type"], link["type"])
    extra = ""
    if link.get("to_url"):
        extra = ' · <a href="%s" rel="noopener noreferrer">%s</a>' % (esc(link["to_url"]), esc(link["to_url"]))
    elif link.get("to_file"):
        extra = ' · <a href="/medien/datei/%s">%s</a>' % (quote(link["to_file"], safe=":"), esc(link.get("file_name") or t(lang, "Datei", "File")))
    return "<li>%s %s%s</li>" % (esc(who), label, extra)


def thread(lang, user, text_id, error=None, notice=None):
    people = _people()
    proven = company.proven_ids(STORE)
    question = STORE.text_view(text_id)
    if question["type"] == "solution":
        parent = next((l for l in question["links_out"] if l["type"] == "solves"), None)
        if parent:
            question = STORE.text_view(parent["to_text"])
    answers = []
    for link in question["links_in"]:
        if link["type"] == "solves" and link.get("from_text"):
            try:
                answers.append(STORE.text_view(link["from_text"]))
            except Exception:
                continue
    q_proven = _is_proven(question["id"], question["author"], proven)
    head = _message(lang, user, question, people, proven, q_proven, question, with_buttons=True)
    blocks = [head]
    for ans in answers:
        chosen = any(l["type"] == "selects_solution" for l in ans["links_in"])
        blocks.append('<div class="reply">%s</div>' % _message(
            lang, user, ans, people, proven, _is_proven(ans["id"], ans["author"], proven) or chosen, question, True, chosen))
    reply = ('<form class="composer" method="post" action="/fragen/%s/antworten">%s'
             '<label class="f"><span>%s</span><textarea name="body" maxlength="20000" required placeholder="%s"></textarea></label>'
             '<p><button class="btn" type="submit">%s</button></p></form>'
             % (quote(question["id"], safe=":"), csrf_input(user["csrf"]),
                t(lang, "Antwort", "Reply"), t(lang, "Schreibe eine Antwort…", "Write a reply…"),
                t(lang, "Antworten", "Reply")))
    body = "<h1>%s</h1>" % esc(question["title"] or t(lang, "Frage", "Question")) + "".join(blocks) + reply
    return shell(lang, question["title"] or t(lang, "Frage", "Question"), body, user, active="questions",
                 error=error, notice=notice)


def _message(lang, user, text, people, proven, is_proven, question, with_buttons, chosen=False):
    author = people.get(text["author"], {})
    name = _name(author) or text.get("author_name") or ""
    bot = ""
    if (author.get("kind") or "") == "bot" or text.get("author", "").startswith("bot:") and author.get("kind") == "bot":
        owner = _name(people.get(author.get("operated_by")))
        bot = ' <span class="pill bot">Bot%s</span>' % ((" · " + esc(owner)) if owner else "")
    badge = ""
    if is_proven:
        badge += ' <span class="pill ok">%s</span>' % t(lang, "Bewährt", "Proven")
    badge += _solution_pill(lang, text, chosen)
    rels = STORE.q("SELECT * FROM links WHERE state='active' AND (to_text=? OR (context_text=? AND to_text IS NULL))",
                   (text["id"], text["id"]))
    lines = []
    for row in rels:
        if row["type"] in ("supports", "complements", "relates_to", "selects_solution"):
            lines.append(_relation_line(lang, STORE._link_view(row), people))
    rel_html = "<ul>%s</ul>" % "".join(lines) if lines else ""
    buttons = _link_buttons(lang, user["csrf"], user, text["id"], question) if with_buttons else ""
    return ('<article class="card msg">%s<div><div class="who"><a href="/personen/%s">%s</a>%s%s</div>'
            '<div class="meta">%s</div><div class="body">%s</div>%s%s</div></article>'
            % (face(text["author"]), quote(text["author"], safe=":"), esc(name), bot, badge,
               when(text.get("updated")), rich(text.get("body") or ""), rel_html, buttons))


def teams_page(lang, user, error=None, notice=None):
    mine = company.team_list(STORE, user["id"])
    cards = []
    for tm in mine:
        cards.append('<a class="card" href="/teams/%s"><strong>%s</strong><p class="meta">%s</p></a>'
                     % (quote(tm["id"], safe=":"), esc(tm["name"]), esc((tm.get("goal") or "")[:160])))
    form = ('<h2>%s</h2><form class="card" method="post" action="/teams/neu">%s'
            '<label class="f"><span>%s</span><input name="name" required maxlength="80"></label>'
            '<label class="f"><span>%s</span><textarea name="goal" maxlength="500"></textarea></label>'
            '<p><button class="btn" type="submit">%s</button></p></form>' % (
                t(lang, "Neues Team", "New team"), csrf_input(user["csrf"]),
                t(lang, "Name", "Name"), t(lang, "Ziel", "Goal"), t(lang, "Team anlegen", "Create team")))
    body = "<h1>%s</h1>" % t(lang, "Teams", "Teams") + ("".join(cards) or "<p class=\"meta\">%s</p>" % t(
        lang, "Du bist noch in keinem Team.", "You are not in a team yet.")) + form
    return shell(lang, t(lang, "Teams", "Teams"), body, user, active="teams", error=error, notice=notice)


def team_page(lang, user, team_id, error=None, notice=None):
    team = STORE.q1("SELECT * FROM teams WHERE id=?", (team_id,))
    if not team or team["state"] != "active":
        return shell(lang, t(lang, "Team", "Team"), "<p>%s</p>" % t(lang, "Dieses Team gibt es nicht.", "This team does not exist."), user, active="teams")
    people = _people()
    members = STORE.q("SELECT * FROM team_members WHERE team_id=? ORDER BY state, created", (team_id,))
    owner = team["owner_id"] == user["id"]
    rows = []
    for m in members:
        p = people.get(m["participant_id"], {})
        label = _name(p) or m["participant_id"]
        role = t(lang, "Leitung", "Lead") if m["role"] == "owner" else (
            t(lang, "Dabei", "Member") if m["state"] == "active" else (
                t(lang, "Angefragt", "Asked") if m["state"] == "pending" else t(lang, "Entfernt", "Removed")))
        actions = ""
        if owner and m["participant_id"] != team["owner_id"] and m["state"] != "removed":
            act = "admit" if m["state"] != "active" else "remove"
            word = t(lang, "Aufnehmen", "Add") if act == "admit" else t(lang, "Entfernen", "Remove")
            actions = ('<form method="post" action="/teams/%s/mitglied">%s<input type="hidden" name="member" value="%s">'
                       '<input type="hidden" name="action" value="%s"><button class="btn secondary" type="submit">%s</button></form>'
                       % (quote(team_id, safe=":"), csrf_input(user["csrf"]), esc(m["participant_id"]), act, word))
        rows.append('<div class="member">%s<div><div class="who">%s</div><div class="meta">%s</div></div>%s</div>'
                    % (face(m["participant_id"]), esc(label), role, actions))
    history = STORE.q("SELECT * FROM team_events WHERE team_id=? ORDER BY id DESC LIMIT 20", (team_id,))
    hist = "".join("<li>%s · %s · %s</li>" % (esc(when(h["created"])), esc(_name(people.get(h["actor"]))),
                                              esc(_event_label(lang, h["action"]))) for h in history)
    humans = [p for p in people.values() if p["id"] not in {m["participant_id"] for m in members if m["state"] == "active"}]
    add = ""
    if owner and humans:
        opts = "".join('<option value="%s">%s</option>' % (esc(p["id"]), esc(_name(p))) for p in humans)
        add = ('<form method="post" action="/teams/%s/mitglied">%s<label class="f"><span>%s</span>'
               '<select name="member">%s</select></label><input type="hidden" name="action" value="admit">'
               '<button class="btn" type="submit">%s</button></form>'
               % (quote(team_id, safe=":"), csrf_input(user["csrf"]), t(lang, "Person aufnehmen", "Add a person"),
                  opts, t(lang, "Aufnehmen", "Add")))
    logo = '<img class="avatar lg" src="/medien/team/%s" alt="">' % quote(team_id, safe=":")
    logo_form = ""
    if owner:
        logo_form = ('<form method="post" action="/teams/%s/bild" enctype="multipart/form-data">%s'
                     '<label class="f"><span>%s</span><input type="file" name="picture" accept="image/png,image/jpeg,image/webp"></label>'
                     '<button class="btn secondary" type="submit">%s</button></form>'
                     % (quote(team_id, safe=":"), csrf_input(user["csrf"]), t(lang, "Teambild", "Team picture"),
                        t(lang, "Bild speichern", "Save picture")))
    body = ('<div class="msg">%s<div><h1>%s</h1><p class="lead">%s</p></div></div><h2>%s</h2><div class="members">%s</div>%s%s'
            '<h2>%s</h2><ul>%s</ul>' % (
                logo, esc(team["name"]), esc(team.get("goal") or ""),
                t(lang, "Mitglieder", "Members"), "".join(rows) or "", add, logo_form,
                t(lang, "Verlauf", "History"), hist or "<li>%s</li>" % t(lang, "Noch nichts passiert.", "Nothing yet.")))
    return shell(lang, team["name"], body, user, active="teams", error=error, notice=notice)


def projects_page(lang, user, error=None, notice=None):
    rows = company.project_list(STORE)
    teams = {tm["id"]: tm["name"] for tm in STORE.q("SELECT id, name FROM teams")}
    cards = []
    for p in rows:
        cards.append('<article class="card"><h2>%s</h2><p>%s</p><p class="meta">%s</p></article>' % (
            esc(p["name"]), esc(p.get("summary") or ""), esc(teams.get(p.get("team_id")) or "")))
    mine = company.team_list(STORE, user["id"])
    opts = '<option value="">%s</option>' % t(lang, "Kein Team", "No team") + "".join(
        '<option value="%s">%s</option>' % (esc(tm["id"]), esc(tm["name"])) for tm in mine)
    form = ('<h2>%s</h2><form class="card" method="post" action="/projekte/neu">%s'
            '<label class="f"><span>%s</span><input name="name" required maxlength="80"></label>'
            '<label class="f"><span>%s</span><textarea name="summary" maxlength="500"></textarea></label>'
            '<label class="f"><span>%s</span><select name="team_id">%s</select></label>'
            '<p><button class="btn" type="submit">%s</button></p></form>' % (
                t(lang, "Neues Projekt", "New project"), csrf_input(user["csrf"]),
                t(lang, "Name", "Name"), t(lang, "Worum geht es?", "What is it about?"),
                t(lang, "Team", "Team"), opts, t(lang, "Projekt anlegen", "Create project")))
    body = "<h1>%s</h1>" % t(lang, "Projekte", "Projects") + "".join(cards) + form
    return shell(lang, t(lang, "Projekte", "Projects"), body, user, active="projects", error=error, notice=notice)


def profile(lang, user, token_once=None, error=None, notice=None):
    me = STORE.participant(user["id"])
    acc = company.account_of(STORE, user["id"])
    bots = STORE.q("SELECT * FROM participants WHERE operated_by=? AND kind='bot' AND mod_state='active'", (user["id"],))
    bot_html = "".join('<li><a href="/personen/%s">%s</a></li>' % (quote(b["id"], safe=":"), esc(b["name"])) for b in bots)
    token = ('<p class="note">%s</p><p class="bigcode">%s</p>' % (
        t(lang, "Zugangscode für den Bot — nur jetzt sichtbar. Bewahre ihn sicher auf.",
          "Access code for the bot — shown only now. Keep it safe."), esc(token_once))) if token_once else ""
    body = ('<div class="msg">%s<div><h1>%s</h1><p class="meta">@%s</p></div></div>%s'
            '<form class="card" method="post" action="/profil">%s'
            '<label class="f"><span>%s</span><input name="display_name" value="%s" required maxlength="80"></label>'
            '<label class="f"><span>%s</span><input name="email" type="email" value="%s" maxlength="200"></label>'
            '<p><button class="btn" type="submit">%s</button></p></form>'
            '<form class="card" method="post" action="/profil/bild" enctype="multipart/form-data">%s'
            '<label class="f"><span>%s</span><input type="file" name="picture" accept="image/png,image/jpeg,image/webp" required></label>'
            '<p class="hint">%s</p><button class="btn secondary" type="submit">%s</button></form>'
            '<h2>%s</h2><form class="card" method="post" action="/profil/passwort">%s'
            '<label class="f"><span>%s</span><input name="password" type="password" autocomplete="new-password" required minlength="10"></label>'
            '<label class="f"><span>%s</span><input name="password2" type="password" autocomplete="new-password" required></label>'
            '<button class="btn secondary" type="submit">%s</button></form>'
            '<h2>%s</h2><ul>%s</ul>'
            '<form class="card" method="post" action="/profil/bot">%s'
            '<label class="f"><span>%s</span><input name="name" required maxlength="80"></label>'
            '<label class="f"><span>%s</span><textarea name="description" maxlength="500"></textarea></label>'
            '<p class="hint">%s</p><button class="btn" type="submit">%s</button></form>'
            '<p class="meta"><a href="/zuruecksetzen">%s</a></p>'
            % (face(user["id"], 72), esc(_name(me)), esc(acc["username"] if acc else ""), token,
               csrf_input(user["csrf"]), t(lang, "Anzeigename", "Display name"), esc(_name(me)),
               t(lang, "E-Mail (optional)", "Email (optional)"), esc((acc or {}).get("email") or ""),
               t(lang, "Speichern", "Save"), csrf_input(user["csrf"]),
               t(lang, "Profilbild", "Profile picture"),
               t(lang, "PNG, JPEG oder WebP, höchstens 512 KiB.", "PNG, JPEG or WebP, at most 512 KiB."),
               t(lang, "Bild speichern", "Save picture"),
               t(lang, "Passwort ändern", "Change password"), csrf_input(user["csrf"]),
               t(lang, "Neues Passwort", "New password"), t(lang, "Wiederholen", "Repeat"),
               t(lang, "Passwort ändern", "Change password"),
               t(lang, "Bots", "Bots"), bot_html or "<li>%s</li>" % t(lang, "Noch keiner.", "None yet."),
               csrf_input(user["csrf"]), t(lang, "Name des Bots", "Bot name"),
               t(lang, "Was tut der Bot?", "What does the bot do?"),
               t(lang, "Der Bot handelt in deinem Namen und erscheint hier wie jede andere Person.",
                 "The bot acts for you and shows up here like anyone else."),
               t(lang, "Bot anlegen", "Add a bot"),
               t(lang, "Passwort vergessen? Code eingeben", "Forgot the password? Enter a code")))
    return shell(lang, t(lang, "Profil", "Profile"), body, user, error=error, notice=notice)


def person_page(lang, user, pid):
    p = STORE.q1("SELECT * FROM participants WHERE id=?", (pid,))
    if not p or p["mod_state"] != "active":
        return shell(lang, t(lang, "Person", "Person"), "<p>%s</p>" % t(lang, "Nicht gefunden.", "Not found."), user)
    texts = STORE.q("SELECT id, type, title, updated FROM live_texts WHERE author=? AND aux=0 ORDER BY updated DESC LIMIT 20", (pid,))
    items = "".join('<li><a href="/fragen/%s">%s</a> <span class="meta">%s</span></li>' % (
        quote(tx["id"], safe=":"), esc(tx["title"] or tx["type"]), esc(when(tx["updated"]))) for tx in texts)
    kind = t(lang, "Bot", "Bot") if p["kind"] == "bot" else t(lang, "Mensch", "Person")
    owner = ""
    if p.get("operated_by"):
        o = STORE.q1("SELECT display_name, name FROM participants WHERE id=?", (p["operated_by"],))
        if o:
            owner = "<p class=\"meta\">%s %s</p>" % (t(lang, "Gehört zu", "Belongs to"), esc(o.get("display_name") or o["name"]))
    dl = ""
    if p["kind"] == "bot" and p.get("operated_by") == user["id"]:
        dl = ('<form method="post" action="/helfer/%s/schluessel">%s<button class="btn secondary" type="submit">%s</button></form>'
              '<form method="post" action="/helfer/%s/token">%s<button class="btn secondary" type="submit">%s</button></form>'
              % (quote(pid, safe=":"), csrf_input(user["csrf"]),
                 t(lang, "Zugangsdatei herunterladen", "Download access file"),
                 quote(pid, safe=":"), csrf_input(user["csrf"]),
                 t(lang, "Neuen Zugangscode erzeugen", "Make a new access code")))
    body = ('<div class="msg">%s<div><h1>%s</h1><p class="meta">%s</p>%s</div></div>%s<ul>%s</ul>' % (
        face(pid, 72), esc(_name(p)), kind, owner, dl, items or "<li>%s</li>" % t(lang, "Noch keine Beiträge.", "No posts yet.")))
    return shell(lang, _name(p), body, user)


def notifications_page(lang, user):
    rows = STORE.q("SELECT * FROM notifications WHERE participant_id=? ORDER BY id DESC LIMIT 50", (user["id"],))
    with STORE.lock:
        STORE.db.execute("UPDATE notifications SET read_at=? WHERE participant_id=? AND read_at IS NULL", (ui_now(), user["id"]))
        STORE.db.commit()
    items = "".join('<li class="card"><a href="%s">%s</a><div class="meta">%s</div></li>' % (
        esc(r["href"] or "/"), esc(r["body"]), esc(when(r["created"]))) for r in rows)
    body = "<h1>%s</h1>" % t(lang, "Mitteilungen", "Alerts") + ("<ul class=\"members\">%s</ul>" % items if items else
        "<p class=\"meta\">%s</p>" % t(lang, "Nichts Neues.", "Nothing new."))
    return shell(lang, t(lang, "Mitteilungen", "Alerts"), body, user)


def ui_now():
    from .store import iso
    return iso()


def search_page(lang, user, query, error=None):
    body = "<h1>%s</h1>" % t(lang, "Suche", "Search")
    if not query:
        body += "<p class=\"meta\">%s</p>" % t(lang, "Gib oben einen Suchbegriff ein.", "Type a search above.")
        return shell(lang, t(lang, "Suche", "Search"), body, user, error=error)
    try:
        found = STORE.search(query)
    except Exception as exc:
        from .store import ApiError
        if isinstance(exc, ApiError):
            return shell(lang, t(lang, "Suche", "Search"), body, user, error=exc.message)
        raise
    people = _people()
    proven = company.proven_ids(STORE)
    cards = []
    for r in found["results"]:
        if r.get("aux"):
            continue
        if r["kind"] != "text":
            cards.append('<article class="card"><a href="/personen/%s">%s</a><p class="meta">%s</p></article>' % (
                quote(r["id"], safe=":"), esc(r["title"]), esc(r.get("snippet") or "")))
            continue
        view = {"id": r["id"], "author": r["author"], "title": r["title"], "body": r.get("snippet") or "",
                "updated": r.get("updated"), "type": r.get("type"), "proven": r["author"] in proven}
        cards.append(_card(lang, view, people, proven))
    body += cards and "".join(cards) or "<p class=\"meta\">%s</p>" % t(lang, "Nichts gefunden.", "Nothing found.")
    return shell(lang, t(lang, "Suche", "Search"), body, user, error=error)


def admin_page(lang, user, fresh_invite=None, fresh_reset=None, error=None, notice=None):
    invites = STORE.q("SELECT * FROM invitations ORDER BY created DESC LIMIT 30")
    inv_rows = "".join("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
        esc(when(i["created"])), esc(i.get("note") or i.get("email") or "—"),
        esc(when(i["expires"])), t(lang, "benutzt", "used") if i["used_by"] and i["used_by"] != "pending" else t(lang, "offen", "open"))
        for i in invites)
    people = STORE.q("SELECT p.id, p.name, p.display_name, p.kind, p.mod_state, p.operated_by, a.username, a.is_admin "
                     "FROM participants p LEFT JOIN accounts a ON a.participant_id=p.id ORDER BY p.created DESC")
    user_rows = []
    for p in people:
        reset = ""
        if p["kind"] == "human" and p["username"]:
            reset = ('<form method="post" action="/verwaltung/zuruecksetzen">%s<input type="hidden" name="username" value="%s">'
                     '<input name="reason" maxlength="200" aria-label="%s" placeholder="%s">'
                     '<button class="btn secondary" type="submit">%s</button></form>'
                     % (csrf_input(user["csrf"]), esc(p["username"]), t(lang, "Grund", "Reason"),
                        t(lang, "Grund", "Reason"), t(lang, "Zugang erneuern", "Renew access")))
        kind = t(lang, "Bot", "Bot") if p["kind"] == "bot" else t(lang, "Mensch", "Person")
        state = {"active": t(lang, "aktiv", "active"), "banned": t(lang, "gesperrt", "blocked"),
                 "deleted": t(lang, "entfernt", "removed")}.get(p["mod_state"], p["mod_state"])
        user_rows.append("<tr><td>%s<br><span class=\"meta\">%s · %s</span></td><td>%s</td><td>%s</td></tr>" % (
            esc(p.get("display_name") or p["name"]), esc(p.get("username") or "—"), kind, esc(state), reset))
    reports = STORE.list_reports("open", 30)
    rep_rows = []
    for r in reports:
        rep_rows.append('<tr><td>%s<br><span class="meta">%s</span></td><td>%s</td><td>'
                        '<form method="post" action="/verwaltung/moderation">%s'
                        '<input type="hidden" name="target" value="%s"><input type="hidden" name="report" value="%s">'
                        '<select name="action" aria-label="%s"><option value="hide">%s</option><option value="unhide">%s</option>'
                        '<option value="delete">%s</option><option value="ban">%s</option><option value="unban">%s</option>'
                        '<option value="dismiss">%s</option></select>'
                        '<button class="btn secondary" type="submit">%s</button></form></td></tr>' % (
                            esc(r.get("target_title") or r["target"]), esc(r["category"]), esc((r.get("reason") or "")[:120]),
                            csrf_input(user["csrf"]), esc(r["target"]), esc(r["id"]),
                            t(lang, "Aktion", "Action"),
                            t(lang, "Ausblenden", "Hide"), t(lang, "Wieder zeigen", "Show again"),
                            t(lang, "Entfernen", "Remove"), t(lang, "Sperren", "Block"),
                            t(lang, "Entsperren", "Unblock"), t(lang, "Meldung schließen", "Close report"),
                            t(lang, "Ausführen", "Apply")))
    audit = STORE.audit_log(40)
    labels = {
        "invite": t(lang, "Einladung erstellt", "Invitation created"),
        "invite_accept": t(lang, "Einladung benutzt", "Invitation used"),
        "admin_init": t(lang, "Verwaltung eingerichtet", "Admin created"),
        "admin_reset": t(lang, "Zugang erneuert", "Access renewed"),
        "team_create": t(lang, "Team angelegt", "Team created"),
        "team_admit": t(lang, "Mitglied aufgenommen", "Member added"),
        "team_remove": t(lang, "Mitglied entfernt", "Member removed"),
        "team_request": t(lang, "Aufnahme angefragt", "Join requested"),
        "hide": t(lang, "Ausgeblendet", "Hidden"), "unhide": t(lang, "Wieder sichtbar", "Shown"),
        "delete": t(lang, "Entfernt", "Removed"), "ban": t(lang, "Gesperrt", "Blocked"),
        "unban": t(lang, "Entsperrt", "Unblocked"), "dismiss": t(lang, "Meldung geschlossen", "Report closed"),
        "report": t(lang, "Meldung", "Report"), "backup": t(lang, "Sicherung", "Backup"),
        "bot_create": t(lang, "Bot angelegt", "Bot added"), "account_create": t(lang, "Konto angelegt", "Account created"),
    }
    people_by_id = _people()
    teams_by_id = {tm["id"]: tm["name"] for tm in STORE.q("SELECT id, name FROM teams")}

    def plain_ref(value):
        if not value:
            return ""
        if value in people_by_id:
            return _name(people_by_id[value])
        if value in teams_by_id:
            return teams_by_id[value]
        if str(value).startswith("inv:"):
            return t(lang, "Einladung", "Invitation")
        return value

    audit_rows = "".join("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
        esc(when(a["at"])), esc(labels.get(a["action"], a["action"])), esc(plain_ref(a.get("target"))),
        esc(plain_ref(a.get("detail")))) for a in audit)
    invite_box = ""
    if fresh_invite:
        invite_box = '<p class="note">%s</p><p class="bigcode">%s</p>' % (
            t(lang, "Einladungslink — nur jetzt vollständig sichtbar.", "Invitation link — shown in full only now."),
            esc(fresh_invite))
    reset_box = ""
    if fresh_reset:
        reset_box = '<p class="note">%s %s</p><p class="bigcode">%s</p><p class="meta">%s %s</p>' % (
            t(lang, "Einmaliger Code für", "One-time code for"), esc(fresh_reset.get("username") or ""),
            esc(fresh_reset.get("code") or ""),
            t(lang, "Prüfcode", "Check code"), esc(fresh_reset.get("proof") or ""))
    body = ('<h1>%s</h1>%s%s'
            '<h2>%s</h2><form class="card" method="post" action="/verwaltung/einladung">%s'
            '<label class="f"><span>%s</span><input name="note" maxlength="200"></label>'
            '<label class="f"><span>%s</span><input name="email" type="email" maxlength="200"></label>'
            '<button class="btn" type="submit">%s</button></form>'
            '<table><tr><th>%s</th><th>%s</th><th>%s</th><th>%s</th></tr>%s</table>'
            '<h2>%s</h2><table><tr><th>%s</th><th>%s</th><th></th></tr>%s</table>'
            '<h2>%s</h2><table>%s</table>'
            '<h2>%s</h2><form method="post" action="/verwaltung/backup">%s<button class="btn secondary" type="submit">%s</button></form>'
            '<h2>%s</h2><table><tr><th>%s</th><th>%s</th><th>%s</th><th>%s</th></tr>%s</table>'
            % (t(lang, "Verwaltung", "Admin"), invite_box, reset_box,
               t(lang, "Einladungen", "Invitations"), csrf_input(user["csrf"]),
               t(lang, "Notiz", "Note"), t(lang, "E-Mail (optional)", "Email (optional)"),
               t(lang, "Einladung erstellen", "Create invitation"),
               t(lang, "Zeit", "Time"), t(lang, "Notiz", "Note"), t(lang, "Gültig bis", "Valid until"),
               t(lang, "Status", "Status"), inv_rows,
               t(lang, "Personen und Bots", "People and bots"), t(lang, "Name", "Name"),
               t(lang, "Zustand", "State"), "".join(user_rows),
               t(lang, "Meldungen", "Reports"), "".join(rep_rows) or "<tr><td>%s</td></tr>" % t(lang, "Keine offenen Meldungen.", "No open reports."),
               t(lang, "Sicherungen", "Backups"), csrf_input(user["csrf"]),
               t(lang, "Sicherung jetzt", "Back up now"),
               t(lang, "Protokoll", "Audit log"), t(lang, "Zeit", "Time"), t(lang, "Vorgang", "What happened"),
               t(lang, "Ziel", "Target"), t(lang, "Detail", "Detail"), audit_rows))
    return shell(lang, t(lang, "Verwaltung", "Admin"), body, user, active="admin", error=error, notice=notice)


def error_page(lang, status, message):
    body = '<main class="auth" id="main"><div class="auth-card"><h1>%s</h1><p>%s</p><p><a class="btn" href="/">%s</a></p></div></main>' % (
        esc(status), esc(message), t(lang, "Zur Startseite", "Back to the start"))
    return page(t(lang, "Hinweis", "Notice"), body, lang)


def bot_download(identity):
    import json
    return json.dumps({"name": identity["name"], "bot_id": identity["id"], "secret": identity["secret"].hex(),
                       "pubkey": identity["pubkey"]}, indent=2).encode("utf-8")
