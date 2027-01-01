import math
import os
import re
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import colours
import lists as L
from store import SCHEMA, Problem, Store


def line(name, qty, **k):
    return {"name": name, "qty": qty, "value": "", "mpn": "", "lcsc": "", "package": "", "category": "Other", **k}


class Base(unittest.TestCase):
    def setUp(self):
        self.s = Store(":memory:")

    def tearDown(self):
        self.s.db.close()

    def part(self, id_):
        return next(p for p in self.s.state()["parts"] if p["id"] == id_)

    def qty(self, id_):
        return self.part(id_)["qty"]


class Stock(Base):
    def test_add_take_count_and_undo(self):
        a = self.s.add_part(name="10k 0603", qty=50)
        self.s.stock(a, "take", 8)
        self.s.stock(a, "count", 40)
        self.assertEqual(self.qty(a), 40)
        self.s.undo(self.s.history(a)[0]["id"])
        self.assertEqual(self.qty(a), 42)

    def test_never_below_zero(self):
        a = self.s.add_part(name="x", qty=3)
        with self.assertRaises(Problem):
            self.s.stock(a, "take", 4)
        self.assertEqual((self.qty(a), len(self.s.history(a))), (3, 1))

    def test_undo_refused_when_already_used(self):
        a = self.s.add_part(name="x", qty=10)
        first = self.s.history(a)[0]["id"]
        self.s.stock(a, "take", 5)
        with self.assertRaises(Problem):
            self.s.undo(first)
        self.assertEqual(self.qty(a), 5)

    def test_undo_twice_refused(self):
        a = self.s.add_part(name="x", qty=10)
        m = self.s.stock(a, "take", 5)
        self.s.undo(m)
        with self.assertRaises(Problem):
            self.s.undo(m)

    def test_first_count_undone_goes_back_to_not_counted(self):
        a = self.s.add_part(name="x")
        self.assertEqual(self.part(a)["counted"], 0)
        m = self.s.stock(a, "count", 0)
        self.assertEqual(self.part(a)["counted"], 1)
        self.s.undo(m)
        self.assertEqual(self.part(a)["counted"], 0)

    def test_bad_amounts(self):
        a = self.s.add_part(name="x", qty=1)
        for bad in ("", "two", 0, -1, 1.5):
            with self.assertRaises(Problem, msg=repr(bad)):
                self.s.stock(a, "add", bad)

    def test_failed_add_leaves_nothing(self):
        with self.assertRaises(Problem):
            self.s.add_part(name="x", qty=-1, place="New box")
        st = self.s.state()
        self.assertEqual((st["parts"], st["places"]), ([], []))


class Places(Base):
    def test_drawers(self):
        c = self.s.add_place("Cabinet 1", "cabinet", 4, 5)
        a = self.s.add_part(name="x", qty=1, place="b3")
        self.assertEqual((self.part(a)["place_id"], self.part(a)["slot"]), (c, "B3"))
        with self.assertRaises(Problem):
            self.s.add_part(name="y", qty=1, place="F1")
        with self.assertRaises(Problem):
            self.s.edit_place(c, rows=1)
        with self.assertRaises(Problem):
            self.s.delete_place(c)

    def test_new_box_from_typing(self):
        a = self.s.add_part(name="x", qty=1, place="Blue box")
        b = self.s.add_part(name="y", qty=1, place="blue BOX")
        self.assertEqual(self.part(a)["place_id"], self.part(b)["place_id"])


