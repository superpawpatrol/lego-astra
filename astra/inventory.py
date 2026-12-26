"""Préparer l'import BrickLink sans modifier le set en cours."""

import csv
import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory

from .stock import Key, Stock, add, quantity_value, xml_fields, xml_items
from .studio import api, options


@dataclass
class Entry:
    ref: str
    color: str
    qty: str
    choices: dict[Key, str] = field(default_factory=dict)
    selected: Key | None = None
    status: str = ""
    manual: bool = False

    @property
    def needs_choice(self):
        return (
            self.manual
            or len(self.choices) > 1
            or (self.ref.startswith("RB ") and bool(self.choices))
        )

    @property
    def token(self):
        return f"{self.ref.lower()}/{self.color}"


def analyse(path: Path, saved: dict[str, str]):
    items = xml_items(path)
    api()  # Studio absent est une erreur globale.
    rows = []
    for item in items:
        row = Entry(
            *(item.findtext(tag, "").strip() for tag in ("ITEMID", "COLOR", "MINQTY"))
        )
        if item.find("MINQTY") is None:
            row.qty = item.findtext("QTY", "").strip()
        rows.append(row)
        try:
            row.ref, row.color, row.qty = xml_fields(item)
        except ValueError as exc:
            row.status = str(exc)
            continue
        resolve(row, saved)
    return rows


def resolve(row, saved):
    try:
        quantity_value(row.qty)
        row.choices = options(row.ref, row.color)
    except ValueError as exc:
        row.status = str(exc)
        return
    select_choice(row, saved)


def select_choice(row, saved):
    if len(row.choices) == 1:
        row.selected = next(iter(row.choices))
        row.status = "Reconnue"
    else:
        row.selected = next(
            (k for k in row.choices if k[0] == saved.get(row.token)), None
        )
        row.status = "Mémorisée" if row.selected else "Variante à choisir"


def collect(rows: list[Entry]) -> Stock:
    stock = Counter()
    for row in rows:
        if row.selected in row.choices:
            add(stock, row.selected, row.qty)
    return stock


def preferences(path):
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not all(isinstance(v, str) for v in data.values()):
        raise ValueError("Correspondances locales illisibles.")
    return data


def remember(path, rows):
    saved = preferences(path)
    for row in rows:
        if row.needs_choice and not row.manual:
            if row.selected:
                saved[row.token] = row.selected[0]
            else:
                saved.pop(row.token, None)
    with TemporaryDirectory(dir=path.parent) as tmp:
        target = Path(tmp) / path.name
        target.write_text(json.dumps(saved, indent=2, sort_keys=True), encoding="utf-8")
        target.replace(path)


def report(path, rows):
    def safe(value):
        return (
            "'" + value
            if value.startswith(("=", "+", "-", "@", "\t", "\r", "\n"))
            else value
        )

    with TemporaryDirectory(dir=path.parent) as tmp:
        target = Path(tmp) / path.name
        with target.open("w", encoding="utf-8-sig", newline="") as out:
            writer = csv.writer(out, delimiter=";")
            writer.writerow(
                [
                    "Ligne",
                    "BrickLink",
                    "Couleur BL",
                    "Quantité",
                    "LDraw",
                    "Couleur LDraw",
                    "État",
                    "Possibilités",
                ]
            )
            for i, row in enumerate(rows, 1):
                writer.writerow(
                    [
                        i,
                        safe(row.ref),
                        safe(row.color),
                        safe(row.qty),
                        *(row.selected or ("", "")),
                        row.status,
                        ", ".join(p for p, c in row.choices),
                    ]
                )
        target.replace(path)
