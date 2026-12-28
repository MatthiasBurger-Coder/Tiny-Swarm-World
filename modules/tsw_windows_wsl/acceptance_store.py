"""Publish the derived Markdown first and commit the authoritative JSON last."""
from contextlib import ExitStack
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from .acceptance_audit import SCENARIOS, validated
from .acceptance_evidence import observation_bytes, observation_path


def _markdown(path, report):
    lines = [f'# WSL-13 {report["run"]} · {report["profile"]} · {report["track"]} · {report["verdict"]}',
             "", f'Campaign `{report["campaign"]}`',
             "", f'Candidate `{report["candidate"]}`', "",
             f'Management `{report["management"]}`', "",
             "| UTC | Scenario | Verdict | Missing or failed observations |",
             "|---|---|---|---|"]
    for index, row in enumerate(report["rows"]):
        name = row["scenario"]
        gaps = [k for k in SCENARIOS[name] if row["actual"].get(k) is not True]
        lines.append(f'| [{row["utc"]}](observations/{row["artifact"]}.json) | [{name}]({path.name}#/rows/{index}) | '
                     f'{row["status"]} | {", ".join(gaps)} |')
    if report.get("pending"):
        lines.extend(["", "Checkpoint pending: " + report["pending"]["scenario"]])
    return "\n".join(lines) + "\n"


def _stage(stack, target, content):
    with NamedTemporaryFile(dir=target.parent, delete=False) as handle:
        temp = Path(handle.name)
        stack.callback(temp.unlink, missing_ok=True)
        handle.write(content)
    return temp


def _archive(path, row):
    target = observation_path(path, row)
    target.parent.mkdir(exist_ok=True)
    content = observation_bytes(row)
    try:
        with target.open("xb") as handle:
            handle.write(content)
    except FileExistsError:
        if target.read_bytes() != content:
            raise ValueError("conflicting observation")


def save(path: Path, report, key=None):
    validated(report, key)
    if path.suffix != ".json":
        raise ValueError("JSON path required")
    markdown = path.with_suffix(".md")
    data = json.dumps(report, indent=2, allow_nan=False).encode("utf-8")
    rendered = _markdown(path, report).encode("utf-8")
    with ExitStack() as stack:
        staged = _stage(stack, path, data)
        view = _stage(stack, markdown, rendered)
        backup = _stage(stack, markdown, markdown.read_bytes()) if markdown.exists() else None
        for row in report["rows"]:
            _archive(path, row)
        view.replace(markdown)
        try:
            staged.replace(path)
        except OSError:
            if backup is None:
                markdown.unlink(missing_ok=True)
            else:
                backup.replace(markdown)
            raise
