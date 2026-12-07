"""Rasterise a live glyph spec, so the model that drew it can SEE it.

A model writes a figure as numbers and never sees the result: an oviduct that
stops short of the ovary and a path that runs through empty space both look
fine as JSON. ``backend/live_glyph`` therefore shows the drawing back to the
model and asks it to mark its own work, which needs a picture.

The reviewed pipeline (``glyph_synth``) gets its picture from a headless
browser; that cannot run inside a request. This is the same picture drawn with
Pillow instead: the fourteen shape ops, with the same splines and the same
role colours as ``frontend/src/board/glyphs/kit.ts`` and ``roles.ts``. It is a
proof for a reviewer, not the board's renderer: no hand-drawn wobble, no
dashes. Part names are printed at their anchors and travel paths are drawn in
red, because those are exactly the things a reviewer has to check.

Pillow is optional. Without it ``render_png`` returns None and the caller
skips the review.
"""

from __future__ import annotations

import io
import math

# stroke, fill: mirrors ROLES in frontend/src/board/roles.ts
_ROLES = {
    "ink": ("#2A2320", "#F1EAE0"), "muted": ("#857A6B", "#F3EEE6"),
    "highlight": ("#CC6A24", "#FBEADC"), "energy": ("#C4841C", "#F9EDD4"),
    "heat": ("#C4362E", "#F9E3E0"), "water": ("#2F6FB0", "#E3EDF7"),
    "plant": ("#3F9D57", "#E4F2E7"), "biology": ("#C25E86", "#F8E7EE"),
    "process": ("#2D6F6A", "#E1EFED"), "abstract": ("#6E52B3", "#ECE7F7"),
    "structure": ("#7C4E28", "#F2E8DD"),
}
_PAPER = "#FBF8F1"
_SCALE = 3.0      # drawn at 3x, shown at 1.5x: cheap anti-aliasing
_OUT = 1.5
_K = 0.5523

Pt = tuple[float, float]


def _bezier(p0: Pt, c1: Pt, c2: Pt, p1: Pt, steps: int = 10) -> list[Pt]:
    out = []
    for i in range(1, steps + 1):
        t = i / steps
        u = 1 - t
        out.append((u**3 * p0[0] + 3 * u * u * t * c1[0] + 3 * u * t * t * c2[0] + t**3 * p1[0],
                    u**3 * p0[1] + 3 * u * u * t * c1[1] + 3 * u * t * t * c2[1] + t**3 * p1[1]))
    return out


def _through(pts: list, closed: bool) -> list[Pt]:
    """The kit's Catmull-Rom spline through every point, as a polyline."""
    n = len(pts)
    if n < 2:
        return [tuple(p) for p in pts]

    def at(i: int) -> Pt:
        return tuple(pts[i % n]) if closed else tuple(pts[max(0, min(n - 1, i))])

    out: list[Pt] = [tuple(pts[0])]
    for i in range(n if closed else n - 1):
        p0, p1, p2, p3 = at(i - 1), at(i), at(i + 1), at(i + 2)
        c1 = (p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6)
        c2 = (p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6)
        out += _bezier(p1, c1, c2, p2)
    return out


def _lobe(cx: float, cy: float, top: float, right: float, bottom: float, left: float) -> list[Pt]:
    t, b, lf, rt = cy - top, cy + bottom, cx - left, cx + right
    out: list[Pt] = [(cx, t)]
    out += _bezier((cx, t), (cx + right * _K, t), (rt, cy - top * _K), (rt, cy))
    out += _bezier((rt, cy), (rt, cy + bottom * _K), (cx + right * _K, b), (cx, b))
    out += _bezier((cx, b), (cx - left * _K, b), (lf, cy + bottom * _K), (lf, cy))
    out += _bezier((lf, cy), (lf, cy - top * _K), (cx - left * _K, t), (cx, t))
    return out


def _on_circle(cx: float, cy: float, r: float, deg: float) -> Pt:
    rad = math.radians(deg - 90)   # 0 deg = 12 o'clock, clockwise
    return cx + r * math.cos(rad), cy + r * math.sin(rad)


def _arc(cx: float, cy: float, r: float, a0: float, a1: float) -> list[Pt]:
    steps = max(6, int(abs(a1 - a0) / 6))
    return [_on_circle(cx, cy, r, a0 + (a1 - a0) * i / steps) for i in range(steps + 1)]


class _Pen:
    def __init__(self, draw, scale: float):
        self.d, self.s = draw, scale

    def _xy(self, pts: list[Pt]) -> list[Pt]:
        return [(x * self.s, y * self.s) for x, y in pts]

    def stroke(self, pts: list[Pt], colour: str, width: float) -> None:
        if len(pts) < 2:
            return
        w = max(1, round(width * self.s))
        xy = self._xy(pts)
        self.d.line(xy, fill=colour, width=w, joint="curve")
        r = w / 2
        for x, y in (xy[0], xy[-1]):
            self.d.ellipse([x - r, y - r, x + r, y + r], fill=colour)

    def area(self, pts: list[Pt], stroke: str, fill: str | None, width: float) -> None:
        if len(pts) < 3:
            return
        if fill:
            self.d.polygon(self._xy(pts), fill=fill)
        self.stroke(pts + [pts[0]], stroke, width)

    def disc(self, at: Pt, r: float, colour: str) -> None:
        x, y, rr = at[0] * self.s, at[1] * self.s, r * self.s
        self.d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=colour)

    def arrow(self, a: Pt, b: Pt, colour: str, width: float) -> None:
        self.stroke([a, b], colour, width)
        ang = math.atan2(b[1] - a[1], b[0] - a[0])
        size = 5 + width * 2
        head = [b] + [(b[0] - size * math.cos(ang + s), b[1] - size * math.sin(ang + s)) for s in (0.45, -0.45)]
        self.d.polygon(self._xy(head), fill=colour)


