"""Validate and optionally install the Hermes department profiles.

Profile creation uses `hermes profile create` (see the profiles guide). The
overlay YAML is copied beside the profile config; it is not written over
config.yaml, because a partial overwrite would drop the model and keys Hermes
already saved.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

PROFILES = (
    {
        "name": "factory-orchestrator",
        "description": "Coordinates research, R&D, and the mandatory security gate. Paper mode only.",
    },
    {
        "name": "factory-research",
        "description": "Scouts public meme and prediction-market data. Does not trade.",
    },
    {
        "name": "factory-rnd",
        "description": "Turns research briefs into paper designs. Does not deploy tokens.",
    },
    {
        "name": "factory-security",
        "description": "Runs the factory security gate. Cannot approve a failed design.",
    },
)

SKILLS = (
    "factory-orchestrator",
    "factory-research",
    "factory-design",
    "factory-security",
)


def repo_root(start: Path | None = None) -> Path:
    root = (start or Path.cwd()).resolve()
    for candidate in [root, *root.parents]:
        if (candidate / "hermes" / "profiles").is_dir() and (candidate / "factory").is_dir():
            return candidate
    return root


def validate(root: Path) -> list[str]:
    problems = []
    for profile in PROFILES:
        base = root / "hermes" / "profiles" / profile["name"]
        soul = base / "SOUL.md"
        overlay = base / "overlay.yaml"
        if not soul.is_file():
            problems.append(f"missing {soul}")
        if not overlay.is_file():
            problems.append(f"missing {overlay}")
            continue
        text = overlay.read_text(encoding="utf-8")
        if "sk-" in text or "BEGIN PRIVATE KEY" in text or "api_key:" in text.lower():
            problems.append(f"{overlay} looks like it contains a secret")
        if "__FACTORY_ROOT__" not in text:
            problems.append(f"{overlay} is missing the __FACTORY_ROOT__ placeholder")
    for skill in SKILLS:
        path = root / ".hermes" / "skills" / skill / "SKILL.md"
        if not path.is_file():
            problems.append(f"missing {path}")
            continue
        front = path.read_text(encoding="utf-8").split("---", 2)
        if len(front) < 3 or f"name: {skill}" not in front[1]:
            problems.append(f"{path} frontmatter must set name: {skill}")
    cron = root / "hermes" / "cron" / "factory-paper-daily.md"
    if not cron.is_file() or "--no-agent" not in cron.read_text(encoding="utf-8"):
        problems.append("scheduled-run example must include a no-agent cron")
    script = root / "hermes" / "scripts" / "factory-paper-pipeline.py"
    if not script.is_file():
        problems.append(f"missing {script}")
    return problems


def sync(apply: bool = False, root: Path | None = None) -> int:
    root = repo_root(root)
    problems = validate(root)
    if problems:
        print("factory hermes sync: template check failed")
        for problem in problems:
            print(f"  {problem}")
        return 1
    print(f"factory hermes templates ok in {root}")
    print("Departments are Hermes profiles. Create them after `hermes setup` so they inherit the model and provider keys.")
    print("Merge each hermes/profiles/<name>/overlay.yaml into that profile's config.yaml.")
    print("Do not put API keys in the overlay. Keys belong in ~/.hermes/.env via `hermes config set`.")
    for profile in PROFILES:
        print(f"  hermes profile create {profile['name']} --description \"{profile['description']}\"")
    print("Then, on the orchestrator only (Hermes >= 0.22.5):")
    print("  hermes -p factory-orchestrator plugins install advanced-delegation")
    print("Trust is not required when skills are loaded through skills.external_dirs in the overlay.")
    print("Scheduled paper run (no model tokens): see hermes/cron/factory-paper-daily.md")
    if not apply:
        print("Dry run. Pass --apply to copy SOUL.md, the overlay, and the cron script into ~/.hermes/profiles when `hermes` is on PATH.")
        return 0
    hermes = shutil.which("hermes")
    if not hermes:
        print("factory hermes sync: `hermes` is not on PATH. Install it, then re-run with --apply.")
        return 1
    home = Path.home() / ".hermes" / "profiles"
    for profile in PROFILES:
        name = profile["name"]
        probe = subprocess.run(
            [hermes, "profile", "show", name],
            check=False,
            capture_output=True,
            text=True,
        )
        if probe.returncode != 0:
            created = subprocess.run(
                [hermes, "profile", "create", name, "--description", profile["description"]],
                check=False,
            )
            if created.returncode != 0:
                print(f"factory hermes sync: could not create profile {name}")
                return created.returncode
        destination = home / name
        destination.mkdir(parents=True, exist_ok=True)
        source = root / "hermes" / "profiles" / name
        shutil.copy(source / "SOUL.md", destination / "SOUL.md")
        overlay = (source / "overlay.yaml").read_text(encoding="utf-8").replace("__FACTORY_ROOT__", str(root))
        (destination / "factory-overlay.yaml").write_text(overlay, encoding="utf-8")
        print(f"  wrote {destination / 'SOUL.md'}")
        print(f"  wrote {destination / 'factory-overlay.yaml'} (merge into config.yaml; config.yaml was left in place)")
    script_src = (root / "hermes" / "scripts" / "factory-paper-pipeline.py").read_text(encoding="utf-8")
    script_src = script_src.replace("__FACTORY_ROOT__", str(root))
    script_dir = home / "factory-orchestrator" / "scripts"
    script_dir.mkdir(parents=True, exist_ok=True)
    script_path = script_dir / "factory-paper-pipeline.py"
    script_path.write_text(script_src, encoding="utf-8")
    script_path.chmod(0o755)
    print(f"  wrote {script_path}")
    print("Next: merge factory-overlay.yaml into each profile config.yaml, install advanced-delegation on the orchestrator, then start the gateway before cron fires.")
    return 0
