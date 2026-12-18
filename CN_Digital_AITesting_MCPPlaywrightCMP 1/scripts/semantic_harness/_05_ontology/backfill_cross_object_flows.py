"""Backfill parent_page/child_page for pageless cross_object_flows (R2).

Spec: activate-ontology-consumption-layer1 R2 (2026-09-17).

FK-derived flows carry ``parent_page=child_page=''`` by construction
(P-Fix-ValFkNoPath) — the C# FK property reveals the entity relation, not
which FE page renders the child. This script infers the page pair from
three evidence artifacts and writes it back with
``detection_source`` merged to ``[foreign_key, page_map_inferred]`` so the
original FK evidence is preserved (spec 确认点 2).

Join rules (deterministic, no fabrication — 无证据保持为空):

  Rule A (name variant): CamelCase stems of the entity (suffix tokens
    view/input/result/entry/page/accepted/status/create/set stripped)
    match a page's stems via (a) plural-tolerant equality, (b) substring
    containment in the page's joined stems (e.g. ``deal`` ⊂ ``new deal``),
    or (c) a shared prefix of >= 6 chars (``history`` / ``historical``).
  Rule B (page-specific noun): a distinctive entity stem (>= 5 chars)
    appears in page-specific intent_hints targets (nav/menu targets
    excluded); applied only when exactly ONE page matches.

A candidate page must exist in route_inventory AND not be a documented
dead route. Human-curated blocks (``# manual`` comment marker) and flows
that already carry pages are never touched. Flows where only ONE side
resolves are left untouched entirely — P70 cross-page generation requires
both sides, and a partial write would flip the validator's FK skip into a
cross_object_no_path gap (regression guard).

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m semantic_harness._05_ontology.backfill_cross_object_flows \
        --project dealforce [--apply]

Default is dry-run: prints the decision report without writing YAML.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from semantic_harness._00_config.project_config import ProjectConfig

# Entity suffix tokens that carry no page-identity information.
# 'summary'/'analysis' are generic in this app: ExecSummaryView's whole
# identity is 'summary' (VersionSummary is about RFP *versions*) and both
# RfpAnalyzerPage ('+ New Analysis') and QuoteAnalyzerView ('analyzer')
# involve analysis — matching on them produced wrong joins (dry-run audit
# 2026-09-17), so they are stripped like view/input/result.
_ENTITY_SUFFIX_TOKENS = {"view", "input", "result", "entry", "page",
                         "accepted", "status", "create", "set",
                         "summary", "analysis"}
# Page suffix tokens likewise.
_PAGE_SUFFIX_TOKENS = {"page", "view"}


def _split_camel(name: str) -> list[str]:
    return [t.lower() for t in re.findall(r"[A-Z]+(?![a-z])|[A-Z][a-z]+", name or "")]


def _entity_stems(entity: str) -> list[str]:
    return [t for t in _split_camel(entity)
            if t not in _ENTITY_SUFFIX_TOKENS]


def _page_stems(page: str) -> list[str]:
    return [t for t in _split_camel(page) if t not in _PAGE_SUFFIX_TOKENS]


def _plural_eq(a: str, b: str) -> bool:
    return a == b or a.rstrip("s") == b.rstrip("s")


def _name_variant_match(entity: str, page: str) -> str | None:
    """Return the matched stem pair description, or None."""
    e_stems = _entity_stems(entity)
    p_stems = _page_stems(page)
    joined = "".join(p_stems)
    for e in e_stems:
        for p in p_stems:
            if _plural_eq(e, p):
                return f"stem {e}=={p}"
        # (b) containment in joined page stems ('deal' ⊂ 'newdeal'), or
        # (c) shared prefix >= 6 chars ('history'/'historical').
        if len(e) >= 4 and e in joined and e not in p_stems:
            return f"stem {e}⊂{joined}"
        for p in p_stems:
            if len(e) >= 6 and len(p) >= 6 and (
                    e.startswith(p[:6]) or p.startswith(e[:6])):
                return f"prefix {e}~{p}[:6]"
    return None


def _load_route_pages(harness: Path) -> set[str]:
    probe = json.loads(
        (harness / "static_probe_results.json").read_text(encoding="utf-8"))
    return {r.get("page_name", "") for r in probe.get("route_inventory", [])
            if r.get("page_name")}


def _load_page_specific_nouns(harness: Path) -> dict[str, str]:
    """page -> lowercase text of page-specific (non-nav) intent targets."""
    ih = json.loads(
        (harness / "semantic_layer_bundle" / "intent_hints.json")
        .read_text(encoding="utf-8"))
    out: dict[str, str] = {}
    for pg, entries in ih.items():
        texts = []
        for e in entries if isinstance(entries, list) else []:
            tgt = e.get("target") or {}
            anchor = (tgt.get("semantic_locator") or {}).get(
                "container_anchor") or {}
            if anchor.get("section") == "navigation" or tgt.get("type") == "menu":
                continue
            texts.append(str(tgt.get("label") or tgt.get("text") or "").lower())
        out[pg] = " ".join(texts)
    return out


def resolve_page(entity: str, candidate_pages: list[str],
                 page_nouns: dict[str, str]) -> tuple[str, str]:
    """Resolve entity -> (page, evidence) via Rule A then Rule B."""
    # Rule A: name variant.
    a_hits = []
    for pg in candidate_pages:
        m = _name_variant_match(entity, pg)
        if m:
            a_hits.append((pg, m))
    if len(a_hits) == 1:
        return a_hits[0][0], f"name_variant ({a_hits[0][1]})"
    if len(a_hits) > 1:
        return "", f"ambiguous name_variant: {[h[0] for h in a_hits]}"
    # Rule B: unique page-specific noun.
    stems = [s for s in _entity_stems(entity) if len(s) >= 5]
    b_hits: list[str] = []
    matched: list[str] = []
    for pg, text in page_nouns.items():
        if pg not in candidate_pages:
            continue
        hit = [s for s in stems if s in text]
        if hit:
            b_hits.append(pg)
            matched.append(hit[0])
    if len(b_hits) == 1:
        return b_hits[0], f"page_target_noun ({matched[0]})"
    if len(b_hits) > 1:
        return "", f"ambiguous page_target_noun: {b_hits}"
    return "", "no evidence"


def backfill(project: str, apply: bool) -> dict[str, Any]:
    config = ProjectConfig.load(project)
    harness = Path(config.output_dir)
    ontology_path = Path(config.repo_root) / "config" / "scan_profiles" / (
        f"{project}.ontology.yaml")

    route_pages = _load_route_pages(harness)
    # Documented dead routes: excluded from candidates. ScorecardPage is a
    # dead route in the live app (page_remove + matrix exclusion,
    # 2026-09-04 probe) — see dealforce.ontology.yaml
    # deal_view_to_scorecard_view manual note.
    dead_routes = {"ScorecardPage"}
    candidates = sorted(route_pages - dead_routes)
    page_nouns = _load_page_specific_nouns(harness)

    text = ontology_path.read_text(encoding="utf-8")

    # Split flow blocks: '- id: X' line starts a block; block ends at the
    # next '- id:' at column 0 or a top-level key.
    starts = [m.start() for m in re.finditer(r"(?m)^- id: ", text)]
    starts.append(re.search(r"(?m)^[a-zA-Z_]+:", text[starts[-1]:]).start()
                  + starts[-1] if starts else len(text))
    blocks = [(starts[i], starts[i + 1]) for i in range(len(starts) - 1)]

    report: dict[str, Any] = {"project": project, "apply": apply,
                              "candidates": candidates,
                              "dead_routes": sorted(dead_routes),
                              "decisions": [], "written": []}
    new_text = text
    for begin, end in reversed(blocks):  # reversed: offsets stay valid
        block = text[begin:end]
        id_m = re.search(r"- id: (\S+)", block)
        flow_id = id_m.group(1) if id_m else "?"
        if "# manual" in block:
            report["decisions"].append(
                {"flow": flow_id, "action": "skipped_manual"})
            continue
        if "parent_page: ''" not in block and "child_page: ''" not in block:
            report["decisions"].append(
                {"flow": flow_id, "action": "skipped_has_pages"})
            continue
        parent_e = re.search(r"parent_entity: (\S+)", block).group(1)
        child_e = re.search(r"child_entity: (\S+)", block).group(1)
        p_page, p_ev = resolve_page(parent_e, candidates, page_nouns)
        c_page, c_ev = resolve_page(child_e, candidates, page_nouns)
        decision = {"flow": flow_id, "parent_entity": parent_e,
                    "child_entity": child_e, "parent_page": p_page,
                    "parent_evidence": p_ev, "child_page": c_page,
                    "child_evidence": c_ev}
        if not (p_page and c_page):
            decision["action"] = "left_empty_no_full_evidence"
            report["decisions"].append(decision)
            continue
        new_block = block
        new_block = new_block.replace(
            "detection_source: foreign_key",
            "detection_source: [foreign_key, page_map_inferred]")
        new_block = re.sub(
            r"detection_detail: (.*)",
            lambda m: (f"detection_detail: {m.group(1)}; "
                       f"originally=foreign_key; page_evidence="
                       f"parent:{parent_e}->{p_page} via {p_ev}; "
                       f"child:{child_e}->{c_page} via {c_ev}"),
            new_block, count=1)
        new_block = new_block.replace(
            "parent_page: ''", f"parent_page: {p_page}", 1)
        new_block = new_block.replace(
            "child_page: ''", f"child_page: {c_page}", 1)
        new_text = new_text[:begin] + new_block + new_text[end:]
        decision["action"] = "backfilled"
        report["decisions"].append(decision)
        report["written"].append(flow_id)

    backfilled = sum(1 for d in report["decisions"]
                     if d.get("action") == "backfilled")
    report["summary"] = {
        "flows_total": len(blocks),
        "backfilled_page_bearing": backfilled,
        "page_bearing_total": backfilled + 2,  # + 2 pre-existing manual
    }

    if apply:
        ontology_path.write_text(new_text, encoding="utf-8")
        print(f"APPLIED: {backfilled} flow(s) written -> {ontology_path}")
    else:
        print("DRY-RUN (no write). Re-run with --apply to write YAML.")
    print(json.dumps(report["summary"], indent=1))
    for d in report["decisions"]:
        print(f"  {d.get('action'):32s} {d.get('flow')}")
        if d.get("action") == "backfilled":
            print(f"      parent {d['parent_entity']} -> {d['parent_page']}"
                  f"  [{d['parent_evidence']}]")
            print(f"      child  {d['child_entity']} -> {d['child_page']}"
                  f"  [{d['child_evidence']}]")

    report_path = harness / "cross_object_flow_backfill_report.json"
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"report -> {report_path}")
    return report


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--project", required=True)
    ap.add_argument("--apply", action="store_true",
                    help="write changes to the ontology yaml")
    args = ap.parse_args()
    backfill(args.project, apply=args.apply)


if __name__ == "__main__":
    main()
