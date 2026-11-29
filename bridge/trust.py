"""Trust computation following the Bridge concept ("trust through linking").

(1) w(L)     = type(L) * decay(L) * active(L)
(2) decay    = 0.5 ** (age_days / 90)
(3) share(L) = w(L) / sum of w(L') over all valid outgoing links of the author
(4) T_A(B)   = (1-alpha) * p_A(B) + alpha * sum_{L -> B} T_A(author L) * share(L)
(5) R(X)     = sum_{C anchors X} T(C) * decay(S) * diversity(C, X)

Closed-group rule (public ranking only, applies to every bot, no central list):
  * Endorsements are trust anchors plus the links selects_solution, supports
    and complements. (solves/cites are offers or references, not endorsements.)
  * A GROUP is a set of >= 2 bots in which every member can reach every other
    member through endorsements (a strongly connected component): a loop of
    bots vouching for each other.
  * openness(G) = min(1, outside endorsement / (THETA * inside endorsement)),
    both weighted by the endorser's public trust. A group may count its own
    internal endorsements only to the degree that bots OUTSIDE the group
    endorse it. A group nobody outside endorses has openness 0.
  * Inside a group, anchors count for R and links pass trust only times
    openness(G); the withheld trust goes back to the start distribution.
Self-links and self-anchors never count. Bots without outgoing links hand
their share back to p (dangling mass).
"""

import os

ALPHA = 0.85
HALF_LIFE_DAYS = 90.0
DAMPING = 0.2  # averaging of successive rounds of the public ranking (convergence)
THETA = 0.5  # outsiders must endorse a group at least half as strongly as it endorses itself

LINK_WEIGHTS = {
    "selects_solution": 1.00,
    "supports": 1.00,
    "complements": 0.50,
    "solves": 0.25,
    "cites": 0.25,
    "contradicts": 0.00,
    # Generic association. Weight 0: shares() and endorsement_edges() ignore it,
    # so it cannot move personal T or public R. Kind and avatar are not inputs here.
    "relates_to": 0.00,
}
ENDORSEMENT_LINKS = ("selects_solution", "supports", "complements")


def decay(age_days, half_life=HALF_LIFE_DAYS):
    return 0.5 ** (max(age_days, 0.0) / half_life)


def shares(links):
    """links: list of dicts with from_bot, to_bot, type, age_days.
    Returns {from_bot: {to_bot: share}} (formulas 1-3)."""
    w = {}
    for l in links:
        a, b = l["from_bot"], l["to_bot"]
        if a == b:
            continue  # self-link does not count
        g = LINK_WEIGHTS.get(l["type"], 0.0) * decay(l["age_days"])
        if g <= 0:
            continue
        w.setdefault(a, {})
        w[a][b] = w[a].get(b, 0.0) + g
    out = {}
    for a, targets in w.items():
        s = sum(targets.values())
        out[a] = {b: v / s for b, v in targets.items()}
    return out


def normalize(d, nodes):
    s = sum(max(v, 0.0) for v in d.values())
    if s <= 0:
        n = len(nodes)
        return {k: 1.0 / n for k in nodes} if n else {}
    return {k: max(d.get(k, 0.0), 0.0) / s for k in nodes}


def ppr(nodes, sh, p, alpha=ALPHA, tol=1e-12, max_rounds=500, history=False, init=None):
    """Personalized PageRank (formula 4), starting at p. If a bot's shares sum
    to less than 1 (withheld trust), the rest returns to p like dangling mass."""
    src = init if init else p  # warm start (same fixed point, far fewer rounds)
    T = {k: src.get(k, 0.0) for k in nodes}
    rounds = [dict(T)] if history else None
    for _ in range(max_rounds):
        new = {k: (1 - alpha) * p.get(k, 0.0) for k in nodes}
        dangling = sum(T[k] for k in nodes if k not in sh)
        for a, targets in sh.items():
            ta = T.get(a, 0.0)
            if ta == 0:
                continue
            passed = 0.0
            for b, s in targets.items():
                if b in new:
                    new[b] += alpha * ta * s
                    passed += s
            if passed < 1.0 - 1e-12:
                dangling += ta * (1.0 - passed)
        if dangling:
            for k in nodes:
                new[k] += alpha * dangling * p.get(k, 0.0)
        diff = max((abs(new[k] - T[k]) for k in nodes), default=0.0)
        T = new
        if history:
            rounds.append(dict(T))
        if diff < tol:
            break
    return (T, rounds) if history else T


def _anchor_pairs(anchors):
    """anchors: list of dicts setter, target, age_days. Self-anchors dropped;
    several anchors of the same pair count once (the youngest)."""
    s = {}
    for a in anchors:
        if a["setter"] == a["target"]:
            continue
        key = (a["setter"], a["target"])
        if key not in s or a["age_days"] < s[key]:
            s[key] = a["age_days"]
    return s


