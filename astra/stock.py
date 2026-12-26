"""Inventaires canoniques LDraw. Les clés incluent toujours la couleur."""

import csv
import re
from collections import Counter
from collections.abc import Callable
from io import StringIO
from pathlib import Path

from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException

Key = tuple[str, int]
Stock = Counter[Key]


def key(part: str, color: str | int) -> Key:
    ref = part.strip().lower().removesuffix(".dat")
    if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{0,63}", ref) or ".." in ref:
        raise ValueError(f"Référence incorrecte « {ref[:64]} ».")
    c = str(color).strip()
    if not re.fullmatch(r"[0-9]{1,6}", c) or int(c) in (16, 24):
        raise ValueError(
            "Indiquez un code couleur LDraw numérique fixe (hors 16 et 24)."
        )
    return ref, int(c)


def quantity_value(quantity: str | int, current: int = 0) -> int:
    q = str(quantity).strip()
    if not re.fullmatch(r"[0-9]{1,6}", q) or int(q) < 1 or current + int(q) > 999999:
        raise ValueError("Quantité cumulée attendue entre 1 et 999 999.")
    return int(q)


def add(stock: Stock, pair: Key, quantity: str | int):
    stock[pair] += quantity_value(quantity, stock[pair])


def _read(path: Path) -> str:
    if path.stat().st_size > 2_000_000:
        raise ValueError("Fichier trop volumineux (2 Mo maximum).")
    return path.read_text(encoding="utf-8-sig")


def xml_items(path: Path):
    data = _read(path)
    try:
        root = ElementTree.fromstring(data, forbid_dtd=True)
    except (ElementTree.ParseError, DefusedXmlException) as exc:
        raise ValueError(
            "XML incorrect ou contenant une déclaration interdite."
        ) from exc
    if root.tag != "INVENTORY":
        raise ValueError("Utilisez un XML BrickLink INVENTORY.")
    if not len(root):
        raise ValueError("Set vide. Ajoutez au moins une pièce.")
    return root


def xml_fields(item):
    if item.tag != "ITEM" or item.findtext("ITEMTYPE", "P").strip() != "P":
        raise ValueError("Élément hors format pièce BrickLink.")
    return (
        item.findtext("ITEMID", "").strip(),
        item.findtext("COLOR", "").strip(),
        item.findtext("MINQTY", item.findtext("QTY", "")).strip(),
    )


def read_stock(path: Path, bricklink: Callable[[str, str], Key] | None = None) -> Stock:
    stock = Counter()
    if path.suffix.lower() == ".xml":
        for item in xml_items(path):
            ref, color, qty = xml_fields(item)
            if not bricklink:
                raise ValueError("Conversion BrickLink requise.")
            add(stock, bricklink(ref, color), qty)
    else:
        data = _read(path)
        sep = ";" if ";" in data.partition("\n")[0] else ","
        rows = csv.reader(StringIO(data), delimiter=sep, strict=True)
        headers = [s.strip().lower() for s in next(rows, [])]

        def column(*names):
            indexes = [i for i, h in enumerate(headers) if h in names]
            if len(indexes) != 1:
                raise ValueError(
                    "En-têtes CSV attendus : piece,couleur,quantite (codes LDraw)."
                )
            return indexes[0]

        columns = [
            column("piece", "pièce", "part", "part_num"),
            column("couleur", "color", "colour"),
            column("quantite", "quantité", "quantity", "qty"),
        ]
        for row in rows:
            if not row:
                continue
            try:
                if len(row) != len(headers):
                    raise ValueError("Nombre de colonnes incorrect.")
                p, c, q = [row[i] for i in columns]
                add(stock, key(p, c), q)
            except ValueError as exc:
                raise ValueError(f"Ligne {rows.line_num} — {exc}") from exc
    if not stock:
        raise ValueError("Set vide. Ajoutez au moins une pièce.")
    return stock


def write_stock(path: Path, stock: Stock):
    with path.open("w", encoding="utf-8-sig", newline="") as out:
        writer = csv.writer(out, delimiter=";")
        writer.writerow(["piece", "couleur", "quantite"])
        writer.writerows((p, c, q) for (p, c), q in sorted(stock.items()) if q)


def check_stock(stock: Stock, used: Stock) -> Stock:
    deficits = used - stock
    if deficits:
        raise ValueError(
            "Stock insuffisant. Il manque "
            + " · ".join(
                f"{n} × {p} (couleur {c})" for (p, c), n in list(deficits.items())[:10]
            )
        )
    return stock - used
