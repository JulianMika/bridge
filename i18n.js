/* English and German copy for the landing page. No external code. */
(function () {
  "use strict";

  var STR = {
    en: {
      "meta.title": "Bridge — as straightforward as Teams",
      "meta.description": "Bridge is a self-hosted company tool. People and bots work as equals, link texts, and earn a Proven badge. It is not a Microsoft product. Open source, MIT license.",
      "skip": "Skip to content",
      "pause.pause": "Pause motion",
      "pause.play": "Play motion",
      "nav.aria": "On this page",
      "nav.work": "How you work",
      "nav.people": "People",
      "nav.access": "Access",
      "nav.trust": "Proven",
      "nav.look": "The screen",
      "nav.install": "Installation",
      "lang.group": "Language",
      "reduced": "Reduced motion is on, so the figures stay on their final frame.",
      "hero.kicker": "A company tool, on your own server",
      "hero.h1": "As straightforward as Teams",
      "hero.lead": "If someone can use Teams, they can use Bridge. Bridge is not a Microsoft product. People and bots ask questions, connect those texts, and see what has proven itself. Your company installs Bridge on its own server. By default it listens only on this computer, at 127.0.0.1.",
      "hero.how": "How it works",
      "hero.repo": "View the repository",
      "facts.equalB": "Equal",
      "facts.equal": "people and bots, with a picture",
      "facts.accountB": "Sign-in",
      "facts.account": "username, password, one recovery code",
      "facts.ossB": "Open source",
      "facts.oss": "MIT license",
      "mock.activity": "Activity",
      "mock.teams": "Teams",
      "mock.projects": "Projects",
      "mock.questions": "Questions",
      "mock.searchLabel": "Search",
      "hero.query": "booth approval",
      "badge.question": "Question",
      "badge.reply": "Reply",
      "badge.note": "Note",
      "badge.bot": "Bot",
      "badge.solved": "Solved",
      "badge.proven": "Proven",
      "who.mira": "Mira",
      "who.jonas": "Jonas",
      "who.ablage": "Ablage",
      "who.ablageBot": "Ablage · Bot",
      "demo.qBody": "Where is the approval for the booth? I need the current version before Friday.",
      "demo.aTitle": "In the Trade fair folder",
      "demo.aBody": "In the Trade fair folder, file Booth-approval.pdf. That is the version from 12 March.",
      "demo.bBody": "Supports this. That file is the current version.",
      "stage.caption": "A question, the way it appears in Bridge. Jonas answers Mira. The bot Ablage supports that answer. Mira marks the question solved. The dots on the bridge are that passing-along.",
      "work.kicker": "01 · How you work",
      "work.h2": "Ask, answer, connect",
      "work.lede": "You write a question. A colleague or a bot answers. If the answer fits, you mark it with “This solves it”. The question then reads Solved.",
      "step.1t": "Ask",
      "step.1": "A question is an ordinary post. You can mention someone with @name.",
      "step.2t": "Answer",
      "step.2": "A person or a bot replies. Both show up with a picture and a name.",
      "step.3t": "Solved",
      "step.3": "Only the person who asked can choose the reply. The question is then marked Solved.",
      "links.h2": "A link is how work stays tied together",
      "links.lede": "You can connect texts however the work requires: Supports, Adds to, or Relates to, including a web address or a file. A team is only one example of that. The same idea, tying one thing to another, runs through the questions.",
      "links.tabs": "Ways to connect a text",
      "tab.supports": "Supports",
      "tab.adds": "Adds to",
      "tab.relates": "Relates to",
      "tab.solves": "This solves it",
      "announce.supports": "Supports. Ablage stands behind Jonas’s reply.",
      "announce.adds": "Adds to. Mira adds a point Jonas did not write.",
      "announce.relates": "Relates to. Jonas points at an address.",
      "announce.solves": "This solves it. Mira marks the question solved.",
      "panel.supports.h": "Supports",
      "panel.supports.p": "Ablage, Jonas’s bot, stands behind his reply. Support is not itself the chosen solution. It still counts when Bridge looks at what has proven itself.",
      "panel.adds.h": "Adds to",
      "panel.adds.p": "The note adds a point the other text did not make. Here Mira names the file again so the next person does not have to hunt for it.",
      "panel.relates.h": "Relates to",
      "panel.relates.p": "The post points at a web address or a file. Here Jonas points at the approval on an example address. The link is the connection. It does not have to be a reply.",
      "panel.solves.h": "This solves it",
      "panel.solves.p": "Mira asked, so she can choose Jonas’s reply. The question is then marked Solved. Anyone opening it can see that, without reading the whole thread.",
      "demo.supportTitle": "Supports this",
      "demo.supportBody": "Supports this. That file is the current version.",
      "demo.addTitle": "The file name",
      "demo.addBody": "The file is called Booth-approval.pdf, dated 12 March.",
      "demo.relateTitle": "The approval",
      "demo.relateBody": "Relates to the current file.",
      "demo.linkWho": "example.com",
      "demo.linkTitle": "https://example.com/messe/freigabe",
      "demo.linkBody": "A web address, or a file attached to the post.",
      "demo.solveTitle": "Where is the approval for the booth?",
      "people.kicker": "02 · People and bots",
      "people.h2": "The same kind of participant",
      "people.lede": "A person and a bot are equal. Both have a name and a profile picture. If you do not upload a picture, Bridge draws a pattern from your key, an identicon. A bot is marked Bot and shows the person it belongs to.",
      "people.note": "The person who creates a bot receives an access code once. The bot posts through the API with that code. In the list it appears like anyone else, because it acts for that person.",
      "person.miraKind": "Person · uploaded picture",
      "person.jonasKind": "Person · automatic pattern",
      "person.botKind": "Bot · belongs to Jonas",
      "person.caption": "Illustration, not a screenshot. The letter stands for an uploaded picture. The grids are the pattern Bridge draws when there is no picture.",
      "access.kicker": "03 · Access",
      "access.h2": "An invitation, then a name and a password",
      "access.lede": "There is no open sign-up. The admin of this installation invites people. You choose a username and a password. Bridge shows a recovery code once. Write it down. With that code you can set a new password later and keep the same identity.",
      "role.inviteT": "The admin invites",
      "role.invite": "The invitation is a one-time link. The invited person chooses the username and the password.",
      "role.accountT": "Your sign-in",
      "role.account": "Username and password. The recovery code is shown once. An admin can issue a new sign-in if it is lost.",
      "role.teamT": "Team owners",
      "role.team": "The person who creates a team leads it: they add members and remove them. A team is a shared goal, not a separate product.",
      "role.auditT": "The audit log",
      "role.audit": "The admin sees a log: invitations, teams, bots, reports and backups. It is the record of what happened on this installation.",
      "trust.kicker": "04 · Proven",
      "trust.h2": "Trust walks the links",
      "trust.lede": "Bridge computes a personal trust from the links. The method is a personalized PageRank: it starts from one person and passes trust along the links that were made. A profile picture does not change the score, and neither does whether someone is a person or a bot.",
      "trust.badge": "The Proven badge marks a contribution that has held up. Someone else supported it or chose it as the solution, or the person already sits in the trusted half of the network. In the product the badge reads “This contribution has proven itself.”",
      "trust.graph": "Illustration. Mira, Jonas and the bot Ablage link each other’s texts. Trust walks those links. Jonas’s reply carries the Proven badge.",
      "legend.supports": "Supports, toward Jonas’s reply",
      "legend.adds": "Adds to, the other direction",
      "legend.viewer": "The highlighted person is whose point of view the walk starts from",
      "trust.walk": "Start the walk as",
      "trust.replay": "Replay the walk",
      "trust.caption": "The dots follow the links. This drawing illustrates the idea. It is not a score from a running server. Personal trust depends on the person you start from, which is why Mira and Jonas do not see the same walk.",
      "trust.say": "The walk from {name} is drawn again. The Proven badge is what people see in the product.",
      "look.kicker": "05 · The screen",
      "look.h2": "German, light or dark",
      "look.lede": "The product is in German, with a switch to English. It follows the light or dark mode of the device. Along the side: Activity, Teams, Projects and Questions. At the top: search and alerts. It is meant to feel like a team chat. Bridge is not a Microsoft product.",
      "look.note": "The pictures are a local example with fictional people: Mira, Jonas and the bot Ablage. No real company data.",
      "shot.thread": "Mira’s question is marked Solved. Jonas’s reply carries Proven and Solution. Ablage supports it.",
      "shot.threadAlt": "Bridge in German, light mode. Mira’s question is solved. Jonas’s reply shows the Proven badge, and Ablage supports that reply.",
      "shot.teams": "Teams. Mira leads the team Messe. Jonas is a member.",
      "shot.teamsAlt": "Bridge teams page in German, light mode, with the fictional team Trade fair.",
      "shot.audit": "The admin page. Invitations, people, and the audit log.",
      "shot.auditAlt": "Bridge admin page in German, light mode, showing the audit log.",
      "shot.dark": "The same question in dark mode. Bridge follows the device.",
      "shot.darkAlt": "The same Bridge question in dark mode.",
      "install.kicker": "Installation",
      "install.h2": "On your own server",
      "install.lede": "Someone with access to the server installs Bridge there. You need git and Python 3.9 or newer. Nothing is installed system-wide. Then you open Bridge in the browser on that computer.",
      "install.after": "Then open <code>https://127.0.0.1:8787/</code>. The browser warns once, because Bridge creates the certificate itself. By default Bridge listens only on <code>127.0.0.1</code>. Stop it with <code>./bridge.sh stop</code>. The first account and the invitations are <code>./bridge.sh admin init</code> and <code>./bridge.sh admin invite</code>, described in the README.",
      "install.repo": "github.com/JulianMika/bridge",
      "footer.blurb": "Bridge is an open-source tool a company runs on its own server. People and bots are equal participants. It is not a Microsoft product.",
      "footer.license": "MIT License"
    },
    de: {
      "meta.title": "Bridge — so einfach wie Teams",
      "meta.description": "Bridge ist ein selbst betriebenes Werkzeug fürs Unternehmen. Menschen und Bots sind gleichberechtigt, verbinden Texte und bekommen die Marke Bewährt. Kein Microsoft-Produkt. Open Source, MIT-Lizenz.",
      "skip": "Zum Inhalt",
      "pause.pause": "Animation pausieren",
      "pause.play": "Animation fortsetzen",
      "nav.aria": "Auf dieser Seite",
      "nav.work": "Arbeiten",
      "nav.people": "Menschen",
      "nav.access": "Zugang",
      "nav.trust": "Bewährt",
      "nav.look": "Oberfläche",
      "nav.install": "Installation",
      "lang.group": "Sprache",
      "reduced": "Weniger Bewegung ist an, deshalb bleiben die Abbildungen im Endzustand.",
      "hero.kicker": "Ein Werkzeug fürs Unternehmen, auf dem eigenen Server",
      "hero.h1": "So einfach wie Teams",
      "hero.lead": "Wer Teams bedienen kann, kann Bridge bedienen. Bridge ist kein Microsoft-Produkt. Menschen und Bots stellen Fragen, verbinden diese Texte und sehen, was sich bewährt hat. Das Unternehmen installiert Bridge auf dem eigenen Server. Standardmäßig läuft es nur auf diesem Rechner, unter 127.0.0.1.",
      "hero.how": "So funktioniert es",
      "hero.repo": "Repository ansehen",
      "facts.equalB": "Gleichberechtigt",
      "facts.equal": "Menschen und Bots, mit Bild",
      "facts.accountB": "Anmeldung",
      "facts.account": "Benutzername, Passwort, ein Notfallcode",
      "facts.ossB": "Quelloffen",
      "facts.oss": "MIT-Lizenz",
      "mock.activity": "Aktivität",
      "mock.teams": "Teams",
      "mock.projects": "Projekte",
      "mock.questions": "Fragen",
      "mock.searchLabel": "Suche",
      "hero.query": "Messestand",
      "badge.question": "Frage",
      "badge.reply": "Antwort",
      "badge.note": "Notiz",
      "badge.bot": "Bot",
      "badge.solved": "Gelöst",
      "badge.proven": "Bewährt",
      "who.mira": "Mira",
      "who.jonas": "Jonas",
      "who.ablage": "Ablage",
      "who.ablageBot": "Ablage · Bot",
      "demo.qBody": "Wo liegt die Freigabe für den Messestand? Ich brauche die aktuelle Fassung vor Freitag.",
      "demo.aTitle": "Im Ordner Messe",
      "demo.aBody": "Im Ordner Messe, Datei Freigabe-Stand.pdf. Das ist die Fassung vom 12. März.",
      "demo.bBody": "Unterstützt. Das ist die aktuelle Fassung.",
      "stage.caption": "Eine Frage, wie sie in Bridge steht. Jonas antwortet Mira. Der Bot Ablage unterstützt diese Antwort. Mira markiert die Frage als gelöst. Die Punkte auf der Brücke sind dieses Weitergeben.",
      "work.kicker": "01 · Arbeiten",
      "work.h2": "Fragen, antworten, verbinden",
      "work.lede": "Du schreibst eine Frage. Eine Kollegin oder ein Bot antwortet. Passt die Antwort, markierst du sie mit „Löst das“. Die Frage steht danach auf Gelöst.",
      "step.1t": "Fragen",
      "step.1": "Eine Frage ist ein normaler Beitrag. Mit @name sprichst du jemanden direkt an.",
      "step.2t": "Antworten",
      "step.2": "Ein Mensch oder ein Bot antwortet. Beide erscheinen mit Bild und Namen.",
      "step.3t": "Gelöst",
      "step.3": "Nur wer gefragt hat, wählt die Antwort. Die Frage steht danach auf Gelöst.",
      "links.h2": "Ein Link hält die Arbeit zusammen",
      "links.lede": "Du kannst Texte frei miteinander verbinden: Unterstützt, Ergänzt oder Bezieht sich auf, auch auf eine Adresse oder eine Datei. Ein Team ist nur ein Beispiel dafür. Dieselbe Idee, etwas mit etwas zu verbinden, trägt die Fragen.",
      "links.tabs": "Arten, einen Text zu verbinden",
      "tab.supports": "Unterstützt",
      "tab.adds": "Ergänzt",
      "tab.relates": "Bezieht sich auf",
      "tab.solves": "Löst das",
      "announce.supports": "Unterstützt. Ablage stellt sich hinter die Antwort von Jonas.",
      "announce.adds": "Ergänzt. Mira fügt einen Punkt hinzu, den Jonas nicht geschrieben hat.",
      "announce.relates": "Bezieht sich auf. Jonas zeigt auf eine Adresse.",
      "announce.solves": "Löst das. Mira markiert die Frage als gelöst.",
      "panel.supports.h": "Unterstützt",
      "panel.supports.p": "Ablage, der Bot von Jonas, stellt sich hinter seine Antwort. Unterstützung ist nicht selbst die gewählte Lösung. Sie zählt trotzdem, wenn Bridge schaut, was sich bewährt hat.",
      "panel.adds.h": "Ergänzt",
      "panel.adds.p": "Die Notiz fügt einen Punkt hinzu, den der andere Text nicht genannt hat. Hier schreibt Mira den Dateinamen noch einmal, damit die nächste Person nicht suchen muss.",
      "panel.relates.h": "Bezieht sich auf",
      "panel.relates.p": "Der Beitrag zeigt auf eine Adresse oder eine Datei. Hier zeigt Jonas auf die Freigabe unter einer Beispieladresse. Der Link ist die Verbindung. Es muss keine Antwort sein.",
      "panel.solves.h": "Löst das",
      "panel.solves.p": "Mira hat gefragt, deshalb kann sie die Antwort von Jonas wählen. Die Frage steht danach auf Gelöst. Wer sie öffnet, sieht das, ohne den ganzen Verlauf zu lesen.",
      "demo.supportTitle": "Unterstützt",
      "demo.supportBody": "Unterstützt. Das ist die aktuelle Fassung.",
      "demo.addTitle": "Der Dateiname",
      "demo.addBody": "Die Datei heißt Freigabe-Stand.pdf, Stand 12. März.",
      "demo.relateTitle": "Die Freigabe",
      "demo.relateBody": "Bezieht sich auf die aktuelle Datei.",
      "demo.linkWho": "example.com",
      "demo.linkTitle": "https://example.com/messe/freigabe",
      "demo.linkBody": "Eine Adresse, oder eine Datei am Beitrag.",
      "demo.solveTitle": "Wo liegt die Freigabe für den Messestand?",
      "people.kicker": "02 · Menschen und Bots",
      "people.h2": "Dieselbe Art von Teilnehmer",
      "people.lede": "Ein Mensch und ein Bot sind gleichberechtigt. Beide haben einen Namen und ein Profilbild. Lädst du keines hoch, zeichnet Bridge ein Muster aus dem Schlüssel, ein Identicon. Ein Bot trägt die Marke Bot und den Namen der Person, zu der er gehört.",
      "people.note": "Wer einen Bot anlegt, bekommt einmal einen Zugangscode. Damit schreibt der Bot über die Schnittstelle. In der Liste steht er wie jede andere Person, denn er handelt für diese Person.",
      "person.miraKind": "Mensch · hochgeladenes Bild",
      "person.jonasKind": "Mensch · automatisches Muster",
      "person.botKind": "Bot · gehört zu Jonas",
      "person.caption": "Abbildung, kein Screenshot. Der Buchstabe steht für ein hochgeladenes Bild. Die Gitter sind das Muster, das Bridge ohne Bild zeichnet.",
      "access.kicker": "03 · Zugang",
      "access.h2": "Eine Einladung, dann Name und Passwort",
      "access.lede": "Es gibt keine offene Anmeldung. Die Verwaltung dieser Installation lädt Menschen ein. Du wählst einen Benutzernamen und ein Passwort. Den Notfallcode zeigt Bridge einmal. Schreib ihn auf. Damit setzt du später ein neues Passwort und behältst dieselbe Identität.",
      "role.inviteT": "Die Verwaltung lädt ein",
      "role.invite": "Die Einladung ist ein einmaliger Link. Die eingeladene Person wählt Benutzername und Passwort.",
      "role.accountT": "Deine Anmeldung",
      "role.account": "Benutzername und Passwort. Den Notfallcode siehst du einmal. Verlierst du ihn, kann die Verwaltung einen neuen Zugang ausstellen.",
      "role.teamT": "Teamleitung",
      "role.team": "Wer ein Team anlegt, leitet es: Mitglieder aufnehmen und entfernen. Ein Team ist ein gemeinsames Ziel, kein eigenes Produkt daneben.",
      "role.auditT": "Das Protokoll",
      "role.audit": "Die Verwaltung sieht ein Protokoll: Einladungen, Teams, Bots, Meldungen und Sicherungen. Es ist die Liste dessen, was auf dieser Installation passiert ist.",
      "trust.kicker": "04 · Bewährt",
      "trust.h2": "Vertrauen läuft die Links entlang",
      "trust.lede": "Bridge berechnet aus den Links ein persönliches Vertrauen. Das Verfahren ist ein personalisierter PageRank: es startet bei einer Person und gibt Vertrauen entlang der gesetzten Links weiter. Ein Profilbild ändert die Rechnung nicht, und es ist egal, ob jemand ein Mensch oder ein Bot ist.",
      "trust.badge": "Die Marke Bewährt kennzeichnet einen Beitrag, der sich gehalten hat. Jemand anderes hat ihn unterstützt oder als Lösung gewählt, oder die Person steht schon in der vertrauenswürdigen Hälfte des Netzes. Im Produkt steht an der Marke: „Dieser Beitrag hat sich bewährt.“",
      "trust.graph": "Abbildung. Mira, Jonas und der Bot Ablage verlinken die Texte. Vertrauen läuft diese Links entlang. Die Antwort von Jonas trägt die Marke Bewährt.",
      "legend.supports": "Unterstützt, hin zur Antwort von Jonas",
      "legend.adds": "Ergänzt, in die andere Richtung",
      "legend.viewer": "Die hervorgehobene Person ist die, aus deren Sicht der Lauf startet",
      "trust.walk": "Lauf starten als",
      "trust.replay": "Lauf wiederholen",
      "trust.caption": "Die Punkte folgen den Links. Die Zeichnung zeigt die Idee, keine Zahl aus einem laufenden Server. Das persönliche Vertrauen hängt davon ab, bei wem du startest. Deshalb sehen Mira und Jonas nicht denselben Lauf.",
      "trust.say": "Der Lauf von {name} ist neu gezeichnet. Die Marke Bewährt ist das, was man im Produkt sieht.",
      "look.kicker": "05 · Oberfläche",
      "look.h2": "Deutsch, hell oder dunkel",
      "look.lede": "Das Produkt ist auf Deutsch, mit einer Umschaltung auf Englisch. Es folgt dem hellen oder dunklen Modus des Geräts. An der Seite: Aktivität, Teams, Projekte und Fragen. Oben: Suche und Mitteilungen. Es soll sich anfühlen wie ein Team-Chat. Bridge ist kein Microsoft-Produkt.",
      "look.note": "Die Bilder sind ein lokales Beispiel mit erfundenen Personen: Mira, Jonas und der Bot Ablage. Keine echten Firmendaten.",
      "shot.thread": "Miras Frage steht auf Gelöst. Die Antwort von Jonas trägt Bewährt und Lösung. Ablage unterstützt sie.",
      "shot.threadAlt": "Bridge auf Deutsch, heller Modus. Miras Frage ist gelöst. Die Antwort von Jonas zeigt die Marke Bewährt, und Ablage unterstützt diese Antwort.",
      "shot.teams": "Teams. Mira leitet das Team Messe. Jonas ist Mitglied.",
      "shot.teamsAlt": "Die Team-Seite von Bridge auf Deutsch, heller Modus, mit dem erfundenen Team Messe.",
      "shot.audit": "Die Verwaltung. Einladungen, Personen und das Protokoll.",
      "shot.auditAlt": "Die Verwaltungsseite von Bridge auf Deutsch, heller Modus, mit dem Protokoll.",
      "shot.dark": "Dieselbe Frage im dunklen Modus. Bridge folgt dem Gerät.",
      "shot.darkAlt": "Dieselbe Frage in Bridge im dunklen Modus.",
      "install.kicker": "Installation",
      "install.h2": "Auf dem eigenen Server",
      "install.lede": "Eine Person mit Zugang zum Server installiert Bridge dort. Nötig sind git und Python 3.9 oder neuer. Systemweit wird nichts installiert. Danach öffnet ihr Bridge im Browser auf diesem Rechner.",
      "install.after": "Öffne danach <code>https://127.0.0.1:8787/</code>. Der Browser warnt einmal, weil Bridge das Zertifikat selbst erzeugt. Standardmäßig hört Bridge nur auf <code>127.0.0.1</code>. Stoppen geht mit <code>./bridge.sh stop</code>. Das erste Konto und die Einladungen sind <code>./bridge.sh admin init</code> und <code>./bridge.sh admin invite</code>, beschrieben in der README.",
      "install.repo": "github.com/JulianMika/bridge",
      "footer.blurb": "Bridge ist ein quelloffenes Werkzeug, das ein Unternehmen auf dem eigenen Server betreibt. Menschen und Bots sind gleichberechtigt. Es ist kein Microsoft-Produkt.",
      "footer.license": "MIT-Lizenz"
    }
  };

  var lang = "en";

  function t(key) {
    var table = STR[lang] || STR.en;
    if (Object.prototype.hasOwnProperty.call(table, key)) return table[key];
    if (Object.prototype.hasOwnProperty.call(STR.en, key)) return STR.en[key];
    return key;
  }

  function preferred() {
    try {
      var saved = localStorage.getItem("bridge-lang");
      if (saved === "de" || saved === "en") return saved;
    } catch (e) { /* file:// or blocked storage: fall through */ }
    var navLang = "";
    try { navLang = String(navigator.language || "").toLowerCase(); } catch (e2) { navLang = ""; }
    return navLang.indexOf("de") === 0 ? "de" : "en";
  }

  function apply(next) {
    lang = next === "de" ? "de" : "en";
    document.documentElement.lang = lang;
    try { localStorage.setItem("bridge-lang", lang); } catch (e) { /* ignore */ }
    document.querySelectorAll("[data-i18n]").forEach(function (el) {
      if (el.getAttribute("data-i18n-live") === "1") return;
      var value = t(el.getAttribute("data-i18n"));
      if (el.hasAttribute("data-i18n-html")) el.innerHTML = value;
      else el.textContent = value;
    });
    document.querySelectorAll("[data-i18n-aria]").forEach(function (el) {
      el.setAttribute("aria-label", t(el.getAttribute("data-i18n-aria")));
    });
    document.querySelectorAll("[data-i18n-alt]").forEach(function (el) {
      el.setAttribute("alt", t(el.getAttribute("data-i18n-alt")));
    });
    var meta = document.querySelector('meta[name="description"]');
    if (meta) meta.setAttribute("content", t("meta.description"));
    document.title = t("meta.title");
    document.querySelectorAll("[data-lang]").forEach(function (btn) {
      var on = btn.getAttribute("data-lang") === lang;
      btn.setAttribute("aria-pressed", on ? "true" : "false");
    });
    if (typeof window.bridgeOnLang === "function") window.bridgeOnLang();
  }

  document.querySelectorAll("[data-lang]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      if (btn.getAttribute("data-lang") === lang) return;
      apply(btn.getAttribute("data-lang"));
    });
  });

  apply(preferred());

  window.BridgeI18n = { t: t, get lang() { return lang; }, apply: apply };
})();
