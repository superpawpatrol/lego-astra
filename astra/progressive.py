"""Orchestration des contrôles. Un module refusé ne remplace jamais le préfixe validé."""

from .export import Assembly
from .quality import assess, report
from .scene import Scene


class Construction:
    def __init__(self, stock, output):
        self.stock = stock.copy()
        self.output = output
        self.workspace = None
        self.done = 0
        self.proposal = None

    def close(self):
        if self.workspace:
            self.workspace.close()
            self.workspace = None
        self.done = 0

    def review(self, proposal):
        if self.workspace and (
            not self.workspace.compatible(proposal.plan)
            or self.proposal.ends[: self.done] != proposal.ends[: self.done]
        ):
            self.close()
        self.proposal = proposal

    def run(self, one, progress, validated):
        p = self.proposal
        if not p or not p.ends:
            raise ValueError("Aucun plan à construire.")
        if not p.frames:
            progress("Diagnostic des appuis et de l’accessibilité")
            assess(p, Scene(p.plan))
        if not self.workspace:
            self.workspace = Assembly(p.plan, self.stock, self.output)
        while self.done < len(p.ends):
            index = self.done
            title = f"{index + 1}/{len(p.ends)} · {p.groups[index].name}"

            def stage(message, title=title):
                progress(f"{title} · {message}")

            stage("Montage")
            self.workspace.advance(p.plan, p.ends[index], stage)
            self.done += 1
            validated(self.done)
            if one and self.done < len(p.ends):
                return None
        progress("Tous les sous-ensembles sont contrôlés")
        return self.workspace.publish(
            p.plan,
            progress,
            p.program,
            report(p.frames, self.stock, p.plan, p.changes),
            groups=p.groups,
        )
