"""Audit modules wired into the pipeline as deterministic quality gates.

ontology_freshness_audit → pipeline stage ``ontology_audit``, running
immediately BEFORE case_generator (spec:
close-quality-loop-hint-gate-and-ontology-freshness, P2-A). It diffs
element_registry.json against the latest runtime_dom_inventory.json and
fails the pipeline when registry/census drift exceeds the threshold.
"""
