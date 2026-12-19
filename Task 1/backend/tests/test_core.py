import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import core

D = core.load(os.path.join(os.path.dirname(__file__), "..", "data"))


class T(unittest.TestCase):
    def test_phone(self):
        self.assertEqual(core.norm_phone("+91 88889 93434"), "8888993434")
        self.assertEqual(core.norm_phone("917204082411"), "7204082411")
        self.assertIsNone(core.norm_phone("0"))
        self.assertIsNone(core.norm_phone(""))

    def test_credit(self):
        self.assertEqual([core.norm_credit(x) for x in ("COD", "30 days", "15", "0", "")], [0, 30, 15, 0, None])

    def test_dates(self):
        for s in ("22/12/2024", "2020-11-17", "05-Dec-21"):
            self.assertIsNotNone(core.parse_date(s))

    def test_towns_all_map_to_a_bdm_territory(self):
        terr = {b["territory"] for b in D["bdms"]}
        self.assertEqual({o["territory"] for o in D["outlets"].values()}, terr)

    def test_segments(self):
        self.assertEqual(core.health([0, 0, 0, 0, 0, 0])["segment"], "inactive")
        self.assertEqual(core.health([5, 5, 5, 5, 0, 0])["segment"], "quiet")
        self.assertEqual(core.health([5, 0, 0, 0, 0, 0])["segment"], "lapsed")
        self.assertEqual(core.health([5, 5, 5, 5, 5, 2])["segment"], "slipping")

    def test_status_field_cannot_be_trusted(self):
        self.assertGreater(D["audit"]["status_contradicts_billing"], 100)

    def test_beat_is_full_and_unique(self):
        c = [o for o in D["outlets"].values() if o["territory"] == "Madurai"]
        plan = core.plan_week(c, {})
        codes = [x for d in plan for x, _ in d]
        self.assertEqual(len(codes), len(set(codes)))
        self.assertTrue(all(len(d) <= 10 for d in plan))

    def test_shared_wall_neighbours_found(self):
        self.assertTrue(any(o["neighbours"] for o in D["outlets"].values() if o["territory"] == "Madurai"))


if __name__ == "__main__":
    unittest.main()
