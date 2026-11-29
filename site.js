/* Motion for the Bridge landing page. The figures stay readable without it. */
(function () {
  "use strict";

  var root = document.documentElement;
  var motion = window.matchMedia("(prefers-reduced-motion: reduce)");
  var paused = false;
  var last = 0;
  var scenes = [];
  var liveRegion = document.getElementById("live");

  function t(key) {
    return window.BridgeI18n ? window.BridgeI18n.t(key) : key;
  }

  function trAttr(btn, name) {
    var value = btn.getAttribute(name) || "";
    return value.indexOf("k:") === 0 ? t(value.slice(2)) : value;
  }

  function labelRound(el) {
    var kind = el.getAttribute("data-round-kind");
    if (kind === "n") return t("trust.roundN").replace("{n}", el.getAttribute("data-round-n") || "");
    if (kind === "0") return t("trust.round0");
    if (kind === "closed") return t("trust.closed");
    if (kind === "settled") return t("trust.settled");
    return "";
  }

  function setRound(card, kind, n) {
    var el = card && card.querySelector(".round");
    if (!el) return;
    el.setAttribute("data-i18n-live", "1");
    el.setAttribute("data-round-kind", kind);
    if (n != null) el.setAttribute("data-round-n", String(n));
    else el.removeAttribute("data-round-n");
    el.textContent = labelRound(el);
  }

  var NODES = ["b1", "b2", "nova", "echo"];
  var NAME = { b1: "Bot 1", b2: "Bot 2", nova: "Nova", echo: "Echo" };
  var ALPHA = 0.85;
  /* Outgoing shares from the concept example in tests/test_trust.py. */
  var SHARE = {
    b1: { nova: 0.8, b2: 0.2 },
    b2: { b1: 0.8, nova: 0.2 },
    nova: { b1: 0.5, b2: 0.5 }
  };
  var RESTART = {
    b1: { b1: 0, b2: 1, nova: 0, echo: 0 },
    b2: { b1: 1, b2: 0, nova: 0, echo: 0 }
  };
  /* Settled personalized PageRank, α = 0.85. Rounded to 3 decimals these are
     0.359 / 0.339 / 0.302 / 0 and 0.443 / 0.219 / 0.338 / 0. */
  var FINALS = {
    b1: { b1: 0.358958, b2: 0.339274, nova: 0.301768, echo: 0 },
    b2: { b1: 0.442703, b2: 0.219025, nova: 0.338272, echo: 0 }
  };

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

  function copyDist(d) {
    var o = {};
    NODES.forEach(function (k) { o[k] = d[k]; });
    return o;
  }

  function stepTrust(cur, p) {
    var next = {};
    var dangling = 0;
    NODES.forEach(function (k) { next[k] = (1 - ALPHA) * p[k]; });
    NODES.forEach(function (a) {
      var outs = SHARE[a];
      var ta = cur[a] || 0;
      if (!outs) { dangling += ta; return; }
      var passed = 0;
      Object.keys(outs).forEach(function (b) {
        next[b] += ALPHA * ta * outs[b];
        passed += outs[b];
      });
      if (passed < 1 - 1e-12) dangling += ta * (1 - passed);
    });
    if (dangling) NODES.forEach(function (k) { next[k] += ALPHA * dangling * p[k]; });
    return next;
  }

  function maxDiff(a, b) {
    var m = 0;
    NODES.forEach(function (k) { m = Math.max(m, Math.abs((a[k] || 0) - (b[k] || 0))); });
    return m;
  }

  function cardFor(viewer) {
    return document.getElementById("read-" + viewer);
  }

  function paint(viewer, dist, label) {
    var card = cardFor(viewer);
    if (!card) return;
    NODES.forEach(function (k) {
      var row = card.querySelector('[data-bot="' + k + '"]');
      if (!row) return;
      var fill = row.querySelector(".fill");
      var num = row.querySelector("b");
      if (fill) fill.style.width = (dist[k] * 100) + "%";
      if (num) num.textContent = dist[k].toFixed(3);
    });
    if (label) setRound(card, label.kind, label.n);
  }

  function showFinal(viewer) {
    paint(viewer, FINALS[viewer], { kind: "settled" });
    var card = cardFor(viewer);
    if (card) {
      card.classList.remove("is-walking");
      card.removeAttribute("aria-busy");
    }
  }

  function markGraph(viewer, walking) {
    var source = viewer === "b1" ? "b2" : "b1";
    document.querySelectorAll("#trust-graph .node").forEach(function (n) {
      var id = n.getAttribute("data-bot");
      n.classList.toggle("is-viewer", id === viewer);
      n.classList.toggle("is-source", walking && id === source);
    });
  }

  var walk = { viewer: "b1", dist: null, acc: 0, round: 0, playing: false, started: false, hold: 0 };

  function setRadio(viewer) {
    var input = document.querySelector('input[name="viewer"][value="' + viewer + '"]');
    if (input) input.checked = true;
  }

  function begin(viewer) {
    walk.viewer = viewer;
    walk.dist = copyDist(RESTART[viewer]);
    walk.round = 0;
    walk.acc = 0;
    walk.playing = true;
    walk.hold = 0;
    setRadio(viewer);
    document.querySelectorAll(".scorecard").forEach(function (c) { c.classList.remove("is-walking"); });
    var card = cardFor(viewer);
    if (card) {
      card.classList.add("is-walking");
      card.setAttribute("aria-busy", "true");
    }
    markGraph(viewer, true);
    paint(viewer, walk.dist, { kind: "0" });
  }

  function trustScene(dt) {
    var sec = document.getElementById("trust");
    if (!sec || !sec.classList.contains("inview")) return;
    if (!walk.started) {
      walk.started = true;
      begin("b1");
    }
    if (walk.hold > 0) {
      walk.hold -= dt;
      if (walk.hold <= 0) begin("b2");
      return;
    }
    if (!walk.playing) return;
    walk.acc += dt;
    if (walk.acc < 50) return;
    walk.acc = 0;
    var prev = walk.dist;
    walk.dist = stepTrust(prev, RESTART[walk.viewer]);
    walk.round += 1;
    paint(walk.viewer, walk.dist, { kind: "n", n: walk.round });
    if (walk.round >= 90 || maxDiff(prev, walk.dist) < 1e-4) {
      showFinal(walk.viewer);
      markGraph(walk.viewer, false);
      walk.playing = false;
      say(t("trust.say").replace("{name}", NAME[walk.viewer]));
      if (walk.viewer === "b1") walk.hold = 900;
    }
  }

  function selectedViewer() {
    var input = document.querySelector('input[name="viewer"]:checked');
    return input ? input.value : "b1";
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
    var t = 0;
    return function (dt) {
      t += dt;
      dots.forEach(function (d) {
        var u = (d.phase + t / 6500) % 1;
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
    g.setAttribute("aria-hidden", "true");
    var firstNode = svg.querySelector(".node");
    if (firstNode) svg.insertBefore(g, firstNode);
    else svg.appendChild(g);
    var movers = [];
    svg.querySelectorAll(".edge").forEach(function (edge) {
      var share = parseFloat(edge.getAttribute("data-share")) || 0.2;
      var n = Math.max(1, Math.round(share * 5));
      var len = edge.getTotalLength();
      var tone = edge.classList.contains("endorse") ? "moss" : "copper";
      var i;
      for (i = 0; i < n; i++) {
        var c = document.createElementNS(ns, "circle");
        c.setAttribute("r", "3.1");
        c.setAttribute("class", "edge-particle " + tone);
        g.appendChild(c);
        movers.push({ el: c, edge: edge, len: len, phase: i / n, speed: 0.08 + share * 0.18 });
      }
    });
    var t = 0;
    return function (dt) {
      var sec = document.getElementById("trust");
      if (!sec || !sec.classList.contains("inview")) return;
      t += dt;
      movers.forEach(function (m) {
        var u = (m.phase + (t / 1000) * m.speed) % 1;
        var p = m.edge.getPointAtLength(((u % 1) + 1) % 1 * m.len);
        m.el.setAttribute("cx", p.x.toFixed(1));
        m.el.setAttribute("cy", p.y.toFixed(1));
        var fade = Math.sin(Math.PI * u);
        m.el.setAttribute("opacity", (0.25 + 0.75 * fade).toFixed(3));
      });
    };
  }

  function fillBody(el, text, mark) {
    el.textContent = "";
    if (!text) return;
    if (mark && text.indexOf(mark) !== -1) {
      var i = text.indexOf(mark);
      el.appendChild(document.createTextNode(text.slice(0, i)));
      var m = document.createElement("mark");
      m.textContent = mark;
      el.appendChild(m);
      el.appendChild(document.createTextNode(text.slice(i + mark.length)));
    } else {
      el.textContent = text;
    }
  }

  function selectTab(btn, fromUser) {
    var tabs = document.querySelectorAll("#link-tabs [role='tab']");
    tabs.forEach(function (tab) {
      var on = tab === btn;
      tab.setAttribute("aria-selected", on ? "true" : "false");
      tab.tabIndex = on ? 0 : -1;
      var panel = document.getElementById(tab.getAttribute("aria-controls"));
      if (!panel) return;
      panel.classList.toggle("is-active", on);
    });
    var fromCard = document.getElementById("from-card");
    var toCard = document.getElementById("to-card");
    if (fromCard && toCard) {
      fromCard.className = "tcard " + (btn.getAttribute("data-from-kind") || "neutral");
      toCard.className = "tcard " + (btn.getAttribute("data-to-kind") || "neutral");
      fromCard.querySelector(".badge").textContent = trAttr(btn, "data-from-badge");
      fromCard.querySelector(".badge").className = "badge b-" + (btn.getAttribute("data-from-kind") || "neutral");
      toCard.querySelector(".badge").textContent = trAttr(btn, "data-to-badge");
      toCard.querySelector(".badge").className = "badge b-" + (btn.getAttribute("data-to-kind") || "neutral");
      fromCard.querySelector(".who").textContent = trAttr(btn, "data-from-who");
      toCard.querySelector(".who").textContent = trAttr(btn, "data-to-who");
      fromCard.querySelector("h3").textContent = trAttr(btn, "data-from-title");
      toCard.querySelector("h3").textContent = trAttr(btn, "data-to-title");
      fillBody(fromCard.querySelector(".body"), trAttr(btn, "data-from-body"), trAttr(btn, "data-from-mark"));
      fillBody(toCard.querySelector(".body"), trAttr(btn, "data-to-body"), trAttr(btn, "data-to-mark"));
    }
    var arrow = document.getElementById("link-arrow");
    if (arrow) {
      var endorse = btn.getAttribute("data-endorse");
      arrow.classList.toggle("endorses", endorse === "yes");
      arrow.classList.toggle("disputes", endorse === "zero");
      var w = parseFloat(btn.getAttribute("data-weight") || "0");
      var shaft = arrow.querySelector(".shaft");
      if (shaft) {
        shaft.setAttribute("stroke-width", endorse === "zero" ? "2.2" : String(1.8 + w * 5));
        if (endorse === "zero") shaft.setAttribute("stroke-dasharray", "5 6");
        else shaft.removeAttribute("stroke-dasharray");
      }
      var lab = arrow.querySelector(".wlab");
      if (lab) lab.textContent = (btn.getAttribute("data-name") || "") + " · " + w.toFixed(2);
      var kind = document.getElementById("link-kind");
      if (kind) {
        kind.className = "badge " + (endorse === "yes" ? "b-yes" : endorse === "zero" ? "b-zero" : "b-no");
        kind.textContent = endorse === "yes" ? t("endorse.yes") : endorse === "zero" ? t("endorse.zero") : t("endorse.no");
      }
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
    var sec = document.getElementById("links");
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

  function searchQuery() {
    return t("search.query");
  }

  function searchScene(dt) {
    var sec = document.getElementById("search");
    if (!sec || !sec.classList.contains("inview") || searchState.done) return;
    var query = searchQuery();
    if (!searchState.started) {
      searchState.started = true;
      sec.classList.add("is-typing");
      sec.querySelectorAll(".typed").forEach(function (el) {
        el.setAttribute("data-i18n-live", "1");
        el.textContent = "";
      });
    }
    searchState.elapsed += dt;
    var chars = Math.min(query.length, Math.floor(searchState.elapsed / 55));
    sec.querySelectorAll(".typed").forEach(function (el) { el.textContent = query.slice(0, chars); });
    if (chars >= query.length && searchState.elapsed > query.length * 55 + 320) {
      sec.classList.add("is-shown");
      searchState.done = true;
      say(t("search.say"));
    }
  }

  function refreshSearch() {
    var sec = document.getElementById("search");
    if (!sec || !searchState.started) return;
    var query = searchQuery();
    if (searchState.done) {
      sec.querySelectorAll(".typed").forEach(function (el) { el.textContent = query; });
      return;
    }
    searchState.elapsed = 0;
    sec.classList.remove("is-shown");
    sec.querySelectorAll(".typed").forEach(function (el) { el.textContent = ""; });
  }

  function refreshRounds() {
    document.querySelectorAll("[data-round-kind]").forEach(function (el) {
      el.textContent = labelRound(el);
    });
  }

  function playOpen(section) {
    if (section.dataset.played) return;
    section.dataset.played = "1";
    if (!motionOk()) return;
    var grid = section.querySelector(".open-grid");
    if (!grid) return;
    var fills = grid.querySelectorAll(".fill");
    fills.forEach(function (f) {
      f.style.transition = "none";
      f.style.width = "0%";
    });
    void grid.offsetWidth;
    grid.classList.add("play");
    fills.forEach(function (f) {
      f.style.transition = "width 1.05s ease";
      f.style.width = f.getAttribute("data-target") || "0%";
    });
  }

  function watch() {
    if (!("IntersectionObserver" in window)) {
      document.querySelectorAll("[data-watch]").forEach(function (el) { el.classList.add("inview"); });
      return;
    }
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (!entry.isIntersecting) return;
        entry.target.classList.add("inview");
        if (entry.target.id === "openness") playOpen(entry.target);
      });
    }, { threshold: 0.28 });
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
      walk.started = true;
      walk.hold = 0;
      if (motionOk()) begin(input.value);
      else {
        showFinal("b1");
        showFinal("b2");
        markGraph(input.value, false);
      }
    });
  });

  var replay = document.getElementById("replay");
  if (replay) {
    replay.addEventListener("click", function () {
      walk.started = true;
      walk.hold = 0;
      var viewer = selectedViewer();
      if (motionOk()) begin(viewer);
      else say(t("trust.sayDone").replace("{name}", NAME[viewer]));
    });
  }

  window.bridgeOnLang = function () {
    sync();
    var active = document.querySelector('#link-tabs [aria-selected="true"]');
    if (active) selectTab(active, false);
    refreshRounds();
    refreshSearch();
  };

  setupTabs();
  markGraph("b1", false);
  watch();
  sync();

  if (!motion.matches) {
    scenes.push(setupHero());
    scenes.push(setupEdges());
    scenes.push(trustScene);
    scenes.push(tabScene);
    scenes.push(searchScene);
    window.requestAnimationFrame(loop);
  }
})();
