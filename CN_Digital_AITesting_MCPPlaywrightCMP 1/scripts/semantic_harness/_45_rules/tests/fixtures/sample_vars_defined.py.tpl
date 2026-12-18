# Sample fixture — shared vars ARE defined:
#   - _container_first_column = page.locator(...)  (module-level assignment)
#   - async def _highlight(el):                     (function definition)
# Used by test_scan_shared_vars_defined.
_container_first_column = page.locator(".first-col")

async def _highlight(el):
    await el.highlight()
