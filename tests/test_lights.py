"""Lights in the drawers, tried against a pretend WLED controller."""
import os
import socket
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lights as L
import server as W
from fake_wled import FakeWled
from store import Problem

CAB = {"id": 1, "name": "Cabinet 1", "kind": "cabinet", "rows": 3, "cols": 4}


def order(place=CAB, **config):
    """Drawers in the order the strip passes them."""
    c = L.clean({"host": "x", "row": 4, **config}, place)
    drawers = [f"{chr(65 + r)}{n + 1}" for r in range(place["rows"]) for n in range(place["cols"])]
    return " ".join(sorted(drawers, key=lambda d: L.numbers(c, place, d)))


class Numbers(unittest.TestCase):
    def test_every_way_to_lay_the_strip(self):
        self.assertEqual(order(), "A1 A2 A3 A4 B4 B3 B2 B1 C1 C2 C3 C4")
        self.assertEqual(order(zigzag=False), "A1 A2 A3 A4 B1 B2 B3 B4 C1 C2 C3 C4")
        self.assertEqual(order(corner="top-right"), "A4 A3 A2 A1 B1 B2 B3 B4 C4 C3 C2 C1")
        self.assertEqual(order(corner="bottom-left"), "C1 C2 C3 C4 B4 B3 B2 B1 A1 A2 A3 A4")
        self.assertEqual(order(corner="bottom-right", zigzag=False), "C4 C3 C2 C1 B4 B3 B2 B1 A4 A3 A2 A1")

    def test_more_lights_than_drawers(self):
        c = L.clean({"host": "x", "row": 7, "first": 11, "between": 2}, CAB)
        row_a = [L.numbers(c, CAB, f"A{n}") for n in (1, 2, 3, 4)]
        self.assertEqual(sum(row_a, []), list(range(10, 17)))  # each light belongs to exactly one drawer
        self.assertTrue(all(row_a))
        self.assertEqual(min(L.numbers(c, CAB, "B4")), 19)
        self.assertEqual(L.used(c, CAB), 10 + 3 * 7 + 2 * 2)
        for row in range(4, 30):
            every = [n for d in order().split() for n in L.numbers({**c, "row": row}, CAB, d)]
            self.assertEqual(len(every), len(set(every)))

    def test_places_that_are_no_drawer(self):
        c = L.clean({"host": "x", "row": 4}, CAB)
        for slot in ("", "D1", "A5", "A0", "x"):
            self.assertEqual(L.numbers(c, CAB, slot), [])
        box = {"kind": "box", "name": "Blue box", "rows": 0, "cols": 0}
        self.assertEqual(L.numbers(L.clean({"host": "x", "first": 5, "row": 2}, box), box), [4, 5])

    def test_wrong_settings(self):
        for bad in ({"host": ""}, {"host": "a b"}, {"host": "x!y"}, {"host": "-x"}, {"host": "x", "row": 3}, {"host": "x", "row": "many"}, {"host": "x", "corner": "middle"}, {"host": "x", "first": 0.5}):
            with self.assertRaises(Problem, msg=bad):
                L.clean(bad, CAB)
        self.assertEqual(L.clean({"host": " HTTP://192.168.1.50/json "}, CAB)["host"], "192.168.1.50")


