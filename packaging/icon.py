"""Draws app/web/icon.ico, the same picture as icon.svg. Run it again only when the icon changes."""
import os

from PIL import Image, ImageDraw

BIG = 1024
u = BIG / 32
im = Image.new("RGBA", (BIG, BIG))
d = ImageDraw.Draw(im)
d.rounded_rectangle((0, 0, BIG - 1, BIG - 1), 4 * u, "#0C4A35")
for x, y, h, c in ((4, 4, 7, 0), (17, 4, 7, 0), (4, 13, 7, 0), (17, 13, 7, 1), (4, 22, 6, 0), (17, 22, 6, 0)):
    d.rounded_rectangle((x * u, y * u, (x + 11) * u - 1, (y + h) * u - 1), u, "#E8BF4A" if c else "#E9F1EA")
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app", "web", "icon.ico")
im.resize((256, 256), Image.LANCZOS).save(out, sizes=[(n, n) for n in (16, 24, 32, 48, 64, 128, 256)])
