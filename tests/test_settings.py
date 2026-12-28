"""Recette des profils, diagnostics et mesures sans appel à un service externe."""

import hashlib
import json
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

import httpx
from httpx import Client
from PySide6.QtWidgets import QApplication, QLineEdit

from astra.gui import Window
from astra.profiles import PROVIDERS, read_profiles, save_profiles
from astra.providers import Config, ProviderError, complete, discover
from astra.settings import Journal, Settings
from astra.usage import history, mark_correction, record, session, summary


class SettingsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "config.json"
        self.path.write_text(
            json.dumps(
                {
                    "provider": "openrouter",
                    "base_url": PROVIDERS["openrouter"][1],
                    "modele": "m:free",
                    "cle_api": "fictive",
                }
            )
        )
        self.main = Window()
        self.addCleanup(self.main.close)
        self.enterContext(patch("astra.gui.ROOT", self.root))

    def test_select_and_cancel(self):
        d = Settings(self.main, self.path)
        self.assertEqual(d.key.echoMode(), QLineEdit.EchoMode.Password)
        d.new()
        self.assertFalse(d.key.text())
        d.provider.setCurrentIndex(d.provider.findData("ollama"))
        d.model.setEditText("local")
        d.profiles.setCurrentRow(0)
        self.assertEqual(d.key.text(), "fictive")
        d.provider.setCurrentIndex(d.provider.findData("anthropic"))
        self.assertFalse(d.key.text())
        d.reject()
        self.assertEqual(Config.load(self.path).provider, "openrouter")

    def test_profiles_and_vault(self):
        d = Settings(self.main, self.path)
        d.new()
        d.name.setText("Maison")
        d.provider.setCurrentIndex(d.provider.findData("llamacpp"))
        d.model.setEditText("local")
        d.batches.setValue(20)
        d.tokens.setValue(8192)
        with patch("astra.profiles.vault") as store:
            d.commit()
            self.assertEqual(store.call_args.args[1], "fictive")
        self.assertNotIn("fictive", self.path.read_text())
        self.assertEqual(Config.load(self.path).max_batches, 20)
        d = Settings(self.main, self.path)
        self.assertEqual(d.name.text(), "Maison")
        d.profiles.setCurrentRow(1)
        with patch("astra.providers.vault", return_value="fictive"):
            d.commit()
            self.assertEqual(
                Config.load(self.path).api_key.get_secret_value(), "fictive"
            )
        self.assertEqual(read_profiles(self.path)[0], "Principal")

    def test_existing_principal_after_upgrade(self):
        """Une référence 3.0.0 doit fonctionner pour le test puis la génération."""
        from astra.assistant import design
        from astra.providers import probe
        from astra.stock import Stock
        from astra.storage import initialize

        ref = "1" * 32
        secret = "sentinelle-ancienne"
        profile = {
            "profile": "Principal",
            "provider": "openrouter",
            "base_url": "https://openrouter.ai/api/v1",
            "model": "test:free",
            "credential": ref,
            "profiles": {},
            "caveman": False,
        }
        self.path.write_text(json.dumps(profile), encoding="utf-8")
        original = self.path.read_bytes()
        (self.root / "version.local.json").write_text(
            '{"version":"3.0.0"}', encoding="utf-8"
        )
        expected = (
            "Astra/"
            + ref
            + "/"
            + hashlib.sha256(b"openrouter|https://openrouter.ai/api/v1").hexdigest()
        )
        windows = Mock(CRED_TYPE_GENERIC=1)
        windows.CredRead.return_value = {"CredentialBlob": secret.encode("utf-16-le")}
        calls = []

        def send(req):
            self.assertEqual(
                str(req.url), "https://openrouter.ai/api/v1/chat/completions"
            )
            self.assertEqual(req.headers["Authorization"], "Bearer " + secret)
            calls.append(json.loads(req.content)["model"])
            content = (
                "OK" if len(calls) == 1 else '{"message":"Réponse test","steps":[]}'
            )
            return httpx.Response(
                200, json={"choices": [{"message": {"content": content}}]}
            )

        transport = httpx.MockTransport(send)
        with (
            patch.dict(sys.modules, {"win32cred": windows}),
            patch(
                "astra.providers.httpx.Client",
                side_effect=lambda **kwargs: Client(transport=transport),
            ),
            patch(
                "astra.assistant.catalogue",
                return_value=([{"part": "3001", "color": 4, "qty": 2}], []),
            ),
            patch.dict(os.environ, {"OPENROUTER_API_KEY": "ne-pas-utiliser"}),
        ):
            initialize(self.root)
            self.assertEqual(probe(Config.load(self.path)), "test:free")
            result = design(
                "Que construire ?",
                Stock({("3001", 4): 2}),
                [],
                False,
                self.root,
                config=self.path,
            )
        self.assertEqual(result.plan.message, "Réponse test")
        self.assertEqual(calls, ["test:free", "test:free"])
        self.assertEqual(windows.CredRead.call_args_list, [call(expected, 1, 0)] * 2)
        windows.CredWrite.assert_not_called()
        windows.CredDelete.assert_not_called()
        self.assertEqual(self.path.read_bytes(), original)

    def test_missing_native_dependency_keeps_old_key(self):
        previous = "2" * 32
        active, profiles = read_profiles(self.path)
        data = profiles[active]
        secret = data.pop("api_key")
        data["credential"] = previous
        self.path.write_text(json.dumps(data), encoding="utf-8")
        original = self.path.read_bytes()
        windows = Mock(CRED_TYPE_GENERIC=1)
        windows.CredRead.side_effect = ModuleNotFoundError(secret, name="win32timezone")
        with patch.dict(
            sys.modules,
            {"win32cred": windows, "pywintypes": SimpleNamespace(error=OSError)},
        ):
            with self.assertRaisesRegex(ValueError, "win32timezone") as err:
                Config.load(self.path)
            self.assertNotIn(secret, str(err.exception))
            self.assertNotIn(previous, str(err.exception))
            windows.CredDelete.assert_not_called()
            data["api_key"] = secret
            with self.assertRaisesRegex(ValueError, "win32timezone"):
                save_profiles(self.path, active, profiles)
            new_target = windows.CredWrite.call_args.args[0]["TargetName"]
            self.assertNotIn(previous, new_target)
            windows.CredDelete.assert_called_once_with(new_target, 1, 0)
        self.assertEqual(self.path.read_bytes(), original)

    @unittest.skipUnless(os.name == "nt", "Coffre natif Windows")
    def test_windows_credential(self):
        import win32cred

        active, profiles = read_profiles(self.path)
        save_profiles(self.path, active, profiles)
        ref = json.loads(self.path.read_text())["credential"]
        try:
            self.assertEqual(
                Config.load(self.path).api_key.get_secret_value(), "fictive"
            )
            # Nouveau processus, sans valeur en mémoire ni requête réseau.
            subprocess.run(
                [
                    sys.executable,
                    "-c",
                    "import sys; from pathlib import Path; from astra.providers import Config; "
                    "cfg = Config.load(Path(sys.argv[1])); "
                    "sys.exit(0 if cfg.api_key.get_secret_value() == 'fictive' else 1)",
                    str(self.path),
                ],
                check=True,
                timeout=30,
                cwd=Path(__file__).resolve().parents[1],
            )
        finally:
            if not ref.startswith("dpapi:"):
                for entry in win32cred.CredEnumerate(f"Astra/{ref}/*", 0):
                    win32cred.CredDelete(entry["TargetName"], 1, 0)
        print(
            "Protection Windows utilisée",
            "DPAPI (1312)" if ref.startswith("dpapi:") else "Gestionnaire",
        )
        self.assertNotIn("fictive", self.path.read_text())

    @unittest.skipUnless(os.name == "nt", "DPAPI Windows")
    def test_windows_without_vault(self):
        import pywintypes
        import win32cred

        active, profiles = read_profiles(self.path)
        with patch.object(
            win32cred,
            "CredWrite",
            side_effect=pywintypes.error(1312, "CredWrite", "no session"),
        ):
            save_profiles(self.path, active, profiles)
        self.assertIn("dpapi:", self.path.read_text())
        self.assertNotIn("fictive", self.path.read_text())
        self.assertEqual(Config.load(self.path).api_key.get_secret_value(), "fictive")

    def test_preserve_file(self):
        original = self.path.read_bytes()
        d = Settings(self.main, self.path)
        with patch("astra.profiles.vault", side_effect=ValueError("Indisponible")):
            d.commit()
        self.assertEqual(self.path.read_bytes(), original)
        self.path.write_text("{}")
        d.commit()
        self.assertEqual(self.path.read_text(), "{}")

    def mock(self, handler):
        self.enterContext(
            patch(
                "astra.providers.httpx.Client",
                return_value=Client(transport=httpx.MockTransport(handler)),
            )
        )

    def test_discovery_gui(self):
        def handler(req):
            self.assertEqual(str(req.url), "https://openrouter.ai/api/v1/models")
            self.assertNotIn("Authorization", req.headers)
            return httpx.Response(
                200,
                json={
                    "data": [
                        {"id": "paid"},
                        {"id": "m:free", "context_length": 4096},
                        {"id": "zero", "pricing": {"prompt": "0", "completion": "0"}},
                    ]
                },
            )

        self.mock(handler)
        d = Settings(self.main, self.path)
        d.fetch.click()
        deadline = time.monotonic() + 8
        while d.job and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(0.01)
        self.assertIsNone(d.job)
        self.assertEqual(d.model.count(), 3)
        d.free.setChecked(True)
        self.assertEqual(d.model.count(), 2)
        self.assertIn("4096", d.meta.text())
        self.assertEqual(
            history(self.root / "journal.local.json")[0]["operation"], "Catalogue"
        )

    def test_usage_and_export(self):
        cfg = Config.load(self.path)
        entries = []
        with session(entries):
            self.mock(
                lambda req: httpx.Response(
                    200,
                    json={
                        "usage": {
                            "prompt_tokens": 15,
                            "completion_tokens": 8,
                            "cost": 0.0,
                        },
                        "choices": [{"message": {"content": "prive"}}],
                    },
                )
            )
            complete(cfg, [{"role": "user", "content": "confidentiel"}])
            self.mock(lambda req: httpx.Response(429, text="fictive"))
            with self.assertRaises(ProviderError):
                complete(cfg, [])
            mark_correction()
        log = self.root / "journal.local.json"
        record(log, entries, False)
        for word in ("prive", "confidentiel", "fictive"):
            self.assertNotIn(word, log.read_text())
        self.assertEqual(entries[1]["status"], "HTTP 429")
        self.assertIn("15 (partiel)", summary(entries))
        self.assertIn("Corrections 1", summary(entries))
        self.assertEqual(entries[0]["usd"], 0)
        d = Journal(self.main, log)
        d.filter.setCurrentIndex(1)
        self.assertEqual(d.table.rowCount(), 2)
        output = self.root / "report.json"
        with patch(
            "astra.settings.QFileDialog.getSaveFileName", return_value=(str(output), "")
        ):
            d.export()
        self.assertNotIn("m:free", output.read_text())

    def test_claude(self):
        cfg = Config(
            provider="anthropic", base_url=PROVIDERS["anthropic"][1], model="claude"
        )
        self.mock(
            lambda req: httpx.Response(
                200, json={"data": [{"id": "claude", "max_input_tokens": 100000}]}
            )
        )
        self.assertEqual(discover(cfg)["claude"][0], 100000)
        events = [
            {"type": "message_start", "message": {"usage": {"input_tokens": 11}}},
            {
                "type": "content_block_delta",
                "delta": {"type": "text_delta", "text": "ok"},
            },
            {
                "type": "message_delta",
                "delta": {"stop_reason": "end_turn"},
                "usage": {"output_tokens": 2},
            },
            {"type": "message_stop"},
        ]
        self.mock(
            lambda req: httpx.Response(
                200, text="".join("data: " + json.dumps(e) + "\n" for e in events)
            )
        )
        entries = []
        with session(entries):
            complete(cfg, [])
        self.assertEqual(
            (entries[0]["input"], entries[0]["output"], entries[0]["usd"]),
            (11, 2, None),
        )

    def test_endpoints(self):
        for provider, (_, url, _) in PROVIDERS.items():
            cfg = Config.parse_profile(
                {
                    "provider": provider,
                    "base_url": url or "https://example.com/v1",
                    "model": "test",
                    "api_key": "fake",
                }
            )
            self.assertTrue(cfg.endpoint.startswith(cfg.base_url + "/"))
        for provider in ("lmstudio", "llamacpp", "ollama"):
            with self.assertRaises(ValueError):
                Config.parse_profile(
                    {
                        "provider": provider,
                        "base_url": "https://example.com/v1",
                        "model": "test",
                        "api_key": "fake",
                    }
                )