class Projects(Base):
    def setUp(self):
        super().setUp()
        self.p = self.s.import_project("Lamp", [
            line("10k", 2, value="10k", package="0603", category="Resistors"),
            line("Regulator", 1, mpn="AP2112K-3.3TRG1", category="Chips")], version="v1")["project_id"]
        self.r, self.u = [l["part_id"] for l in self.s.state()["projects"][0]["lines"]]

    def can(self, i=0):
        return self.s.state()["projects"][i]["can_build"]

    def test_listed_parts_are_not_counted(self):
        self.assertEqual((self.part(self.r)["counted"], self.qty(self.r), self.can()), (0, 0, 0))

    def test_build_takes_parts_and_undo_returns_them(self):
        self.s.stock(self.r, "count", 11)
        self.s.stock(self.u, "count", 4)
        self.assertEqual(self.can(), 4)
        b = self.s.build(self.p, 3)
        self.assertEqual((self.qty(self.r), self.qty(self.u)), (5, 1))
        self.s.undo(build_id=b)
        self.assertEqual((self.qty(self.r), self.qty(self.u)), (11, 4))

    def test_short_build_changes_nothing(self):
        self.s.stock(self.r, "count", 11)
        with self.assertRaises(Problem):
            self.s.build(self.p, 1)
        self.assertEqual(self.qty(self.r), 11)
        self.s.build(self.p, 1, short_ok=True)
        self.assertEqual(self.qty(self.r), 9)

    def test_same_part_number_is_shared(self):
        r = self.s.import_project("Fan", [line("LDO", 1, mpn="ap2112k 3.3trg1")])
        self.assertEqual(r["new_parts"], 0)
        self.assertEqual(self.part(self.u)["uses"], [self.p, r["project_id"]])

    def test_tax_mark_comes_with_its_price(self):
        self.s.import_project("A", [line("Chip", 1, mpn="ABC12345", price=None, price_taxed=0)])
        self.s.import_project("B", [line("Chip", 1, mpn="ABC12345", price=10, price_taxed=1)])
        p = next(p for p in self.s.state()["parts"] if p["mpn"] == "ABC12345")
        self.assertEqual((p["price"], p["price_taxed"]), (10, 1))

    def test_board_label_is_not_the_part_name(self):
        self.s.import_project("A", [line("WALL BUTTON", 1, value="WALL BUTTON", mpn="KF128-5.08-2P", described=False),
                                    line("TL331", 1, value="TL331", mpn="TL331IDBVR", described=False)])
        names = {p["name"] for p in self.s.state()["parts"]}
        self.assertTrue({"KF128-5.08-2P", "TL331"} <= names)

    def test_different_voltage_is_not_shared(self):
        a = self.s.import_project("A", [line("100nF 50V", 1, value="100nF 50V", package="0603")])
        b = self.s.import_project("B", [line("100nF 16V", 1, value="100nF 16V", package="0603")])
        c = self.s.import_project("C", [line("0.1uF 50V", 1, value="0.1uF 50V", package="0603")])
        self.assertEqual((a["new_parts"], b["new_parts"], c["new_parts"]), (1, 1, 0))

    def test_plain_line_uses_the_part_you_own(self):
        a = self.s.add_part(name="4.7k", category="Resistors", package="0603", mpn="0603WAF4701T5E", qty=100)
        r = lambda n, **k: self.s.import_project(n, [line("4k7", 1, value="4k7", package="0603", category="Resistors", **k)])["new_parts"]
        self.assertEqual(r("Plain"), 0)
        self.assertEqual(r("Exact other part", mpn="RC0603FR-074K7L"), 1)
        self.assertEqual(self.s.import_project("Fine", [line("4k7 0.1%", 1, value="4k7 0.1%", package="0603", category="Resistors")])["new_parts"], 1)
        self.assertEqual(len(self.part(a)["uses"]), 1)

    def test_thermistor_is_not_a_resistor(self):
        a = self.s.add_part(name="10k NTC 0603", category="Resistors", package="0603", qty=5)
        self.assertIsNone(self.part(a)["kind"])
        self.assertNotIn(a, self.s.quick_preview("10k 0603 x5")["matches"])

    def test_quantities_for_ten_boards(self):
        p = self.s.import_project("Ten", [line("Screw", 25)], boards=10)["project_id"]
        self.assertEqual(list(self.s.needs(p, 1).values()), [3])
        self.assertEqual(list(self.s.needs(p, 10).values()), [25])

    def test_buy_list_counts_shared_parts_once(self):
        fan = self.s.import_project("Fan", [line("LDO", 1, mpn="AP2112K-3.3TRG1")])["project_id"]
        self.s.stock(self.u, "count", 10)
        self.s.stock(self.r, "count", 100)
        self.s.plan(self.p, 10)
        self.assertEqual(self.s.buy_list(), [])
        self.s.plan(fan, 10)
        self.assertEqual([(b["part_id"], b["qty"]) for b in self.s.buy_list()], [(self.u, 10)])
        self.s.receive(self.u, 10)
        self.assertEqual(self.s.buy_list(), [])

    def test_keep_at_least_and_extra(self):
        self.s.stock(self.r, "count", 5)
        self.s.edit_part(self.r, min_qty=20)
        self.s.set_extra(self.r, 30)
        self.assertEqual(self.s.buy_list()[0]["qty"], 45)
        self.s.receive(self.r, 25)
        self.assertEqual(self.s.buy_list()[0]["qty"], 20)

    def test_left_out_lines_are_not_needed(self):
        self.s.stock(self.r, "count", 10)
        l = self.s.state()["projects"][0]["lines"][1]["id"]
        self.s.edit_line(l, skip=True)
        self.assertEqual(self.can(), 5)

    def test_join_two_entries(self):
        b = self.s.add_part(name="AP2112 regulator", qty=7, place="Bag")
        self.s.merge(b, self.u)
        self.assertEqual((self.qty(self.u), self.part(self.u)["counted"]), (7, 1))
        self.assertIsNotNone(self.part(self.u)["place_id"])

    def test_used_part_cannot_be_deleted(self):
        with self.assertRaises(Problem):
            self.s.delete_part(self.r)

    def test_same_version_twice_refused(self):
        with self.assertRaises(Problem):
            self.s.import_project("lamp", [line("x", 1)], version="V1")

    def test_quick_add_finds_known_parts(self):
        self.assertEqual(self.s.quick_preview("AP2112K-3.3 x10")["matches"], [self.u])
        self.assertEqual(self.s.quick_preview("10k 0603 x10")["matches"], [self.r])
        self.assertEqual(self.s.quick_preview("10k 0805 x10")["matches"], [])


