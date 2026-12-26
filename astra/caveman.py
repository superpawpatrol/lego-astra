"""Client MCP stdio minimal. Ne compacter que les données réversibles."""

import json
import os
import subprocess
from threading import Timer

from installer import CAVE


def compact(data) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def encode(data, enabled=True):
    raw = compact(data)
    if not enabled:
        return raw, "JSON"
    try:
        # Pas de clé de fournisseur dans l'environnement du compresseur.
        env = {
            k: v
            for k, v in os.environ.items()
            if k.upper()
            in {
                "PATH",
                "SYSTEMROOT",
                "TEMP",
                "TMP",
                "HOME",
                "USERPROFILE",
                "LOCALAPPDATA",
            }
        }
        with subprocess.Popen(
            [str(CAVE)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=env,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ) as proc:
            timer = Timer(12, proc.kill)
            timer.start()

            def rpc(method, params, idx=None):
                body = {"jsonrpc": "2.0", "method": method, "params": params}
                if idx is not None:
                    body["id"] = idx
                proc.stdin.write((compact(body) + "\n").encode())
                proc.stdin.flush()
                if idx is None:
                    return
                result = json.loads(proc.stdout.readline(4_000_000))
                if result.get("id") != idx or "error" in result:
                    raise ValueError("MCP")
                return result["result"]

            def toon(action, text, num):
                r = rpc(
                    "tools/call",
                    {"name": "caveman_toon_" + action, "arguments": {"input": text}},
                    num,
                )
                if r.get("isError"):
                    raise ValueError("TOON")
                return json.loads(r["content"][0]["text"])

            try:
                rpc(
                    "initialize",
                    {
                        "protocolVersion": "2025-03-26",
                        "capabilities": {},
                        "clientInfo": {"name": "Astra", "version": "1"},
                    },
                    1,
                )
                rpc("notifications/initialized", {})
                result = toon("encode", raw, 2)
                text = result["output"]
                if (
                    result["encoded"]
                    and len(text) < len(raw)
                    and toon("decode", text, 3) == data
                ):
                    return text, "Caveman TOON"
                return raw, "JSON plus sûr ou plus court"
            finally:
                timer.cancel()
                if proc.poll() is None:
                    proc.kill()
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        subprocess.SubprocessError,
    ):
        return raw, "Caveman indisponible · JSON"
