"""Exact command grammar and installation binding for on-demand updates."""
from argparse import ArgumentParser, Namespace
from collections.abc import Sequence
import re


def parse_update(tokens: Sequence[str], args: Namespace) -> Namespace:
    parser = ArgumentParser(prog="tsw update", allow_abbrev=False,
                            description="Preview by default. Use --live to review and confirm changes.")
    parser.add_argument("service", nargs="?")
    parser.add_argument("--all", action="store_true", help="Select eligible installed applications.")
    parser.add_argument("--to", help="Select one exact reviewed target.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true")
    mode.add_argument("--preview", action="store_true")
    parser.add_argument("--approve-live", action="store_true")
    parser.add_argument("--recover", action="store_true")
    parser.add_argument("--json", action="store_true")
    if "--check" in tokens:
        if list(tokens) not in (["--check"], ["--check", "--json"]):
            parser.error("expected update --check [--json]")
        from tiny_swarm_world.infrastructure.adapters.cli.registry import CLI_WORKFLOWS_BY_KEY

        args.check = True
        args.json = "--json" in tokens
        args.workflow_namespace = "update"
        args.workflow_action = "--check"
        args.workflow = CLI_WORKFLOWS_BY_KEY[("update", "--check")]
        args.selection_preview = False
        return args
    flags = [token for token in tokens if token.startswith("-")]
    if len(flags) != len(set(flags)) or any("=" in token or token == "--" for token in flags):
        parser.error("Use each option once and pass the target separately.")
    options = parser.parse_args(tokens)
    if options.all and (options.service or options.to):
        parser.error("--all cannot be combined with a service or target")
    if options.approve_live and not options.live:
        parser.error("--approve-live requires --live")
    if options.recover and options.to and options.service:
        parser.error("--recover uses the recorded target")
    for value in (options.service, options.to):
        if value is not None and not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{0,99}", value):
            parser.error("Expected a canonical service or release identifier.")
    args.workflow = None
    args.workflow_namespace = "update"
    args.workflow_action = "--all" if options.all else options.service
    args.live = options.live
    args.preview = not options.live
    args.approve_live = options.approve_live
    args.recover = options.recover
    args.json = options.json
    args.to = options.to
    return args