class QuickAdd(Base):
    def test_onto_a_known_part_with_a_new_box(self):
        a = self.s.add_part(name="10k 0603", qty=5)
        got = self.s.quick_add("10k 0603 x50 in Blue box", into=a)
        self.assertEqual((got["id"], self.qty(a)), (a, 55))
        self.assertIsNotNone(self.part(a)["place_id"])
        self.s.undo(got["move_id"])
        self.assertEqual(self.qty(a), 5)

    def test_typed_part_is_found_by_a_list(self):
        got = self.s.quick_add("AO3400A SOT-23 mosfet x5")
        self.assertEqual(self.part(got["id"])["mpn"], "AO3400A")
        self.assertEqual(self.s.import_project("P", [line("Q", 1, mpn="AO3400A")])["new_parts"], 0)

    def test_unknown_drawer_adds_nothing(self):
        a = self.s.add_part(name="10k 0603", qty=5)
        for into in (a, None):
            with self.assertRaises(Problem):
                self.s.quick_add("10k 0603 x50 in A3", into=into)
        self.assertEqual((self.qty(a), len(self.s.state()["parts"])), (5, 1))

    def test_no_amount_means_not_counted(self):
        self.assertEqual(self.part(self.s.quick_add("AP2112K-3.3")["id"])["counted"], 0)


