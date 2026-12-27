"""PDF A4 hors ligne. Les images sont incorporées et le texte reste sélectionnable."""

from io import BytesIO
from pathlib import Path
from threading import Lock

import reportlab
from PIL import Image
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from .guide import encoded

W, H = A4
INK = "#102F43"
MUTED = "#415F70"
SEA = "#006C60"
PALE = "#E1F5EF"
SOFT = "#F0F5F7"
WHITE = "#FFFFFF"
LOCK = Lock()


def pages(items, count):
    items = list(items)
    for start in range(0, len(items), count):
        yield items[start : start + count]


class Printer:
    def __init__(self, book, folder):
        self.book = book
        self.folder = folder
        self.c = Canvas(str(folder / "notice.pdf"), pagesize=A4, pageCompression=1)
        self.c.setTitle("Astra · Notice de montage")
        self.c.setAuthor("Astra")
        self.n = len(book.plan.steps)

    def rect(self, x, y, w, h, fill=SOFT, r=9):
        self.c.setFillColor(fill)
        self.c.roundRect(x, H - y - h, w, h, r, fill=1, stroke=0)

    def text(self, x, y, value, size=12, color=INK, bold=False, width=None):
        font = "AstraBold" if bold else "AstraRegular"
        value = " ".join(str(value).split())
        if width and pdfmetrics.stringWidth(value, font, size) > width:
            while value and pdfmetrics.stringWidth(value + "…", font, size) > width:
                value = value[:-1]
            value += "…"
        self.c.setFont(font, size)
        self.c.setFillColor(color)
        self.c.drawString(x, H - y, value)

    def paragraph(self, x, y, value, width, size, lines, bold=False, color=INK):
        font = "AstraBold" if bold else "AstraRegular"
        value = " ".join(value.split())
        for line in range(lines):
            if not value:
                break
            if line + 1 == lines:
                chunk = value
            else:
                end = min(len(value), int(width / size * 3))
                while (
                    end > 1 and pdfmetrics.stringWidth(value[:end], font, size) > width
                ):
                    end -= 1
                if end < len(value) and " " in value[:end]:
                    end = value.rfind(" ", 0, end + 1)
                chunk = value[:end]
            self.text(x, y + size * 1.25 * line, chunk, size, color, bold, width)
            value = value[len(chunk) :].lstrip()

    def image(self, source, x, y, w, h):
        if isinstance(source, Path):
            with Image.open(source) as im:
                source = encoded(im.convert("RGB"), "JPEG")
        self.c.drawImage(
            ImageReader(BytesIO(source)),
            x,
            H - y - h,
            w,
            h,
            preserveAspectRatio=True,
            anchor="c",
        )

    def header(self, name, tag):
        self.text(35, 42, "ASTRA", 16, INK, True)
        self.text(113, 41, "/   " + name, 10, MUTED, True, 250)
        self.rect(W - 188, 22, 153, 29, PALE)
        self.text(W - 175, 41, tag, 10, SEA, True, 130)
        self.c.setStrokeColor("#D7E4E8")
        self.c.line(35, H - 64, W - 35, H - 64)
        self.c.line(35, 51, W - 35, 51)
        self.text(35, H - 28, "ASTRA    /    NOTICE DE MONTAGE", 9, MUTED, True)
        self.text(W - 104, H - 28, f"Page {self.c.getPageNumber():02}", 10, MUTED, True)

    def mark(self, title, key, level=0):
        self.c.bookmarkPage(key)
        self.c.addOutlineEntry(title, key, level)

    def cover(self):
        self.mark("Couverture", "cover")
        self.rect(0, 0, W, 178, INK, 0)
        self.text(36, 48, "ASTRA", 18, WHITE, True)
        self.text(390, 47, "ATELIER DE CONSTRUCTION", 9, "#93E7D1", True)
        self.text(35, 110, "Notice de montage", 36, WHITE, True)
        self.text(37, 146, "Modèle terminé", 13, "#93E7D1")
        self.rect(35, 200, W - 70, 373, "#F3F3F3", 14)
        self.image(self.folder / f"etape-{self.n:02}.png", 45, 209, W - 90, 355)
        for k, (number, label) in enumerate(
            [
                (self.book.plan.usage().total(), "PIÈCES"),
                (self.n, "ÉTAPES" if self.n > 1 else "ÉTAPE"),
                (
                    len(self.book.bags),
                    "SACHETS" if len(self.book.bags) > 1 else "SACHET",
                ),
            ]
        ):
            x = 35 + k * 178
            self.rect(x, 593, 168, 75, PALE if k == 0 else SOFT)
            self.text(x + 16, 630, number, 25, SEA, True)
            self.text(x + 16, 653, label, 10, MUTED, True)
        self.paragraph(36, 702, self.book.plan.message, 520, 13, 4)
        self.text(
            36, 802, "Commencez par trier les pièces à la page suivante.", 11, SEA, True
        )
        self.c.showPage()

    def card(self, x, y, w, key, n):
        part, c = key
        self.rect(x, y, w, 69)
        self.image(self.book.icons[key], x + 6, y + 6, 76, 57)
        reference = f"×{n}   {part}"
        if pdfmetrics.stringWidth(reference, "AstraBold", 12) > w - 96:
            self.paragraph(x + 90, y + 13, reference, w - 98, 8, 3, True)
        else:
            self.text(x + 90, y + 21, reference, 12, INK, True, w - 96)
        self.paragraph(
            x + 90, y + 46, f"({c}) {self.book.colors[c]}", w - 98, 10, 2, color=MUTED
        )

    def inventory(self):
        self.mark("Inventaire et sachets", "stock")
        entries = [("Inventaire", self.book.plan.usage())]
        if len(self.book.bags) > 1:
            entries += [
                (f"Sachet {i:02}  ·  étapes {b.first} à {b.last}", b.stock)
                for i, b in enumerate(self.book.bags, 1)
            ]
        for idx, (title, stock) in enumerate(entries):
            if idx:
                self.mark(title, f"bag{idx}", 1)
            for page, pairs in enumerate(pages(stock.items(), 16)):
                self.header("PRÉPARATION", f"{stock.total()} pièces")
                self.text(
                    35, 106, title + ("  ·  suite" if page else ""), 21, INK, True, 525
                )
                desc = (
                    "Un seul sachet pour tout le modèle."
                    if len(self.book.bags) == 1
                    else (
                        "Répartissez ce total dans les sachets des pages suivantes."
                        if not idx
                        else "Prélevez ces pièces dans l’inventaire général."
                    )
                )
                self.text(35, 135, desc, 11, MUTED)
                for k, (key, n) in enumerate(pairs):
                    self.card(35 + k % 2 * 267, 155 + k // 2 * 77, 257, key, n)
                self.text(
                    35,
                    777,
                    "Les nombres entre parenthèses sont les codes couleur LDraw.",
                    10,
                    MUTED,
                )
                self.c.showPage()

    def sections(self):
        for page, items in enumerate(pages(self.book.sections, 6)):
            if not page:
                self.mark("Sous-ensembles", "sections")
            self.header("REPÉRAGE", "Sous-ensembles")
            self.text(35, 102, "Les sous-ensembles", 23, INK, True)
            self.text(
                35,
                128,
                "Vues isolées pour le repérage. Suivez les étapes dans l’ordre indiqué.",
                11,
                MUTED,
            )
            for k, section in enumerate(items):
                x, y = 35 + k % 2 * 267, 148 + k // 2 * 210
                self.rect(x, y, 257, 201)
                self.image(section.image, x + 33, y + 6, 191, 120)
                self.paragraph(x + 12, y + 143, section.name, 231, 11, 2, True)
                a, b = section.steps[0], section.steps[-1]
                if len(section.steps) == b - a + 1:
                    period = f"Étape {a}" if a == b else f"Étapes {a} à {b}"
                else:
                    period = f"Dès l’étape {a} · {len(section.steps)} étapes"
                self.c.linkRect(
                    "",
                    f"step{a}",
                    (x, H - y - 201, x + 257, H - y),
                    relative=0,
                    thickness=0,
                )
                repeat = (
                    f" · ×{section.repeat} ({section.occurrence}/{section.repeat})"
                    if section.repeat > 1
                    else ""
                )
                self.text(
                    x + 12,
                    y + 185,
                    f"{period} · {len(section.ids)} p.{repeat}",
                    10,
                    SEA,
                    True,
                    231,
                )
            self.c.showPage()

    def step(self, i, step, shot):
        if i == 1:
            self.mark("Montage", "steps")
        self.mark(f"Étape {i} · {step.label[:50]}", f"step{i}", 1)
        self.header(
            f"MONTAGE   /   {i:02} SUR {self.n:02}", f"Sachet {self.book.bag(i):02}"
        )
        self.rect(35, 82, 66, 55, SEA)
        self.text(44, 119, f"{i:02}", 21 if i > 99 else 26, WHITE, True)
        size = 13 if pdfmetrics.stringWidth(step.label, "AstraBold", 13) < 1180 else 10
        self.paragraph(115, 98, step.label, 443, size, 4, True)
        context = "  ·  ".join(s.name for s in self.book.headings(i))
        self.text(35, 165, context or "Vue d’ensemble", 11, MUTED, True, 328)
        self.text(378, 165, self.book.repetition(i), 10, SEA, True, 182)
        self.rect(35, 178, 525, 334, "#F3F3F3")
        self.image(self.folder / f"etape-{i:02}.png", 45, 182, 505, 326)
        self.text(35, 537, "Détail  /  " + shot.angle, 12, INK, True)
        self.text(316, 537, f"À ajouter  ·  {len(step.parts)}", 12, INK, True)
        self.rect(35, 548, 267, 176, "#F3F3F3")
        self.image(self.folder / f"ajouts-{i:02}.png", 36, 548, 265, 176)
        self.text(35, 745, "Ajouts visibles en rose.", 10, MUTED)
        if shot.hidden:
            self.text(
                35,
                762,
                f"{shot.hidden} pièce(s) masquée(s) sur le détail.",
                10,
                "#953C1B",
                True,
            )
        elif shot.arrows:
            self.text(35, 762, "Les flèches indiquent les emplacements.", 10, MUTED)
        pairs = list(step.usage().items())
        for k, (key, n) in enumerate(pairs[:3]):
            self.card(316, 548 + k * 74, 244, key, n)
        if len(pairs) > 3:
            self.text(317, 783, "Suite des pièces à la page suivante", 9, SEA, True)
        self.c.showPage()
        for rest in pages(pairs[3:], 16):
            self.header("PIÈCES À AJOUTER", f"Étape {i:02} · suite")
            self.text(35, 109, "Pièces supplémentaires de cette étape", 18, INK, True)
            for k, (key, n) in enumerate(rest):
                self.card(35 + k % 2 * 267, 139 + k // 2 * 79, 257, key, n)
            self.c.showPage()


def write_pdf(book, folder, progress):
    # ReportLab partage son registre de polices entre les fils d'exécution.
    with LOCK:
        for name, file in [("AstraRegular", "Vera.ttf"), ("AstraBold", "VeraBd.ttf")]:
            if name not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(
                    TTFont(name, str(Path(reportlab.__file__).parent / "fonts" / file))
                )
        printer = Printer(book, folder)
        printer.cover()
        printer.inventory()
        printer.sections()
        for i, (step, shot) in enumerate(
            zip(book.plan.steps, book.shots, strict=True), 1
        ):
            progress(f"Notice PDF · étape {i} sur {printer.n}")
            printer.step(i, step, shot)
        printer.c.save()
