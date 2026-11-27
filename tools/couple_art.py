"""Generate the "young couple" what-to-wear pixel-art illustrations.

One PNG per weather slug (e.g. cool_rain.png) into assets/couple/.
Pure stdlib (zlib PNG writer), so it runs anywhere:  python3 tools/couple_art.py

How the art is built
--------------------
Each person is assembled from parts (head, hair, coat, arms...) painted in
z-order onto an ownership map. Rendering then gives every part:
  * volume shading  - highlight on the lit (left/top) edge, shadow on the right/bottom
  * a texture       - quilting, ribbing, denim, dither...
  * inner outlines  - a darker line where a part meets one drawn in front of it
and the whole figure gets a solid black silhouette outline, like hand-made
pixel art. Tones are 0 (black) .. 15 (white).
"""

import math
import os
import random
import struct
import zlib

SCALE = 8  # output pixels per art pixel

BANDS = ["freezing", "cold", "cool", "mild", "warm", "hot", "very_hot"]
SLUGS = ["freezing_dry", "freezing_snow"] + [
    f"{b}_{w}" for b in BANDS[1:-1] for w in ("dry", "rain")
] + ["very_hot_dry"]


# ------------------------------------------------------------------ masks

def ellipse(cx, cy, rx, ry):
    return {(x, y) for y in range(int(cy - ry) - 1, int(cy + ry) + 2)
            for x in range(int(cx - rx) - 1, int(cx + rx) + 2)
            if ((x + .5 - cx) / rx) ** 2 + ((y + .5 - cy) / ry) ** 2 <= 1}


def rect(x0, y0, x1, y1):
    return {(x, y) for y in range(y0, y1 + 1) for x in range(x0, x1 + 1)}


def poly(*pts):
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    out = set()
    for y in range(int(min(ys)) - 1, int(max(ys)) + 2):
        for x in range(int(min(xs)) - 1, int(max(xs)) + 2):
            px, py, inside, j = x + .5, y + .5, False, len(pts) - 1
            for i in range(len(pts)):
                (xi, yi), (xj, yj) = pts[i], pts[j]
                if (yi > py) != (yj > py) and px < (xj - xi) * (py - yi) / (yj - yi) + xi:
                    inside = not inside
                j = i
            if inside:
                out.add((x, y))
    return out


def mirror(mask, w=40):
    return {(w - 1 - x, y) for x, y in mask}


def clip(mask, fn):
    return {p for p in mask if fn(*p)}


# ------------------------------------------------------------------ canvas

class Part:
    def __init__(self, tone, shade=True, texture=None, lines=True, rim=True):
        self.tone, self.shade, self.texture, self.lines, self.rim = tone, shade, texture, lines, rim