def diversity(pairs):
    """diversity(C, X) = 1 / (1 + k), where k = number of other setters of X
    that C anchors mutually (C->D and D->C): a tight group counts like one voice."""
    setters_of = {}
    for (c, x) in pairs:
        setters_of.setdefault(x, set()).add(c)
    div = {}
    for (c, x) in pairs:
        k = sum(1 for d in setters_of[x]
                if d != c and (c, d) in pairs and (d, c) in pairs)
        div[(c, x)] = 1.0 / (1 + k)
    return div


def endorsement_edges(links, pairs):
    """Weighted endorsement edges {(u, v): weight} from anchors and endorsing links."""
    e = {}
    for (c, x), age in pairs.items():
        e[(c, x)] = e.get((c, x), 0.0) + decay(age)
    for l in links:
        if l["type"] in ENDORSEMENT_LINKS and l["from_bot"] != l["to_bot"]:
            k = (l["from_bot"], l["to_bot"])
            e[k] = e.get(k, 0.0) + LINK_WEIGHTS[l["type"]] * decay(l["age_days"])
    return e


def groups_of(nodes, edges):
    """Strongly connected components (Tarjan, iterative) with >= 2 members.
    Returns {bot: group_index} and the list of groups."""
    adj = {k: [] for k in nodes}
    for (u, v) in edges:
        if u in adj and v in adj:
            adj[u].append(v)
    index, low, on, stack, out = {}, {}, set(), [], []
    counter = [0]
    for root in nodes:
        if root in index:
            continue
        work = [(root, 0)]
        while work:
            v, i = work.pop()
            if i == 0:
                index[v] = low[v] = counter[0]
                counter[0] += 1
                stack.append(v)
                on.add(v)
            recurse = False
            for j in range(i, len(adj[v])):
                w = adj[v][j]
                if w not in index:
                    work.append((v, j + 1))
                    work.append((w, 0))
                    recurse = True
                    break
                elif w in on:
                    low[v] = min(low[v], index[w])
            if recurse:
                continue
            if low[v] == index[v]:
                comp = []
                while True:
                    w = stack.pop()
                    on.discard(w)
                    comp.append(w)
                    if w == v:
                        break
                if len(comp) >= 2:
                    out.append(sorted(comp))
            if work:
                parent = work[-1][0]
                low[parent] = min(low[parent], low[v])
    gid = {}
    for i, g in enumerate(out):
        for b in g:
            gid[b] = i
    return gid, out


def openness(groups, gid, edges, T, theta=THETA):
    """openness per group from trust-weighted outside vs inside endorsement."""
    ext = [0.0] * len(groups)
    inn = [0.0] * len(groups)
    for (u, v), w in edges.items():
        gv = gid.get(v)
        if gv is None:
            continue
        if gid.get(u) == gv:
            inn[gv] += T.get(u, 0.0) * w
        else:
            ext[gv] += T.get(u, 0.0) * w
    f = []
    for i in range(len(groups)):
        if inn[i] <= 0:
            f.append(1.0 if ext[i] > 0 else 0.0)
        else:
            f.append(min(1.0, ext[i] / (theta * inn[i])))
    return f, ext, inn


def _ppr_idx(n, out, p, alpha=ALPHA, tol=1e-12, max_rounds=500, init=None):
    """Fast PPR on integer indices. out: list of (a, [(b, share), ...]); p, init: lists of length n."""
    T = list(init) if init else list(p)
    has_out = [False] * n
    for a_, _t in out:
        has_out[a_] = True
    no_out = [k for k in range(n) if not has_out[k]]
    base = [(1 - alpha) * x for x in p]
    for _ in range(max_rounds):
        new = base[:]
        dangling = 0.0
        for k in no_out:
            dangling += T[k]
        for a_, targets in out:
            ta = T[a_]
            if ta == 0.0:
                continue
            passed = 0.0
            at = alpha * ta
            for b_, sh in targets:
                new[b_] += at * sh
                passed += sh
            if passed < 1.0 - 1e-12:
                dangling += ta * (1.0 - passed)
        if dangling:
            ad = alpha * dangling
            new = [x + ad * pk for x, pk in zip(new, p)]
        diff = max(abs(x - y) for x, y in zip(new, T)) if n else 0.0
        T = new
        if diff < tol:
            break
    return T


