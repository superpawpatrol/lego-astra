"""Mesures par opération, sans texte utilisateur, adresse ni réponse brute."""

import json
import math
import re
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime
from time import monotonic

from .profiles import atomic

_current = ContextVar("current_operation", default=None)


@contextmanager
def session(entries):
    token = _current.set(entries)
    try:
        yield
    finally:
        _current.reset(token)


@contextmanager
def measure(cfg, kind):
    usage = {}
    start = monotonic()
    status = "OK"
    try:
        yield usage
    except Exception as exc:
        code = re.match(r"^(?:HTTP|Erreur API) (\d{3})\b", str(exc))
        status = code[0] if code else "Échec"
        raise
    finally:
        entries = _current.get()
        if entries is not None:

            def count(a, b):
                n = usage.get(a, usage.get(b))
                return n if type(n) is int and 0 <= n < 10**12 else None

            cost = usage.get("cost")
            model = cfg.model
            secret = cfg.api_key.get_secret_value()
            if secret and secret in model:
                model = "[masqué]"
            entries.append(
                {
                    "date": datetime.now().isoformat(timespec="seconds"),
                    "operation": kind,
                    "provider": cfg.provider,
                    "model": model[:160],
                    "status": status,
                    "seconds": round(monotonic() - start, 3),
                    "input": count("prompt_tokens", "input_tokens"),
                    "output": count("completion_tokens", "output_tokens"),
                    "usd": cost
                    if cfg.provider == "openrouter"
                    and type(cost) in (float, int)
                    and 0 <= cost < 10**9
                    and math.isfinite(cost)
                    else None,
                }
            )


def summary(rows):
    if not rows:
        return "Aucun appel enregistré"

    def total(key):
        numbers = [r[key] for r in rows if r[key] is not None]
        if not numbers:
            return "—"
        n = sum(numbers)
        return (f"{n:.6f}" if key == "usd" else str(n)) + (
            " (partiel)" if len(numbers) < len(rows) else ""
        )

    corrections = sum(r["operation"] == "Correction" for r in rows)
    suffix = f"  ·  Corrections {corrections}" if corrections else ""
    return f"{len(rows)} appel(s)  ·  Entrée {total('input')}  ·  Sortie {total('output')}  ·  USD {total('usd')}  ·  {sum(r['seconds'] for r in rows):.2f} s{suffix}"


def history(path):
    if not path.exists():
        return []
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(rows, list):
            raise ValueError
        summary(rows)
        for row in rows:
            if set(row) != {
                "date",
                "operation",
                "provider",
                "model",
                "status",
                "seconds",
                "input",
                "output",
                "usd",
                "group",
                "result",
            }:
                raise ValueError
        return rows
    except (ValueError, TypeError, KeyError, RecursionError, OverflowError):
        raise ValueError(
            "Journal illisible. Renommez journal.local.json pour repartir à zéro."
        ) from None


def record(path, entries, success):
    if entries:
        from uuid import uuid4

        group = uuid4().hex[:10]
        for row in entries:
            row.update(group=group, result="Terminé" if success else "Échec")
        atomic(path, (entries + history(path))[:500])


def mark_correction():
    """Le premier lot d'un nouvel essai répare le plan refusé."""
    if rows := _current.get():
        rows[-1]["operation"] = "Correction"
