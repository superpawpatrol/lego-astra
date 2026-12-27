"""Recherche bornée d'idées et de lots réalisables avec un inventaire commun."""

import json
import re
from collections import Counter
from dataclasses import dataclass
from itertools import combinations
from unicodedata import normalize

from pydantic import Field

from .architect import RULES, Proposal, compile_design, parse
from .caveman import encode
from .locations import DATA as ROOT
from .operations import Blueprint, Instruction
from .providers import Config, ProviderError, complete
from .recipes import placed, recipes
from .scene import Scene
from .stock import Stock, check_stock
from .studio import catalogue
from .usage import mark_correction
from .vision import Preferences, inspect_proposal


def plain(text):
    return normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()


def creative_request(text):
    return bool(
        re.search(
            r"que puis.je construire|qu.est.ce que je peux construire|idees? de construction|"
            r"(?:constructions?|modeles?|objets?) .*simultan|pieces? restantes?|"
            r"au moins \d+\s*%|construction maximale|maximum de (?:mes )?pieces|"
            r"enfant de \d+ ans|propose.{0,30}variantes",
            plain(text),
        )
    )


@dataclass(frozen=True)
class Criteria:
    count: int = 1
    minimum: int = 0
    child: bool = False
    remaining: bool = False
    maximum: bool = False

    def __post_init__(self):
        if self.count not in (1, 2, 3) or not 0 <= self.minimum <= 100:
            raise ValueError(
                "Choisissez 1 à 3 modèles et un minimum compris entre 0 et 100 %."
            )

    @classmethod
    def from_text(cls, text):
        s = plain(text)
        n = re.search(
            r"\b(deux|trois|[23])\s+(?:petites? |grandes? )?(?:constructions?|modeles?|objets?)",
            s,
        )
        pct = re.search(r"(\d+)\s*%", s)
        return cls(
            1 if not n else (2 if n[1] in ("2", "deux") else 3),
            min(int(pct[1][:4]), 100) if pct else 0,
            "enfant" in s,
            "restant" in s,
            bool(re.search("maxim|plus grand", s)),
        )


def available(stock, current, criteria):
    if criteria.remaining and not current:
        raise ValueError("Ouvrez une maquette pour calculer les pièces restantes.")
    result = check_stock(stock, current.usage()) if criteria.remaining else stock.copy()
    if not result:
        raise ValueError("Aucune pièce disponible pour cette recherche.")
    return result


@dataclass
class Idea:
    title: str
    proposal: Proposal
    scene: Scene
    used: Stock
    difficulty: int
    warnings: int


def inspect(title, program, rows, child):
    p = compile_design(program, rows)
    used = p.plan.usage()
    n = used.total()
    if n < 2:
        raise ValueError("Deux pièces minimum par modèle.")
    steps = len(p.plan.steps)
    peak = max(len(s.parts) for s in p.plan.steps)
    if child and (n > 40 or steps > 15 or peak > 5):
        raise ValueError("Limites du mode enfant dépassées.")
    scene = inspect_proposal(p, Preferences(size=1200))
    warnings = sum(bool(f.warning) for f in p.frames)
    if child and warnings:
        raise ValueError("Appui ou accès délicat en mode enfant.")
    level = 1 + sum(
        n > a or steps > b or peak > c
        for a, b, c in [(15, 6, 3), (40, 15, 5), (150, 40, 8), (500, 100, 12)]
    )
    return Idea(title, p, scene, used, min(5, level + bool(warnings)), warnings)


def signature(plan):
    parts = [row for s in plan.steps for row in s.parts]
    dx, dy, dz = (min(r[k] for r in parts) for k in (2, 3, 4))
    return tuple(
        sorted((p, c, x - dx, y - dy, z - dz, r % 360) for p, c, x, y, z, r in parts)
    )


@dataclass
class Choice:
    models: tuple[Idea, ...]
    used: Stock

    @property
    def difficulty(self):
        return max(i.difficulty for i in self.models)


def combine(ideas, stock, criteria):
    """Le pourcentage porte sur tout le stock demandé, références exclues comprises."""
    results = []
    total = stock.total()
    for group in combinations(ideas, criteria.count):
        used = sum((i.used for i in group), Counter())
        if used <= stock and 100 * used.total() >= criteria.minimum * total:
            results.append(Choice(group, used))
    if criteria.maximum:
        results.sort(key=lambda c: (-c.used.total(), c.difficulty))
    elif criteria.child:
        results.sort(key=lambda c: (c.difficulty, -c.used.total()))
    return results[:6]


class Batch(Instruction):
    ideas: list[object] = Field(min_length=1, max_length=6)