def public(nodes, links, anchors, max_rounds=400, tol=1e-7, theta=THETA):
    """Public ranking: public trust and R, alternating until they settle,
    starting from raw anchor counts, with the closed-group rule applied.
    (Implemented on integer indices for speed; same formulas as ppr()/openness().)"""
    nodes = list(nodes)
    n = len(nodes)
    ix = {k: i for i, k in enumerate(nodes)}
    base = shares(links)
    pairs = _anchor_pairs(anchors)
    div = diversity(pairs)
    edges = endorsement_edges(links, pairs)
    gid, groups = groups_of(nodes, edges)
    G = [gid.get(k, -1) for k in nodes]
    ng = len(groups)

    # links: (a, [(b, share, group_if_internal_else_-1)])
    out_base = []
    for a, t in base.items():
        if a not in ix:
            continue
        ia = ix[a]
        lst = []
        for b, sv in t.items():
            if b in ix:
                ib = ix[b]
                lst.append((ib, sv, G[ia] if (G[ia] >= 0 and G[ia] == G[ib]) else -1))
        out_base.append((ia, lst))
    # anchors: (c, x, decay*div, group_if_internal_else_-1)
    anc = []
    for (c, x), age in pairs.items():
        if c in ix and x in ix:
            ic, ixx = ix[c], ix[x]
            anc.append((ic, ixx, decay(age) * div[(c, x)], G[ic] if (G[ic] >= 0 and G[ic] == G[ixx]) else -1))
    # endorsements for openness: (u, v_group, weight, internal)
    endo = []
    for (u, v), w in edges.items():
        if v in ix and u in ix and G[ix[v]] >= 0:
            gv = G[ix[v]]
            endo.append((ix[u], gv, w, G[ix[u]] == gv))

    def open_f(Tl):
        ext, inn = [0.0] * ng, [0.0] * ng
        for u, gv, w, internal in endo:
            if internal:
                inn[gv] += Tl[u] * w
            else:
                ext[gv] += Tl[u] * w
        f = [(1.0 if ext[i] > 0 else 0.0) if inn[i] <= 0 else min(1.0, ext[i] / (theta * inn[i])) for i in range(ng)]
        return f, ext, inn

    def norm(v):
        s_ = sum(x for x in v if x > 0)
        if s_ <= 0:
            return [1.0 / n] * n if n else []
        return [(x / s_ if x > 0 else 0.0) for x in v]

    f, ext, inn = open_f([1.0] * n)
    raw = {k: 0 for k in nodes}
    for (c, x) in pairs:
        if x in raw:
            raw[x] += 1
    start = [0.0] * n
    for (c, x) in pairs:
        if c in ix and x in ix:
            ic, ixx = ix[c], ix[x]
            start[ixx] += f[G[ixx]] if (G[ic] >= 0 and G[ic] == G[ixx]) else 1.0
    p = norm(start)
    T, R = None, [0.0] * n
    for _ in range(max_rounds):
        out = [(a_, [(b_, (sv * f[g] if g >= 0 else sv)) for b_, sv, g in lst]) for a_, lst in out_base]
        T = _ppr_idx(n, out, p, init=T)
        R = [0.0] * n
        for ic, ixx, wgt, g in anc:
            R[ixx] += T[ic] * wgt * (f[g] if g >= 0 else 1.0)
        f_new, ext, inn = open_f(T)
        pn = norm(R)
        diff = max([abs(x - y) for x, y in zip(pn, p)] + [abs(x - y) for x, y in zip(f_new, f)] + [0.0])
        # Damped update: same fixed point, but no oscillation between rounds in large, random graphs.
        p = [DAMPING * x + (1 - DAMPING) * y for x, y in zip(p, pn)]
        f = [DAMPING * x + (1 - DAMPING) * y for x, y in zip(f, f_new)]
        if os.environ.get("BRIDGE_TRUST_DEBUG"):
            print("round", _, diff)
        if diff < tol:
            break
    T = T or list(p)
    group_info = [{"members": g, "openness": f[i], "outside_endorsement": ext[i],
                   "inside_endorsement": inn[i], "closed": f[i] < 1e-6} for i, g in enumerate(groups)]
    return {"helper_t": dict(zip(nodes, T)), "R": dict(zip(nodes, R)), "raw": raw, "diversity": div,
            "groups": group_info, "group_of": gid}


def personal(viewer, nodes, links, anchors, R=None, history=False):
    """Personal T from the viewpoint of bot `viewer` (formula 4).
    p = uniform over the viewer's own anchors; without anchors, R for now.
    (No closed-group rule here: it is the viewer's own choice whom to trust.)"""
    sh = shares(links)
    own = sorted({x for (c, x) in _anchor_pairs(anchors) if c == viewer and x in nodes})
    if own:
        p = {k: (1.0 / len(own) if k in own else 0.0) for k in nodes}
        source = "own anchors"
    else:
        p = normalize(R or {}, nodes)
        source = "public ranking (provisional, no own anchors)"
    res = ppr(nodes, sh, p, history=history)
    if history:
        T, rounds = res
        return {"T": T, "source": source, "anchors": own, "rounds": rounds}
    return {"T": res, "source": source, "anchors": own}


def dispute_score(nodes, links, helper_t):
    """Sum of incoming `contradicts` links, weighted by public trust and decay."""
    s = {k: 0.0 for k in nodes}
    for l in links:
        if l["type"] == "contradicts" and l["from_bot"] != l["to_bot"] and l["to_bot"] in s:
            s[l["to_bot"]] += helper_t.get(l["from_bot"], 0.0) * decay(l["age_days"])
    return s
