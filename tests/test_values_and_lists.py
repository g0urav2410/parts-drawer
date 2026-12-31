import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import kinds as K
import lists as L
import values as V


class Values(unittest.TestCase):
    def test_reads_values(self):
        for text, want in {
            "100nF 50V": ("C", 1e-7), "0.1uF": ("C", 1e-7), "4u7": ("C", 4.7e-6), "22 uF 16 V": ("C", 2.2e-5),
            "10k": ("R", 10000), "4k7": ("R", 4700), "5.1K 1%": ("R", 5100), "330R": ("R", 330), "0R": ("R", 0),
            "1M": ("R", 1e6), "10 ohm": ("R", 10), "4.7uH": ("L", 4.7e-6), "2R2": ("R", 2.2),
        }.items():
            self.assertEqual(V.parse_value(text), want, text)

    def test_part_numbers_are_not_values(self):
        for text in ("ESP32-C3FH4", "AP2112K-3.3TRG1", "TPS259472ARPWR", "SS34", "2N7002", "40 MHz", "SN74AHCT1G125DBVR", "3.3 V regulator"):
            self.assertIsNone(V.parse_value(text), text)

    def test_formats_values(self):
        self.assertEqual([V.format_value(*V.parse_value(t)) for t in ("0.1uF", "4700R", "1000nF", "0R", "2.2M")],
                         ["100nF", "4.7k", "1uF", "0R", "2.2M"])

    def test_codes(self):
        self.assertEqual(V.code3("C", 1e-7), "104")
        self.assertEqual(V.code3("R", 10000), "103")
        self.assertEqual(V.code3("R", 4700), "472")
        self.assertEqual(V.code3("R", 0), "")

    def test_search_words(self):
        self.assertTrue({"100nf", "0.1uf", "104"} <= set(V.value_words("C", 1e-7)))
        self.assertTrue({"4.7k", "4k7", "4700"} <= set(V.value_words("R", 4700)))

    def test_packages(self):
        for text, want in {"C_0603_1608Metric": "0603", "D_SOD-123": "SOD-123", "SOT-23-5 (SOT-25)": "SOT-23-5",
                           "QFN-32-1EP_5x5mm_P0.5mm": "QFN-32", "CP_Elec_6.3x7.7": "Can 6.3x7.7mm", "ESP32": ""}.items():
            self.assertEqual(V.parse_package(text), want, text)

    def test_library_name_is_not_a_size(self):
        self.assertEqual(V.clean_package("Connector_USB:USB_C_Receptacle"), "USB C Receptacle")

    def test_categories(self):
        self.assertEqual(V.guess_category("AP2112K-3.3", "U2"), "Chips")
        self.assertEqual(V.guess_category("ESP32-C3-MINI-1-N4", "U5"), "Modules")
        self.assertEqual(V.guess_category("10k 0603"), "Resistors")
        self.assertEqual(V.guess_category("B5819W schottky"), "Diodes")
        self.assertEqual(V.guess_category("E-fuse IC, 5.5 A"), "Chips")
        self.assertEqual(V.guess_category("HC-SR04 distance sensor"), "Sensors")
        self.assertEqual(V.guess_category("18650 battery"), "Batteries")
        self.assertEqual(V.guess_category("SG90 servo"), "Motors")

    def test_many_kinds(self):
        for text, want in {"5V relay module": "Relays", "SSD1306 OLED display": "Displays", "Arduino Nano": "Dev boards", "Piezo buzzer": "Speakers and buzzers",
                           "10k potentiometer": "Potentiometers", "Heat shrink 3 mm": "Supplies", "Jumper wire 20 cm": "Wire and cable",
                           "Slide switch": "Switches", "M3 screw 8 mm": "Hardware", "WiFi module": "Modules", "Perfboard 5x7": "Circuit boards",
                           "WS2812B RGB LED": "LEDs", "IRLZ44N mosfet": "Transistors", "12V power supply": "Power supplies"}.items():
            self.assertEqual(V.guess_category(text), want, text)

    def test_every_guess_is_a_real_kind(self):
        self.assertTrue({c for c, _ in V._WORD_CAT} | set(V._REF_CAT.values()) | set(V._DETAILS) <= set(K.BASES))

    def test_details(self):
        self.assertEqual(V.read_details("Capacitors", "100nF 50V X7R 10%"), {"Voltage": "50V", "Dielectric": "X7R", "Tolerance": "10%"})
        self.assertEqual(V.read_details("Resistors", "10k 1/4W 1%"), {"Power": "1/4W", "Tolerance": "1%"})
        self.assertEqual(V.read_details("Connectors", "JST 4 pin 2.5 mm pitch"), {"Pins": "4", "Pitch": "2.5 mm"})

    def test_quick_add(self):
        q = V.parse_quick("10k 0603 x50 in A3")
        self.assertEqual((q["name"], q["qty"], q["place"], q["package"], q["category"]), ("10k 0603", 50, "A3", "0603", "Resistors"))
        q = V.parse_quick("ESP32-C3 SuperMini 3 pcs @ Blue box")
        self.assertEqual((q["name"], q["qty"], q["place"], q["category"]), ("ESP32-C3 SuperMini", 3, "Blue box", "Dev boards"))
        q = V.parse_quick("2x20 pin header")
        self.assertEqual((q["name"], q["qty"]), ("2x20 pin header", None))
        self.assertEqual(V.parse_quick("20x 100nF 50V in Cabinet 1 B2")["qty"], 20)


    def test_in_inside_a_word_is_not_a_place(self):
        for text, name, place in (("OLED display 0.96 inch x3 in Sensor bag", "OLED display 0.96 inch", "Sensor bag"),
                                  ("4.7uH inductor 2A x15 in D8", "4.7uH inductor 2A", "D8"), ("0.96 inch display", "0.96 inch display", "")):
            q = V.parse_quick(text)
            self.assertEqual((q["name"], q["place"]), (name, place))

    def test_part_number_at_the_start(self):
        for text, want in {"AO3400A SOT-23 mosfet": "AO3400A", "SS34 schottky": "SS34", "HC-SR04 sensor": "HC-SR04", "16MHz crystal": "", "40-pin header": "",
                           "10k 0603": "", "2x20 header": "", "Slide switch": "", "ESP32 board": "ESP32", "SOT-23 adapter": ""}.items():
            self.assertEqual(V.mpn_in(text), want, text)


