# Centrifuge Pricing DOM Structure

> Live crawl: `python scripts/crawl_centrifuge_pricing_dom.py` (set `CENTRIFUGE_EMAIL` / `CENTRIFUGE_PASSWORD`).
> Latest audit reference: `logs/audit-dom-20260707-170849.json` (Users tab), `170858.json` (Audit Logs).

## Tech Stack

- React + **shadcn/ui** (Tailwind CSS) + **Radix UI**
- Icons: **Lucide** (`svg.lucide-*`)
- No Element/Ant/Fluent on Centrifuge pages

## Routes

| Path | Purpose |
|------|---------|
| `/auth` | Login (`#email`, `#password`, `form button[type='submit']`) |
| `/dashboard` | Quotation dashboard |
| `/admin` | Admin console (9 tabs) |

## Admin Navigation Tabs

Button-style tabs (NOT `[role=tab]` on all envs):

```
Users | Buy Rates | Services | Adjustors | Max Txn Combos | Centrifuge | NN Zone | SKU Lookup | Audit Logs
```

Selector: `button.relative.inline-flex.-mb-px:has-text('{tab}')`

## Per-Tab Components

### Users

| Element | Selector |
|---------|----------|
| Search | `input[placeholder*='Search by name, email, or role']` |
| Add User | `button:has-text('Add User')` or `button:has(svg.lucide-plus)` |
| Table | `table` / `tbody tr` |
| Edit | `tbody tr button:has(svg.lucide-pencil)` |
| Reset password | `button:has(svg.lucide-key-round)` |
| Deactivate | `button:has(svg.lucide-user-x)` |
| Delete | `button:has(svg.lucide-trash2)` |
| Sort columns | `thead button:has(svg.lucide-arrow-up-down)` |

### Buy Rates / Services / Adjustors / Max Txn Combos / NN Zone

| Element | Selector |
|---------|----------|
| Table | `table` / `tbody tr` |
| Sort columns | `thead button:has(svg.lucide-arrow-up-down)` |
| Edit | `tbody tr td:last-child button:has(svg.lucide-pencil)` |
| Delete | `tbody tr td:last-child button:has(svg.lucide-trash2)` |
| Add | `button:has(svg.lucide-plus)` or `button:has-text('Add')` |

### Centrifuge / SKU Lookup

| Element | Selector |
|---------|----------|
| Form inputs | `main input`, `form input` |
| SKU search | `main input.flex.h-10` |

### Audit Logs

| Element | Selector |
|---------|----------|
| Search | `input[placeholder*='Search by field, value, or user']` |
| Filter dropdown | `button[role='combobox']` (label: "Filter by Section") |
| View details | `tbody tr button:has(svg.lucide-sticky-note)` |
| Options | `[role='listbox'] [role='option']`, `[data-radix-collection-item]` |

### Dialogs (Add User, etc.)

| Element | Selector |
|---------|----------|
| Container | `[role='dialog']:visible` |
| Inputs | `[role='dialog'] input`, `label[for]` bindings |
| Role combobox | `[role='dialog'] button[role='combobox']` |

## MCP Coverage

| Layer | Path |
|-------|------|
| Executors | `projects/centrifuge_pricing/{page,form,table,modal}_executor.py` |
| Scan profile | `config/scan_profiles/centrifuge_pricing.yaml` |
| Locator profile | `config/locator_profiles/centrifuge_pricing.yaml` |
| Tab scenarios | `tests/fixtures/centrifuge_admin_tab_scenarios.json` |
| Scenario tests | `tests/test_centrifuge_admin_tab_scenarios.py` |

## Known Fixes (2026-07-07)

1. **select 动作** — trimmed 代码缺少 `_locate_form`，导致 `name '_locate_form' is not defined`
2. **搜索框** — 支持 `search input field` 等泛化 label + 各 tab 不同 placeholder
3. **下拉框** — Radix combobox：`button[role='combobox']` + `[data-radix-collection-item]` 选项
4. **图标按钮** — Lucide：`pencil`, `key-round`, `trash2`, `user-x`, `arrow-up-down`, `plus`, `sticky-note`
5. **table click** — `row: "first"` + `column: "Actions"` + icon alias 映射（Deactivate User → `user-x`）
6. **table verify** — 支持 `row: "first"` via `_resolve_table_row`
7. **框架** — 全局 `ACTION_HELPERS` 传递依赖审计（`tests/test_action_helpers_transitive_closure.py`）
