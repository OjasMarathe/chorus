"""Does a project enforce type checking in CI?

Section IX-D of an earlier draft conceded that we could not rule out an alternative
explanation for the annotation effect: perhaps annotated callers guard more because a
type checker in CI *forces* them to, making the association an artifact of tooling rather
than a property of developers.

That concession was unnecessary. The configuration is in the repository. We classify each
project by mining, from its working tree:

  CONFIGURED   a checker is configured at all (mypy.ini, setup.cfg [mypy],
               pyproject.toml [tool.mypy]/[tool.pyright], pyrightconfig.json)
  CI_ENFORCED  a checker actually runs in CI or pre-commit -- i.e. a failing check blocks
               a merge (.github/workflows/*.yml, .pre-commit-config.yaml, tox.ini)
  STRICT       the configuration turns on strict/disallow-untyped settings

The distinction that matters is CI_ENFORCED: a config file nobody runs cannot coerce
anyone. If the annotation effect is really checker coercion, it should be concentrated in
CI-enforced projects and largely absent elsewhere.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from rich.console import Console  # noqa: E402

console = Console()
CACHE = ROOT / "corpus" / "github_cache"
OUT = ROOT / "evals" / "runs" / "real" / "ci_typecheck.json"

CHECKER = re.compile(r"\b(mypy|pyright|pyre-check|pytype|basedpyright)\b", re.I)
STRICT = re.compile(r"(strict\s*=\s*true|disallow_untyped_defs\s*=\s*true|"
                    r"typeCheckingMode\"?\s*[:=]\s*\"?strict)", re.I)


def _read(p: Path, limit: int = 200_000) -> str:
    try:
        return p.read_text(errors="replace")[:limit]
    except OSError:
        return ""


def classify(repo: Path) -> dict:
    configured = strict = ci = False
    evidence: list[str] = []

    for name in ("mypy.ini", ".mypy.ini", "pyrightconfig.json", "setup.cfg",
                 "pyproject.toml", "tox.ini"):
        f = repo / name
        if not f.exists():
            continue
        txt = _read(f)
        if name in ("mypy.ini", ".mypy.ini", "pyrightconfig.json"):
            configured = True
            evidence.append(name)
        elif CHECKER.search(txt) and re.search(r"\[(tool\.)?(mypy|pyright)", txt, re.I):
            configured = True
            evidence.append(f"{name}:[tool]")
        if STRICT.search(txt):
            strict = True

    # CI: a checker invoked in a workflow, pre-commit hook, or tox env
    pc = repo / ".pre-commit-config.yaml"
    if pc.exists() and CHECKER.search(_read(pc)):
        ci = True
        evidence.append(".pre-commit")
    for wf in list((repo / ".github" / "workflows").glob("*.y*ml"))[:40]:
        if CHECKER.search(_read(wf)):
            ci = True
            evidence.append(f"workflow:{wf.name}")
            break
    tox = repo / "tox.ini"
    if not ci and tox.exists() and CHECKER.search(_read(tox)):
        ci = True
        evidence.append("tox.ini")

    return {"configured": configured or ci, "ci_enforced": ci, "strict": strict,
            "evidence": evidence[:5]}


def main() -> int:
    manifest = json.loads((ROOT / "evals" / "runs" / "real" / "manifest.json").read_text())
    out = {}
    for m in manifest:
        d = Path(m["dir"])
        if d.exists():
            out[m["slug"]] = classify(d)
    n_cfg = sum(1 for v in out.values() if v["configured"])
    n_ci = sum(1 for v in out.values() if v["ci_enforced"])
    n_strict = sum(1 for v in out.values() if v["strict"])
    console.print(f"  {len(out)} projects scanned")
    console.print(f"    checker configured : {n_cfg}")
    console.print(f"    enforced in CI     : {n_ci}")
    console.print(f"    strict mode        : {n_strict}")
    OUT.write_text(json.dumps(out, indent=2))
    console.print(f"[dim]-> {OUT.relative_to(ROOT)}[/dim]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
