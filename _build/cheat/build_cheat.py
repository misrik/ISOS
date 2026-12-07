"""Шпаргалки до захисту: cheat_content.CHEATS[N] -> HTML -> PDF (Chrome), той самий стиль, що й у звітах.

  venv/bin/python cheat/build_cheat.py 2 3 4 5 6
"""
import sys
from html import escape
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
_argv, sys.argv = sys.argv, ["build.py"]
import build  # noqa: E402  (CSS і форматування рядків звітів)
sys.argv = _argv
from cheat_content import CHEATS  # noqa: E402

OUT = Path("/Users/polinka/soa/Захист")
CSS = build.CSS + """
.ct { text-align: center; font-weight: bold; text-indent: 0; margin: 0 0 6pt; }
.sec { font-weight: bold; text-indent: 0; margin: 14pt 0 4pt; break-after: avoid; }
.q { font-weight: bold; text-indent: 0; margin: 10pt 0 2pt; break-after: avoid; }
.q::before { content: "?"; color: #c00; font-family: Arial, sans-serif; font-weight: 900; margin: 0 8pt 0 2pt; }
"""


def render(n):
    h = build.h_inline
    parts = [f"<!doctype html><html lang='uk'><head><meta charset='utf-8'>"
             f"<title>Захист ЛР{n} – шпаргалка</title><style>{CSS}</style></head><body>"]
    tab = 0
    for b in CHEATS[n]:
        k = b[0]
        if k == "title":
            parts.append(f"<p class='ct'>{h(b[1])}</p>")
        elif k == "pni":
            parts.append(f"<p class='ni'>{h(b[1])}</p>")
        elif k == "p":
            parts.append(f"<p>{h(b[1])}</p>")
        elif k == "sec":
            parts.append(f"<p class='sec'>{h(b[1])}</p>")
        elif k == "q":
            parts.append(f"<p class='q'>{h(b[1])}</p>")
        elif k == "ul":
            parts.append("<ul>" + "".join(f"<li>{h(x)}</li>" for x in b[1]) + "</ul>")
        elif k == "code":
            parts.append(f"<pre>{escape(b[1])}</pre>")
        elif k == "table":
            _, cap, head, rows, widths = b
            tab += 1
            tot = sum(widths)
            cols = "".join(f"<col style='width:{100 * w / tot:.1f}%'>" for w in widths)
            th = "".join(f"<th>{h(x)}</th>" for x in head)
            trs = "".join("<tr>" + "".join(f"<td>{h(build.soft(c))}</td>" for c in r) + "</tr>" for r in rows)
            parts.append(f"<p class='tcap'>Таблиця {tab} – {escape(cap)}</p><table><colgroup>{cols}</colgroup>"
                         f"<thead><tr>{th}</tr></thead><tbody>{trs}</tbody></table>")
        else:
            raise ValueError(k)
    parts.append("</body></html>")
    return "".join(parts)


def main(labs):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        br = p.chromium.launch(channel="chrome", headless=True)
        pg = br.new_page()
        pg.set_viewport_size({"width": 643, "height": 900})
        for n in labs:
            f = HERE / f"cheat{n}.html"
            f.write_text(render(n), encoding="utf-8")
            pg.goto(f.as_uri())
            pg.wait_for_timeout(300)
            out = OUT / f"Захист ЛР{n} – шпаргалка.pdf"
            pg.pdf(path=str(out), format="A4", prefer_css_page_size=True, print_background=True)
            print("built", out.name)
        br.close()


if __name__ == "__main__":
    main([int(x) for x in sys.argv[1:]] or [2, 3, 4, 5, 6])