class Talking(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.app = W.App(self.dir.name, use_kicad=False)
        self.s = self.app.store
        self.cab = self.s.add_place("Cabinet 1", "cabinet", 3, 4)
        self.fakes = []

    def tearDown(self):
        self.app.lights.off()
        for f in self.fakes:
            f.close()
        self.s.db.close()
        self.dir.cleanup()

    def wled(self, *a, **k):
        self.fakes.append(FakeWled(*a, **k))
        return self.fakes[-1]

    def part(self, name, place, **k):
        return self.s.add_part(name=name, place=place, qty=5, **k)

    def test_one_part(self):
        w = self.wled(12)
        self.app.do_save_lights(self.cab, {"host": w.host})
        got = self.app.do_light([self.part("NE555", "B4")])
        self.assertEqual(w.lit(), {4: "00FF00"})
        self.assertEqual(got["shown"][0]["where"], ["Cabinet 1 B4"])
        self.app.do_light([self.part("LM358", "A1")])
        self.assertEqual(w.lit(), {0: "00FF00"})  # the one before is dark again
        self.app.do_lights_off()
        self.assertEqual((w.on, w.bri, w.segs[0]["frz"]), (True, 128, False))  # the strip has its own pattern back

    def test_a_strip_that_was_off_goes_off_again(self):
        w = self.wled(12)
        w.on = False
        self.app.do_save_lights(self.cab, {"host": w.host})
        self.app.do_light_drawer(self.cab, "C4")
        self.assertEqual(w.lit(), {11: "00FF00"})
        self.app.do_lights_off()
        self.assertFalse(w.on)

    def test_lights_go_off_by_themselves(self):
        w = self.wled(12)
        w.on = False
        self.app.lights.show({w.host: {3: "00FF00"}}, 0.05)
        self.assertTrue(w.lit())
        for _ in range(100):
            if not w.on:
                break
            time.sleep(0.02)
        self.assertEqual(w.lit(), {})

    def test_a_colour_for_each_part(self):
        w = self.wled(12)
        self.app.do_save_lights(self.cab, {"host": w.host})
        ids = [self.part(f"chip {n}", d) for n, d in enumerate("A1 A2 A3 A4 B4 B3 B2 B1 C1".split())]
        same, none = self.part("with chip 0", "A1"), self.s.add_part(name="loose")
        got = self.app.do_light([*ids, same, none], stay=True)
        self.assertEqual([x["id"] for x in got["shown"]], ids[:7] + [same])
        self.assertEqual((got["later"], got["dark"]), (ids[7:], [none]))
        self.assertEqual(len({x["hex"] for x in got["shown"]}), 7)
        self.assertEqual(got["shown"][-1]["hex"], got["shown"][0]["hex"])
        self.assertEqual(w.lit(), {n: x["hex"] for n, x in enumerate(got["shown"][:7])})
        self.assertEqual(len(self.app.do_light(got["later"], stay=True)["shown"]), 2)
        self.assertEqual(set(w.lit()), {7, 8})

    def test_a_part_in_two_places_on_two_controllers(self):
        a, b = self.wled(12), self.wled(1)
        box = self.s.add_place("Blue box")
        self.app.do_save_lights(self.cab, {"host": a.host})
        self.app.do_save_lights(box, {"host": b.host})
        p = self.part("100nF", "A2")
        self.s.split(p, place="Blue box", qty=2)
        self.app.do_light([p])
        self.assertEqual((a.lit(), b.lit()), ({1: "00FF00"}, {0: "00FF00"}))
        self.s.stock(p, "take", 2, spot=self.s.state()["parts"][0]["spots"][0]["id"])
        self.app.do_light([p])  # the box is empty now, so it goes back to its own pattern
        self.assertEqual((a.lit(), b.lit()), ({1: "00FF00"}, {0: "EFFECT"}))

    def test_lights_per_row_are_worked_out(self):
        w = self.wled(24)
        self.assertEqual(self.app.do_try_lights(self.cab, {"host": w.host}, "A1"), {"name": "Drawer lights", "count": 24, "row": 8})
        self.assertEqual(w.lit(), {0: "00FF00", 1: "00FF00"})
        self.app.do_save_lights(self.cab, {"host": w.host, "row": 4})
        two = self.s.add_place("Cabinet 2", "cabinet", 3, 4)
        self.assertEqual(self.app.do_try_lights(two, {"host": w.host, "first": 13}, "A1")["row"], 4)  # the strip is shared
        self.assertEqual(set(w.lit()), {12})

    def test_a_strip_in_several_segments(self):
        w = self.wled(12, [(0, 5), (5, 12)])
        self.app.do_save_lights(self.cab, {"host": w.host})
        self.app.lights.show({w.host: {4: "FF0000", 5: "0030FF"}}, 5)
        self.assertEqual(w.lit(), {4: "FF0000", 5: "0030FF"})
        self.app.do_lights_off()
        gap = self.wled(12, [(0, 5)])
        with self.assertRaisesRegex(Problem, "no segment"):
            self.app.lights.show({gap.host: {8: "FF0000"}}, 5)

    def test_problems_are_said_plainly(self):
        w = self.wled(8)
        with self.assertRaisesRegex(Problem, "needs 12 lights, but Drawer lights has 8"):
            self.app.do_save_lights(self.cab, {"host": w.host})
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            gone = f"127.0.0.1:{s.getsockname()[1]}"
        with self.assertRaisesRegex(Problem, "did not answer"):
            self.app.do_save_lights(self.cab, {"host": gone})
        with mock.patch("lights.socket.gethostbyname", return_value="93.184.216.34"), self.assertRaisesRegex(Problem, "own network"):
            self.app.do_save_lights(self.cab, {"host": "example.com"})
        self.assertIsNone(self.s.places()[0]["lights"])
        with self.assertRaises(Problem):
            self.app.do_light_drawer(self.cab, "A1")

    def test_one_dead_controller_does_not_stop_the_other(self):
        good, dead, box = self.wled(12), self.wled(1), self.s.add_place("Blue box")
        self.app.do_save_lights(self.cab, {"host": good.host})
        self.app.do_save_lights(box, {"host": dead.host})
        ids = [self.part("a", "Blue box"), self.part("b", "A1")]
        dead.close()
        self.fakes.remove(dead)
        with mock.patch("lights.look", side_effect=lambda h, timeout=3, real=L.look: real(h, 0.3)), self.assertRaises(Problem):
            self.app.do_light(ids)
        self.assertEqual(good.lit(), {0: "0030FF"})

    def test_phones_light_but_do_not_see_the_address(self):
        w = self.wled(12)
        self.app.do_save_lights(self.cab, {"host": w.host})
        self.assertIs(self.app.phone_state()["places"][0]["lights"], True)
        self.assertTrue({"light", "light_drawer", "lights_off"} <= W.PHONE_MAY)
        self.assertFalse({"save_lights", "try_lights", "find_lights"} & W.PHONE_MAY)
        self.app.do_save_lights(self.cab)
        self.assertIs(self.app.phone_state()["places"][0]["lights"], False)

    def test_finding_controllers(self):
        w = self.wled(30)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.bind(("127.0.0.1", 0))

            def answer():
                data, who = s.recvfrom(1000)
                s.sendto(data[:2] + b"\x84\x00" + data[4:], who)
            threading.Thread(target=answer, daemon=True).start()
            with mock.patch("lights.look", side_effect=lambda h, t, real=L.look: real(w.host, t)):
                self.assertEqual(L.find(0.5, s.getsockname()), [{"host": "127.0.0.1", "name": "Drawer lights", "count": 30}])


if __name__ == "__main__":
    unittest.main()
