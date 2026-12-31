"""Made-up stock for trying the program and for the pictures in the README."""
import base64
import os

HERE = os.path.dirname(os.path.abspath(__file__))
EXAMPLES = next((p for p in (os.path.join(HERE, "examples"), os.path.join(os.path.dirname(HERE), "examples")) if os.path.isdir(p)), "")

# text as typed into "Add parts", keep at least
STOCK = [
    ("100R 0603 1% x180 in A1", 0), ("330R 0603 1% x95 in A2", 0), ("1k 0603 1% x240 in A3", 50), ("4.7k 0603 1% x160 in A4", 50),
    ("5.1k 0603 1% x22 in A5", 50), ("10k 0603 1% x310 in A6", 50), ("100k 0603 1% x85 in A7", 0), ("1k 1/4W resistor x60 in A8", 0),
    ("18pF 50V C0G 0603 x70 in B1", 0), ("10nF 50V X7R 0603 x120 in B2", 0), ("100nF 50V X7R 0603 x400 in B3", 100), ("1uF 25V X7R 0603 x90 in B4", 0),
    ("10uF 25V X5R 0805 x35 in B5", 40), ("22uF 16V X5R 0805 x48 in B6", 20), ("100uF 35V electrolytic x12 in B7", 0), ("470uF 25V electrolytic x6 in B8", 0),
    ("1N4148W SOD-123 x60 in C1", 0), ("SS34 schottky 40V 3A SMA x25 in C2", 0), ("Zener 5.1V SOD-123 x18 in C3", 0), ("LED red 0603 x90 in C4", 0),
    ("LED green 0603 x75 in C5", 0), ("LED warm white 5 mm x40 in C6", 0), ("WS2812B RGB LED x32 in C7", 0), ("2N3904 NPN transistor x30 in C8", 0),
    ("AO3400A SOT-23 N-channel 30V 5.7A x4 in D1", 10), ("IRLZ44N TO-220 N-channel 55V 47A x5 in D2", 0), ("AMS1117-3.3 SOT-223 x14 in D3", 0), ("NE555 DIP-8 x8 in D4", 0),
    ("ATTINY85-20SU x3 in D5", 0), ("LM358 SOIC-8 x9 in D6", 0), ("16MHz crystal 18pF x10 in D7", 0), ("4.7uH inductor 2A x15 in D8", 0),
    ("USB-C receptacle 16 pin x12 in E1", 5), ("JST-XH connector 4 pin 2.5 mm pitch x20 in E2", 0), ("Pin header 40 pin 2.54 mm pitch x9 in E3", 0), ("Screw terminal 2 pin 5.08 mm pitch x16 in E4", 0),
    ("Tact button 6 mm x45 in E5", 0), ("Slide switch x7 in E6", 0), ("Potentiometer 10k linear x6 in E7", 0), ("Fuse 1A 250V x10 in E8", 0),
    ("ESP32-DEVKITC-32E x2 in Boards box", 0), ("Raspberry Pi Pico x3 in Boards box", 0), ("Arduino Nano x1 in Boards box", 0), ("TP4056 charger module x5 in Boards box", 0),
    ("BME280 sensor x2 in Sensor bag", 0), ("HC-SR04 distance sensor x4 in Sensor bag", 0), ("PIR sensor HC-SR501 x0 in Sensor bag", 1), ("SSD1306 OLED display 0.96 inch x3 in Sensor bag", 0),
    ("SG90 servo motor 5V x4 in Motion box", 0), ("5V relay module x2 in Motion box", 0), ("Piezo buzzer 5V x6 in Motion box", 0),
    ("18650 battery 3.7V 3000mAh x4 in Battery case", 0), ("M3 screw 8 mm x130 in Hardware tray", 50), ("Heat shrink 3 mm x20 in Hardware tray", 0),
]


def fill(app):
    s = app.store
    s.save_settings(currency="USD", ready="yes")
    s.add_place("Cabinet 1", "cabinet", 6, 8)
    for text, least in STOCK:
        got = s.quick_add(text)
        if least:
            s.edit_part(got["id"], min_qty=least)
    names = {p["name"]: p["id"] for p in s.state()["parts"]}
    extra = {
        "USB-C receptacle 16 pin": dict(mpn="TYPE-C-31-M-12", price=0.18, supplier="LCSC"),
        "AO3400A SOT-23 N-channel 30V 5.7A": dict(price=0.07, supplier="LCSC", tags="smd, logic level"),
        "ATTINY85-20SU": dict(price=1.35, supplier="DigiKey"),
        "Tact button 6 mm": dict(mpn="TS-1187A-B-A-B", price=0.02, supplier="LCSC"),
        "Potentiometer 10k linear": dict(mpn="PTV09A-4020F-B103", price=0.9, supplier="Mouser"),
        "SS34 schottky 40V 3A SMA": dict(price=0.05, supplier="LCSC"),
        "18650 battery 3.7V 3000mAh": dict(mpn="INR18650-30Q"), "5.1k 0603 1%": dict(price=0.001, supplier="LCSC"),
        "10uF 25V X5R 0805": dict(price=0.02, supplier="LCSC"), "PIR sensor HC-SR501": dict(price=1.1, supplier="Adafruit"),
        "SSD1306 OLED display 0.96 inch": dict(price=3.2, supplier="Adafruit"),
    }
    for name, fields in extra.items():
        s.edit_part(names[name], **fields)
    s.stock(names["1k 0603 1%"], "plenty")
    s.stock(names["Heat shrink 3 mm"], "few")
    s.split(names["100nF 50V X7R 0603"], place="Boards box", qty=100)
    for name in ("BC547 NPN transistor TO-92", "LM7805 regulator TO-220", "Slide potentiometer 50k"):  # to try the counting screen
        s.add_part(name=name)
    for name, version, file in (("Desk lamp", "v1.2", "desk-lamp-kicad.csv"), ("Weather station", "v1", "weather-station.csv")):
        with open(os.path.join(EXAMPLES, file), "rb") as f:
            app.do_import_list("project", file, base64.b64encode(f.read()).decode(), project=name, version=version)
    s.build(1, 1, short_ok=True)
    s.plan(1, 5)