class Places(Base):
    def setUp(self):
        super().setUp()
        self.s.add_place("Cabinet 1", "cabinet", 3, 4)
        self.s.add_place("Blue box")
        self.a = self.s.add_part(name="10k 0603", qty=50, place="A1")

    def spots(self, id_=None):
        return [s["qty"] for s in self.part(id_ or self.a)["spots"]]

    def test_split_take_and_undo(self):
        self.s.split(self.a, place="Blue box", qty=20)
        self.assertEqual((self.qty(self.a), self.spots()), (50, [20]))
        self.s.stock(self.a, "take", 35)  # main place first, then the box
        self.assertEqual((self.qty(self.a), self.spots()), (15, [15]))
        self.s.undo(self.s.history(self.a)[0]["id"])
        self.assertEqual((self.qty(self.a), self.spots()), (50, [20]))
        self.s.undo(self.s.history(self.a)[2]["id"])
        self.assertEqual((self.qty(self.a), self.spots()), (50, [0]))

    def test_each_place_has_its_own_count(self):
        spot = self.s.split(self.a, place="Blue box", qty=20)["spot"]
        self.s.stock(self.a, "count", 5, spot=spot)
        self.assertEqual((self.qty(self.a), self.spots()), (35, [5]))
        self.s.stock(self.a, "count", 10, spot=0)
        self.assertEqual((self.qty(self.a), self.spots()), (15, [5]))
        for where, n in ((spot, 6), (0, 11)):
            with self.assertRaises(Problem):
                self.s.stock(self.a, "take", n, spot=where)
        self.assertEqual((self.qty(self.a), self.spots()), (15, [5]))

    def test_cannot_move_more_than_there_is(self):
        with self.assertRaises(Problem):
            self.s.split(self.a, place="Blue box", qty=51)
        self.assertEqual(self.spots(), [])
        with self.assertRaises(Problem):
            self.s.split(self.a, place="A1", qty=1)

    def test_place_in_use_by_a_second_pile_stays(self):
        self.s.split(self.a, place="C4", qty=1)
        with self.assertRaises(Problem):
            self.s.edit_place(1, rows=2)
        self.s.split(self.a, place="Blue box", qty=1)
        with self.assertRaises(Problem):
            self.s.delete_place(2)

    def test_remove_second_place_keeps_the_pieces(self):
        spot = self.s.split(self.a, place="Blue box", qty=20)["spot"]
        move = self.s.drop_spot(spot)
        self.assertEqual((self.qty(self.a), self.spots()), (50, []))
        with self.assertRaises(Problem):
            self.s.undo(move)

    def test_main_place_moved_onto_the_second(self):
        self.s.split(self.a, place="Blue box", qty=20)
        self.s.edit_part(self.a, place_id=2)
        self.assertEqual((self.qty(self.a), self.spots()), (50, []))

    def test_undo_when_the_pile_has_shrunk(self):
        spot = self.s.split(self.a, place="Blue box")["spot"]
        add = self.s.stock(self.a, "add", 10, spot=spot)
        self.s.stock(self.a, "take", 8, spot=spot)
        self.s.undo(add)
        self.assertEqual(self.qty(self.a), 42)
        self.assertLessEqual(sum(self.spots()), 42)

    def test_join_keeps_each_pile_where_it_is(self):
        b = self.s.add_part(name="10k", qty=7, place="Blue box")
        self.s.merge(b, self.a)
        p = self.part(self.a)
        self.assertEqual((p["qty"], p["place_id"], [(s["place_id"], s["qty"]) for s in p["spots"]]), (57, 1, [(2, 7)]))


class Rough(Base):
    """Plenty and Few: useful without counting."""

    def test_plenty_builds_and_is_never_bought(self):
        a, b = self.s.add_part(name="10k 0603", package="0603", min_qty=100), self.s.add_part(name="NE555", qty=4)
        self.s.stock(a, "plenty")
        self.s.import_project("P", [line("10k", 3, value="10k", package="0603", category="Resistors"), line("NE555", 2)])
        self.assertEqual(self.s.can_build(1), 2)
        self.assertEqual(self.s.buy_list(), [])
        build = self.s.build(1, 2)
        self.assertEqual((self.part(a)["level"], self.qty(a), self.qty(b)), ("plenty", 0, 0))
        self.s.undo(build_id=build)
        self.assertEqual((self.part(a)["level"], self.qty(b)), ("plenty", 4))

    def test_everything_plenty_has_no_limit(self):
        self.s.stock(self.s.add_part(name="NE555"), "plenty")
        self.s.import_project("P", [line("NE555", 2)])
        self.assertIsNone(self.s.can_build(1))
        self.s.build(1, 5)

    def test_few_goes_on_the_buy_list(self):
        a = self.s.add_part(name="NE555")
        self.s.stock(a, "few")
        self.assertEqual([(x["qty"], x["why"], x["uncounted"]) for x in self.s.buy_list()], [(1, ["only a few left"], False)])
        self.s.receive(a, 25)
        self.assertEqual((self.qty(a), self.part(a)["counted"], self.part(a)["level"], self.s.buy_list()), (25, 1, "", []))

    def test_adding_and_taking_keeps_plenty(self):
        a = self.s.add_part(name="NE555")
        self.s.stock(a, "plenty")
        self.s.stock(a, "add", 5)
        self.s.stock(a, "take", 9)
        self.assertEqual((self.part(a)["level"], self.part(a)["counted"], self.qty(a)), ("plenty", 0, 0))

    def test_undo_brings_the_count_back(self):
        a = self.s.add_part(name="NE555", qty=12)
        self.s.undo(self.s.stock(a, "plenty"))
        self.assertEqual((self.qty(a), self.part(a)["counted"], self.part(a)["level"]), (12, 1, ""))
        m = self.s.stock(a, "few")
        n = self.s.stock(a, "count", 3)
        self.s.undo(n)
        self.assertEqual((self.part(a)["level"], self.qty(a)), ("few", 0))
        self.s.undo(m)
        self.assertEqual(self.qty(a), 12)

    def test_counting_card(self):
        a = self.s.add_part(name="NE555")
        self.s.count_up(a, "count", 7, "Blue box")
        self.assertEqual((self.qty(a), self.s.state()["places"][0]["name"]), (7, "Blue box"))
        b = self.s.add_part(name="LM358")
        with self.assertRaises(Problem):
            self.s.count_up(b, "plenty", place="A9")  # no such drawer: nothing is saved
        self.assertEqual(self.part(b)["level"], "")

    def test_typed_and_exported(self):
        self.s.add_place("Cabinet 1", "cabinet", 3, 4)
        for text, name, place in (("10k 0603 plenty in A3", "10k 0603", "A3"), ("NE555 in A2 lots", "NE555", "A2")):
            p = self.part(self.s.quick_add(text)["id"])
            self.assertEqual((p["name"], p["level"], p["slot"]), (name, "plenty", place))
        rows = L.read_file("x.csv", self.s.csv_parts().encode())[0][1]
        g, new = L.guess(rows), Store(":memory:")
        new.import_stock(L.to_lines(rows, g["header"], g["columns"])[0])
        self.assertEqual({p["level"] for p in new.state()["parts"]}, {"plenty"})
        new.db.close()

    def test_key_for_phones_is_not_shown(self):
        self.s.private("phone_key", "secret")
        self.assertNotIn("secret", str(self.s.state()))


