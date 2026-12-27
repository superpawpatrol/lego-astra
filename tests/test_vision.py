"""Photos, protocole multimodal et approbation visuelle sans fournisseur externe."""

import base64
import io
import json
import os
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx
from PIL import Image
from PySide6.QtWidgets import QApplication

from astra.architect import compile_design, local_program
from astra.designer import Designer
from astra.gui import Window
from astra.mosaic import layout, mosaic
from astra.optimise import Policy
from astra.providers import ProviderError
from astra.stock import read_stock
from astra.studio import ROOT, catalogue
from astra.usage import session
from astra.vision import (
    Comparison,
    Description,
    Preferences,
    describe,
    design,
    inspect_proposal,
    load_picture,
    prepare_image,
)
from astra.vision_ui import VisionDialog
from tests.test_architect import BASE, SECOND, part, program
from tests.test_profiles import settings

SAMPLE = ROOT / "examples/maison.png"


def picture(fmt="PNG", rgb="red"):
    stream = io.BytesIO()
    Image.new("RGB", (16, 8), rgb).save(stream, fmt)
    return prepare_image(stream.getvalue())


def reply(cls):
    return json.dumps(dict.fromkeys(cls.model_fields, "un test"))


class Inputs(unittest.TestCase):
    def test_jpeg_exif_is_removed_after_orientation(self):
        image = Image.new("RGB", (2048, 1024), "red")
        exif = image.getexif()
        exif[274] = 6
        exif[315] = "Confidentiel"
        stream = io.BytesIO()
        image.save(stream, "JPEG", exif=exif)
        pic = prepare_image(stream.getvalue())
        self.assertEqual((pic.width, pic.height), (640, 1280))
        self.assertNotIn(b"Confidentiel", pic.jpeg)
        self.assertFalse(Image.open(io.BytesIO(pic.jpeg)).getexif())
        self.assertNotIn("jpeg=", repr(pic))

    def test_alpha_and_formats(self):
        buf = io.BytesIO()
        Image.new("RGBA", (20, 20), (0, 127, 0, 0)).save(buf, "PNG")
        self.assertEqual(prepare_image(buf.getvalue()).palette, ("#FFFFFF",))
        self.assertTrue(picture("WEBP").jpeg.startswith(b"\xff\xd8"))
        self.assertGreaterEqual(len(load_picture(SAMPLE).palette), 4)

    def test_invalid_images(self):
        with self.assertRaisesRegex(ValueError, "illisible"):
            prepare_image(b"invalid")
        with (
            patch("astra.vision.PIXEL_LIMIT", 10),
            self.assertRaisesRegex(ValueError, "grande"),
        ):
            picture()
        with (
            patch("astra.vision.FILE_LIMIT", 5),
            self.assertRaisesRegex(ValueError, "lourde"),
        ):
            load_picture(SAMPLE)
        buf = io.BytesIO()
        Image.new("RGB", (4, 4), "blue").save(
            buf, "PNG", save_all=True, append_images=[Image.new("RGB", (4, 4), "red")]
        )
        with self.assertRaisesRegex(ValueError, "fixe"):
            prepare_image(buf.getvalue())

    def test_limits(self):
        p = compile_design(program(BASE, SECOND), [part()])
        with self.assertRaisesRegex(ValueError, "maximum"):
            Preferences(count=1).check(p)
        with self.assertRaisesRegex(ValueError, "Encombrement"):
            Preferences(size=1).check(p)
        p = compile_design(program(dict(BASE, count=[1, 16, 1])), [part()])
        with self.assertRaisesRegex(ValueError, "Complexité"):
            Preferences(complexity="Simple").check(p)

    def test_mosaic_stock_and_bounds(self):
        rows = [part("3036", w=8, d=6, h=8, n=1), part("3024", n=20, w=1, h=8)]
        with self.assertRaisesRegex(ValueError, "Mosaïque"):
            layout(picture(), rows, Preferences(size=5))
        with self.assertRaisesRegex(ValueError, "Mosaïque"):
            layout(picture(), rows[:-1], Preferences())
        *_, nx, nz, ref = layout(picture(), rows, Preferences(count=13))
        self.assertEqual(ref, "3024")
        self.assertLessEqual(nx * nz, 12)


