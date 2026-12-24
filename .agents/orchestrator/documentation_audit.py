"""Check the engineering workflow index and its local entry points offline."""

import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PART = Path("documentation/handbook/05-development")
PROCESS = PART / "process"
AUDIT = PROCESS / "skills/audit"
REGISTRY = AUDIT / "skill-registry.json"
OWNERS = AUDIT / "owner-map.md"
HOST = PROCESS / "verification-state-policy.md"
SKILL = Path(".agents/skills/quality-gate/SKILL.md")
STALE = re.compile(r"\blinux[- ]?only\b|\bonly (?:on )?(?:native )?linux\b|"
                   r"\b(?:skip|ignore|never (?:run|test)) (?:native )?(?:windows|wsl2?)\b", re.I)


def audit(root: Path = ROOT) -> list[str]:
    root = root.resolve()
    issues = []

    def read(path):
        if not (root / path).is_file():
            issues.append(f"{path}: missing file")
            return ""
        return (root / path).read_text(encoding="utf-8")

    def links(path, text):
        found = []
        for url in re.findall(r"\]\(([^)]+)\)", text):
            if url.startswith("https://"):
                continue
            name, _, anchor = url.partition("#")
            target = (root / path.parent / name).resolve()
            if not target.is_relative_to(root) or not target.is_file():
                issues.append(f"{path}: broken link {url}")
                continue
            relative = target.relative_to(root)
            if anchor:
                headings = re.findall(r"^#+ (.+)$", read(relative), re.M)
                if anchor not in {re.sub(r"[^\w -]", "", h.lower()).replace(" ", "-") for h in headings}:
                    issues.append(f"{path}: missing heading {url}")
            found.append((relative, anchor))
        return found

    registry = json.loads(read(REGISTRY))["engineering_workflow"]
    pin = json.loads(read(".agents/capabilities/lock.json"))["revision"]
    index = AUDIT / "skill-registry.md"
    summary = read(index)
    if registry["revision"] != pin or f"/commit/{pin})" not in summary:
        issues.append(f"{REGISTRY}: review pin differs from {index} or lock")
    owner = (OWNERS, "engineering-workflow")
    windows = (HOST, "native-windows-execution")
    if registry["owners"] != f"{OWNERS.as_posix()}#{owner[1]}":
        issues.append(f"{REGISTRY}: owner index mismatch")
    for path in (index, AUDIT / "organigramm.md"):
        if owner not in links(path, read(path)):
            issues.append(f"{path}: missing owner route")

    text = read(OWNERS)
    links(OWNERS, text)
    rows = re.findall(r"^\| \[([^\]]+)\]\(([^)]+)\) \| ([^|]+) \| \[[^]]+\]\(([^)]+)\) \|$", text, re.M)
    counts = Counter(label for label, *_ in rows)
    if counts != Counter(registry["rules"]) or any(n != 1 for n in counts.values()):
        issues.append(f"{OWNERS}: missing, unexpected or duplicate rule")
    for label, _, name, _ in rows:
        role = name.lower().replace(" ", "-")
        if role == "senior-devops-engineer":
            role = "senior-devops"
        source = root / ".agents/roles" / role
        if not (source.with_suffix(".md").is_file() or (source / "SKILL.md").is_file()):
            issues.append(f"{OWNERS}: ambiguous owner for {label}")
    if not any(url.endswith("/verification-state-policy.md#native-windows-execution")
               and code.endswith("/orchestrator/native_windows.py") for _, url, _, code in rows):
        issues.append(f"{OWNERS}: Windows route mismatch")

    entries = sorted(p.relative_to(root) for p in (root / ".agents/prompts").glob("*.md")) + [SKILL]
    if [p.as_posix() for p in entries] != registry["entrypoints"]:
        issues.append(f"{REGISTRY}: prompt or skill inventory mismatch")
    for path in entries:
        text = read(path)
        if STALE.search(" ".join(text.split())):
            issues.append(f"{path}: conflicting platform instruction")
        if not {owner, windows}.issubset(links(path, text)):
            issues.append(f"{path}: inconsistent workflow route")

    catalogue = PART / "README.adoc"
    content = read(catalogue)
    for path, anchor in (owner, windows):
        if f"link:{{handbook-root}}{path.relative_to('documentation').as_posix()}#{anchor}[" not in content:
            issues.append(f"{catalogue}: missing {path}#{anchor}")
    for path in (catalogue, index):
        if not registry["guide"].endswith("/Tiny-Swarm-World/wiki") or registry["guide"] not in read(path):
            issues.append(f"{path}: missing engineering guide")
    return issues


if __name__ == "__main__":
    problems = audit()
    for problem in problems:
        print(problem)
    raise SystemExit(int(bool(problems)))
