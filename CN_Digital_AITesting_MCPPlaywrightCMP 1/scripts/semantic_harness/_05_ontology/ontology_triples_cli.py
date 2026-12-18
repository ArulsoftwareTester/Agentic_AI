"""Ontology triples CLI — load ontology.yaml and output triples or full ontology as JSON.

Usage:
    python -m semantic_harness._05_ontology.ontology_triples_cli --project {name} [--json] [--full]

Outputs:
    Default (--json): the unified triple list (subject-predicate-object) derived
    from the ontology via Ontology.to_triples(). Used by the C# backend
    GET /api/ontology/triples endpoint.

    --full: the complete ontology as JSON (entity_hierarchy, core_flows,
    test_data_naming, triples, scenario_templates, industry) plus the
    `write_permissions` section inlined when the ontology's
    `write_permissions_ref` resolves to a valid permission matrix. Used by the
    C# backend OntologyBLL.LoadAsync when the YAML file cannot be parsed as
    JSON (hand-written YAML files with comments/YAML syntax).

Exit codes:
    0 — success, JSON printed to stdout
    1 — ontology file not found or invalid
    2 — unexpected error
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Ensure semantic_harness is importable when run as a module from CMP root.
_here = Path(__file__).resolve().parent
if str(_here.parent) not in sys.path:
    sys.path.insert(0, str(_here.parent))

from semantic_harness._05_ontology.ontology_loader import (  # noqa: E402
    load_ontology,
    ontology_full_payload,
)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Load ontology.yaml and output triples or full ontology as JSON"
    )
    parser.add_argument(
        "--project", required=True, help="Project name (e.g., oneforma)"
    )
    parser.add_argument(
        "--json",
        action="store_true",
        default=True,
        help="Output as JSON to stdout (default: on)",
    )
    parser.add_argument(
        "--full",
        action="store_true",
        help="Output full ontology as JSON (instead of just triples). "
             "Used by C# LoadAsync when JSON parser cannot handle hand-written YAML.",
    )
    args = parser.parse_args()

    ontology = load_ontology(args.project)
    if ontology is None:
        print(
            json.dumps(
                {
                    "tag": 0,
                    "message": f"Ontology not found or invalid for project '{args.project}'",
                }
            )
        )
        return 1

    if args.full:
        # Output full ontology as JSON. ontology_full_payload is the single
        # payload-assembly point: Pydantic dump (persisted fields, including
        # write_permissions_ref) + the COMPUTED write_permissions section
        # inlined when the referenced matrix resolves. The section is payload-
        # only — it is never written back into the ontology YAML.
        full_data = ontology_full_payload(ontology)
        output = {
            "tag": 1,
            "message": f"Full ontology for project '{args.project}'",
            "data": full_data,
        }
    else:
        # Output triples (default behavior).
        triples = ontology.to_triples()
        output = {
            "tag": 1,
            "message": f"{len(triples)} triple(s) from ontology '{args.project}'",
            "data": [
                {
                    "subject": t.subject,
                    "predicate": t.predicate.value
                    if hasattr(t.predicate, "value")
                    else str(t.predicate),
                    "object": t.object,
                    **({"attributes": t.attributes} if t.attributes else {}),
                }
                for t in triples
            ],
        }
    print(json.dumps(output, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