class Concept(Instruction):
    title: str = Field(min_length=1, max_length=60)
    program: Blueprint


def ask(cfg, rows, request, criteria, source, feedback):
    data, mode = encode(rows, cfg.caveman)
    system = (
        RULES.replace(
            "Renvoie du JSON strict sans Markdown", "Format de chaque programme"
        )
        + f"\nStock vérifié ({mode}) · {data}"
        + """
Pour cette exploration, encapsule chaque programme ci-dessus dans un seul JSON
{"ideas":[{"title":"Titre court","program":{"message":"...","modules":[...]}}]}.
Renvoie uniquement ce JSON strict sans Markdown. Propose 3 à 6 concepts distincts, complets et connectés. Si plusieurs modèles sont demandés simultanément, répartis le stock entre eux. Respecte le minimum de pièces du lot, et maximise leur nombre si demandé.
En mode enfant, limite chaque modèle à 40 pièces, 15 étapes et 5 pièces par étape, sans surplomb.
Si un programme est fourni, crée des variantes de ce modèle."""
    )
    payload = {
        "demande": request,
        "simultanés": criteria.count,
        "minimum_pourcent": criteria.minimum,
        "enfant": criteria.child,
        "maximum": criteria.maximum,
    }
    if source:
        payload["programme"] = source.program.model_dump()
    if feedback:
        payload["corrections"] = feedback
    raw = complete(
        cfg,
        [
            {"role": "system", "content": system},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
        ],
    )
    if feedback:
        mark_correction()
    return parse(raw, Batch).ideas


@dataclass
class Search:
    choices: list[Choice]
    stock: Stock
    rows: list
    excluded: list


def explore(
    stock,
    criteria,
    progress,
    *,
    request="",
    source=None,
    ai=False,
    config=ROOT / "config.json",
):
    """stock est déjà réduit au périmètre choisi. Aucun export ni réservation ici."""
    progress("Lecture des pièces et des couleurs Studio…")
    rows, excluded = catalogue(stock)
    if not rows:
        raise ValueError("Aucune référence utilisable dans Studio.")
    if source and not isinstance(source, Proposal):
        # Une maquette issue du chat ou de l'atelier peut ne plus avoir de programme.
        program = placed("Modèle de référence", [step.parts for step in source.steps])
        source = compile_design(program, rows)
    seen = {signature(source.plan)} if source else set()
    ideas = []
    failures = []
    if criteria.minimum * stock.total() > 100 * criteria.count * (
        40 if criteria.child else 1200
    ):
        raise ValueError(
            "Le minimum demandé dépasse la capacité de ces modèles. Réduisez le pourcentage ou augmentez leur nombre."
        )
    cfg = (
        (config if isinstance(config, Config) else Config.load(config)) if ai else None
    )
    for attempt in range(cfg.attempts if cfg else 1):
        progress(
            f"Recherche avec {cfg.provider} · essai {attempt + 1}"
            if cfg
            else "Recherche locale…"
        )
        try:
            candidates = (
                ask(cfg, rows, request, criteria, source, failures[-3:])
                if cfg
                else recipes(stock, source)
            )
        except ProviderError:
            raise
        except ValueError as exc:
            failures.append(str(exc)[:280])
            continue
        for idx, item in enumerate(candidates, 1):
            progress(f"Vérification géométrique · idée {idx}")
            try:
                if cfg:
                    parsed = Concept.model_validate(item)
                    title, program = parsed.title, parsed.program
                else:
                    title, program = item
                idea = inspect(title, program, rows, criteria.child)
                key = signature(idea.proposal.plan)
                if key not in seen:
                    seen.add(key)
                    ideas.append(idea)
            except ValueError as exc:
                failures.append(str(exc).splitlines()[0][:240])
        progress("Vérification des quantités cumulées…")
        choices = combine(ideas, stock, criteria)
        if choices:
            return Search(choices, stock, rows, excluded)
        failures.append(
            "Aucun groupe compatible avec le stock et les filtres. Répartis mieux les pièces."
        )
    hint = (
        "Essayez un autre profil ou revoyez les filtres."
        if ai
        else "Réduisez les contraintes ou essayez une recherche avec l’IA."
    )
    detail = ""
    if ideas:
        relaxed = combine(ideas, stock, Criteria(count=criteria.count, maximum=True))
        detail = (
            f"Meilleur taux trouvé pour ce nombre de modèles : {relaxed[0].used.total() * 100 / stock.total():.1f} %."
            if relaxed
            else "Les propositions ne peuvent pas partager ce stock."
        )
    elif ai and failures:
        detail = failures[0]
    raise ValueError(f"Aucune proposition vérifiée pour ces critères. {detail} {hint}")
