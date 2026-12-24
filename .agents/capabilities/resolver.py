"""Resolve pinned workflow documents for the local agent. No executable plugins."""

import argparse
import hashlib
import http.client
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
UPSTREAM = "MatthiasBurger-Coder/ai-capabilities"
LOCK = HERE / "lock.json"
DEFAULT_SOURCE = PROJECT.parent / "ai-capabilities"
MAX_BYTES = 2 * 1024 * 1024


def digest(data):
    return hashlib.sha256(data).hexdigest()


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate key: {key}")
        result[key] = value
    return result


def read_json(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def check_revision(revision):
    if not re.fullmatch("[a-f0-9]{40}", revision):
        raise ValueError("expected an immutable full Git commit ID")


def check_path(path):
    if path == "guards/python/.importlinter" or re.fullmatch(r"(guards|guidelines|ci|skills/principal-coding-guard)/(?:[a-z]+/)?[.]?[A-Za-z0-9_-]+(?:[.][a-z]+)+", path):
        return
    if not re.fullmatch(r"workflows/(?:[A-Za-z0-9_-]+/)+[A-Za-z0-9_-]+\.(md|adoc)", path):
        raise ValueError(f"invalid workflow path: {path}")


def git(source, *args):
    return subprocess.check_output(
        ["git", "--no-replace-objects", "-C", str(source), *args],
        env={**os.environ, "GIT_NO_LAZY_FETCH": "1"},
    )


def fetch(revision, path, source, online):
    if source is not None:
        return git(source, "cat-file", "blob", f"{revision}:{path}")
    if not online:
        raise ValueError(f"cache miss: {path}. Supply --source or permit --online")
    client = http.client.HTTPSConnection("raw.githubusercontent.com", timeout=20)
    try:
        client.request("GET", f"/{UPSTREAM}/{revision}/{path}")
        response = client.getresponse()
        if response.status != 200:
            raise ValueError(f"retrieval failed: HTTP {response.status} for {path}")
        return response.read(MAX_BYTES + 1)
    finally:
        client.close()


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        except OSError:
            handle.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def closure(routes, requested, files):
    ordered = {}
    visiting = set()
    visited = set()

    def visit(name):
        if name in visiting:
            raise ValueError(f"cyclic dependency at {name}")
        if name in visited:
            return
        if name not in routes:
            raise ValueError(f"unknown route: {name}")
        visiting.add(name)
        entry = routes[name]
        for dep in entry["requires"]:
            visit(dep)
        for path in entry["files"]:
            check_path(path)
            if path not in files or not re.fullmatch("[a-f0-9]{64}", files[path]):
                raise ValueError(f"missing or invalid pin: {path}")
            ordered[path] = files[path]
        visiting.remove(name)
        visited.add(name)

    for name in requested:
        visit(name)
    if not ordered:
        raise ValueError("empty selection")
    return ordered


def encode(obj):
    return (json.dumps(obj, sort_keys=True, indent=2) + "\n").encode()


def propose(source, revision, routes):
    check_revision(revision)
    if git(source, "cat-file", "-t", revision).strip() != b"commit":
        raise ValueError("pin a commit, not a tag or tree")
    paths = {path for route in routes.values() for path in route["files"]}
    files = {}
    for path in sorted(paths):
        check_path(path)
        data = fetch(revision, path, source, False)
        data.decode("utf-8")
        if not data or len(data) > MAX_BYTES:
            raise ValueError(f"invalid document size: {path}")
        files[path] = digest(data)
    closure(routes, routes, files)
    return {"schema": 1, "source": UPSTREAM, "revision": revision, "files": files}


def pointer(cache):
    return cache / "active" / (digest(os.fsencode(PROJECT)) + ".json")


def active_routes(cache, routes, lock):
    saved = read_json(pointer(cache))
    names = saved["routes"]
    expected = {**lock, "files": closure(routes, names, lock["files"]), "routes": names}
    if saved != expected:
        raise ValueError("active selection differs from the current lock or profile")
    return names


def resolve(routes, names, lock, cache, source=None, online=False, read_only=False):
    if lock["schema"] != 1 or lock["source"] != UPSTREAM:
        raise ValueError("unsupported schema or source")
    revision = lock["revision"]
    check_revision(revision)
    pins = closure(routes, names, lock["files"])
    documents = {}
    missing = {}
    for path, expected in pins.items():
        blob = cache / "objects" / expected
        if blob.is_file():
            data = blob.read_bytes()
        else:
            data = fetch(revision, path, source, online)
            missing[blob] = data
        if not data or len(data) > MAX_BYTES or digest(data) != expected:
            raise ValueError(f"integrity failure: {path}")
        documents[path] = data.decode("utf-8")
    if not read_only:
        for blob, data in missing.items():
            atomic(blob, data)
        # One pointer per worktree. Only publish after the entire selection verified.
        selection = {**lock, "files": pins, "routes": names}
        atomic(pointer(cache), encode(selection))
    return documents


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("routes", nargs="*", help="local skill names or route IDs")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--source", type=Path, help="trusted local ai-capabilities checkout")
    mode.add_argument("--online", action="store_true", help="allow pinned public GitHub reads")
    mode.add_argument("--offline", action="store_true", help="verified cache only")
    mode.add_argument("--active", action="store_true", help="read the current verified selection offline")
    parser.add_argument("--read-only", action="store_true", help="no cache or activation writes")
    parser.add_argument("--list", action="store_true", help="show local bindings only")
    parser.add_argument("--pin", metavar="COMMIT", help="update lock for review using --source")
    args = parser.parse_args()
    profile = read_json(HERE / "routes.json")
    routes = profile["routes"]
    aliases = profile["skills"]
    if args.list:
        print(encode(profile).decode(), end="")
        return
    if args.pin:
        if not args.source or args.routes or args.read_only:
            parser.error("--pin requires --source and no route or read-only flag")
        for route in aliases.values():
            if route not in routes:
                raise ValueError(f"unknown route: {route}")
        atomic(LOCK, encode(propose(args.source, args.pin, routes)))
        print("Review lock.json before adoption. No selection has been activated.")
        return
    if not args.routes and not args.active:
        parser.error("select a route or use --list")
    names = [aliases.get(name, name) for name in args.routes]
    source = args.source
    if source is None and not args.offline and not args.online and (DEFAULT_SOURCE / ".git").exists():
        source = DEFAULT_SOURCE
    cache = Path(os.environ.get("AI_CAPABILITIES_CACHE", Path.home() / ".cache" / "ai-capabilities"))
    lock = read_json(LOCK)
    if args.active:
        if args.routes:
            parser.error("--active does not accept a replacement selection")
        names = active_routes(cache, routes, lock)
        source = None
    documents = resolve(routes, names, lock, cache, source, args.online, args.read_only or args.active)
    for path, content in documents.items():
        print(f"## {UPSTREAM}@{lock['revision']} / {path}\n\n{content}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError, http.client.HTTPException) as error:
        sys.exit(
            f"Shared workflow unavailable: {error}. Stop before execution. "
            "Verify the reviewed lock and retry with a fresh private "
            "AI_CAPABILITIES_CACHE and --source pointing to the trusted checkout."
        )
