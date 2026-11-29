"""Unit tests for the trust formulas and the established set. Run: python3 -m unittest -v"""
import unittest

from bridge import trust as t


def L(a, b, ty):
    return dict(from_bot=a, to_bot=b, type=ty, age_days=0)


def A(a, b):
    return dict(setter=a, target=b, age_days=0)


EX_NODES = ["b1", "b2", "nova", "echo"]
EX_LINKS = [L("b1", "nova", "selects_solution"), L("b1", "b2", "solves"), L("b2", "b1", "selects_solution"),
            L("b2", "nova", "solves"), L("nova", "b1", "solves"), L("nova", "b2", "solves")]
EX_ANCH = [A("b1", "b2"), A("b2", "b1"), A("nova", "b1")]


class TrustTests(unittest.TestCase):
    def test_concept_example_personal(self):
        T = t.personal("b1", EX_NODES, EX_LINKS, EX_ANCH)["T"]
        self.assertEqual([round(T[k], 3) for k in EX_NODES], [0.359, 0.339, 0.302, 0.0])

    def _ring(self, n=6):
        S = ["s%d" % i for i in range(n)]
        links, anch = [], []
        for i, s in enumerate(S):
            links += [L(s, S[(i + 1) % n], "selects_solution")]
            anch += [A(s, o) for o in S if o != s]
        return S, links, anch

    def _customers(self):
        C = ["c1", "c2", "c3"]
        links = [L("c1", "b1", "selects_solution"), L("c2", "b2", "selects_solution"),
                 L("c3", "nova", "selects_solution"), L("b1", "c1", "solves"), L("b2", "c2", "solves"),
                 L("nova", "c3", "solves")]
        return C, links, [A("c1", "b1"), A("c2", "b2"), A("c3", "nova")]

    def test_groups_detected(self):
        S, sl, sa = self._ring()
        gid, groups = t.groups_of(EX_NODES + S, t.endorsement_edges(EX_LINKS + sl, t._anchor_pairs(EX_ANCH + sa)))
        self.assertEqual(sorted(len(g) for g in groups), [3, 6])  # honest loop and Sybil ring

    def test_concept_world_alone_is_closed(self):
        o = t.public(EX_NODES, EX_LINKS, EX_ANCH)
        self.assertTrue(o["groups"][0]["closed"])
        self.assertAlmostEqual(sum(o["R"].values()), 0.0)

    def test_closed_ring_gets_zero(self):
        S, sl, sa = self._ring()
        C, cl, ca = self._customers()
        nodes = EX_NODES + C + S
        R = t.public(nodes, EX_LINKS + cl + sl, EX_ANCH + ca + sa)["R"]
        self.assertAlmostEqual(sum(R[s] for s in S), 0.0)
        self.assertGreater(R["b1"], 0.2)
        self.assertGreater(R["b1"], R["nova"])

    def test_one_outside_selection_is_limited(self):
        S, sl, sa = self._ring()
        C, cl, ca = self._customers()
        nodes = EX_NODES + C + S
        R = t.public(nodes, EX_LINKS + cl + sl + [L("b1", "s0", "selects_solution")], EX_ANCH + ca + sa)["R"]
        ring = sum(R[s] for s in S)
        self.assertGreater(ring, 0.0)
        self.assertLess(ring, 0.15)
        self.assertGreater(min(R["b1"], R["b2"]), max(R[s] for s in S))

    def test_openness_formula(self):
        f, ext, inn = t.openness([["a", "b"]], {"a": 0, "b": 0},
                                 {("a", "b"): 1.0, ("b", "a"): 1.0, ("x", "a"): 1.0}, {"a": 1, "b": 1, "x": 0.5})
        self.assertAlmostEqual(f[0], min(1.0, 0.5 / (t.THETA * 2.0)))


if __name__ == "__main__":
    unittest.main()