class Providers(unittest.TestCase):
    def test_openrouter_lmstudio_and_anthropic(self):
        photo = picture()
        for name in ("openrouter", "lmstudio", "anthropic"):
            with self.subTest(name=name):
                cfg = settings(name).model_copy(
                    update={"caveman": False, "model": "vision"}
                )
                calls = []

                def send(req, calls=calls):
                    calls.append(json.loads(req.content))
                    if req.url.path.endswith("/messages"):
                        chunks = [
                            {
                                "type": "content_block_delta",
                                "delta": {
                                    "type": "text_delta",
                                    "text": reply(Description),
                                },
                            },
                            {"type": "message_stop"},
                        ]
                        return httpx.Response(
                            200,
                            text="".join(
                                "data: " + json.dumps(e) + "\n\n" for e in chunks
                            ),
                        )
                    return httpx.Response(
                        200,
                        json={
                            "choices": [{"message": {"content": reply(Description)}}]
                        },
                    )

                client = httpx.Client(transport=httpx.MockTransport(send))
                entries = []
                with (
                    patch("astra.providers.httpx.Client", return_value=client),
                    session(entries),
                ):
                    info = describe(cfg, photo, [part()], Preferences(), "privé")
                self.assertEqual(info.volumes, "un test")
                self.assertEqual(len(calls), 1)
                blocks = calls[0]["messages"][-1]["content"]
                self.assertEqual(blocks[-1]["type"], "text")
                if name == "anthropic":
                    self.assertEqual(blocks[0]["source"]["media_type"], "image/jpeg")
                    encoded = blocks[0]["source"]["data"]
                else:
                    encoded = blocks[0]["image_url"]["url"].split(",")[1]
                self.assertEqual(base64.b64decode(encoded), photo.jpeg)
                self.assertEqual(entries[0]["operation"], "Vision")
                self.assertNotIn(encoded, str(entries))
                self.assertNotIn("privé", str(entries))

    def test_comparison_order(self):
        a, b = picture(), picture(rgb="blue")
        cfg = settings("openrouter").model_copy(update={"caveman": False})
        with patch("astra.vision.complete", return_value=reply(Comparison)) as provider:
            res = describe(cfg, a, [part()], Preferences(), "compare", b)
        blocks = provider.call_args.args[1][-1]["content"]
        self.assertEqual(res.ecarts, "un test")
        self.assertEqual(
            [
                base64.b64decode(i["image_url"]["url"].split(",")[1])
                for i in blocks[:-1]
            ],
            [a.jpeg, b.jpeg],
        )

    def test_rejection_no_text_fallback(self):
        cfg = settings("openrouter").model_copy(update={"caveman": False})
        client = httpx.Client(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(400, text="détail confidentiel")
            )
        )
        with (
            patch("astra.providers.httpx.Client", return_value=client),
            self.assertRaisesRegex(ProviderError, "accepte les images") as error,
        ):
            describe(cfg, picture(), [part()], Preferences(), "essai")
        self.assertNotIn("confidentiel", str(error.exception))

    def test_budget_retry_and_refinement(self):
        cfg = settings("openrouter").model_copy(
            update={"attempts": 2, "caveman": False}
        )
        now = program(BASE)
        previous = program(BASE, SECOND)
        with (
            patch(
                "astra.architect.complete",
                side_effect=[previous.model_dump_json(), now.model_dump_json()],
            ) as llm,
            patch("astra.vision.Scene"),
            patch("astra.vision.assess"),
        ):
            p, _ = design(
                cfg,
                picture(),
                [part()],
                Preferences(count=1),
                "revois",
                "garde le rouge",
                lambda _: None,
                Policy.EXACT,
                current=previous,
                render=picture(rgb="blue"),
            )
        self.assertEqual(p.plan.usage().total(), 1)
        first = llm.call_args_list[0].args[1][1]["content"]
        self.assertEqual(len(first), 3)
        self.assertIn("garde le rouge", first[-1]["text"])
        self.assertIn("plan", json.loads(first[-1]["text"]))
        retry = llm.call_args_list[1].args[1]
        self.assertNotIn("base64", str(retry))
        self.assertIn("maximum demandé", retry[-1]["content"])

    def test_invalid_reply(self):
        with (
            patch("astra.vision.complete", return_value='{"sujet":"maison"}'),
            self.assertRaises(ValueError),
        ):
            describe(
                settings("lmstudio").model_copy(update={"caveman": False}),
                picture(),
                [part()],
                Preferences(),
                "test",
            )


