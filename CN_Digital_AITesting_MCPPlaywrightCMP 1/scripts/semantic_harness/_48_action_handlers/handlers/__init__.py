"""Action Handlers — each produces 1-N standardized step dicts.

Phase 1 (P0): navigate, fill_field, verify_result.
Phase 2 (P1): open_form, submit_form, close_form, select_row,
              search_filter, delete_entity, sort_column, switch_tab,
              upload_file.
"""
from __future__ import annotations