class Layer:
    """Ownership map: pixel -> part index. Later paints are in front."""

    def __init__(self):
        self.own, self.parts = {}, []

    def paint(self, mask, tone, **kw):
        self.parts.append(Part(tone, **kw))
        pid = len(self.parts) - 1
        for p in mask:
            self.own[p] = pid
        return pid

    def render(self, outline=True):
        own, parts, out = self.own, self.parts, {}
        for (x, y), pid in own.items():
            part = parts[pid]
            t = part.tone

            def same(dx, dy):
                return own.get((x + dx, y + dy)) == pid

            if part.shade:
                if not same(1, 0) or not same(2, 0):
                    t -= 2
                elif not same(-1, 0) and part.rim:
                    t += 2
                if not same(0, 1):
                    t -= 1
                elif not same(0, -1) and part.rim and same(1, 0):
                    t += 1
            tx = part.texture
            if tx == "dither" and (x + y) % 2 == 0:
                t -= 1
            elif tx == "quilt":
                if y % 6 == 0:
                    t -= 3
                elif y % 6 == 1:
                    t += 1
            elif tx == "rib" and x % 2 == 0:
                t -= 1
            elif tx == "denim" and (x * 3 + y) % 5 == 0:
                t -= 1
            elif tx == "strands" and (x * 2 + y // 3) % 5 == 0:
                t -= 1
            elif tx == "stripes" and y % 4 < 2:
                t -= 2
            elif tx == "dots" and x % 4 == 0 and y % 4 == 0:
                t -= 4
            # inner outline: darken where a part drawn in front of us begins
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                n = own.get((x + dx, y + dy))
                if n is not None and n > pid and parts[n].lines:
                    t = min(t, part.tone - 5)
                    break
            out[(x, y)] = max(0, min(15, t))
        if outline:
            for (x, y) in list(own):
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    q = (x + dx, y + dy)
                    if q not in own:
                        out[q] = 0
        return out


# ------------------------------------------------------------------ people

SKIN = 13


def person(s, inner):
    """Draw one person in a 40x92 local box. inner = side whose hand is held."""
    L = Layer()
    her = s["who"] == "her"
    top = s["top"]

    # long hair falls behind the body
    if her:
        L.paint(poly((7, 14), (32, 14), (34, 47), (29, 50), (20, 48), (10, 50), (5, 47)),
                s["hair"], texture="strands")

    # legs
    legs = poly((11, 57), (29, 57), (28, 85), (21, 85), (20, 66), (19, 66), (18, 85), (12, 85))
    bottom = s["bottom"]
    if bottom in ("shorts", "skirt"):
        L.paint(clip(legs, lambda x, y: y >= 66), SKIN)
        if bottom == "shorts":
            L.paint(clip(legs, lambda x, y: y < 69), s["bottom_c"], texture="denim")
    else:
        L.paint(legs, s["bottom_c"], texture="denim" if s["bottom_c"] < 8 else None)
        L.paint(rect(12, 82, 18, 83) | rect(21, 82, 27, 83), s["bottom_c"] - 1, shade=False)  # cuffs

    # shoes / boots
    if s.get("boots"):
        for m in (rect(11, 75, 19, 87), rect(20, 75, 28, 87)):
            L.paint(m, s["boot_c"])
        L.paint(rect(11, 75, 19, 76) | rect(20, 75, 28, 76), s["boot_c"] + 3, shade=False)
        L.paint(rect(10, 88, 19, 89) | rect(20, 88, 29, 89), 1, shade=False)
    else:
        shoe_c = s.get("shoe_c", 3)
        L.paint(clip(ellipse(14.5, 87, 6, 3.2), lambda x, y: y >= 85), shoe_c)
        L.paint(clip(ellipse(25, 87, 6, 3.2), lambda x, y: y >= 85), shoe_c)
        L.paint(rect(9, 89, 20, 89) | rect(19, 89, 30, 89), 14 if shoe_c < 8 else 2, shade=False)

    # skirt / dress lower half
    if bottom == "skirt":
        L.paint(poly((11, 55), (29, 55), (33, 71), (7, 71)), s["bottom_c"], texture=s.get("skirt_tx"))

    # neck
    L.paint(rect(16, 28, 23, 37), SKIN - 1)

    # torso
    coat = s.get("coat")
    torso = poly((10, 35), (30, 35), (32, 40), (31, 60), (9, 60), (8, 40))
    if coat:
        torso = poly((9, 34), (31, 34), (33, 40), (33, 73), (7, 73), (7, 40))
    if s["sleeves"] == "none":
        torso = clip(torso, lambda x, y: y >= 39) | rect(12, 35, 14, 39) | rect(25, 35, 27, 39)
        L.paint(poly((10, 35), (30, 35), (32, 40), (8, 40)), SKIN)  # shoulders
    L.paint(torso, top, texture=s.get("top_tx"))

    # garment details
    if coat:
        L.paint(rect(19, 37, 20, 72), top - 3, shade=False)  # zip / placket
        if coat == "wool":
            for by in (43, 51, 59):
                L.paint(rect(17, by, 17, by), 1, shade=False, lines=False)
                L.paint(rect(22, by, 22, by), 1, shade=False, lines=False)
            L.paint(poly((12, 34), (19, 34), (19, 44)) | poly((20, 34), (27, 34), (20, 44)), top + 1)  # lapels
        L.paint(rect(10, 62, 15, 63) | rect(24, 62, 29, 63), top - 2, shade=False)  # pockets
    if s.get("hood"):
        L.paint(clip(ellipse(19.5, 36, 10, 4), lambda x, y: y >= 34), top - 1)
        L.paint(rect(17, 38, 17, 45) | rect(22, 38, 22, 45), 14, shade=False)
        L.paint(poly((13, 49), (26, 49), (28, 57), (11, 57)), top)
    if s.get("cardigan"):
        L.paint(poly((17, 35), (22, 35), (23, 60), (16, 60)), s["cardigan"])
        for by in (42, 48, 54):
            L.paint(rect(15, by, 15, by), 2, shade=False, lines=False)
    if s["sleeves"] != "none" and not coat and not s.get("hood") and not s.get("cardigan"):
        L.paint(clip(ellipse(19.5, 35, 4.5, 2.5), lambda x, y: y >= 35), SKIN - 1, lines=False)  # collar
    if s.get("print"):
        L.paint(ellipse(19.5, 46, 4, 3), s["print"], texture="dither")

    # arms
    outer_arm = poly((9, 36), (13, 37), (11, 59), (5, 58))
    inner_arm = poly((27, 37), (31, 37), (36, 57), (32, 59))
    if inner == "left":
        outer_arm, inner_arm = mirror(outer_arm), mirror(inner_arm)
    for arm in (outer_arm, inner_arm):
        if s["sleeves"] == "long" or coat:
            L.paint(arm, top, texture=s.get("top_tx"))
            L.paint(clip(arm, lambda x, y: y >= 56), top - 1)  # cuff
        elif s["sleeves"] == "short":
            L.paint(clip(arm, lambda x, y: y >= 45), SKIN)
            L.paint(clip(arm, lambda x, y: y < 45), top, texture=s.get("top_tx"))
        else:
            L.paint(arm, SKIN)
    hand_c = s.get("gloves", SKIN)
    oh = ellipse(8, 61, 3, 3)
    ih = ellipse(34.5, 60.5, 3, 3)
    if inner == "left":
        oh, ih = mirror(oh), mirror(ih)
    L.paint(oh, hand_c)
    L.paint(ih, hand_c)

    # head
    L.paint(ellipse(9.5, 21, 1.8, 2.6) | ellipse(29.5, 21, 1.8, 2.6), SKIN - 1)
    L.paint(ellipse(19.5, 20, 10, 11), SKIN)

    # face
    if s.get("shades"):
        L.paint(ellipse(14.5, 22, 3.2, 2.2) | ellipse(24.5, 22, 3.2, 2.2) | rect(17, 21, 22, 21),
                1, shade=False, lines=False)
        L.paint({(13, 21), (23, 21)}, 10, shade=False, lines=False)
    else:
        L.paint(rect(14, 21, 15, 23) | rect(24, 21, 25, 23), 1, shade=False, lines=False)
        L.paint({(14, 21), (24, 21)}, 15, shade=False, lines=False)
        if her:
            L.paint({(13, 21), (23, 21)}, 1, shade=False, lines=False)  # lashes
        L.paint(rect(13, 18, 16, 18) | rect(23, 18, 26, 18), s["hair"] + 1, shade=False, lines=False)
    L.paint({(19, 25), (20, 25)}, SKIN - 3, shade=False, lines=False)
    L.paint({(17, 27), (22, 27)} | rect(18, 28, 21, 28), 3, shade=False, lines=False)
    if her:
        L.paint(rect(11, 25, 13, 25) | rect(26, 25, 28, 25), 10, shade=False, lines=False)

    # hair
    hat = s.get("hat")
    if her:
        front = clip(ellipse(19.5, 15, 11.5, 9.5), lambda x, y: y <= 15)
        front |= rect(8, 14, 10, 33) | rect(29, 14, 31, 33)
        front |= poly((10, 11), (27, 11), (24, 17), (18, 15), (12, 18))
        L.paint(front, s["hair"], texture="strands")
    elif hat != "beanie":
        front = clip(ellipse(19.5, 15, 11, 9), lambda x, y: y <= 16)
        front |= rect(9, 15, 10, 21) | rect(29, 15, 30, 21)
        front |= {(x, y) for x in range(10, 30) for y in range(13, 16 + (x % 4 == 1))}
        L.paint(front, s["hair"], texture="strands")

    # headwear
    if hat == "beanie":
        L.paint(clip(ellipse(19.5, 14, 11.5, 10.5), lambda x, y: y <= 14), s["hat_c"], texture="rib")
        L.paint(rect(8, 12, 31, 16), s["hat_c"] + 2, texture="rib")
        L.paint(ellipse(19.5, 3.5, 3.6, 3.2), min(15, s["hat_c"] + 4), texture="dither")
    elif hat == "cap":
        L.paint(clip(ellipse(19.5, 14, 10.5, 9), lambda x, y: y <= 13), s["hat_c"])
        L.paint(ellipse(19.5, 14.5, 12.5, 2.2), s["hat_c"] - 1)
        L.paint({(19, 6), (20, 6)}, s["hat_c"] + 3, shade=False, lines=False)
    elif hat == "sunhat":
        L.paint(clip(ellipse(19.5, 12, 8.5, 7), lambda x, y: y <= 13), s["hat_c"], texture="dither")
        L.paint(rect(11, 11, 28, 12), 3, shade=False)
        L.paint(ellipse(19.5, 14, 17.5, 3.2), s["hat_c"] + 1)

    # scarf
    if s.get("scarf") is not None:
        L.paint(poly((12, 31), (27, 31), (28, 37), (11, 37)), s["scarf"], texture="stripes")
        L.paint(poly((21, 36), (26, 36), (26, 50), (21, 49)), s["scarf"], texture="stripes")
        L.paint(rect(21, 50, 26, 51), s["scarf"] - 1, texture="rib", shade=False)

    return L.render()


def outfit(band, wet, who):
    her = who == "her"
    s = dict(who=who, hair=2 if her else 3, sleeves="long", bottom="pants")
    if band == "freezing":
        s.update(top=11 if her else 5, top_tx="quilt", coat="puffer",
                 bottom_c=2 if her else 5, boots=True, boot_c=3 if her else 2,
                 hat="beanie", hat_c=6 if her else 9, scarf=6 if her else 11,
                 gloves=4 if her else 2)
    elif band == "cold":
        s.update(top=9 if her else 4, coat="wool", bottom_c=2 if her else 6,
                 boots=True, boot_c=2, scarf=5 if her else 11,
                 hat="beanie" if her else None, hat_c=12)
    elif band == "cool":
        if wet:
            s.update(top=10 if her else 6, coat="rain", bottom_c=3 if her else 4,
                     boots=True, boot_c=2)
        elif her:
            s.update(top=11, top_tx="rib", bottom_c=4, shoe_c=14)
        else:
            s.update(top=7, hood=True, bottom_c=4, shoe_c=13)
    elif band == "mild":
        if her:
            s.update(top=7, cardigan=14, bottom_c=3, shoe_c=4)
        else:
            s.update(top=11, bottom_c=4, shoe_c=13, print=7)
    elif band == "warm":
        if her:
            s.update(top=12, sleeves="short", bottom="skirt", bottom_c=12,
                     top_tx="dots", skirt_tx="dots", shoe_c=5, shades=not wet)
        else:
            s.update(top=14, sleeves="short", bottom_c=9, shoe_c=13, print=6, shades=not wet)
    elif band == "hot":
        if her:
            s.update(top=15, sleeves="none", bottom="shorts", bottom_c=6, shades=True, shoe_c=12)
        else:
            s.update(top=15, sleeves="short", bottom="shorts", bottom_c=5, shades=True,
                     hat="cap", hat_c=3, shoe_c=13)
    else:  # very_hot
        if her:
            s.update(top=12, sleeves="none", bottom="shorts", bottom_c=5, shades=True,
                     hat="sunhat", hat_c=12, shoe_c=12)
        else:
            s.update(top=14, sleeves="none", bottom="shorts", bottom_c=4, shades=True,
                     hat="cap", hat_c=2, shoe_c=13)
    return s


# ------------------------------------------------------------------ scene

def scene(slug):
    band, weather = slug.rsplit("_", 1)
    wet, snow = weather == "rain", weather == "snow"
    rng = random.Random(slug)

    W = 88
    fy = 30 if wet else 10
    img = {}

    def put(pix, ox, oy, under=False):
        for (x, y), t in pix.items():
            if under and (x + ox, y + oy) in img:
                continue
            img[(x + ox, y + oy)] = t

    # ground shadows
    for cx in (27, 60):
        for (x, y) in ellipse(cx, fy + 91, 15, 2.6):
            if (x + y) % 2 == 0:
                img[(x, y)] = 11

    put(person(outfit(band, wet, "her"), inner="left"), 41, fy + 3)
    put(person(outfit(band, wet, "him"), inner="right"), 8, fy)

    if wet:
        U = Layer()
        cx, cy = 44, fy - 3
        canopy = clip(ellipse(cx, cy, 43, 19), lambda x, y: y <= cy)
        for sx in range(cx - 43, cx + 44, 12):  # scalloped hem
            canopy -= clip(ellipse(sx + 6, cy + 1.5, 6, 3), lambda x, y: y >= cy - 1)
        panels = {}
        for (x, y) in canopy:
            ang = math.atan2(cy + 6 - (y + .5), x + .5 - cx)
            panels.setdefault(int(ang / (math.pi / 6)) % 2, set()).add((x, y))
        U.paint(panels.get(0, set()), 4)
        U.paint(panels.get(1, set()), 6)
        U.paint(rect(cx - 1, cy - 21, cx, cy - 19), 1, shade=False)
        put(U.render(), 0, 0)
        for p in rect(44, cy + 1, 44, fy + 58):  # shaft down to the joined hands
            img[p] = 1
    if snow:
        for _ in range(90):
            x, y = rng.randrange(1, W - 1), rng.randrange(0, fy + 88)
            pts = [(x, y), (x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)]
            if all(p not in img for p in pts):
                if rng.random() < .4:
                    for p in pts:
                        img[p] = 8
                    img[(x, y)] = 13
                else:
                    img[(x, y)] = 6
    if band in ("warm", "hot", "very_hot") and not wet:
        S = Layer()
        S.paint(ellipse(78, 9, 6.5, 6.5), 12, texture="dither")
        sun = S.render()
        for a in range(8):
            ang = a * math.pi / 4
            for t in (9, 10, 11):
                sun[(round(78 + t * math.cos(ang)), round(9 + t * math.sin(ang)))] = 2
        put(sun, 0, 0, under=True)
    if band in ("cool", "mild") and not wet:
        for cx, cy, rx in ((11, 9, 8), (74, 6, 10)):
            C = Layer()
            C.paint(ellipse(cx, cy, rx, 3.2) | ellipse(cx - rx / 3, cy - 2, rx / 2, 3)
                    | ellipse(cx + rx / 4, cy - 2.5, rx / 2.2, 3.4), 14)
            put(C.render(), 0, 0, under=True)

    if wet:  # widen the scene and let rain fall around (not under) the umbrella
        pad = 18
        img = {(x + pad, y): t for (x, y), t in img.items()}
        W += 2 * pad
        cx0, cx1, cy = 44 + pad - 44, 44 + pad + 44, fy - 3
        for x in range(W):
            for y in range(fy - 26, fy + 90):
                if rng.random() > .022 or (cx0 <= x <= cx1 and y >= cy - 1):
                    continue
                streak = [(x + d // 2, y + d) for d in range(3)]
                if all(p not in img for p in streak):
                    for p in streak:
                        img[p] = 8

    # crop to a tight square around the art
    img = {k: v for k, v in img.items() if 0 <= k[0] < W and k[1] >= -3}
    xs, ys = [x for x, _ in img], [y for _, y in img]
    x0, x1, y0, y1 = min(xs) - 2, max(xs) + 2, min(ys) - 2, max(ys) + 2
    side = max(x1 - x0, y1 - y0) + 1
    ox, oy = x0 - (side - (x1 - x0 + 1)) // 2, y0 - (side - (y1 - y0 + 1)) // 2
    return {(x - ox, y - oy): t for (x, y), t in img.items()}, side


def to_png(pix, side, scale=SCALE):
    n = side * scale
    rows = []
    for ay in range(side):
        line = bytearray([0])
        for ax in range(side):
            t = pix.get((ax, ay))
            line += (b"\xff\x00" if t is None else bytes([t * 17, 255])) * scale  # gray + alpha
        rows.extend([bytes(line)] * scale)

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 4, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b""))


if __name__ == "__main__":
    out = os.path.join(os.path.dirname(__file__), "..", "assets", "couple")
    os.makedirs(out, exist_ok=True)
    for f in os.listdir(out):
        if f.endswith(".svg"):
            os.remove(os.path.join(out, f))
    for slug in SLUGS:
        pix, side = scene(slug)
        with open(os.path.join(out, f"{slug}.png"), "wb") as f:
            f.write(to_png(pix, side))
    print("wrote", len(SLUGS), "illustrations to", os.path.normpath(out))
