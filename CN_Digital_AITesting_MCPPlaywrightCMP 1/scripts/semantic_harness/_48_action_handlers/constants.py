"""Constants — button label aliases and keyword tables.

Extracted from scenario_templates.py L601-607 to provide a single source
of truth for button-finding keywords used by all Action Handlers.
"""
from __future__ import annotations

# ── Button keyword tables (checked in priority order) ──────────────────────

# Modal-opener buttons: New, Add, Create, Upload, Import.
# NOTE: "Edit" is deliberately excluded — it opens row-level edit, not the
# page-level create/add form. Including it caused P1/P5/P16 to pick 'Edit'
# as the create-button, opening the wrong form.
MODAL_OPENER_KEYWORDS: tuple = ("New", "Add", "Create", "Upload", "Import")

# Submit/save buttons: Save, Submit, OK, Confirm, Create, Update, Next, Publish.
SUBMIT_KEYWORDS: tuple = (
    "Save", "Submit", "OK", "Confirm", "Create", "Update", "Next", "Publish",
)

# Cancel/close buttons: Cancel, Close, Discard, No.
CANCEL_KEYWORDS: tuple = ("Cancel", "Close", "Discard", "No")

# Delete buttons: Delete, Remove.
DELETE_KEYWORDS: tuple = ("Delete", "Remove")

# Edit buttons: Edit, Modify.
EDIT_KEYWORDS: tuple = ("Edit", "Modify")

# ── Default expectation strings ────────────────────────────────────────────

DEFAULT_NAVIGATE_EXPECTATION = "{page} page loads"
DEFAULT_FORM_OPEN_EXPECTATION = "Form/Modal opens with input fields visible"
DEFAULT_FORM_CLOSE_EXPECTATION = "Form/Modal closes without saving"
DEFAULT_FILL_EXPECTATION = "Field accepts input or shows validation error"
DEFAULT_SUBMIT_EXPECTATION = "Form submits successfully"
DEFAULT_SEARCH_EXPECTATION = "Search results are filtered"
DEFAULT_DELETE_EXPECTATION = "Row is removed from the table"
