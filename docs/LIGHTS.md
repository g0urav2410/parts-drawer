# Lights in the drawers

Look for a part, and its drawer glows. For a whole project, each part gets its own colour, and the screen shows the same colour beside its name.

![Each part of a project has its own colour](images/lights.jpg)

It works with any controller that runs [WLED](https://kno.wled.ge), the free and open LED software. Nothing has to be changed in WLED, and no special board is needed.

**Not tried on a real strip yet.** It was written from WLED 16.1's own source and tested against a pretend controller. Please [tell us](https://github.com/g0urav2410/parts-drawer/issues) how yours goes.

## What you need

- A controller that runs WLED: an ESP32 or ESP8266 board, or a ready-made one
- A strip of addressable LEDs that WLED supports, such as WS2812B or SK6812
- A power supply for the strip. Only a few lights glow at a time here, but WLED's own effects can use every light at once, at up to about 60 mA each. Set the limit of your supply in WLED, under LED preferences

Fix the strip to the cabinet's frame behind the drawers, one length for each row, so no wire moves when a drawer opens. Try one row first: a full drawer can block the light.

The strip does not have to match your drawers. With more lights than drawers in a row, each drawer gets the ones behind it.

## Set it up

1. In WLED, connect the controller to your Wi-Fi and set how many lights the strip has.
2. In Parts Drawer, open **Storage** and choose **Add lights** beside the cabinet.
3. If the controller does not show up by itself, type its address.
4. Pick the corner where the strip starts, seen from the front.
5. Press **Test**. The drawers glow one after the other, and the screen says which one it should be.
6. Save.

A box or bag can have a light too: click it in Storage, then **Add a light**.

Several cabinets can share one strip. For the second one, **More** already holds the next free light.

## Use it

| Where | What glows |
|---|---|
| Open a part | Its drawer, for 20 seconds. Settings can change the time or switch this off |
| A search in Parts, then **Light up these drawers** | Everything that was found |
| A project, then **Light up these parts** | All its parts, seven at a time, with the number to take |
| Buy list, then **Light up their drawers** | Where the parts go when they arrive |

Seven colours are easy to tell apart, so a longer list goes in rounds. Parts that share a drawer share its colour. Afterwards the strip goes back to what it was showing.

It also works from a paired phone.

## Hardware made for other projects

These drive their lights with WLED, so the same hardware should work here:

- [WLEDger](https://github.com/tuxedocurly/wledger), which also has an open [board with 8 lights](https://github.com/tuxedocurly/wledger/tree/main/hardware) for one row of an 8 x 8 organizer
- [InvenTree's WLED locator](https://github.com/invenhost/inventree-wled-locator)
- [Pick-n-Light](https://github.com/BangerTech/pick-n-light)

[SmartParts](https://github.com/olemlong/SmartParts) uses its own program on an ESP8266. Its lights should work once WLED is put on that ESP8266.

## For programmers

`app/lights.py` reads `/json/si` and sends single lights to `/json/state` (the `i` field). It finds controllers by asking the network for `_wled._tcp` (mDNS). It only talks to addresses inside a home network. To try it without any hardware:

```
python tests/fake_wled.py 8171 48
python app/server.py --demo
```

Then use the address `127.0.0.1:8171`.
