# Sample fixture — shared vars NOT defined:
#   - _container_first_column is never assigned
#   - _highlight is never defined (no def, no assignment)
# A reference like `await _container_first_column.hover()` would NOT count
# as a definition (it's a usage, not an assignment).
# Used by test_scan_shared_vars_missing.
_other_var = "nothing useful"

async def something_else():
    pass
