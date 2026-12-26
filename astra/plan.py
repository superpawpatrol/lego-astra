"""Contrat des propositions IA et modèle local de démonstration."""

from collections import Counter
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator

from .stock import Stock, key

MAX_PARTS = 1200
MAX_STEPS = 200
Coord = Annotated[StrictInt, Field(ge=-100000, le=100000)]
Row = tuple[str, StrictInt, Coord, Coord, Coord, StrictInt]


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    label: str = Field(min_length=1, max_length=150)
    parts: list[Row] = Field(min_length=1, max_length=MAX_PARTS)

    @model_validator(mode="after")
    def normalize(self):
        for i, (p, c, x, y, z, r) in enumerate(self.parts):
            if r not in (-270, -180, -90, 0, 90, 180, 270):
                raise ValueError("Rotation par quarts de tour uniquement.")
            self.parts[i] = (*key(p, c), x, y, z, r)
        return self

    def usage(self) -> Stock:
        return Counter((p, c) for p, c, *_ in self.parts)

    def specs(self):
        return [
            {"part": p + ".dat", "color": c, "x": x, "y": y, "z": z, "ry": r}
            for p, c, x, y, z, r in self.parts
        ]


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    message: str = Field(min_length=1, max_length=1500)
    steps: list[Step] = Field(max_length=MAX_STEPS)

    @model_validator(mode="after")
    def check_size(self):
        if len(self.steps) > MAX_STEPS:
            raise ValueError(f"Limite de {MAX_STEPS} étapes.")
        if sum(len(step.parts) for step in self.steps) > MAX_PARTS:
            raise ValueError(f"Limite de {MAX_PARTS} pièces par maquette.")
        return self

    def usage(self) -> Stock:
        self.check_size()
        used = Counter()
        for step in self.steps:
            used.update(step.usage())
        return used


def house() -> Plan:
    def walls(y):
        return [("3001", 14, x, y, 0, 90) for x in (-40, 40)] + [
            ("3003", 14, 0, y, 20, 0),
            ("3003", 1, 0, y, -20, 0),
        ]

    def slopes(y, d):
        return [
            ("3039", 4, side * d, y, z, -side * 90)
            for side in (-1, 1)
            for z in (-20, 20)
        ]

    return Plan(
        message="Voici une maison jaune à porte bleue et toit rouge, avec une cheminée.",
        steps=[
            Step(
                label="Posez la plaque verte, côté long face à vous.",
                parts=[("3036", 2, 0, 0, 0, 0)],
            ),
            Step(
                label="Laissez une rangée libre sur chaque bord. Placez la porte bleue devant.",
                parts=walls(-24),
            ),
            Step(
                label="Superposez un deuxième rang de murs en alignant les couleurs.",
                parts=walls(-48),
            ),
            Step(
                label="Posez la brique rouge au centre, de la porte au mur arrière.",
                parts=[("3001", 4, 0, -72, 0, 90)],
            ),
            Step(
                label="Ajoutez deux pentes de chaque côté, bord bas vers l’extérieur.",
                parts=slopes(-72, 30),
            ),
            Step(
                label="Rapprochez les quatre pentes suivantes pour fermer le toit.",
                parts=slopes(-96, 10),
            ),
            Step(
                label="Fixez la cheminée noire à l’arrière droit du faîtage.",
                parts=[("3005", 0, 10, -120, 30, 0)],
            ),
        ],
    )
