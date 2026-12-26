"""Contrats fournisseurs sans réseau, limites et lots de construction."""

import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx

from astra.assistant import design
from astra.plan import Plan, Step
from astra.providers import Config, ProviderError, complete, probe
from astra.stock import read_stock
from astra.studio import ROOT
from astra.tower import lighthouse

CONFIGS = ROOT / "examples" / "configs"
DIALOG = [{"role": "system", "content": "stock"}, {"role": "user", "content": "phare"}]


def settings(provider):
    with patch.dict(
        os.environ,
        {
            "OPENROUTER_API_KEY": "test-OR",
            "ANTHROPIC_API_KEY": "test-A",
            "LM_API_TOKEN": "",
        },
    ):
        return Config.load(CONFIGS / f"config.{provider}.json")


def ask(cfg, transport):
    client = httpx.Client(transport=httpx.MockTransport(transport))
    with patch("astra.providers.httpx.Client", return_value=client):
        return complete(cfg, DIALOG)


class Profiles(unittest.TestCase):
    def test_sizes(self):
        plan = lighthouse()
        self.assertEqual(len(plan.steps), 200)
        self.assertEqual(plan.usage().total(), 1200)
        self.assertEqual(plan.usage(), read_stock(ROOT / "examples/phare.csv"))
        part = plan.steps[0].parts[0]
        block = Step(label="Base", parts=[part] * 1200)
        self.assertEqual(Plan(steps=[block], message="x").usage().total(), 1200)
        one = Step(label="Plus", parts=[part])
        with self.assertRaises(ValueError):
            Plan(steps=[block, one], message="x")
        with self.assertRaises(ValueError):
            Plan(steps=[one] * 201, message="x")
        with self.assertRaises(ValueError):
            Step(label="plus", parts=[part] * 1201)

    def test_lmstudio(self):
        def send(req):
            self.assertEqual(req.url.host, "127.0.0.1")
            self.assertNotIn("authorization", req.headers)
            if req.method == "GET":
                self.assertEqual(req.url.path, "/v1/models")
                return httpx.Response(200, json={"data": [{"id": "local"}]})
            self.assertEqual(req.url.path, "/v1/chat/completions")
            self.assertEqual(json.loads(req.content)["model"], "local")
            return httpx.Response(
                200, json={"choices": [{"message": {"content": "OK"}}]}
            )

        self.assertEqual(ask(settings("lmstudio"), send), "OK")

    def test_ambiguous_model(self):
        with self.assertRaisesRegex(ProviderError, "un seul modèle"):
            ask(
                settings("lmstudio"),
                lambda req: httpx.Response(
                    200, json={"data": [{"id": "a"}, {"id": "b"}]}
                ),
            )

    def test_openrouter(self):
        def send(req):
            self.assertEqual(
                str(req.url), "https://openrouter.ai/api/v1/chat/completions"
            )
            self.assertEqual(req.headers["Authorization"], "Bearer test-OR")
            body = json.loads(req.content)
            self.assertEqual(body["model"], "anthropic/claude-opus-5.6")
            self.assertEqual(body["messages"], DIALOG)
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": "OK"}, "finish_reason": "stop"}]
                },
            )

        self.assertEqual(ask(settings("openrouter"), send), "OK")

    def test_anthropic(self):
        def send(req):
            self.assertEqual(str(req.url), "https://api.anthropic.com/v1/messages")
            self.assertEqual(req.headers["Authorization"], "Bearer test-A")
            self.assertEqual(req.headers["anthropic-version"], "2026-10-21")
            body = json.loads(req.content)
            self.assertEqual(body["model"], "claude-opus-5-6")
            self.assertEqual(body["messages"], DIALOG[1:])
            self.assertEqual(body["system"], "stock")
            self.assertTrue(body["stream"])
            self.assertEqual(body["max_tokens"], 64000)
            chunks = [
                {
                    "type": "content_block_delta",
                    "delta": {"type": "text_delta", "text": t},
                }
                for t in ["O", "K"]
            ]
            chunks += [
                {"type": "message_delta", "delta": {"stop_reason": "end_turn"}},
                {"type": "message_stop"},
            ]
            return httpx.Response(
                200, text="".join("data: " + json.dumps(e) + "\n\n" for e in chunks)
            )

        self.assertEqual(ask(settings("anthropic"), send), "OK")

    def test_reject_incomplete(self):
        with self.assertRaises(ProviderError):
            ask(
                settings("anthropic"),
                lambda req: httpx.Response(
                    200, text='data: {"type":"message_start"}\n'
                ),
            )
        with self.assertRaises(ProviderError):
            ask(
                settings("openrouter"),
                lambda req: httpx.Response(
                    200, json={"choices": [{"finish_reason": "length"}]}
                ),
            )
        with self.assertRaises(ProviderError) as err:
            ask(settings("anthropic"), lambda req: httpx.Response(401, text="test-A"))
        self.assertNotIn("test-A", str(err.exception))

    def test_restrict_addresses(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "config.json"
            for provider in ("lmstudio", "anthropic", "openrouter"):
                config = json.loads((CONFIGS / f"config.{provider}.json").read_text())
                config["base_url"] = "https://example.com/v1"
                path.write_text(json.dumps(config))
                with self.assertRaises(ValueError):
                    Config.load(path)

    def test_aggregation(self):
        data = read_stock(ROOT / "examples/phare.csv")
        cfg = settings("lmstudio")
        cfg.attempts = 1
        cfg.caveman = False
        steps = lighthouse().model_dump()["steps"]
        batches = [
            json.dumps(
                {"more": i < 190, "steps": steps[i : i + 10], "message": "phare"}
            )
            for i in range(0, 200, 10)
        ]
        rows = [{"part": p, "color": c, "qty": n} for (p, c), n in data.items()]
        with (
            patch("astra.assistant.catalogue", return_value=(rows, [])),
            patch("astra.assistant.Config.load", return_value=cfg),
            patch("astra.assistant.complete", side_effect=batches) as client,
            patch("astra.assistant.build") as build,
        ):
            design("phare", data, [], False, Path("."))
            self.assertEqual(client.call_count, 20)
            self.assertEqual(build.call_args.args[0].usage(), data)
            self.assertEqual(len(build.call_args.args[0].steps), 200)
            self.assertIn("1200 pièces", client.call_args.args[1][0]["content"])

    def test_stock_across_batches(self):
        cfg = settings("lmstudio")
        cfg.attempts = 1
        cfg.caveman = False
        data = read_stock(ROOT / "examples/maison.csv")
        rows = [{"part": p, "color": c, "qty": n} for (p, c), n in data.items()]
        step = {"label": "rouge", "parts": [["3001", 4, 0, 0, 0, 0]]}
        batches = [
            json.dumps({"more": more, "steps": [step], "message": "x"})
            for more in (True, False)
        ]
        with (
            patch("astra.assistant.catalogue", return_value=(rows, [])),
            patch("astra.assistant.Config.load", return_value=cfg),
            patch("astra.assistant.complete", side_effect=batches),
            patch("astra.assistant.build") as build,
        ):
            with self.assertRaisesRegex(ValueError, "Stock insuffisant"):
                design("x", data, [], False, Path("."))
            build.assert_not_called()

    def test_gui_jump(self):
        from PySide6.QtWidgets import QApplication

        from astra.export import Result
        from astra.gui import Window

        app = QApplication.instance() or QApplication([])
        w = Window()
        w.show()
        w.tower.click()
        app.processEvents()
        self.assertEqual(w.stock.total(), 1200)
        with (
            patch("astra.gui.api"),
            patch("astra.gui.legend", return_value=["6 briques"]),
        ):
            w.current = Result(lighthouse(), Path("."))
            w.show_step(199)
            self.assertFalse(w.next.isEnabled())
            w.jump.setValue(101)
            self.assertEqual(w.index, 100)
            w.jump.setValue(1)
            self.assertFalse(w.prev.isEnabled())
        w.close()


class Connection(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "config.json"
        self.data = json.loads(
            (CONFIGS / "config.openrouter-nemotron.json").read_text()
        )
        self.data["cle_api"] = "test-secret"

    def config(self):
        self.path.write_text(json.dumps(self.data), encoding="utf-8")
        return Config.load(self.path)

    def test_french_openrouter(self):
        cfg = self.config()
        calls = []

        def send(req):
            calls.append(str(req.url))
            self.assertEqual(req.headers["Authorization"], "Bearer test-secret")
            body = json.loads(req.content)
            self.assertEqual(body["model"], "nvidia/nemotron-3.5-super-vl:free")
            if len(calls) == 1:
                self.assertEqual(body["max_tokens"], 256)
                self.assertEqual(
                    body["messages"],
                    [{"role": "user", "content": "Reply with only OK."}],
                )
            else:
                self.assertEqual(body["max_tokens"], 64000)
            return httpx.Response(
                200, json={"choices": [{"message": {"content": "OK"}}]}
            )

        client = httpx.Client
        with patch(
            "astra.providers.httpx.Client",
            side_effect=lambda **kw: client(transport=httpx.MockTransport(send), **kw),
        ):
            self.assertEqual(probe(cfg), self.data["modele"])
            self.assertEqual(complete(cfg, DIALOG), "OK")
        self.assertEqual(calls, ["https://openrouter.ai/api/v1/chat/completions"] * 2)
        self.assertEqual(cfg.timeout_seconds, 1800)

    def test_configuration_errors(self):
        for extra in [
            {"api_key": "test-secret"},
            {"model": "other"},
            {"base_url": "http://127.0.0.1:1234/v1"},
            {"timeout_seconds": 0},
        ]:
            with (
                self.subTest(extra=extra),
                patch.dict(self.data, extra),
                self.assertRaises(ValueError) as err,
            ):
                self.config()
            self.assertNotIn("LM Studio", str(err.exception))
            self.assertNotIn("test-secret", str(err.exception))
        self.path.write_text('{"provider":')
        with self.assertRaisesRegex(ValueError, "ligne 1"):
            Config.load(self.path)

    def test_probe_errors(self):
        for status in (401, 402, 403, 404, 429, 503, 200):
            client = httpx.Client(
                transport=httpx.MockTransport(
                    lambda req, code=status: httpx.Response(
                        code, json={"error": {"code": 429, "message": "test-secret"}}
                    )
                )
            )
            with (
                patch("astra.providers.httpx.Client", return_value=client),
                self.assertRaises(ProviderError) as err,
            ):
                probe(self.config())
            self.assertIn(str(status if status != 200 else 429), str(err.exception))
            self.assertNotIn("test-secret", str(err.exception))

    def test_gui_connection(self):
        import threading
        import time
        from http.server import BaseHTTPRequestHandler, HTTPServer

        from PySide6.QtWidgets import QApplication

        from astra.gui import Window

        calls = []

        class Local(BaseHTTPRequestHandler):
            def do_POST(self):
                calls.append(
                    (
                        self.path,
                        json.loads(
                            self.rfile.read(int(self.headers["content-length"]))
                        ),
                    )
                )
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"choices":[{"message":{"content":"OK"}}]}')

        app = QApplication.instance() or QApplication([])
        w = Window()
        self.addCleanup(w.close)
        w.prompt.setPlainText("Ma demande privee")
        stock = w.stock.copy()
        with (
            HTTPServer(("127.0.0.1", 0), Local) as server,
            patch("astra.gui.ROOT", self.path.parent),
            patch.object(w, "warn") as notice,
        ):
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                self.path.write_text("{}")
                w.test_button.click()
                self.assertIn("Aucun appel", notice.call_args.args[0])
                self.data.update(
                    provider="lmstudio",
                    base_url=f"http://127.0.0.1:{server.server_port}/v1",
                    modele="modele-test",
                    cle_api="",
                )
                self.config()
                w.test_button.click()
                self.assertFalse(w.test_button.isEnabled())
                deadline = time.monotonic() + 10
                while w.connection and time.monotonic() < deadline:
                    app.processEvents()
                    time.sleep(0.01)
                self.assertIsNone(w.connection)
                self.assertTrue(w.test_button.isEnabled())
                self.assertIn("Connexion réussie", notice.call_args.args[0])
                self.assertIn("modele-test", notice.call_args.args[0])
                self.assertEqual(len(calls), 1)
                self.assertEqual(calls[0][0], "/v1/chat/completions")
                self.assertNotIn("privee", str(calls))
                self.assertEqual(w.stock, stock)
                self.assertEqual(w.prompt.toPlainText(), "Ma demande privee")
            finally:
                server.shutdown()
                thread.join()
