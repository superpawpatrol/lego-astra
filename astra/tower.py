"""Construction locale de référence à la capacité maximale d'Astra 1.1."""

from .plan import Plan, Step


def lighthouse() -> Plan:
    # Couronne carrée de 16 tenons. Décaler les joints d'un tenon à chaque rang.
    edge = (
        [(x, -150) for x in range(-150, 150, 20)]
        + [(150, z) for z in range(-150, 150, 20)]
        + [(x, 150) for x in range(150, -150, -20)]
        + [(-150, z) for z in range(150, -150, -20)]
    )

    def brick(layer, i):
        j = 2 * i + layer % 2
        a, b = edge[j], edge[(j + 1) % 60]
        x, z = (a[0] + b[0]) // 2, (a[1] + b[1]) // 2
        color = (
            0
            if layer < 2 or layer in (34, 38, 39)
            else (14 if layer > 34 else (15 if (layer - 2) // 4 % 2 == 0 else 4))
        )
        return ("3004", color, x, -24 * layer, z, 90 if a[0] == b[0] else 0)

    # Monter la base et sa liaison ensemble afin que chaque étape reste solidaire.
    ring = [brick(0, 0)]
    for i in range(1, 30):
        ring.extend((brick(0, i), brick(1, i - 1)))
    ring.append(brick(1, 29))
    cuts = [0, 5, 11, 17, 23, 29, 35, 41, 47, 53, 60]
    steps = []
    for i, (start, end) in enumerate(zip(cuts, cuts[1:], strict=False)):
        label = (
            "Commencez en bas à gauche de la vue du dessus. Reliez trois briques par deux briques décalées."
            if not i
            else "Prolongez les deux premiers rangs dans le sens antihoraire. Décalez les joints d’un tenon."
        )
        steps.append(Step(label=label, parts=ring[start:end]))
    for layer in range(2, 40):
        for k in range(5):
            part = [brick(layer, i) for i in range(6 * k, 6 * k + 6)]
            label = f"Rang {layer + 1} · secteur {k + 1}/5. " + (
                "Partez de l’angle avant gauche, joints décalés d’un tenon."
                if k == 0
                else "Continuez dans le sens antihoraire, vu de dessus."
            )
            steps.append(Step(label=label, parts=part))
    return Plan(
        message="Tour de phare à bandes rouges et blanches. Chaque rang de 16 × 16 tenons comprend 30 briques 1 × 2. Le centre reste creux.",
        steps=steps,
    )