class Money(unittest.TestCase):
    def test_numbers_from_other_countries(self):
        for text, want in {"1,234.50": 1234.5, "1.234,50 €": 1234.5, "0,12": 0.12, "0,125": 0.125, "1,000": 1000, "12,5": 12.5, "$0.0021": 0.0021,
                           "1,00,000": 100000, "": None}.items():
            self.assertEqual(L.number(text), want, text)

    def test_currency_found(self):
        def cur(head, cell="1"):
            return L.price_currency([["Part", head], ["x", cell]], 0, {"price": 1})
        self.assertEqual([cur("Unit Price($)"), cur("Price", "€0,12"), cur("Rs each"), cur("Unit price")], ["$", "EUR", "INR", ""])
        self.assertTrue(L.same_currency("$", "CAD") and L.same_currency("", "EUR") and not L.same_currency("$", "INR"))

    def test_tax_words(self):
        for head, want in {"Price each incl VAT": 1, "Price each before GST": 0, "Price each excl. VAT": 0, "Price each": None}.items():
            lines, _ = L.to_lines([["Part", "Qty", head], ["x", "1", "5"]], 0, {"name": 0, "qty": 1, "price": 2})
            self.assertEqual(lines[0]["price_taxed"], want, head)


class Lists(unittest.TestCase):
    def test_lcsc_order(self):
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "examples", "lcsc-order.csv"), "rb") as f:
            rows = L.read_file("lcsc-order.csv", f.read())[0][1]
        g = L.guess(rows)
        lines, _ = L.to_lines(rows, g["header"], g["columns"])
        a = lines[0]
        self.assertEqual((L.shop_of(rows, 0), a["qty"], a["price"], a["lcsc"], a["mpn"], a["brand"], a["supplier"], a["package"], a["category"]),
                         ("LCSC", 100, 0.0021, "C14663", "CC0603KRX7R9BB104", "YAGEO", "LCSC", "0603", "Capacitors"))
        self.assertEqual(lines[2]["category"], "Transistors")

    def test_shop_headings_with_colons(self):
        rows = [["Mouser #:", "Mfr. #:", "Desc.:", "Order Qty.", "Price (USD)"], ["595-X", "SN74HC595N", "Shift register", "5", "$0.62"]]
        g = L.guess(rows)
        a = L.to_lines(rows, 0, g["columns"])[0][0]
        self.assertEqual((L.shop_of(rows, 0), a["sku"], a["mpn"], a["name"], a["qty"], a["price"]), ("Mouser", "595-X", "SN74HC595N", "Shift register", 5, 0.62))

    def test_plain_jlc_list_is_not_an_order(self):
        self.assertEqual(L.shop_of([["Comment", "Designator", "Footprint", "LCSC Part #"]], 0), "")

    def test_do_not_place(self):
        (lines, _), _, _ = self.lines("Reference,Value,Qty,DNP\nR1,10k,1,\nR2,10k,1,DNP\n")
        self.assertEqual([l["skip"] for l in lines], [False, True])

    def lines(self, text, name="x.csv"):
        rows = L.read_file(name, text.encode("utf-8"))[0][1]
        g = L.guess(rows)
        return L.to_lines(rows, g["header"], g["columns"]), g, rows

    def test_kicad_list(self):
        (lines, skipped), _, _ = self.lines(
            '\ufeffDesignator,Value,Part number,LCSC,Qty per board,Footprint,Note\n"C2,C7",10uF 50V,CL31A106KBHNNNE,C13585,2,C_1206_3216Metric,\n')
        self.assertEqual(skipped, [])
        l = lines[0]
        self.assertEqual((l["refs"], l["qty"], l["mpn"], l["lcsc"], l["package"], l["category"]),
                         ("C2 C7", 2, "CL31A106KBHNNNE", "C13585", "1206", "Capacitors"))

    def test_jlc_list_counts_designators(self):
        (lines, _), _, _ = self.lines("Comment,Designator,Footprint,LCSC Part #\nCC0603KRX7R9BB104,\"C4,C8,C9\",C_0603_1608Metric,C14663\n")
        self.assertEqual((lines[0]["qty"], lines[0]["mpn"]), (3, "CC0603KRX7R9BB104"))

    def test_line_total_price_becomes_each(self):
        (lines, _), _, _ = self.lines(
            "Parts,Qty per board,Value,Package,FOR 50 BOARDS: buy from,Part number,Qty,Rs incl GST,Link,FOR 10 BOARDS: buy from,Part number,Qty,Rs incl GST,Link,Note\n"
            "C1 C19,2,22uF 16V,C_0805_2012Metric,A,CL21 (C98190),100,500,https://a,B,CL21A226MOQNNNE (C98190),40,210.8,https://b,\n")
        l = lines[0]
        self.assertEqual((l["qty"], l["price"], l["price_taxed"], l["supplier"], l["url"]), (2, 5.27, 1, "B", "https://b"))
        self.assertEqual((l["mpn"], l["lcsc"]), ("CL21A226MOQNNNE", "C98190"))

    def test_title_rows_and_boards(self):
        rows = [["Parts list, 10 boards", "", ""], ["", "", ""], ["Part", "Part number", "Pieces"], ["Regulator", "AP2112K-3.3TRG1", "10"]]
        g = L.guess(rows)
        self.assertEqual(g["header"], 2)
        self.assertEqual(L.guess_boards("x.xlsx", rows, g["columns"], 2), 10)

    def test_section_rows_are_reported_not_lost(self):
        (lines, skipped), _, _ = self.lines("Part,Part number,Buy\n1. Shop one,,\nWiFi chip,ESP32-C3FH4X,11\n")
        self.assertEqual((len(lines), len(skipped)), (1, 1))

    def test_total_rows_and_one_board_lists(self):
        rows = [["What goes on one board", "", ""], ["Cost if making 50 boards", "", ""], ["Part", "Pieces", "Size"], ["Chip", "1", "0402"], ["Total", "36", ""]]
        g = L.guess(rows)
        lines, skipped = L.to_lines(rows, g["header"], g["columns"])
        self.assertEqual((len(lines), len(skipped)), (1, 1))
        self.assertEqual(L.guess_boards("x.xlsx", rows, g["columns"], g["header"]), 1)

    def test_spaced_resistor_value(self):
        self.assertEqual(V.parse_value("Resistor 5.1 k 1%"), ("R", 5100))

    def test_script_links_are_dropped(self):
        (lines, _), _, _ = self.lines("Part,Qty,Link\nThing,1,javascript:alert(1)\n")
        self.assertEqual(lines[0]["url"], "")

    def test_wrong_file_type(self):
        with self.assertRaises(ValueError):
            L.read_file("x.pdf", b"")


if __name__ == "__main__":
    unittest.main()