class Kinds(Base):
    def test_rename_keeps_parts_and_behaviour(self):
        a = self.s.add_part(name="10k 0603", qty=1)
        self.s.save_kind("Widerstände", old="Resistors", base="Resistors", ref="R", specs=["Toleranz"])
        self.assertEqual((self.part(a)["category"], self.part(a)["base"]), ("Widerstände", "Resistors"))
        b = self.s.add_part(name="4k7 0603", qty=1)
        self.assertEqual((self.part(b)["category"], self.part(b)["label"]), ("Widerstände", "4.7k"))

    def test_own_kind_with_own_words(self):
        self.s.save_kind("Vacuum tubes", grp="Audio", base="Transistors", ref="V", specs=["Heater", "Socket"], words="ECC83, 12AX7, tube")
        got = self.s.quick_add("12AX7 preamp x4")
        self.assertEqual(self.part(got["id"])["category"], "Vacuum tubes")
        self.s.edit_part(got["id"], specs={"Heater": "6.3V", "Socket": " "})
        self.assertEqual(self.part(got["id"])["specs"], {"Heater": "6.3V"})

    def test_kind_in_use_stays(self):
        self.s.add_part(name="10k", qty=1)
        with self.assertRaises(Problem):
            self.s.delete_kind("Resistors")
        self.s.delete_kind("Tools")
        self.assertNotIn("Tools", [k["name"] for k in self.s.state()["kinds"]])
        self.assertEqual(self.part(self.s.add_part(name="Screwdriver", qty=1))["category"], "Other")

    def test_same_name_twice_refused(self):
        with self.assertRaises(Problem):
            self.s.save_kind("resistors", base="Other")

    def test_details_are_read_from_the_name(self):
        a = self.s.add_part(name="100nF 50V X7R 0603", qty=1)
        self.assertEqual(self.part(a)["specs"], {"Voltage": "50V", "Dielectric": "X7R"})

    def test_settings_are_checked(self):
        for bad in ({"currency": "rupees"}, {"tax_percent": "lots"}, {"tax_percent": "-1"}, {"colour": "red"}):
            with self.assertRaises(Problem, msg=str(bad)):
                self.s.save_settings(**bad)
        self.s.save_settings(currency="EUR", tax_name="VAT", tax_percent="19")
        self.assertEqual(self.s.settings()["currency"], "EUR")


