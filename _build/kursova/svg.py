"""Minimal SVG toolkit for the coursework diagrams: boxes, arrows, UML sequence diagrams."""
from html import escape

FONT = "Arial, Helvetica, sans-serif"
PAL = {  # fill, stroke
    "blue": ("#e0e7ff", "#4338ca"), "green": ("#dcfce7", "#15803d"), "orange": ("#ffedd5", "#c2410c"),
    "yellow": ("#fef9c3", "#a16207"), "red": ("#fee2e2", "#b91c1c"), "purple": ("#f3e8ff", "#7e22ce"),
    "gray": ("#f1f5f9", "#334155"), "white": ("#ffffff", "#1f2937"), "teal": ("#ccfbf1", "#0f766e"),
    "pink": ("#fce7f3", "#be185d"),
}


def tw(text, size=15):
    """Approximate text width in px (Arial)."""
    w = 0.0
    for ch in text:
        w += 0.33 if ch in "ilj.,:;|!'І" else 0.62 if ch.isupper() else 0.55
    return w * size


class SVG:
    def __init__(self, w, h):
        self.w, self.h, self.el = w, h, []

    def add(self, s):
        self.el.append(s)

    def text(self, x, y, s, size=15, anchor="middle", weight="normal", color="#111", italic=False):
        st = "font-style:italic;" if italic else ""
        self.add(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" text-anchor="{anchor}" font-weight="{weight}" '
                 f'fill="{color}" style="{st}">{escape(s)}</text>')

    def lines(self, x, y, rows, size=15, anchor="middle", lh=None, **kw):
        lh = lh or size * 1.3
        for i, r in enumerate(rows):
            if isinstance(r, tuple):
                self.text(x, y + i * lh, r[0], size=r[1] if len(r) > 1 else size, anchor=anchor,
                          weight=r[2] if len(r) > 2 else "normal", **kw)
            else:
                self.text(x, y + i * lh, r, size=size, anchor=anchor, **kw)

    def rect(self, x, y, w, h, color="white", rx=10, dash=False, sw=2.2, fill=None):
        f, s = PAL[color]
        d = ' stroke-dasharray="8 6"' if dash else ""
        self.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill or f}" stroke="{s}" '
                 f'stroke-width="{sw}"{d}/>')

    def box(self, x, y, w, h, title, sub=(), color="white", size=16, stereo=None, icon=None, rx=10, dash=False):
        """Box with bold title and smaller sub-lines, vertically centered."""
        self.rect(x, y, w, h, color, rx=rx, dash=dash)
        rows = ([(f"«{stereo}»", size - 3, "normal")] if stereo else []) + [(title, size, "bold")] + \
               [(s, size - 2.5, "normal") for s in sub]
        lh = size * 1.32
        top = y + h / 2 - (len(rows) - 1) * lh / 2 + size * 0.35
        self.lines(x + w / 2, top, rows, lh=lh)
        if icon == "component":
            ix, iy = x + w - 30, y + 9
            s = PAL[color][1]
            self.add(f'<rect x="{ix}" y="{iy}" width="20" height="24" fill="#fff" stroke="{s}" stroke-width="1.6"/>'
                     f'<rect x="{ix - 5}" y="{iy + 5}" width="10" height="5" fill="#fff" stroke="{s}" stroke-width="1.6"/>'
                     f'<rect x="{ix - 5}" y="{iy + 14}" width="10" height="5" fill="#fff" stroke="{s}" stroke-width="1.6"/>')
        if icon == "db":
            self.cyl_icon(x + w - 30, y + 8, PAL[color][1])

    def cyl_icon(self, x, y, s):
        self.add(f'<path d="M{x} {y + 4} v16 a10 4 0 0 0 20 0 v-16" fill="#fff" stroke="{s}" stroke-width="1.5"/>'
                 f'<ellipse cx="{x + 10}" cy="{y + 4}" rx="10" ry="4" fill="#fff" stroke="{s}" stroke-width="1.5"/>')

    def cylinder(self, x, y, w, h, title, sub=(), color="gray", size=15):
        f, s = PAL[color]
        ry = 9
        self.add(f'<path d="M{x} {y + ry} v{h - 2 * ry} a{w / 2} {ry} 0 0 0 {w} 0 v{-(h - 2 * ry)}" fill="{f}" '
                 f'stroke="{s}" stroke-width="2"/><ellipse cx="{x + w / 2}" cy="{y + ry}" rx="{w / 2}" ry="{ry}" '
                 f'fill="{f}" stroke="{s}" stroke-width="2"/>')
        rows = [(title, size, "bold")] + [(t, size - 2.5) for t in sub]
        lh = size * 1.3
        self.lines(x + w / 2, y + h / 2 + ry / 2 - (len(rows) - 1) * lh / 2 + size * 0.35, rows, lh=lh)

    def frame(self, x, y, w, h, label, color="gray", size=15):
        self.rect(x, y, w, h, color, rx=14, dash=True, sw=1.8, fill="#fbfcfe" if color == "gray" else None)
        self.text(x + 16, y + 24, label, size=size, anchor="start", italic=True, color=PAL[color][1], weight="bold")

    def actor(self, cx, y, label, size=15, color="#111"):
        self.add(f'<g stroke="{color}" stroke-width="2.2" fill="none"><circle cx="{cx}" cy="{y + 10}" r="9"/>'
                 f'<line x1="{cx}" y1="{y + 19}" x2="{cx}" y2="{y + 42}"/><line x1="{cx - 15}" y1="{y + 27}" '
                 f'x2="{cx + 15}" y2="{y + 27}"/><line x1="{cx}" y1="{y + 42}" x2="{cx - 12}" y2="{y + 60}"/>'
                 f'<line x1="{cx}" y1="{y + 42}" x2="{cx + 12}" y2="{y + 60}"/></g>')
        for i, part in enumerate(label.split("\n")):
            self.text(cx, y + 80 + i * size * 1.25, part, size=size, weight="bold")

    def arrow(self, pts, label=None, color="#334155", dash=False, head="filled", sw=2, lpos=0.5, ldx=0, ldy=-8,
              lsize=13.5, both=False, lanchor="middle"):
        d = "M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in pts)
        da = ' stroke-dasharray="7 5"' if dash else ""
        mid = f"a{abs(hash((color, head))) % 10**8}"
        if head == "filled":
            mk = (f'<marker id="{mid}" markerWidth="12" markerHeight="10" refX="11" refY="5" orient="auto-start-reverse" '
                  f'markerUnits="userSpaceOnUse"><path d="M0 0 L12 5 L0 10 z" fill="{color}"/></marker>')
        elif head == "open":
            mk = (f'<marker id="{mid}" markerWidth="13" markerHeight="12" refX="12" refY="6" orient="auto-start-reverse" '
                  f'markerUnits="userSpaceOnUse"><path d="M0 0 L12 6 L0 12" fill="none" stroke="{color}" '
                  f'stroke-width="2"/></marker>')
        elif head == "hollow":
            mk = (f'<marker id="{mid}" markerWidth="16" markerHeight="14" refX="15" refY="7" orient="auto-start-reverse" '
                  f'markerUnits="userSpaceOnUse"><path d="M0 0 L15 7 L0 14 z" fill="#fff" stroke="{color}" '
                  f'stroke-width="1.8"/></marker>')
        elif head == "diamond":
            mk = (f'<marker id="{mid}" markerWidth="20" markerHeight="12" refX="19" refY="6" orient="auto-start-reverse" '
                  f'markerUnits="userSpaceOnUse"><path d="M0 6 L10 0 L20 6 L10 12 z" fill="{color}" '
                  f'stroke="{color}" stroke-width="1.5"/></marker>')
        else:
            mk = ""
        self.add(mk and f"<defs>{mk}</defs>")
        me = f' marker-end="url(#{mid})"' if mk else ""
        ms = f' marker-start="url(#{mid})"' if mk and both else ""
        self.add(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{sw}"{da}{me}{ms}/>')
        if label:
            # label at lpos along the polyline length
            segs = list(zip(pts, pts[1:]))
            lens = [((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5 for a, b in segs]
            target = sum(lens) * lpos
            for (a, b), L in zip(segs, lens):
                if target <= L or (a, b) == segs[-1]:
                    t = target / L if L else 0
                    x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
                    break
                target -= L
            rows = label.split("\n")
            for i, r in enumerate(rows):
                yy = y + ldy - (len(rows) - 1 - i) * lsize * 1.25
                wpx = tw(r, lsize)
                ax = x + ldx - (wpx / 2 if lanchor == "middle" else 0 if lanchor == "start" else wpx)
                self.add(f'<rect x="{ax - 3:.1f}" y="{yy - lsize + 1:.1f}" width="{wpx + 6:.1f}" height="{lsize + 4}" '
                         f'fill="#fff" opacity="0.85"/>')
                self.text(x + ldx, yy, r, size=lsize, color=color, anchor=lanchor)

    def save(self, path, bg="#ffffff"):
        body = "\n".join(e for e in self.el if e)
        path.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" '
                        f'viewBox="0 0 {self.w} {self.h}" font-family="{FONT}"><rect width="100%" height="100%" '
                        f'fill="{bg}"/>{body}</svg>', encoding="utf-8")


# ---------------------------------------------------------------- UML sequence diagram
class Seq:
    """parts: [(key, label, color, kind)] kind: actor|box|db|queue ; steps: list of tuples (see add_*)."""

    def __init__(self, parts, width=None, gap=None, top=20, size=14.5):
        self.parts, self.steps, self.size, self.top = parts, [], size, top
        n = len(parts)
        self.gap = gap or 210
        self.width = width or (n * self.gap + 40)
        self.gap = (self.width - 60) / n if width else self.gap
        self.x = {k: 30 + self.gap * (i + 0.5) for i, (k, *_r) in enumerate(parts)}

    def msg(self, a, b, text, kind="sync"):   # sync | async | return
        self.steps.append(("msg", a, b, text, kind))
        return self

    def self_(self, a, text):
        self.steps.append(("self", a, text)); return self

    def note(self, a, b, text, color="yellow"):
        self.steps.append(("note", a, b, text, color)); return self

    def alt(self, label, kind="alt"):
        self.steps.append(("alt", label, kind)); return self

    def else_(self, label):
        self.steps.append(("else", label)); return self

    def end(self):
        self.steps.append(("end",)); return self

    def gap_(self, h=12):
        self.steps.append(("gap", h)); return self

    def render(self, path):
        S, size = self.size, self.size
        head_h = 64
        y = self.top + head_h + 34
        ops = []          # deferred drawing ops with y
        frames = []       # stack of [y0, label, kind, else_ys]
        done_frames = []
        for st in self.steps:
            k = st[0]
            if k == "msg":
                _, a, b, text, kind = st
                rows = text.split("\n")
                y += (len(rows) - 1) * S * 1.25
                ops.append(("msg", a, b, rows, kind, y))
                y += 40
            elif k == "self":
                _, a, text = st
                rows = text.split("\n")
                y += (len(rows) - 1) * S * 1.25
                ops.append(("self", a, rows, y))
                y += 54
            elif k == "note":
                _, a, b, text, color = st
                rows = text.split("\n")
                h = len(rows) * S * 1.3 + 14
                ops.append(("note", a, b, rows, color, y - 16, h))
                y += h + 12
            elif k == "alt":
                y += 8
                frames.append([y - 6, st[1], st[2], []])
                y += 38
            elif k == "else":
                frames[-1][3].append((y - 4, st[1]))
                y += 34
            elif k == "end":
                f = frames.pop()
                done_frames.append((f[0], y - 14, f[1], f[2], f[3], len(frames)))
                y += 10
            elif k == "gap":
                y += st[1]
        H = y + 20 + head_h
        svg = SVG(self.width, H)
        xs = self.x
        minx, maxx = min(xs.values()), max(xs.values())
        # frames (behind)
        for y0, y1, label, kind, elses, depth in done_frames:
            fx0, fx1 = minx - self.gap * 0.45 + depth * 10, maxx + self.gap * 0.45 - depth * 10
            svg.add(f'<rect x="{fx0}" y="{y0}" width="{fx1 - fx0}" height="{y1 - y0}" fill="none" stroke="#64748b" '
                    f'stroke-width="1.5"/>')
            tag = kind
            tw_ = tw(tag, 13) + 18
            svg.add(f'<path d="M{fx0} {y0} h{tw_} v14 l-8 10 h{-tw_ + 8} z" fill="#e2e8f0" stroke="#64748b" '
                    f'stroke-width="1.5"/>')
            svg.text(fx0 + 7, y0 + 17, tag, size=13, anchor="start", weight="bold", color="#334155")
            svg.text(fx0 + tw_ + 10, y0 + 18, f"[{label}]", size=13.5, anchor="start", color="#334155")
            for ey, el in elses:
                svg.add(f'<line x1="{fx0}" y1="{ey}" x2="{fx1}" y2="{ey}" stroke="#64748b" stroke-width="1.4" '
                        f'stroke-dasharray="6 5"/>')
                svg.text(fx0 + 10, ey + 20, f"[{el}]", size=13.5, anchor="start", color="#334155")
        # lifelines + heads
        for key, label, color, kind in self.parts:
            x = xs[key]
            for yy in (self.top, H - head_h - 6):
                self._head(svg, x, yy, label, color, kind)
            svg.add(f'<line x1="{x}" y1="{self.top + head_h + 2}" x2="{x}" y2="{H - head_h - 8}" stroke="#94a3b8" '
                    f'stroke-width="1.6" stroke-dasharray="7 6"/>')
        for op in ops:
            if op[0] == "msg":
                _, a, b, rows, kind, yy = op
                xa, xb = xs[a], xs[b]
                sgn = 1 if xb > xa else -1
                col = "#1e293b" if kind != "return" else "#475569"
                svg.arrow([(xa, yy), (xb - sgn * 2, yy)], dash=kind == "return",
                          head="filled" if kind == "sync" else "open", color=col, sw=1.8)
                for i, r in enumerate(rows):
                    svg.text((xa + xb) / 2, yy - 7 - (len(rows) - 1 - i) * S * 1.25, r, size=S, color=col)
            elif op[0] == "self":
                _, a, rows, yy = op
                x = xs[a]
                svg.arrow([(x, yy), (x + 46, yy), (x + 46, yy + 22), (x + 3, yy + 22)], head="filled", sw=1.8,
                          color="#1e293b")
                for i, r in enumerate(rows):
                    svg.text(x + 54, yy + 4 - (len(rows) - 1 - i) * S * 1.25, r, size=S, anchor="start")
            elif op[0] == "note":
                _, a, b, rows, color, yy, h = op
                x0, x1 = min(xs[a], xs[b]) - 70, max(xs[a], xs[b]) + 70
                w = max(x1 - x0, max(tw(r, S - 0.5) for r in rows) + 26)
                cx = (xs[a] + xs[b]) / 2
                x0 = cx - w / 2
                f, s = PAL[color]
                svg.add(f'<path d="M{x0} {yy} h{w - 12} l12 12 v{h - 12} h{-w} z" fill="{f}" stroke="{s}" '
                        f'stroke-width="1.5"/>')
                svg.lines(cx, yy + S + 4, rows, size=S - 0.5, lh=S * 1.3)
        svg.save(path)
        return svg

    def _head(self, svg, x, y, label, color, kind):
        rows = label.split("\n")
        if kind == "actor":
            svg.add(f'<g stroke="#111" stroke-width="2" fill="none"><circle cx="{x}" cy="{y + 8}" r="7"/>'
                    f'<line x1="{x}" y1="{y + 15}" x2="{x}" y2="{y + 32}"/><line x1="{x - 12}" y1="{y + 21}" '
                    f'x2="{x + 12}" y2="{y + 21}"/><line x1="{x}" y1="{y + 32}" x2="{x - 10}" y2="{y + 45}"/>'
                    f'<line x1="{x}" y1="{y + 32}" x2="{x + 10}" y2="{y + 45}"/></g>')
            svg.lines(x, y + 60, rows, size=13.5, lh=15)
            return
        w = min(self.gap - 14, max(tw(r, 14) for r in rows) + 26)
        if kind == "db":
            svg.cylinder(x - w / 2, y, w, 58, rows[0], rows[1:], color=color, size=14)
            return
        svg.rect(x - w / 2, y, w, 58, color, rx=8 if kind != "queue" else 2)
        svg.lines(x, y + 29 - (len(rows) - 1) * 8 + 5, [(r, 14, "bold" if i == 0 else "normal")
                                                         for i, r in enumerate(rows)], lh=16)