def _draw_shape(pen: _Pen, shape: dict) -> None:
    stroke, tint = _ROLES.get(shape.get("role"), _ROLES["ink"])
    fill = tint if shape.get("fill") else None
    w = shape.get("w") if isinstance(shape.get("w"), (int, float)) else 1.7
    op = shape["op"]
    if op == "blob":
        pen.area(_through(shape["points"], True)[:-1], stroke, fill, w)
    elif op == "curve":
        pen.stroke(_through(shape["points"], False), stroke, w)
    elif op == "poly":
        pen.area([tuple(p) for p in shape["points"]], stroke, fill, w)
    elif op == "tube":
        line = _through(shape["points"], False)
        pen.stroke(line, stroke, shape["width"] + 2 * w)
        pen.stroke(line, fill or _PAPER, shape["width"])
    elif op == "lobe":
        pen.area(_lobe(*shape["at"], *shape["r"]), stroke, fill, w)
    elif op in ("circle", "ellipse"):
        r = shape["r"]
        rx, ry = (r, r) if op == "circle" else r
        pen.area(_lobe(*shape["at"], ry, rx, ry, rx), stroke, fill, w)
    elif op == "dot":
        pen.disc(tuple(shape["at"]), shape["r"], stroke)
    elif op == "rect":
        (x, y), (ww, hh) = shape["at"], shape["size"]
        pen.area([(x, y), (x + ww, y), (x + ww, y + hh), (x, y + hh)], stroke, fill, w)
    elif op == "line":
        pen.stroke([tuple(shape["from"]), tuple(shape["to"])], stroke, w)
    elif op == "arrow":
        pen.arrow(tuple(shape["from"]), tuple(shape["to"]), stroke, w)
    elif op == "arc":
        pen.stroke(_arc(*shape["at"], shape["r"], *shape["deg"]), stroke, w)
    elif op == "wedge":
        pen.area([tuple(shape["at"])] + _arc(*shape["at"], shape["r"], *shape["deg"]), stroke, fill, w)
    elif op == "zigzag":
        x0, x1, y, amp, teeth = (shape[k] for k in ("from", "to", "y", "amp", "teeth"))
        teeth = max(1, int(teeth))
        step = (x1 - x0) / (teeth * 2)
        pts = [(x0, y)] + [(x0 + step * i, y + (-amp if i % 2 else amp)) for i in range(1, teeth * 2 + 1)] + [(x1, y)]
        pen.stroke(pts, stroke, w)


def render_png(spec: dict, names: dict[str, str] | None = None) -> bytes | None:
    """A PNG proof of a checked spec: the shapes, each anchor marked with its
    printed name, and every travel path in red. None when Pillow is missing or
    the spec cannot be drawn. Never raises."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return None
    try:
        width, height = float(spec["width"]), float(spec["height"])
        image = Image.new("RGB", (round(width * _SCALE), round(height * _SCALE)), _PAPER)
        draw = ImageDraw.Draw(image)
        pen = _Pen(draw, _SCALE)
        for shape in spec["shapes"]:
            try:
                _draw_shape(pen, shape)
            except (KeyError, TypeError, ValueError, IndexError):
                continue

        for motion in (spec.get("motion") or {}).get("motions") or []:
            path = motion.get("path") if motion.get("type") == "travel" else None
            if isinstance(path, list) and len(path) >= 2:
                line = _through(path, False)
                pen.stroke(line, "#D8201A", 1.1)
                pen.arrow(line[-2], line[-1], "#D8201A", 1.1)

        try:
            font = ImageFont.load_default(size=round(9.5 * _SCALE))
        except TypeError:   # Pillow < 10.1 has only the fixed bitmap font
            font = ImageFont.load_default()
        names = names or {}
        placed: list[tuple[float, float, float, float]] = []
        for key, at in (spec.get("anchors") or {}).items():
            x, y = at[0] * _SCALE, at[1] * _SCALE
            pen.disc((at[0], at[1]), 2.2, "#111111")
            text = names.get(key) or key.replace("_", " ")
            box = draw.textbbox((0, 0), text, font=font)
            tw, th = box[2] - box[0], box[3] - box[1]
            tx = x + 4 * _SCALE if x + 4 * _SCALE + tw < image.width - 4 else x - 4 * _SCALE - tw
            ty = min(max(2, y - th / 2 - box[1]), image.height - th - box[1] - 2)
            # Two names on top of each other read as a fault of the drawing.
            for _ in range(8):
                hit = next((b for b in placed if tx < b[2] and tx + tw > b[0] and ty < b[3] and ty + th + 6 > b[1]), None)
                if hit is None:
                    break
                ty = hit[3] + 2 if hit[3] + th + 8 < image.height else hit[1] - th - 8
            placed.append((tx, ty, tx + tw, ty + th + 6))
            draw.rectangle([tx - 3, ty + box[1] - 2, tx + tw + 3, ty + box[1] + th + 2], fill="#FFFFFF", outline="#999999")
            draw.text((tx, ty), text, fill="#111111", font=font)

        size = (round(width * _OUT), round(height * _OUT))
        out = io.BytesIO()
        image.resize(size, Image.LANCZOS).save(out, format="PNG", optimize=True)
        return out.getvalue()
    except Exception:  # noqa: BLE001 - a proof that cannot be drawn just skips the review
        return None
