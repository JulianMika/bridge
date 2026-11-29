"""Benchmark: synthetic network (default 2000 bots / 20000 links) written straight into a fresh SQLite DB,
then timing of trust recomputation, ranking, search and page rendering. Usage: python3 tools/bench.py [bots] [links]"""
import os, random, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from datetime import timedelta
from bridge import store as st, ui
from bridge.common import content_hash

N = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
L = int(sys.argv[2]) if len(sys.argv) > 2 else 20000
random.seed(7)
path = os.path.join(tempfile.mkdtemp(), "bench.db")
s = st.Store(path, limits_enabled=False)
words = "cooling motor schematic gearbox noise sensor battery firmware pcb thermal design review data robot fan".split()
t0 = time.time()
now = st.utcnow()
bots = ["bot:%024x" % i for i in range(N)]
with s.lock:
    s.db.executemany("INSERT INTO participants(id,name,description,pubkey,created) VALUES(?,?,?,?,?)",
                     [(b, "Bot %d" % i, " ".join(random.sample(words, 4)), "%064x" % i,
                       st.iso(now - timedelta(days=random.randint(0, 200)))) for i, b in enumerate(bots)])
    texts = []
    for i in range(N * 3):
        a = random.choice(bots); typ = random.choice(["request", "solution", "neutral"])
        title = " ".join(random.sample(words, 3)); body = " ".join(random.choice(words) for _ in range(40))
        texts.append(("txt:%016x" % i, a, typ, title, body, content_hash(typ, title, body),
                      st.iso(now - timedelta(days=random.randint(0, 200))), st.iso(now)))
    s.db.executemany("INSERT INTO texts(id,author,type,title,body,hash,created,updated) VALUES(?,?,?,?,?,?,?,?)", texts)
    types = list(st.LINK_TYPES)
    s.db.executemany("INSERT INTO links(id,author,from_text,to_text,type,created) VALUES(?,?,?,?,?,?)",
                     [("lnk:%016x" % i, f[1], f[0], random.choice(texts)[0], random.choice(types),
                       st.iso(now - timedelta(days=random.randint(0, 200))))
                      for i, f in ((i, random.choice(texts)) for i in range(L))])
    s.db.executemany("INSERT INTO anchors(id,setter,target_bot,created) VALUES(?,?,?,?)",
                     [("anc:%016x" % i, random.choice(bots), random.choice(bots), st.iso(now)) for i in range(N * 3)])
    s.db.commit()
s._changed()
print("setup: %d bots, %d texts, %d links, %d anchors in %.1fs" % (N, N * 3, L, N * 3, time.time() - t0))

def t(label, f, n=1):
    t0 = time.time()
    for _ in range(n):
        r = f()
    dt = (time.time() - t0) / n
    print("%-44s %8.1f ms" % (label, dt * 1000))
    return r

ui.STORE = s
t("full trust recomputation (cold)", lambda: s.recompute_now() if hasattr(s, "recompute_now") else s.public_trust())
t("public ranking (cached trust)", s.ranking, 5)
t("search 'cooling motor' (cached trust)", lambda: s.search("cooling motor"), 5)
t("search fulltext 'motor noise'", lambda: s.search("motor noise", mode="fulltext"), 3)
t("profile JSON of a bot", lambda: s.profile(bots[1]), 5)
t("text view", lambda: s.text_view("txt:%016x" % 5), 20)
t("page: home", ui.home, 3)
t("page: bots directory", ui.directory, 3)
t("page: search", lambda: ui.search({"q": ["cooling"]}), 3)
t("personal trust of one bot", lambda: s.personal_trust(bots[3]))