class Desktop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.w = Window(Path(tmp.name))
        self.addCleanup(self.w.close)

    def open(self):
        self.d = Designer(self.w)
        self.addCleanup(self.d.reject)
        self.dialog = VisionDialog(self.d)
        self.d.vision_dialog = self.dialog
        return self.dialog

    def test_import_never_calls_provider(self):
        with (
            patch("astra.vision_ui.Config.load") as config,
            patch("astra.providers._send") as network,
        ):
            dlg = self.open()
            dlg.example.click()
            self.assertTrue(dlg.local_btn.isEnabled())
            self.assertFalse(dlg.compare_btn.isEnabled())
            dlg.load(Path(self.w.output) / "absente photo.jpg")
            self.assertIsNone(dlg.picture)
            dlg.example.click()
            dlg.remove.click()
            self.assertIsNone(dlg.picture)
            self.assertFalse(dlg.local_btn.isEnabled())
            config.assert_not_called()
            network.assert_not_called()

    def test_invalid_config_keeps_local(self):
        self.w.mode.setCurrentIndex(1)
        with patch(
            "astra.vision_ui.Config.load", side_effect=ValueError("clé absente")
        ):
            dlg = self.open()
            dlg.example.click()
            self.assertTrue(dlg.local_btn.isEnabled())
            self.assertFalse(dlg.generate_btn.isEnabled())
            self.assertIn("clé absente", dlg.privacy.text())

    def wait(self):
        deadline = time.monotonic() + 80
        while self.dialog.job and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(0.025)
        self.assertIsNone(self.dialog.job)

    @unittest.skipUnless(
        (Path(os.environ["STUDIO_DIR"]) / "data/StudioPartDefinition2.txt").exists(),
        "Studio requis",
    )
    def test_ai_review_compare_rollback_and_adoption(self):
        self.w.mode.setCurrentIndex(1)
        cfg = settings("openrouter").model_copy(
            update={"caveman": False, "attempts": 1}
        )
        with patch("astra.vision_ui.Config.load", return_value=cfg):
            dlg = self.open()
        dlg.example.click()
        with (
            patch(
                "astra.vision.complete",
                side_effect=[reply(Description), reply(Comparison)],
            ),
            patch(
                "astra.architect.complete",
                side_effect=[
                    local_program("maison").model_dump_json(),
                    local_program("pont").model_dump_json(),
                    "invalide",
                ],
            ),
        ):
            dlg.analyse_btn.click()
            self.wait()
            self.assertIn("Volumes", dlg.notes.toPlainText())
            dlg.generate_btn.click()
            self.wait()
            self.assertTrue(dlg.compare_btn.isEnabled(), dlg.status.text())
            initial = dlg.candidate
            dlg.compare_btn.click()
            self.wait()
            self.assertIn("Corrections", dlg.notes.toPlainText())
            dlg.refine_btn.click()
            self.wait()
            self.assertIsNot(initial, dlg.candidate)
            dlg.undo.click()
            self.assertIs(initial, dlg.candidate)
            dlg.refine_btn.click()
            self.wait()
            self.assertIs(initial, dlg.candidate)
            self.assertFalse(self.w.current)
            with patch.object(dlg, "exec", side_effect=lambda: (dlg.adopt(), 1)[1]):
                self.d.open_vision()
            self.assertTrue(self.d.build_btn.isEnabled())
            self.assertEqual(self.d.flow.proposal.plan.usage().total(), 19)
            self.assertIsNone(self.d.flow.workspace)


@unittest.skipUnless(
    (Path(os.environ["STUDIO_DIR"]) / "data/StudioPartDefinition2.txt").exists(),
    "Studio requis",
)
class Studio(unittest.TestCase):
    def test_mosaic_offline(self):
        stock = read_stock(ROOT / "examples/mosaique.csv")
        rows, _ = catalogue(stock)
        with patch("astra.providers._send") as network:
            p, _ = mosaic(load_picture(SAMPLE), rows, Preferences(), lambda _: None)
            network.assert_not_called()
        self.assertEqual(len(p.frames), 12)
        self.assertEqual(p.plan.usage().total(), 177)
        self.assertFalse(p.plan.usage() - stock)
        self.assertFalse(any(f.illegal for f in p.frames))
        self.assertGreater(p.plan.steps[1].parts[0][4], p.plan.steps[-1].parts[0][4])
        self.assertEqual(p.plan, compile_design(p.program, rows).plan)

    def test_strength_is_checked(self):
        rows, _ = catalogue(read_stock(ROOT / "examples/maison.csv"))
        p = compile_design(local_program("console"), rows)
        with self.assertRaisesRegex(ValueError, "appuis"):
            inspect_proposal(p, Preferences(strength="Renforcée"))