class StockSheets(Base):
    def test_export_comes_back_the_same(self):
        self.s.add_place("Cabinet 1", "cabinet", 6, 8)
        a = self.s.add_part(name="100nF 50V X7R 0603", qty=40, place="C5", package="0603")
        self.s.edit_part(a, min_qty=10, tags="smd, smd, decoupling", price="0.5", price_taxed=0, supplier="Shop", sku="AB-1", notes="Reel")
        self.s.add_part(name="-5V regulator", mpn="LM7905", qty=0, place="Blue box")
        self.s.add_part(name="Odd thing")
        rows = L.read_file("p.csv", self.s.csv_parts().encode("utf-8"))[0][1]
        g = L.guess(rows)
        lines, skipped = L.to_lines(rows, g["header"], g["columns"])
        self.assertEqual(skipped, [])
        new = Store(":memory:")
        new.import_stock(lines)
        keep = ("name", "category", "qty", "counted", "slot", "min_qty", "tags", "price", "price_taxed", "supplier", "sku", "notes", "specs", "package", "mpn")
        self.assertEqual([[p[k] for k in keep] for p in new.state()["parts"]], [[p[k] for k in keep] for p in self.s.state()["parts"]])
        self.assertEqual({p["name"] for p in new.state()["places"]}, {"Cabinet 1", "Blue box"})
        new.db.close()

    def test_unknown_kind_word_becomes_a_tag(self):
        self.s.import_stock([line("Knob", 3, given_category="Guitar bits")])
        self.assertEqual(self.s.state()["parts"][0]["tags"], "Guitar bits")

    def test_left_out_lines_arrive_left_out(self):
        self.s.import_project("P", [line("a", 1), line("b", 1, skip=True)])
        self.assertEqual([l["skip"] for l in self.s.state()["projects"][0]["lines"]], [0, 1])


class Colours(Base):
    def colour(self, kind):
        return next(k["colour"] for k in self.s.state()["kinds"] if k["name"] == kind)

    def test_each_kind_gets_its_own_with_its_first_part(self):
        self.assertEqual(self.colour("Resistors"), "")
        for text in ("10k 0603", "100nF 0603", "NE555 timer", "1N4148 diode", "red LED 5mm", "BC547 transistor", "16MHz crystal"):
            first = self.s.state()["free_colours"][0]
            self.s.quick_add(text)
            self.assertNotIn(first, self.s.state()["free_colours"])
        got = [k["colour"] for k in self.s.state()["kinds"] if k["colour"]]
        self.assertEqual((len(got), len(set(got))), (7, 7))
        before = self.colour("Resistors")
        self.s.quick_add("22k 0603")
        self.assertEqual(self.colour("Resistors"), before)

    def test_suggestions_are_clearly_different(self):
        taken = []
        for _ in range(14):
            c = colours.suggest(taken)[0]
            self.assertGreater(min((math.dist(colours.EYE[c], colours.EYE[t]) for t in taken), default=1), 0.1)
            taken.append(c)
        self.assertEqual(colours.suggest(colours.PALETTE), [])
        self.assertEqual(len(set(colours.PALETTE)), 32)

    def test_picking_one(self):
        pick = self.s.state()["free_colours"][4]
        self.s.quick_add("10k 0603", colour=pick)
        self.assertEqual(self.colour("Resistors"), pick)
        self.s.quick_add("22k 0603", colour=self.s.state()["free_colours"][0])  # only the first part may choose
        self.assertEqual(self.colour("Resistors"), pick)
        with self.assertRaises(Problem):
            self.s.save_kind("Vacuum tubes", colour=pick)
        self.assertNotIn("Vacuum tubes", self.s.kinds)
        other = self.s.state()["free_colours"][2]
        self.s.save_kind("Ohms", old="Resistors", base="Resistors", colour=other)
        self.assertEqual(self.colour("Ohms"), other)
        self.s.save_kind("Ohms", old="Ohms", base="Resistors")
        self.assertEqual(self.colour("Ohms"), other)
        for bad in ("red", "#123456", "#fff;x"):
            with self.assertRaises(Problem):
                self.s.save_kind("Ohms", old="Ohms", base="Resistors", colour=bad)

    def test_more_kinds_than_colours(self):
        for n in range(40):
            self.s.save_kind(f"Kind {n}", words=f"zork{n}")
            self.s.quick_add(f"zork{n} thing")
        got = [self.colour(f"Kind {n}") for n in range(40)]
        self.assertTrue(all(got))
        self.assertEqual(max(got.count(c) for c in got), 2)  # repeats are spread out


def old_schema(version):
    """The tables as an older version made them."""
    s = SCHEMA.replace(", lights TEXT NOT NULL DEFAULT ''", "").replace(", colour TEXT NOT NULL DEFAULT ''", "")
    if version == 3:
        return s
    s = re.sub(r"CREATE TABLE IF NOT EXISTS spot\(.*?\);", "", s, flags=re.S)
    s = s.replace(",\n  level TEXT NOT NULL DEFAULT ''", "").replace(", was_level TEXT NOT NULL DEFAULT '', spots TEXT NOT NULL DEFAULT '{}'", "")
    if version == 1:
        s = re.sub(r"CREATE TABLE IF NOT EXISTS (kind|setting)\(.*?\);", "", s, flags=re.S).replace("price_taxed", "price_gst")
        s = re.sub(r",\s*sku TEXT.*?'\{\}'\)", ")", s, flags=re.S)
    return s


