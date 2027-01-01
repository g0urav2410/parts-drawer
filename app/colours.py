"""A colour for each kind of part, as different as possible from the ones already on the shelf."""
import math

# Chosen by calculation to be far apart to the eye, and clear of the green background.
PALETTE = [
    "#e2703a", "#e0b32e", "#4aa8dc", "#3856c9", "#a9763f", "#a57bd0", "#8fa39a", "#6cc070",
    "#e58ab2", "#35b8a6", "#a52a7b", "#2bf4da", "#cb2c2e", "#5a6c35", "#baea2c", "#f45478",
    "#5484a6", "#edc1f2", "#7f3bc5", "#c1db9d", "#8c504c", "#3e7ff2", "#489d43", "#845d96",
    "#ea69df", "#b86e86", "#b0acf2", "#bd46bc", "#ebb49c", "#ab9d2a", "#73cde3", "#2de785",
]


def _eye(colour):
    """Oklab: distances here match how different two colours look."""
    r, g, b = ((c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4) for c in (int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)))
    x = (.4122214708 * r + .5363325363 * g + .0514459929 * b) ** (1 / 3)
    y = (.2119034982 * r + .6806995451 * g + .1073969566 * b) ** (1 / 3)
    z = (.0883024619 * r + .2817188376 * g + .6299787005 * b) ** (1 / 3)
    return (.2104542553 * x + .793617785 * y - .0040720468 * z, 1.9779984951 * x - 2.428592205 * y + .4505937099 * z, .0259040371 * x + .7827717662 * y - .808675766 * z)


EYE = {c: _eye(c) for c in PALETTE}


def suggest(taken):
    """Free colours, the most different from the taken ones first. Each next one also differs from those before it."""
    taken = [c for c in taken if c in EYE]
    free = [c for c in PALETTE if c not in taken]
    near = {c: min((math.dist(EYE[c], EYE[t]) for t in taken), default=9) for c in free}
    out = []
    while near:
        best = max(near, key=near.get)  # the first of equals, so an empty shelf starts with the first colour
        del near[best]
        out.append(best)
        for c in near:
            near[c] = min(near[c], math.dist(EYE[c], EYE[best]))
    return out
