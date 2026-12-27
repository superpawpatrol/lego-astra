"""Collection personnelle. Un exemplaire par inventaire, multiplié à la sélection."""

import sqlite3
from collections import Counter
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from uuid import uuid4

from .stock import Stock, add, key
from .storage import backup_db


@dataclass
class SetEntry:
    name: str
    stock: Stock
    copies: int = 1
    selected: bool = True
    number: str = ""
    uid: str = field(default_factory=lambda: uuid4().hex)

    def validate(self):
        if (
            not isinstance(self.name, str)
            or not self.name.strip()
            or len(self.name) > 100
        ):
            raise ValueError("Donnez au set un nom de 1 à 100 caractères.")
        if (
            not self.stock
            or type(self.copies) is not int
            or not 1 <= self.copies <= 999
        ):
            raise ValueError("Set vide ou nombre d’exemplaires incorrect.")
        for pair, n in self.stock.items():
            if key(*pair) != pair or type(n) is not int or not 1 <= n <= 999999:
                raise ValueError("Référence ou quantité incorrecte dans la collection.")


def combine(entries: list[SetEntry]) -> Stock:
    stock = Counter()
    for entry in entries:
        if entry.selected:
            entry.validate()
            for pair, n in entry.stock.items():
                add(stock, pair, n * entry.copies)
    return stock


@contextmanager
def database(path: Path):
    with closing(sqlite3.connect(path, timeout=3)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN IMMEDIATE")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version == 0:
            db.execute("CREATE TABLE state(revision INTEGER NOT NULL)")
            db.execute("INSERT INTO state VALUES(0)")
            db.execute("""CREATE TABLE sets(
                uid TEXT PRIMARY KEY NOT NULL, name TEXT NOT NULL, number TEXT NOT NULL,
                copies INTEGER NOT NULL CHECK(copies BETWEEN 1 AND 999),
                selected INTEGER NOT NULL CHECK(selected IN (0,1)))""")
            db.execute("""CREATE TABLE pieces(
                uid TEXT REFERENCES sets(uid) ON DELETE CASCADE NOT NULL,
                part TEXT NOT NULL,color INTEGER NOT NULL, qty INTEGER NOT NULL CHECK(qty BETWEEN 1 AND 999999),
                PRIMARY KEY(uid,part,color))""")
            db.execute("PRAGMA user_version=1")
        elif version == 1:
            # La réservation empêche une écriture concurrente pendant la copie.
            backup_db(path)
        if version in (0, 1):
            db.execute("CREATE INDEX pieces_reference ON pieces(part,color)")
            db.execute("PRAGMA user_version=2")
        elif version != 2:
            raise ValueError(
                "Cette collection requiert une version plus récente d’Astra."
            )
        yield db


def load(path):
    with database(path) as db:
        state = db.execute("SELECT revision FROM state").fetchone()
        if not state or type(state[0]) is not int:
            raise ValueError(
                "État de collection illisible. Restaurez votre sauvegarde."
            )
        revision = state[0]
        entries = {
            uid: SetEntry(name, Counter(), copies, bool(active), number, uid)
            for uid, name, number, copies, active in db.execute(
                "SELECT uid,name,number,copies,selected FROM sets ORDER BY rowid"
            )
        }
        for uid, part, color, n in db.execute("SELECT uid,part,color,qty FROM pieces"):
            if uid not in entries or not isinstance(part, str):
                raise ValueError("Stock de la collection incohérent.")
            entries[uid].stock[part, color] = n
        for e in entries.values():
            e.validate()
        return revision, list(entries.values())


def persist(path, revision, entries):
    """Sauvegarder toutes les modifications du dialogue dans une transaction."""
    for e in entries:
        e.validate()
    combine(entries)
    with database(path) as db:
        changed = db.execute(
            "UPDATE state SET revision=revision+1 WHERE revision=?", (revision,)
        )
        if changed.rowcount != 1:
            raise ValueError(
                "Collection modifiée dans une autre fenêtre. Rouvrez-la avant de continuer."
            )
        db.execute("DELETE FROM sets")
        for e in entries:
            db.execute(
                "INSERT INTO sets VALUES(?,?,?,?,?)",
                (e.uid, e.name.strip(), e.number, e.copies, int(e.selected)),
            )
            db.executemany(
                "INSERT INTO pieces VALUES(?,?,?,?)",
                ((e.uid, p, c, n) for (p, c), n in e.stock.items()),
            )
