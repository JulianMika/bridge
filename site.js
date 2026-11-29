/* Motion for the Bridge landing page. The figures stay readable without it. */
(function () {
  "use strict";

  var root = document.documentElement;
  var motion = window.matchMedia("(prefers-reduced-motion: reduce)");
  var paused = false;
  var last = 0;
  var scenes = [];
  var liveRegion = document.getElementById("live");
  var viewer = "mira";
  var edgeClock = 0;

  function t(key) {
    return window.BridgeI18n ? window.BridgeI18n.t(key) : key;
  }

  function trAttr(btn, name) {
    var value = btn.getAttribute(name) || "";
    return value.indexOf("k:") === 0 ? t(value.slice(2)) : value;
  }

  function motionOk() {
    return !motion.matches && !paused && document.visibilityState !== "hidden";
  }

  function sync() {
    root.classList.toggle("is-live", !motion.matches);
    root.classList.toggle("is-paused", paused && !motion.matches);
    var btn = document.getElementById("pause");
    if (btn && !motion.matches) {
      btn.setAttribute("aria-pressed", paused ? "true" : "false");
      btn.textContent = paused ? t("pause.play") : t("pause.pause");
    }
  }

  function say(text) {
    if (!liveRegion) return;
    liveRegion.textContent = "";
    window.setTimeout(function () { liveRegion.textContent = text; }, 30);
  }

  function loop(now) {
    var dt = last ? Math.min(50, now - last) : 16;
    last = now;
    if (motionOk()) {
      for (var i = 0; i < scenes.length; i++) scenes[i](dt);
    }
    window.requestAnimationFrame(loop);
  }

  function setupHero() {
    var svg = document.querySelector(".bridge");
    if (!svg) return function () {};
    var ns = "http://www.w3.org/2000/svg";
    var g = document.createElementNS(ns, "g");
    g.setAttribute("class", "particles");
    g.setAttribute("aria-hidden", "true");
    svg.appendChild(g);
    var dots = [];
    var i;
    for (i = 0; i < 6; i++) {
      var c = document.createElementNS(ns, "circle");
      c.setAttribute("class", "particle");
      c.setAttribute("r", i % 2 ? "3.4" : "2.4");
      g.appendChild(c);
      dots.push({ el: c, phase: i / 6 });
    }
    var clock = 0;
    return function (dt) {
      clock += dt;
      dots.forEach(function (d) {
        var u = (d.phase + clock / 6500) % 1;
        var x = 130 + 460 * u;
        var fade = Math.sin(Math.PI * u);
        d.el.setAttribute("cx", x.toFixed(1));
        d.el.setAttribute("cy", "200");
        d.el.setAttribute("opacity", (0.2 + 0.8 * fade).toFixed(3));
      });
    };
  }

  function setupEdges() {
    var svg = document.getElementById("trust-graph");
    if (!svg) return function () {};
    var ns = "http://www.w3.org/2000/svg";
    var g = document.createElementNS(ns, "g");
    g.setAttribute("class", "edge-dots");
    g.setAttribute("aria-hidden", "true");
    var firstNode = svg.querySelector(".node");
    if (firstNode) svg.insertBefore(g, firstNode);
    else svg.appendChild(g);
    var movers = [];
    svg.querySelectorAll(".edge").forEach(function (edge) {
      var len = 0;
      try { len = edge.getTotalLength(); } catch (e) { len = 0; }
      if (!len) return;
      var tone = edge.classList.contains("endorse") ? "moss" : "copper";
      var i;
      for (i = 0; i < 3; i++) {
        var c = document.createElementNS(ns, "circle");
        c.setAttribute("r", "3.2");
        c.setAttribute("class", "edge-particle " + tone);
        g.appendChild(c);
        movers.push({ el: c, edge: edge, len: len, phase: i / 3, from: edge.getAttribute("data-from") });
      }
    });
    return function (dt) {
      var sec = document.getElementById("trust");
      if (!sec || !sec.classList.contains("inview")) return;
      edgeClock += dt;
      movers.forEach(function (m) {
        var u = (m.phase + edgeClock / 2800) % 1;
        var p = m.edge.getPointAtLength(((u % 1) + 1) % 1 * m.len);
        m.el.setAttribute("cx", p.x.toFixed(1));
        m.el.setAttribute("cy", p.y.toFixed(1));
        var mine = m.from === viewer;
        var fade = Math.sin(Math.PI * u);
        m.el.setAttribute("opacity", mine ? (0.35 + 0.65 * fade).toFixed(3) : "0.12");
      });
    };
  }

  function markViewer(id) {
    viewer = id || "mira";
    document.querySelectorAll("#trust-graph .node").forEach(function (n) {
      n.classList.toggle("is-viewer", n.getAttribute("data-who") === viewer);
    });
    var input = document.querySelector('input[name="viewer"][value="' + viewer + '"]');
    if (input) input.checked = true;
  }

  function selectTab(btn, fromUser) {
    var tabs = document.querySelectorAll("#link-tabs [role='tab']");
    tabs.forEach(function (tab) {
      var on = tab === btn;
      tab.setAttribute("aria-selected", on ? "true" : "false");
      tab.tabIndex = on ? 0 : -1;
      var panel = document.getElementById(tab.getAttribute("aria-controls"));
      if (panel) panel.classList.toggle("is-active", on);
    });
    var fromCard = document.getElementById("from-card");
    var toCard = document.getElementById("to-card");
    function paint(card, prefix) {
      if (!card) return;
      var kind = btn.getAttribute(prefix + "kind") || "note";
      card.className = "tcard " + kind;
      var badge = card.querySelector(".badge");
      if (badge) {
        badge.textContent = trAttr(btn, prefix + "badge");
        badge.className = "badge b-" + kind;
      }
      var who = card.querySelector(".who");
      if (who) who.textContent = trAttr(btn, prefix + "who");
      var title = card.querySelector("h3");
      if (title) title.textContent = trAttr(btn, prefix + "title");
      var body = card.querySelector(".body");
      if (body) body.textContent = trAttr(btn, prefix + "body");
    }
    paint(fromCard, "data-from-");
    paint(toCard, "data-to-");
    var arrow = document.getElementById("link-arrow");
    if (arrow) {
      var tone = btn.getAttribute("data-tone") || "yes";
      arrow.classList.toggle("endorses", tone === "yes");
      arrow.classList.toggle("refers", tone === "ref");
      arrow.classList.toggle("chooses", tone === "choice");
      var lab = arrow.querySelector(".wlab");
      if (lab) lab.textContent = trAttr(btn, "data-name");
    }
    if (fromUser) {
      var buttons = Array.prototype.slice.call(tabs);
      tabState.index = buttons.indexOf(btn);
      tabState.acc = 0;
      tabState.held = true;
      say(trAttr(btn, "data-announce"));
    }
  }

  var tabState = { acc: 0, held: false, index: 0 };

  function tabScene(dt) {
    var sec = document.getElementById("work");
    if (!sec || !sec.classList.contains("inview") || tabState.held) return;
    tabState.acc += dt;
    if (tabState.acc < 4200) return;
    tabState.acc = 0;
    var buttons = document.querySelectorAll("#link-tabs [role='tab']");
    if (!buttons.length) return;
    tabState.index = (tabState.index + 1) % buttons.length;
    selectTab(buttons[tabState.index], false);
  }

  function setupTabs() {
    var list = document.getElementById("link-tabs");
    if (!list) return;
    var tabsRoot = document.getElementById("link-types");
    if (tabsRoot) tabsRoot.classList.add("is-enhanced");
    var buttons = Array.prototype.slice.call(list.querySelectorAll("[role='tab']"));
    buttons.forEach(function (btn, i) {
      btn.tabIndex = i === 0 ? 0 : -1;
      btn.addEventListener("click", function () {
        selectTab(btn, true);
        btn.focus();
      });
    });
    list.addEventListener("keydown", function (e) {
      var keys = ["ArrowRight", "ArrowLeft", "Home", "End"];
      if (keys.indexOf(e.key) === -1) return;
      e.preventDefault();
      var i = buttons.indexOf(document.activeElement);
      if (i < 0) i = tabState.index;
      if (e.key === "ArrowRight") i = (i + 1) % buttons.length;
      if (e.key === "ArrowLeft") i = (i - 1 + buttons.length) % buttons.length;
      if (e.key === "Home") i = 0;
      if (e.key === "End") i = buttons.length - 1;
      selectTab(buttons[i], true);
      buttons[i].focus();
    });
    if (buttons[0]) selectTab(buttons[0], false);
  }

  var searchState = { started: false, elapsed: 0, done: false };

  function searchScene(dt) {
    var host = document.getElementById("hero-stage");
    if (!host || searchState.done) return;
    var query = t("hero.query");
    var mock = host.querySelector(".mock");
    if (!searchState.started) {
      searchState.started = true;
      if (mock) mock.classList.add("is-typing");
      host.querySelectorAll(".typed").forEach(function (el) {
        el.setAttribute("data-i18n-live", "1");
        el.textContent = "";
      });
    }
    searchState.elapsed += dt;
    var chars = Math.min(query.length, Math.floor(searchState.elapsed / 70));
    host.querySelectorAll(".typed").forEach(function (el) { el.textContent = query.slice(0, chars); });
    if (chars >= query.length && searchState.elapsed > query.length * 70 + 400) {
      if (mock) mock.classList.add("is-shown");
      searchState.done = true;
    }
  }

  function refreshSearch() {
    var host = document.getElementById("hero-stage");
    if (!host || !searchState.started) return;
    var query = t("hero.query");
    if (searchState.done) {
      host.querySelectorAll(".typed").forEach(function (el) { el.textContent = query; });
      return;
    }
    searchState.elapsed = 0;
    var mock = host.querySelector(".mock");
    if (mock) mock.classList.remove("is-shown");
    host.querySelectorAll(".typed").forEach(function (el) { el.textContent = ""; });
  }

  function watch() {
    if (!("IntersectionObserver" in window)) {
      document.querySelectorAll("[data-watch]").forEach(function (el) { el.classList.add("inview"); });
      return;
    }
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) entry.target.classList.add("inview");
      });
    }, { threshold: 0.2 });
    document.querySelectorAll("[data-watch]").forEach(function (el) { io.observe(el); });
  }

  var pauseBtn = document.getElementById("pause");
  if (pauseBtn) {
    pauseBtn.addEventListener("click", function () {
      if (motion.matches) return;
      paused = !paused;
      sync();
    });
  }
  if (typeof motion.addEventListener === "function") {
    motion.addEventListener("change", function () {
      paused = false;
      sync();
    });
  }

  document.querySelectorAll('input[name="viewer"]').forEach(function (input) {
    input.addEventListener("change", function () {
      if (!input.checked) return;
      markViewer(input.value);
      edgeClock = 0;
    });
  });

  var replay = document.getElementById("replay");
  if (replay) {
    replay.addEventListener("click", function () {
      edgeClock = 0;
      var name = viewer === "mira" ? "Mira" : viewer === "jonas" ? "Jonas" : "Ablage";
      say(t("trust.say").replace("{name}", name));
    });
  }

  window.bridgeOnLang = function () {
    sync();
    var active = document.querySelector('#link-tabs [aria-selected="true"]');
    if (active) selectTab(active, false);
    refreshSearch();
  };

  setupTabs();
  markViewer("mira");
  watch();
  sync();

  if (!motion.matches) {
    scenes.push(setupHero());
    scenes.push(setupEdges());
    scenes.push(tabScene);
    scenes.push(searchScene);
    window.requestAnimationFrame(loop);
  }
})();
