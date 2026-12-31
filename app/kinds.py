"""The kinds of part a new inventory starts with. People can rename, add and delete them in Settings.

Each row: name, group, letter used on circuit boards, details worth keeping.
The name here is also the kind's "base": how it is drawn and how values are read, which stays when it is renamed.
"""

DEFAULTS = [
    ("Resistors", "Passives", "R", ["Tolerance", "Power"]),
    ("Potentiometers", "Passives", "RV", ["Power", "Taper", "Turns"]),
    ("Capacitors", "Passives", "C", ["Voltage", "Dielectric", "Tolerance"]),
    ("Inductors", "Passives", "L", ["Current", "Resistance", "Tolerance"]),
    ("Transformers", "Passives", "T", ["Input", "Output", "Power"]),
    ("Crystals", "Passives", "Y", ["Frequency", "Load"]),
    ("Fuses", "Passives", "F", ["Current", "Voltage", "Speed"]),
    ("Diodes", "Semiconductors", "D", ["Type", "Voltage", "Current"]),
    ("LEDs", "Semiconductors", "D", ["Colour", "Voltage", "Current"]),
    ("Transistors", "Semiconductors", "Q", ["Type", "Voltage", "Current", "On resistance"]),
    ("Chips", "Semiconductors", "U", ["Function", "Supply", "Interface"]),
    ("Sensors", "Semiconductors", "U", ["Measures", "Supply", "Interface"]),
    ("Displays", "Semiconductors", "DS", ["Size", "Resolution", "Interface"]),
    ("Dev boards", "Boards", "A", ["Chip", "Supply", "Connector"]),
    ("Modules", "Boards", "U", ["Function", "Supply", "Interface"]),
    ("Circuit boards", "Boards", "", ["Version", "Layers", "Size"]),
    ("Connectors", "Connections and controls", "J", ["Pins", "Pitch", "Current", "Fit"]),
    ("Switches", "Connections and controls", "SW", ["Type", "Current", "Mounting"]),
    ("Relays", "Connections and controls", "K", ["Coil", "Contacts", "Type"]),
    ("Wire and cable", "Connections and controls", "W", ["Thickness", "Length", "Colour"]),
    ("Batteries", "Power, motion and sound", "BT", ["Voltage", "Capacity", "Chemistry"]),
    ("Power supplies", "Power, motion and sound", "PS", ["Input", "Output", "Current"]),
    ("Motors", "Power, motion and sound", "M", ["Type", "Voltage", "Current"]),
    ("Speakers and buzzers", "Power, motion and sound", "LS", ["Resistance", "Power", "Size"]),
    ("Hardware", "Workshop", "H", ["Thread", "Length", "Material"]),
    ("Enclosures", "Workshop", "", ["Size", "Material", "Colour"]),
    ("Tools", "Workshop", "", ["Condition"]),
    ("Supplies", "Workshop", "", ["Size", "Best before"]),
    ("Other", "Workshop", "", []),
]
BASES = [d[0] for d in DEFAULTS]
