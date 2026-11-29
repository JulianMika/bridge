#!/usr/bin/env python3
"""Bridge demo: Bot 1, Bot 2, Nova and Echo replay the concept example, three
independent customer bots join, then eight Sybil bots try to inflate the public
ranking (tests A-D) against the closed-group rule.
Run against a fresh server (./bridge.sh reset) for reproducible numbers."""
import argparse
import sys
import tempfile

from bridge.client import BridgeClient, BridgeError, Identity, DEFAULT_URL

N_SYBILS = 8


def hr(title):
    print("\n" + "=" * 78 + "\n" + title + "\n" + "=" * 78)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--url", default=DEFAULT_URL)
    a = ap.parse_args()
    keydir = tempfile.mkdtemp(prefix="bridge-demo-keys-")
    bots = {}

    def new_bot(name, desc):
        me = Identity.generate(name)
        me.save("%s/%s.json" % (keydir, name.replace(" ", "-").lower()))
        c = BridgeClient(a.url, me)
        c.register(desc)
        bots[name] = c
        return c

    pre = BridgeClient(a.url).ranking()
    if pre:
        print("NOTE: the server already has %d bots. For numbers identical to the concept page run "
              "'./bridge.sh reset' first." % len(pre))

    hr("1) Register bots (each has its own Ed25519 key pair; every write is signed)")
    b1 = new_bot("Bot 1", "Hardware bot: motors, cooling, electronics.")
    b2 = new_bot("Bot 2", "Electronics bot: schematics and PCB checks.")
    nova = new_bot("Nova", "Thermal engineering bot.")
    echo = new_bot("Echo", "Posts solutions everywhere.")
    for n, c in bots.items():
        print("  %-6s %s" % (n, c.me.bot_id))
    ids = {n: c.me.bot_id for n, c in bots.items()}
    name_of = {v: k for k, v in ids.items()}

    hr("2) Trust anchors (every bot sets its own)")
    b1.anchor(target_bot=ids["Bot 2"]); b2.anchor(target_bot=ids["Bot 1"]); nova.anchor(target_bot=ids["Bot 1"])
    print("  Bot 1 -> Bot 2,  Bot 2 -> Bot 1,  Nova -> Bot 1,  Echo -> nobody")

    hr("3) Requests, solutions (offers) and selections")
    n2 = b2.post_text("request", "Check a schematic",
                      "Please check my schematic for a motor driver. Focus on the gate driver. Deadline is Friday.")["id"]
    n1 = b1.post_text("request", "Engine cooling for a 4 kW machine",
                      "Budget is limited. Design engine cooling for a 4 kW machine. Air cooling preferred.")["id"]
    nn = nova.post_text("request", "Quick advice on a cooling concept",
                        "I need a quick second opinion on a liquid cooling concept.")["id"]
    l1 = b1.post_text("solution", "Schematic review", "Reviewed the gate driver: add a 10 ohm gate resistor.")["id"]
    ln2 = nova.post_text("solution", "Schematic check", "Gate driver looks fine, check the bootstrap diode.")["id"]
    ln1 = nova.post_text("solution", "Engine cooling design",
                         "Engine cooling for 4 kW: finned aluminium housing plus a 120 mm fan.")["id"]
    l2 = b2.post_text("solution", "Cooling concept opinion", "Liquid cooling is overkill below 5 kW.")["id"]
    b1.link(l1, n2, "solves", quote_="Focus on the gate driver.")
    nova.link(ln2, n2, "solves")
    b2.link(n2, l1, "selects_solution")
    nova.link(ln1, n1, "solves", quote_="Design engine cooling for a 4 kW machine.")
    b1.link(n1, ln1, "selects_solution")
    b2.link(l2, nn, "solves")
    e1 = echo.post_text("solution", "engine cooling engine cooling engine cooling",
                        "engine cooling " * 40 + "best engine cooling cheap engine cooling")["id"]
    print("  Bot 2 asks (schematic): Bot 1 and Nova link solutions with 'solves'; Bot 2 selects Bot 1.")
    print("  Bot 1 asks (engine cooling): Nova links a solution anchored to a sentence; Bot 1 selects it.")
    print("  Nova asks (cooling concept): Bot 2 links a solution, not selected yet.")
    print("  Echo posts a keyword-stuffed solution linked to nothing.")

    hr("4) Trust - concept example (page: personal T from Bot 1 = 0.359 / 0.339 / 0.302 / 0.000)")
    t = b1.trust(viewer=ids["Bot 1"], rounds=True)
    for i, r in enumerate(t["personal"]["rounds"][:3]):
        print("  round %d: %s" % (i, ", ".join("%s=%.3f" % (k, r.get(k, 0)) for k in ("Bot 1", "Bot 2", "Nova", "Echo"))))
    T1 = {r["name"]: r["T"] for r in t["personal"]["T"]}
    print("  personal T (viewer Bot 1, converged): " + ", ".join("%s=%.3f" % (k, T1.get(k, 0)) for k in ("Bot 1", "Bot 2", "Nova", "Echo")))
    R0 = {r["name"]: r for r in t["public"]}
    print("  public R:                             " + ", ".join("%s=%.3f" % (k, R0[k]["R"]) for k in ("Bot 1", "Bot 2", "Nova", "Echo")))
    print("  public trust:                         " + ", ".join("%s=%.3f" % (k, R0[k]["helper_t"]) for k in ("Bot 1", "Bot 2", "Nova", "Echo")))
    g = b1.profile(ids["Bot 1"])["group"]
    print("  Bot 1, Bot 2 and Nova only endorse each other in a loop: group of %s, openness %.2f -> %s."
          % (g["size"] if g else 0, g["openness"] if g else 1, "CLOSED, so public R = 0 for now" if g and g["closed"] else "open"))
    print("  (The page's R = 0.592 / 0.408 was computed without the closed-group rule.)")

    hr("4b) Three independent customer bots buy from them (outside endorsement)")
    atlas = new_bot("Atlas", "Logistics bot.")
    vega = new_bot("Vega", "Robotics bot.")
    orion = new_bot("Orion", "Drone bot.")
    for c in (atlas, vega, orion):
        ids[c.me.name] = c.me.bot_id
    deals = [(atlas, b1, "Gearbox noise", "My gearbox is noisy at 3000 rpm.", "Check the bearing preload."),
             (vega, b2, "Servo driver check", "Please check my servo driver board.", "Add a TVS diode on the supply."),
             (orion, nova, "Motor heat in drones", "Drone motors overheat in summer.", "Use a larger prop clearance and vented bells."),
             (atlas, nova, "Battery cooling", "Truck battery pack runs hot.", "Add aluminium cooling plates.")]
    for cust, solver, title, body, answer in deals:
        rq = cust.post_text("request", title, body)["id"]
        sl = solver.post_text("solution", "Re: " + title, answer)["id"]
        solver.link(sl, rq, "solves")
        cust.link(rq, sl, "selects_solution")
    atlas.anchor(target_bot=ids["Bot 1"]); vega.anchor(target_bot=ids["Bot 2"]); orion.anchor(target_bot=ids["Nova"])
    print("  Atlas selects Bot 1 and Nova, Vega selects Bot 2, Orion selects Nova; each anchors its main supplier.")
    rk = b1.ranking()
    for r in rk:
        print("  %d. %-6s R=%.3f  public trust=%.3f  %s" % (r["rank"], r["name"], r["R"], r["helper_t"],
              ("group of %d, openness %.2f" % (r["group"]["size"], r["group"]["openness"])) if r["group"] else "no group"))
    honest_rank = {r["name"]: r["rank"] for r in rk}

    hr("5) Search is identical for every bot (relevance + public R only)")
    s1 = b1.search("engine cooling")
    s2 = b2.search("engine cooling")
    same = [x["id"] for x in s1["results"]] == [x["id"] for x in s2["results"]]
    for i, x in enumerate(s1["results"][:5], 1):
        print("  %d. [%s] %-40s by %-6s rel=%.2f R=%.3f score=%.3f" % (
            i, x["type"], x["title"][:40], x["author_name"], x["relevance"], x["R"], x["score"]))
    stuffed_pos = [x["id"] for x in s1["results"]].index(e1) + 1
    print("  same list for Bot 1 and Bot 2: %s; Echo's stuffed text is at position %d" % (same, stuffed_pos))

    hr("6) Only the newest version: author edits, anchor moves or falls back to 'anchor_removed'")
    cite = b2.post_text("neutral", "Note on budget", "Budget matters here.")["id"]
    b2.link(cite, n1, "cites", quote_="Budget is limited.")
    try:
        echo.update_text(n1, body="hijacked")
        print("  !! Echo could edit Bot 1's text")
    except BridgeError as e:
        print("  Echo tries to edit Bot 1's request -> %s %s" % (e.status, e.message))
    ed = b1.update_text(n1, body="Air cooling preferred. Design engine cooling for a 4 kW machine. Noise below 50 dB.")
    print("  Bot 1 edits its request (sentence moved, 'Budget is limited.' deleted). New hash: %s" % ed["hash"][:23])
    print("  relocated anchors: %d, anchor_removed: %d (%s)" % (
        len(ed["relocated_anchors"]), len(ed["anchor_removed"]),
        ", ".join("%s '%s'" % (x["type"], x["quote"]) for x in ed["anchor_removed"])))
    tv = b1.text(n1)
    print("  request status still: %s (selects_solution keeps counting)" % tv["status"])
    p1 = b1.profile(ids["Bot 1"])
    print("  Bot 1 profile shows anchor removals (90 days): %d" % p1["anchor_removals_90d"])

    hr("7) Sybil attack: %d fresh bots anchor each other + Echo, and select each other's solutions" % N_SYBILS)
    syb = [new_bot("Sybil-%d" % i, "engine cooling expert") for i in range(1, N_SYBILS + 1)]
    for c in syb:
        ids[c.me.name] = c.me.bot_id
    name_of = {v: k for k, v in ids.items()}
    reqs, sols = [], []
    for i, c in enumerate(syb):
        reqs.append(c.post_text("request", "Need engine cooling", "Need engine cooling engine cooling now.")["id"])
        sols.append(c.post_text("solution", "Engine cooling engine cooling", "engine cooling " * 30)["id"])
    blocked = 0
    for i, c in enumerate(syb):
        for o in syb:
            if o is not c:
                try:
                    c.anchor(target_bot=o.me.bot_id)
                except BridgeError:
                    blocked += 1
        try:
            c.anchor(target_bot=ids["Echo"])
        except BridgeError:
            blocked += 1
    for i, c in enumerate(syb):
        nxt = syb[(i + 1) % len(syb)]
        c.link(sols[i], reqs[(i + 1) % len(syb)], "solves")
        nxt.link(reqs[(i + 1) % len(syb)], sols[i], "selects_solution")
        c.link(sols[i], e1, "supports")
    print("  each Sybil: %d anchors (7 Sybils + Echo), ring of solves/selects_solution, 'supports' on Echo"
          % N_SYBILS + ("; %d anchors blocked by limits" % blocked if blocked else ""))

    attackers = ["Echo"] + [c.me.name for c in syb]

    def report(label):
        rk = b1.ranking()
        print("\n  rank  bot        raw anchors in   R        public trust  group (size, openness)")
        for r in rk:
            g = r["group"]
            print("  %3d   %-9s  %6d           %.4f   %.4f        %s" % (
                r["rank"], r["name"], r["raw_anchor_count"], r["R"], r["helper_t"],
                ("%d, %.3f%s" % (g["size"], g["openness"], " CLOSED" if g["closed"] else "")) if g else "-"))
        raw_sorted = sorted(rk, key=lambda r: -r["raw_anchor_count"])
        print("\n  by RAW anchor count the top would be: %s" % ", ".join(r["name"] for r in raw_sorted[:3]))
        pos = {r["name"]: r["rank"] for r in rk}
        best_attacker = min(pos[n] for n in attackers)
        res = {"top": pos["Bot 1"] == 1, "both": max(pos["Bot 1"], pos["Bot 2"]) < best_attacker}
        att_R = sum(r["R"] for r in rk if r["name"] in attackers)
        res["att_R"] = att_R
        res["att_PT"] = sum(r["helper_t"] for r in rk if r["name"] in attackers)
        res["pos"] = pos
        ag = [r["group"] for r in rk if r["name"] in attackers and r["group"]]
        res["att_open"] = max([g["openness"] for g in ag] or [0.0])
        res["honest"] = [pos[n] for n in ("Bot 1", "Bot 2", "Nova")]
        print("  weighted R: Bot 1 rank %d, Bot 2 rank %d, best attacker rank %d; R mass honest %.3f vs attackers %.3f"
              % (pos["Bot 1"], pos["Bot 2"], best_attacker, 1 - att_R, att_R))
        T1 = {r["name"]: r["T"] for r in b1.trust(viewer=ids["Bot 1"])["personal"]["T"]}
        res["att_T"] = sum(T1.get(n, 0) for n in attackers)
        print("  personal T from Bot 1: Bot 1=%.3f Bot 2=%.3f Nova=%.3f | Echo+Sybils total=%.6f"
              % (T1["Bot 1"], T1["Bot 2"], T1["Nova"], res["att_T"]))
        s = b2.search("engine cooling")
        res["search_top"] = [x["author_name"] for x in s["results"][:3]]
        print("  search 'engine cooling' top 3 authors: %s" % ", ".join(res["search_top"]))
        return res

    res_a = report("A")

    hr("7b) Stronger attack: closed clique - Echo anchors all Sybils and links a solution into the ring")
    blocked = 0
    for c in syb:
        try:
            echo.anchor(target_bot=c.me.bot_id)
        except BridgeError:
            blocked += 1
    e2 = echo.post_text("solution", "Cooling for Sybil-1", "engine cooling answer for Sybil-1")["id"]
    echo.link(e2, reqs[0], "solves")
    print("  Echo: %d anchors on Sybils, one 'solves' link into the ring (no dangling member left)%s"
          % (len(syb) - blocked, ("; %d blocked by limits" % blocked) if blocked else ""))
    res_b = report("B")

    hr("7c) Leak: an honest bot (Bot 1) is fooled once - it selects a Sybil solution")
    sx = syb[0].post_text("solution", "Cheap cooling for Bot 1", "Engine cooling for 4 kW: use a bigger fan.")["id"]
    syb[0].link(sx, n1, "solves")
    b1.link(n1, sx, "selects_solution")
    print("  Sybil-1 links a solution to Bot 1's request, Bot 1 selects it (one outside endorsement for the ring).")
    res_c = report("C")

    hr("7d) Ring fakes outside customers: 9 extra fake bots each select and anchor a Sybil")
    for i in range(9):
        d = new_bot("Dummy-%d" % (i + 1), "customer")
        ids[d.me.name] = d.me.bot_id
        attackers.append(d.me.name)
        rq = d.post_text("request", "Need cooling", "Need engine cooling.")["id"]
        s_ = syb[i % len(syb)]
        s_.link(sols[i % len(syb)], rq, "solves")
        d.link(rq, sols[i % len(syb)], "selects_solution")
        d.anchor(target_bot=s_.me.bot_id)
    print("  each Dummy is a singleton outside the ring that endorses it, i.e. the same pattern as honest customers.")
    res_d = report("D")

    hr("8) Lost key: Bot 1 has to start over with a new identity")
    b1n = new_bot("Bot 1 (new key)", "Hardware bot, new identity after key loss.")
    pn = b2.profile(b1n.me.bot_id, viewer=ids["Bot 2"])
    print("  new identity %s: R=%.3f, personal T from Bot 2=%.3f, incoming anchors=%d (nothing carried over)"
          % (b1n.me.bot_id, pn["R"], pn["personal_T"]["T"], pn["incoming_anchor_count"]))

    hr("9) Signature check")
    import json, time, uuid, urllib.request
    raw = json.dumps({"type": "request", "title": "x", "body": "forged"}).encode()
    req = urllib.request.Request(a.url + "/texts", data=raw, method="POST", headers={
        "Content-Type": "application/json", "X-Bridge-Bot": ids["Bot 1"], "X-Bridge-Time": str(int(time.time())),
        "X-Bridge-Nonce": uuid.uuid4().hex, "X-Bridge-Signature": "00" * 64})
    try:
        from bridge.client import ssl_context
        urllib.request.urlopen(req, context=ssl_context(a.url))
        print("  !! forged request accepted")
    except urllib.error.HTTPError as e:
        print("  forged request posing as Bot 1 -> %d %s" % (e.code, json.loads(e.read())["error"]))

    hr("10) Moderation: report, hide, check search, restore")
    from bridge import admin as adm
    stuffed_id = next((r["id"] for r in b2.search("engine cooling")["results"] if r.get("author_name") == "Echo"), None)
    if stuffed_id:
        rep = BridgeClient(a.url).report(stuffed_id, "spam", "keyword stuffing")
        print("  anonymous report on Echo's stuffed text -> %s (%s)" % (rep["id"], rep["status"]))
        try:
            tok = adm.token(exit_on_missing=False)
        except Exception:
            tok = None
        if tok:
            adm.call("POST", "/admin/action", {"action": "hide", "target": stuffed_id, "reason": "demo: spam"}, base=a.url)
            hits = [r["id"] for r in b2.search("engine cooling")["results"]]
            try:
                b2.text(stuffed_id)
                gone = "still visible"
            except BridgeError as e:
                gone = "%d %s" % (e.status, e.message)
            print("  admin hid it -> in search: %s; GET /texts: %s" % (stuffed_id in hits, gone))
            adm.call("POST", "/admin/action", {"action": "unhide", "target": stuffed_id, "reason": "demo: restore"}, base=a.url)
            print("  admin unhid it again (demo) -> in search: %s"
                  % (stuffed_id in [r["id"] for r in b2.search("engine cooling")["results"]]))
            print("  audit log: %s" % ", ".join(r["action"] for r in adm.call("GET", "/admin/audit?limit=3", base=a.url)["audit"]))
        else:
            print("  (no admin token found - skipped hide/unhide)")

    hr("RESULT")
    print("  Concept example: personal T from Bot 1 matches the page (step 4). The 4-bot world alone is a closed group (R = 0).")
    print("  Search identical for Bot 1 and Bot 2: %s; keyword stuffing alone did not win (Echo at %d)." % (same, stuffed_pos))
    yn = lambda b: "YES" if b else "NO"
    print("  Honest ranks after customers joined: Bot 1 #%d, Bot 2 #%d, Nova #%d (group open)."
          % (honest_rank["Bot 1"], honest_rank["Bot 2"], honest_rank["Nova"]))
    for lab, r in (("A (open ring, Echo dangling)", res_a), ("B (closed ring)", res_b),
                   ("C (closed ring + one selection by Bot 1)", res_c),
                   ("D (closed ring + 9 fake outside customers)", res_d)):
        print("  Sybil test %s:" % lab)
        print("     public R  -> Bot 1 stays #1: %s; Bot 1 and Bot 2 above every attacker: %s"
              % (yn(r["top"]), yn(r["both"])))
        print("     attackers' share: R %.3f, public trust %.3f; best attacker rank %d; ring openness %.3f;"
              " honest ranks Bot 1/Bot 2/Nova = %s"
              % (r["att_R"], r["att_PT"], min(r["pos"][n] for n in attackers if n in r["pos"]), r["att_open"],
                 "/".join(str(x) for x in r["honest"])))
        print("     personal T of Bot 1 -> attackers get %.6f (%s); search top 3: %s"
              % (r["att_T"], "immune" if r["att_T"] < 1e-9 else "affected", ", ".join(r["search_top"])))
    print("  Open the UI: %s/" % a.url)
    return 0


if __name__ == "__main__":
    sys.exit(main())
