"""Recette sans réseau de la distribution, des migrations et de l'assistance."""

import hashlib
import json
import os
import sqlite3
import tempfile
import unittest
from collections import Counter
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import httpx
from PySide6.QtWidgets import QApplication

from astra import __version__, collection, locations, storage
from astra import maintenance as m
from astra.gui import Window
from astra.profiles import atomic
from astra.support import Support


def ignore(_):
    pass


def schema(path):
    with closing(sqlite3.connect(path)) as db:
        return db.execute("PRAGMA user_version").fetchone()[0]


class Distribution(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "Profil Astra"
        self.root.mkdir()
        self.source = Path(tmp.name) / "Ancienne édition"
        self.source.mkdir()
        self.db = self.root / storage.COLLECTION
        self.config = self.root / storage.CONFIG
        self.item = collection.SetEntry("Ma maison", Counter({("3001", 4): 5}))

    def test_locations(self):
        self.assertEqual(locations.data_dir(False, {}), locations.RESOURCES)
        self.assertEqual(
            locations.data_dir(True, {"LOCALAPPDATA": str(self.root)}),
            self.root / "Astra",
        )
        with self.assertRaises(ValueError):
            locations.data_dir(True, {"LOCALAPPDATA": "relatif"})
        path = self.source
        (path / "ldraw/parts").mkdir(parents=True)
        (path / "data").mkdir()
        for filename in (
            "Studio.exe",
            "data/StudioColorDefinition.txt",
            "data/StudioPartDefinition2.txt",
        ):
            (path / filename).touch()
        self.assertEqual(
            locations.detect_studio({}, self.root, [self.root, path]), path
        )
        (self.root / "studio.local.txt").write_text(str(path), encoding="utf-8")
        self.assertEqual(locations.detect_studio({}, self.root, []), path)
        self.assertEqual(
            locations.detect_studio({"STUDIO_DIR": str(self.root)}, self.root, []),
            self.root,
        )
        (path / "Studio.exe").unlink()
        self.assertEqual(locations.detect_studio({}, self.root, []), locations.DEFAULT)

    def test_upgrade(self):
        storage.initialize(self.root)
        marker = self.root / "version.local.json"
        atomic(marker, {"version": "2.4.0"})
        exports = self.root / "sorties"
        exports.mkdir()
        (exports / "maison.io").write_bytes(b"model")
        value = self.config.read_bytes()
        collection.persist(self.db, 0, [self.item])
        storage.initialize(self.root)
        storage.initialize(self.root)
        self.assertEqual(self.config.read_bytes(), value)
        self.assertEqual(json.loads(marker.read_text())["version"], __version__)
        (snapshot,) = (self.root / "sauvegardes").iterdir()
        self.assertEqual(
            collection.load(snapshot / storage.COLLECTION), (1, [self.item])
        )
        self.assertEqual((exports / "maison.io").read_bytes(), b"model")
        atomic(marker, {"version": "999.0.0"})
        with self.assertRaises(ValueError):
            storage.initialize(self.root)

    def old_db(self, path):
        collection.persist(path, 0, [self.item])
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("DROP INDEX pieces_reference")
            db.execute("PRAGMA user_version=1")

    def test_migration_with_wal(self):
        self.old_db(self.db)
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("UPDATE state SET revision=7")
            db.commit()
            self.assertEqual(collection.load(self.db), (7, [self.item]))
        (backup,) = (self.root / "sauvegardes").glob("*.sqlite3")
        self.assertEqual(schema(backup), 1)
        self.assertEqual(schema(self.db), 2)
        with closing(sqlite3.connect(backup)) as db:
            self.assertEqual(db.execute("SELECT revision FROM state").fetchone(), (7,))

    def test_migration_failure_keeps_old_schema(self):
        self.old_db(self.db)
        with (
            patch("astra.collection.backup_db", side_effect=OSError),
            self.assertRaises(OSError),
        ):
            collection.load(self.db)
        self.assertEqual(schema(self.db), 1)
        self.assertFalse((self.root / "version.local.json").exists())
        self.assertEqual(collection.load(self.db), (1, [self.item]))

    def test_import_and_secrets(self):
        storage.initialize(self.root)
        old = self.source / storage.COLLECTION
        self.old_db(old)
        config = self.source / storage.CONFIG
        atomic(
            config,
            {
                "provider": "openrouter",
                "modele": "exemple",
                "cle_api": "sentinelle",
                "base_url": "https://openrouter.ai/api/v1",
            },
        )
        with patch("astra.profiles.vault") as vault:
            self.assertEqual(storage.import_previous(self.source, self.root, ignore), 2)
            vault.assert_called_once()
            self.assertEqual(vault.call_args.args[1], "sentinelle")
        self.assertIn("sentinelle", config.read_text())
        self.assertEqual(schema(old), 1)
        self.assertEqual(collection.load(self.db), (1, [self.item]))
        self.assertIn("credential", json.loads(self.config.read_text()))
        storage.backup(self.root)
        for file in self.root.rglob("*.json"):
            self.assertNotIn("sentinelle", file.read_text(encoding="utf-8"))
        with self.assertRaisesRegex(ValueError, "existe déjà"):
            storage.import_previous(self.source, self.root, ignore)

    def test_refuse_damaged_and_interrupted_import(self):
        storage.initialize(self.root)
        first = self.config.read_bytes()
        atomic(
            self.source / storage.CONFIG,
            {"model": "exemple", "base_url": "http://localhost:1234/v1"},
        )
        prefs = self.source / "journal.local.json"
        atomic(prefs, {})
        with self.assertRaises(ValueError):
            storage.import_previous(self.source, self.root, ignore)
        self.assertEqual(self.config.read_bytes(), first)
        atomic(prefs, [])
        original = Path.replace

        def fail_second(file, target):
            if target == self.root / prefs.name:
                raise OSError("disque indisponible")
            return original(file, target)

        with patch.object(Path, "replace", fail_second), self.assertRaises(OSError):
            storage.import_previous(self.source, self.root, ignore)
        self.assertEqual(self.config.read_bytes(), first)
        self.assertFalse((self.root / prefs.name).exists())

    def test_diagnostic(self):
        collection.persist(self.db, 0, [self.item])
        m.record(self.root, "connexion", "erreur")
        row = m.events(self.root)[0]
        atomic(
            self.root / m.LOG,
            [dict(row, message="secret")] * 201
            + [
                dict(row, etat="secret"),
                dict(row, date="secret"),
                dict(row, operation=[]),
            ],
        )
        report = m.diagnostic(self.root)
        self.assertEqual(report["schema_collection"], 2)
        self.assertEqual(report["evenements"], [row] * 197)
        for token in ("Ma maison", "secret", str(self.root), os.environ["STUDIO_DIR"]):
            self.assertNotIn(token, str(report))
        with self.assertRaises(ValueError):
            m.record(self.root, "secret", "erreur")

    def test_support(self):
        app = QApplication.instance() or QApplication([])
        with patch("astra.gui.ROOT", self.root), patch("httpx.get") as request:
            w = Window(self.root / "sorties")
            self.addCleanup(w.close)
            dlg = Support(w, self.root)
            dlg.show()
            app.processEvents()
            request.assert_not_called()
            self.assertFalse(dlg.get.isVisible())
            self.assertGreaterEqual(dlg.check.height(), dlg.check.sizeHint().height())
            report = self.root / "export.json"
            with patch(
                "astra.support.QFileDialog.getSaveFileName",
                return_value=(str(report), ""),
            ):
                dlg.export()
            self.assertEqual(json.loads(report.read_bytes())["astra"], __version__)
            dlg.close()


class Updates(unittest.TestCase):
    def setUp(self):
        self.data = b"MZexemple"
        self.release = m.Update(
            "30.0.1", len(self.data), "sha256:" + hashlib.sha256(self.data).hexdigest()
        )
        self.asset = {
            "name": self.release.filename,
            "browser_download_url": self.release.url,
            "size": self.release.size,
            "digest": self.release.digest,
        }
        self.meta = {"tag_name": "v30.0.1", "assets": [self.asset]}

    def test_only_stable_official(self):
        self.assertEqual(m.parse_release(self.meta), self.release)
        for change in (
            {"prerelease": True},
            {"draft": True},
            {"tag_name": "v" + __version__},
        ):
            self.assertIsNone(m.parse_release(self.meta | change))
        for change in (
            {"size": -1},
            {"size": 2**31},
            {"digest": None},
            {"browser_download_url": "https://example.org/program.exe"},
        ):
            with self.assertRaises(ValueError):
                m.parse_release(dict(self.meta, assets=[self.asset | change]))
        with self.assertRaises(ValueError):
            m.parse_release(dict(self.meta, tag_name="v../../1"))

    def test_stream_and_rejection(self):
        def receive(root, reply):
            client = httpx.Client(transport=httpx.MockTransport(lambda request: reply))
            with patch("httpx.Client", return_value=client):
                return m.download(self.release, root, ignore)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = receive(root, httpx.Response(200, content=self.data))
            self.assertEqual(target.read_bytes(), self.data)
            target.write_bytes(b"ancien")
            for reply in [
                httpx.Response(200, content=s)
                for s in (b"C" * len(self.data), b"X", self.data + b"X")
            ] + [
                httpx.Response(
                    302, headers={"Location": "https://github.com.invalid/"}
                ),
                httpx.Response(500),
            ]:
                with self.assertRaises(ValueError):
                    receive(root, reply)
                self.assertEqual(target.read_bytes(), b"ancien")
                self.assertEqual(list(target.parent.iterdir()), [target])
