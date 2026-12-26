"""Catalogue Rebrickable local, jointure par identifiant d’élément LEGO."""

import csv
import gzip
import json
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

from .inventory import Entry, resolve, select_choice
from .stock import quantity_value
from .studio import api, options

FILES = ("inventories", "inventory_parts", "elements")
BASE = "https://cdn.rebrickable.com/media/downloads/"


def normalize(text):
    number = text.strip()
    if not re.fullmatch(r"[0-9]{1,10}(-[0-9]{1,3})?", number):
        raise ValueError("Saisissez un numéro de set, par exemple 10696 ou 10696-1.")
    return number if "-" in number else number + "-1"


def download(path, progress):
    """Les trois fichiers forment un seul cache remplacé après validation."""
    with TemporaryDirectory(dir=path.parent) as temp:
        folder = Path(temp)
        for i, name in enumerate(FILES, 1):
            progress(f"Téléchargement du catalogue Rebrickable · {i}/3")
            filename = name + ".csv.gz"
            with httpx.stream(
                "GET", BASE + filename, timeout=60, follow_redirects=False
            ) as response:
                response.raise_for_status()
                with (folder / filename).open("wb") as target:
                    for chunk in response.iter_bytes(65536):
                        if target.tell() + len(chunk) > 64_000_000:
                            raise ValueError("Fichier du catalogue trop volumineux.")
                        target.write(chunk)
        progress("Indexation des inventaires sur ce PC…")
        new = folder / "catalog.db"
        build_index(folder, new)
        new.replace(path)


def rows(folder, name, columns):
    with gzip.open(
        folder / (name + ".csv.gz"), "rt", encoding="utf-8-sig", newline=""
    ) as stream:
        reader = csv.reader(stream, strict=True)
        header = next(reader, [])
        indexes = [header.index(c) for c in columns]
        count = 0
        for line in reader:
            if len(line) != len(header):
                raise ValueError("Ligne de catalogue incomplète.")
            count += 1
            if count > 4_000_000 or stream.buffer.tell() > 400_000_000:
                raise ValueError("Catalogue trop volumineux.")
            yield tuple(line[i] for i in indexes)
        if not count:
            raise ValueError("Catalogue vide.")


def build_index(folder, path):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(
            "CREATE TABLE inventory(id INTEGER PRIMARY KEY, version INTEGER, number TEXT)"
        )
        db.execute(
            "CREATE TABLE items(inventory INTEGER,part TEXT,color TEXT,qty INTEGER,spare TEXT)"
        )
        db.execute("CREATE TABLE elements(id TEXT,part TEXT,color TEXT)")
        db.executemany(
            "INSERT INTO inventory VALUES(?,?,?)",
            rows(folder, "inventories", ("id", "version", "set_num")),
        )
        db.executemany(
            "INSERT INTO items VALUES(?,?,?,?,?)",
            rows(
                folder,
                "inventory_parts",
                ("inventory_id", "part_num", "color_id", "quantity", "is_spare"),
            ),
        )
        db.executemany(
            "INSERT INTO elements VALUES(?,?,?)",
            rows(folder, "elements", ("element_id", "part_num", "color_id")),
        )
        db.execute("CREATE INDEX item_idx ON items(inventory)")
        db.execute("CREATE INDEX element_idx ON elements(part,color)")
        db.execute("CREATE INDEX inventory_idx ON inventory(number)")


@lru_cache(maxsize=1)
def element_map():
    path = api().DATA_DIR / "elementInfoList.json"
    result = defaultdict(set)
    for row in json.loads(path.read_text(encoding="utf-8-sig")):
        result[str(row["elementId"])].add(
            (str(row["blItemNo"]), str(row["blColorCode"]))
        )
    return result


def lookup(path: Path, number, spares, saved):
    number = normalize(number)
    if not path.is_file():
        raise ValueError("Téléchargez d’abord le catalogue Rebrickable.")
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        info = db.execute(
            "SELECT id,version FROM inventory WHERE number=? ORDER BY version DESC LIMIT 1",
            (number,),
        ).fetchone()
        if not info:
            raise ValueError(
                f"Set {number} absent du catalogue. Vérifiez le numéro ou actualisez les données."
            )
        mapping = element_map()
        result = []
        for part, color, qty, spare in db.execute(
            "SELECT part,color,qty,spare FROM items WHERE inventory=?", (info[0],)
        ):
            if spare.lower() not in ("true", "false"):
                raise ValueError("Indicateur de pièce supplémentaire inconnu.")
            if not spares and spare.lower() == "true":
                continue
            qty = str(quantity_value(qty))
            matches = set()
            for (ident,) in db.execute(
                "SELECT id FROM elements WHERE part=? AND color=?", (part, color)
            ):
                matches.update(mapping.get(ident, ()))
            if len(matches) == 1:
                ref, code = next(iter(matches))
                row = Entry(ref, code, qty)
                resolve(row, saved)
            elif matches and len({c for _, c in matches}) == 1:
                row = Entry("RB " + part, next(iter(matches))[1], qty)
                for ref, code in sorted(matches):
                    try:
                        row.choices.update(options(ref, code))
                    except ValueError:
                        continue
                if len(row.choices) > 1:
                    select_choice(row, saved)
                elif row.choices:
                    row.selected = (
                        next(iter(row.choices))
                        if saved.get(row.token) == next(iter(row.choices))[0]
                        else None
                    )
                    row.status = "Mémorisée" if row.selected else "Variante à confirmer"
                else:
                    row.status = "Aucune variante disponible."
            else:
                row = Entry(
                    "RB " + part,
                    "RB " + color,
                    qty,
                    status="Élément sans correspondance unique dans Studio.",
                )
            result.append(row)
        if not result:
            raise ValueError(
                "Ce set ne contient aucune pièce individuelle dans le catalogue."
            )
        return result, info[1]