class Upgrade(unittest.TestCase):
    def test_version_3_database(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "parts.db")
            db = sqlite3.connect(path)
            db.executescript(old_schema(3) + "PRAGMA user_version=3;")
            self.assertNotIn("lights", [c[1] for c in db.execute("PRAGMA table_info(place)")])
            db.execute("INSERT INTO place(name,kind,rows,cols) VALUES('Cabinet 1','cabinet',2,3)")
            db.execute("INSERT INTO part(name,qty,counted,created,place_id,slot,level) VALUES('NE555',7,1,'x',1,'B2','')")
            db.commit()
            db.close()
            s = Store(path)
            got = s.state()
            self.assertEqual((s.upgraded_from, got["parts"][0]["slot"], got["places"][0]["lights"]), (3, "B2", None))
            self.assertEqual([bool(k["colour"]) for k in got["kinds"]].count(True), 1)
            s.set_lights(1, {"host": "x"})
            self.assertEqual(s.places()[0]["lights"], {"host": "x"})
            s.db.close()
            self.assertEqual(len(os.listdir(os.path.join(d, "backups"))), 1)

    def test_version_2_database(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "parts.db")
            db = sqlite3.connect(path)
            db.executescript(old_schema(2) + "PRAGMA user_version=2;")
            self.assertNotIn("level", [c[1] for c in db.execute("PRAGMA table_info(part)")])
            db.execute("INSERT INTO part(name,qty,counted,created) VALUES('NE555',7,1,'x')")
            db.execute("INSERT INTO move(at,part_id,delta,after,why,was_counted) VALUES('x',1,7,7,'Added',0)")
            db.execute("INSERT INTO setting VALUES('currency','EUR')")
            db.commit()
            db.close()
            s = Store(path)
            self.assertEqual((s.upgraded_from, s.settings()["currency"], s.state()["parts"][0]["qty"]), (2, "EUR", 7))
            s.stock(1, "take", 2)
            s.stock(1, "add", 2)
            s.undo(1)
            self.assertEqual(s.state()["parts"][0]["qty"], 0)
            s.db.close()
            self.assertEqual(len(os.listdir(os.path.join(d, "backups"))), 1)

    def test_version_1_database(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "parts.db")
            db = sqlite3.connect(path)
            db.executescript(old_schema(1))
            db.execute("INSERT INTO part(name,category,price,price_gst,qty,counted,created) VALUES('100nF 50V','Capacitors',5,0,7,1,'x')")
            db.execute("INSERT INTO part(name,category,created) VALUES('Gizmo','Gone kind','x')")
            db.commit()
            db.close()
            s = Store(path)
            a, b = s.rows("SELECT * FROM part ORDER BY id")
            self.assertEqual((a["qty"], a["price_taxed"], a["specs"], s.settings()["currency"]), (7, 0, '{"Voltage": "50V"}', "INR"))
            self.assertIn("Gone kind", s.kinds)
            s.db.close()
            self.assertEqual(len(os.listdir(os.path.join(d, "backups"))), 1)
            again = Store(path)
            self.assertEqual((again.upgraded_from, len(os.listdir(os.path.join(d, "backups")))), (0, 1))
            again.db.execute("PRAGMA user_version=99")
            again.db.close()
            with self.assertRaises(Problem):
                Store(path)


class Files(Base):
    def test_csv_cannot_run_formulas(self):
        self.s.add_part(name="=HYPERLINK(1)", qty=1)
        self.assertIn("'=HYPERLINK", self.s.csv_parts())

    def test_bad_links_refused(self):
        with self.assertRaises(Problem):
            self.s.add_part(name="x", url="javascript:alert(1)")

    def test_backup_opens(self):
        self.s.add_part(name="x", qty=5)
        with tempfile.TemporaryDirectory() as d:
            path = self.s.backup(d)
            self.assertIsNone(self.s.backup(d))
            again = Store(path)
            self.assertEqual(again.state()["parts"][0]["qty"], 5)
            again.db.close()


if __name__ == "__main__":
    unittest.main()
