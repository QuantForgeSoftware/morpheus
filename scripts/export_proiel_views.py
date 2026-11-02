#!/usr/bin/env python3
"""Export/verify immutable PUBLIC surface views and mandatory loss reports.

These PROIEL-labeled columns are not a certified UD treebank or editor exchange.
Default loss-policy=error refuses any recorded graph/feature loss; explicit
surface policy allows it and records every affected identity. Originals and
existing bundles are never overwritten.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "python"))
from morpheus_toolkit.proiel_views import export_bundle, verify_bundle  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    export = commands.add_parser("export")
    export.add_argument("--xml", required=True, type=Path)
    export.add_argument("--out-dir", required=True, type=Path)
    export.add_argument("--format", choices=["conllu", "conllx"], default="conllu")
    export.add_argument("--loss-policy", choices=["error", "surface"], default="error")
    verify = commands.add_parser("verify")
    verify.add_argument("--xml", required=True, type=Path)
    verify.add_argument("bundle", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "export":
            result = export_bundle(args.xml, args.out_dir, format=args.format, loss_policy=args.loss_policy)
        else:
            result = verify_bundle(args.xml, args.bundle)
        print(json.dumps(result, sort_keys=True))
        return 0
    except (OSError, ValueError, KeyError, TypeError, ET.ParseError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
