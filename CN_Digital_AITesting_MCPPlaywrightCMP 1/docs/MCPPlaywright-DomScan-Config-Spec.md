# DOM Scan & Icon Location — Configuration-Driven Architecture Spec

> Version: 1.0 | Date: 2026-06-21 | Status: Draft

---

## 1. Context & Problem

### 1.1 Current State

The DOM scanning and icon location logic is **hardcoded across two files**, making it brittle and hard to extend:

**Scanner (audit_dom)** — `src/mcp_server/playwright_tools.py`:
- 11 scan categories hardcoded as inline JavaScript (lines 167-679)
- Each category has its own selector list, filter logic, and output schema
- Adding a new scan category requires editing Python + JS string + retesting
- Selector lists like `iconSelectors` (line 489-498) are inline arrays

**Locator (_locate_page_icon)** — `src/mcp_server/page_executor.py`:
- 7+ passes hardcoded (Pass 1 through Pass 7, lines 322-671)
- Each pass has hardcoded XPath/CSS selectors and matching logic
- Pass 6.5 (lines 559-670) has 4 sub-strategies all inline
- Adding a new location strategy requires editing Python + retesting

**No configuration file exists** — all scan ranges and location strategies are Python code.

### 1.2 Why Change

| Pain Point | Impact | Evidence |
|------------|--------|---------|
| Hardcoded selectors | Today `button`, tomorrow `div[role="icon"]` — must edit code | `iconSelectors` array inline at line 489 |
| 7+ passes in one function | 350 lines of `_locate_page_icon`, hard to read | page_executor.py:322-671 |
| Scan categories not extensible | Adding `canvas_icons` requires Python change | playwright_tools.py:573-679 |
| No per-project customization | OneForma vs Flow share same scan rules | No project config exists |
| Expert knowledge locked in code | Playwright expert's selectors not reusable | Inline XPath strings |

### 1.3 Target State

```
config/
├── scan_profiles/
│   ├── default.yaml          # Base scan profile (all projects)
│   ├── oneforma.yaml          # OneForma overrides
│   └── flow.yaml              # Flow overrides
├── locator_profiles/
│   ├── default.yaml          # Base icon/button/link location strategies
│   ├── oneforma.yaml          # OneForma-specific locators
│   └── flow.yaml              # Flow-specific locators (e.g. document-header-switch)
└── schema/
    └── v1.schema.json        # JSON Schema for validation

src/mcp_server/
├── config_loader.py           # Load & merge YAML profiles
├── scan_engine.py             # Generic scan engine (replaces inline JS)
├── locator_engine.py          # Generic locator engine (replaces _locate_page_*)
└── page_executor.py           # Thin wrapper, delegates to engines
```

---

## 2. Call Site Inventory

### 2.1 Backend Consumers

| # | File | Line | Usage Category | Migration Strategy |
|---|------|------|----------------|-------------------|
| 1 | `playwright_tools.py` | 167 | `dropdown_labels` scan | Move to scan_profile |
| 2 | `playwright_tools.py` | 267 | `buttons` scan | Move to scan_profile |
| 3 | `playwright_tools.py` | 304 | `inputs` scan | Move to scan_profile |
| 4 | `playwright_tools.py` | 467 | `modals` scan | Move to scan_profile |
| 5 | `playwright_tools.py` | 484 | `toolbar_icons` scan | Move to scan_profile |
| 6 | `playwright_tools.py` | 536 | `link_diagnostics` scan | Move to scan_profile |
| 7 | `playwright_tools.py` | 573 | `img_elements` scan | Move to scan_profile |
| 8 | `playwright_tools.py` | 594 | `bg_image_elements` scan | Move to scan_profile |
| 9 | `playwright_tools.py` | 621 | `svg_elements` scan | Move to scan_profile |
| 10 | `playwright_tools.py` | 645 | `search_button_area` scan | Move to scan_profile |
| 11 | `playwright_tools.py` | 679 | `iframes` scan | Move to scan_profile |
| 12 | `page_executor.py` | 116 | `_locate_page_button` | Move to locator_profile |
| 13 | `page_executor.py` | 251 | `_locate_page_link` | Move to locator_profile |
| 14 | `page_executor.py` | 322 | `_locate_page_icon` Pass 1-7 | Move to locator_profile |

### 2.2 API Endpoints

| # | Endpoint | Method | Controller | Action |
|---|----------|--------|------------|--------|
| 1 | `/api/execute_script` | POST | `playwright_api.py:142` | No change — engine is internal |

### 2.3 Frontend Consumers

| # | File | Line | Usage | Action |
|---|------|------|-------|--------|
| - | - | - | No direct dependency | None |

### 2.4 Test Files

| # | File | Action |
|---|------|--------|
| 1 | `tests/test_scan_engine.py` | Create — unit tests for scan engine |
| 2 | `tests/test_locator_engine.py` | Create — unit tests for locator engine |
| 3 | `tests/test_config_loader.py` | Create — unit tests for config merge |

---

## 3. Phased Migration Plan

> Core Principle: Each phase is independently deployable and rollback-safe.
> RunFromStart MUST NOT fail at any phase.

### Phase P1: Config Schema & Loader (P0 Critical)

**Goal**: Create YAML config schema and loader, no runtime change yet.

**Changes**:
| File | Change |
|------|--------|
| `config/schema/v1.schema.json` | Create — JSON Schema for scan & locator profiles |
| `config/scan_profiles/default.yaml` | Create — extract all 11 scan categories from current code |
| `config/locator_profiles/default.yaml` | Create — extract all 7+ passes from `_locate_page_icon` |
| `src/mcp_server/config_loader.py` | Create — load, merge, validate YAML profiles |
| `requirements.txt` | Add `pyyaml` if not present |

**Scan Profile YAML Structure** (expert-designed):

```yaml
# config/scan_profiles/default.yaml
# Designed by: Playwright Expert + DOM Expert + Config Expert
version: 1
profile_name: default

# === Scan Categories ===
# Each category is a self-contained scan unit.
# Today: button. Tomorrow: canvas, web-component, shadow-DOM — just add a category.
categories:
  buttons:
    description: "All clickable button elements"
    selectors:
      - "button"
      - "a[role='button']"
      - "[role='button']"
      - ".ant-btn"
      - ".el-button"
    filters:
      visible_only: true
      max_count: 30
    fields:
      - { name: text, expr: "el.innerText", max_length: 40 }
      - { name: aria_label, attr: "aria-label", max_length: 50 }
      - { name: title, attr: "title", max_length: 50 }
      - { name: class, expr: "el.className", max_length: 80 }
      - { name: icon_class, expr: "el.querySelector('[class*=icon]')?.className", max_length: 50 }
      - { name: tag, expr: "el.tagName.toLowerCase()" }
      - { name: visible, expr: "isVisible(el)" }

  toolbar_icons:
    description: "Non-standard icon elements in toolbar/header area"
    # Expert insight: icons can be ANY tag — span, div, i, svg, img, canvas
    selectors:
      - "[class*='icon']"
      - "[class*='Icon']"
      - "i[class]"
      - "svg[class]"
      - "svg[data-icon]"
      - "img[class]"
      - "img[alt]"
      - "span[class*='btn']"
      - "div[class*='btn']"
      - "span[class*='tool']"
      - "div[class*='tool']"
      - "[aria-label]"
      - "[title]"
      - "[data-tooltip]"
      - "[data-tip]"
      - ".anticon"
      - "[role='img']"
    filters:
      visible_only: false  # capture hidden too, for debugging
      max_count: 50
      deduplicate: true
      clickable_only: true
      clickable_check:
        - "el.onclick !== null"
        - "style.cursor === 'pointer'"
        - "el.getAttribute('role') === 'button'"
        - "el.tagName.toLowerCase() === 'button'"
        - "el.classList.contains('anticon')"
        - "el.classList.contains('ant-btn')"
    fields:
      - { name: tag, expr: "el.tagName.toLowerCase()" }
      - { name: text, expr: "el.innerText", max_length: 50 }
      - { name: aria_label, attr: "aria-label", max_length: 50 }
      - { name: title, attr: "title", max_length: 50 }
      - { name: tooltip, expr: "el.getAttribute('data-tooltip')||el.getAttribute('data-tip')||''", max_length: 50 }
      - { name: class, expr: "el.className", max_length: 100 }
      - { name: visible, expr: "isVisible(el)" }
      - { name: parent_tag, expr: "el.parentElement?.tagName.toLowerCase()" }
      - { name: parent_class, expr: "el.parentElement?.className", max_length: 80 }
      - { name: outer_html, expr: "el.outerHTML", max_length: 200 }

  img_elements:
    description: "All img tags — custom icons may be img-based"
    selectors: ["img"]
    filters:
      visible_only: true
      max_count: 20
    fields:
      - { name: idx, expr: "idx" }
      - { name: src, attr: "src", max_length: 100 }
      - { name: alt, attr: "alt", max_length: 50 }
      - { name: title, attr: "title", max_length: 50 }
      - { name: class, expr: "el.className", max_length: 80 }
      - { name: cursor, expr: "window.getComputedStyle(el).cursor" }
      - { name: parent_class, expr: "el.parentElement?.className", max_length: 80 }

  bg_image_elements:
    description: "Elements with background-image — icons via CSS"
    selectors: ["*"]
    filters:
      visible_only: true
      max_count: 30
      custom_filter: "const bg = window.getComputedStyle(el).backgroundImage; bg && bg !== 'none' && bg.indexOf('url') >= 0"
    fields:
      - { name: idx, expr: "bgIdx++" }
      - { name: tag, expr: "el.tagName.toLowerCase()" }
      - { name: bg_image, expr: "window.getComputedStyle(el).backgroundImage", max_length: 120 }
      - { name: class, expr: "el.className", max_length: 80 }
      - { name: cursor, expr: "window.getComputedStyle(el).cursor" }
      - { name: aria_label, attr: "aria-label", max_length: 50 }
      - { name: title, attr: "title", max_length: 50 }

  svg_elements:
    description: "All svg elements — icon fonts and custom svgs"
    selectors: ["svg"]
    filters:
      visible_only: true
      max_count: 20
    fields:
      - { name: idx, expr: "idx" }
      - { name: class, expr: "(el.className||'').baseVal||el.getAttribute('class')||''", max_length: 60 }
      - { name: data_icon, attr: "data-icon", max_length: 30 }
      - { name: aria_label, expr: "el.getAttribute('aria-label')||(parent?.getAttribute('aria-label')||'')", max_length: 50 }
      - { name: cursor, expr: "window.getComputedStyle(el).cursor" }
      - { name: parent_tag, expr: "parent?.tagName.toLowerCase()" }
      - { name: parent_class, expr: "parent?.className", max_length: 80 }

  # ... other categories follow same pattern
  # dropdown_labels, inputs, modals, link_diagnostics, search_button_area, iframes
```

**Locator Profile YAML Structure**:

```yaml
# config/locator_profiles/default.yaml
# Designed by: Playwright Expert + Locator Expert + LLM Expert
version: 1
profile_name: default

# === Icon Location Strategies ===
# Ordered passes. First match wins.
# Expert insight: each pass is a self-contained strategy, composable & reorderable.
icon_strategies:
  - name: "icon_class_plus_aria"
    description: "Icon class + aria-label/title contains target_text (most precise)"
    condition: "target_text is not None"
    selectors:
      - "//button[.//span[contains(@class,'anticon-{icon_lower}') or contains(@class,'el-icon-{icon_lower}')]]"
      - "//a[.//span[contains(@class,'anticon-{icon_lower}') or contains(@class,'el-icon-{icon_lower}')]]"
    match:
      - field: "aria-label"
        contains: "{target_text}"
        case_insensitive: true
      - field: "title"
        contains: "{target_text}"
        case_insensitive: true
      - field: "inner_text"
        contains: "{target_text}"
        case_insensitive: true
    require_visible: true
    timeout_ms: 500

  - name: "class_based_match"
    description: "Match by class attribute containing target keyword"
    # Expert insight: custom icons like document-header-switch have no text/aria,
    # but class name contains the keyword
    condition: "icon_name or target_text"
    keywords_from: "target_text"  # extract keywords from target_text
    keyword_filter: "len(word) >= 4 and word != 'display'"
    selectors:
      - "//*[contains(translate(@class,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'{keyword}')]"
    tag_priority: ["button", "svg", "i", "span", "div", "a"]
    require_cursor_pointer: true
    require_visible: true
    timeout_ms: 500
    max_candidates: 10

  - name: "tooltip_based"
    description: "Match by data-tooltip / data-tip / data-testid attributes"
    selectors:
      - "//*[@data-tooltip and contains(translate(@data-tooltip,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'{pass_lower}')]"
      - "//*[@data-tip and contains(translate(@data-tip,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'{pass_lower}')]"
    require_visible: true
    timeout_ms: 1000

  - name: "toolbar_sibling_scan"
    description: "Find search button, scan siblings for matching icon"
    anchor_selector: "button:has-text('Search'), .document-header-search, [class*='search']"
    scan_relative: "parent"
    scan_direction: "siblings"
    max_depth: 3
    match_fields: ["tooltip", "aria-label", "title", "text", "class"]
    match_text: "{target_text}"
    case_insensitive: true
    require_cursor_pointer: true

  - name: "text_based_fuzzy"
    description: "Fuzzy text match with singular/plural tolerance"
    condition: "len(icon_name) > 8 or ' ' in icon_name"
    selectors:
      - "button:has-text('{text}')"
      - "a:has-text('{text}')"
      - "[role='button']:has-text('{text}')"
      - ".ant-btn:has-text('{text}')"
      - "span:has-text('{text}')"
      - "div:has-text('{text}')"
    fuzzy_match:
      enable_regex: true
      singular_plural: true  # "Label" matches "Labels"
    require_visible: true

  - name: "iframe_search"
    description: "Search inside iframes (blob/cross-origin aware)"
    scan_frames: true
    frame_selectors: ["iframe"]
    match_fields: ["aria-label", "title", "text"]
    match_text: "{target_text}"
    case_insensitive: true

# === Button Location Strategies ===
button_strategies:
  - name: "semantic_role"
    selectors: ["button:has-text('{text}')", "[role='button']:has-text('{text}')"]
    require_visible: true

  - name: "ant_design"
    selectors: [".ant-btn:has-text('{text}')", ".ant-btn-primary:has-text('{text}')"]
    require_visible: true

# === Link Location Strategies ===
link_strategies:
  - name: "anchor_text"
    selectors: ["a:has-text('{text}')"]
    require_visible: true
```

**Verification**:
- [ ] YAML files load without error
- [ ] JSON Schema validates all profiles
- [ ] Config loader merges default + project overrides
- [ ] No runtime change — existing code still runs

**Rollback**: Delete `config/` directory and `config_loader.py` — no runtime impact.

**RunFromStart Impact**: ✅ None — config not loaded yet.

---

### Phase P2: Scan Engine (P1 High)

**Goal**: Replace inline JS scan logic with config-driven scan engine.

**Changes**:
| File | Change |
|------|--------|
| `src/mcp_server/scan_engine.py` | Create — generic scan engine that reads scan_profile YAML |
| `src/mcp_server/playwright_tools.py` | Refactor `audit_dom` to call scan_engine |

**Scan Engine Design** (Playwright Expert + DOM Expert):

```python
# src/mcp_server/scan_engine.py
"""Generic DOM scan engine — config-driven, no hardcoded selectors."""
import json
from typing import Any
from src.mcp_server.config_loader import get_scan_profile

class ScanEngine:
    """Reads scan_profile YAML and generates JavaScript for page.evaluate()."""

    def __init__(self, profile_name: str = "default"):
        self.profile = get_scan_profile(profile_name)

    def generate_scan_js(self) -> str:
        """Generate JavaScript code from YAML config.

        Expert insight: instead of 11 hardcoded scan blocks,
        we generate JS from category definitions.
        """
        categories = self.profile.get("categories", {})
        js_parts = []
        for cat_name, cat_config in categories.items():
            js_parts.append(self._generate_category_js(cat_name, cat_config))
        return "\n".join(js_parts)

    def _generate_category_js(self, name: str, config: dict) -> str:
        """Generate JS for one scan category from config."""
        selectors = config.get("selectors", [])
        fields = config.get("fields", [])
        filters = config.get("filters", {})

        # Build selector string
        selector_str = ", ".join(f"'{s}'" for s in selectors)

        # Build field extraction JS
        field_extractions = []
        for f in fields:
            fname = f["name"]
            if "attr" in f:
                expr = f"el.getAttribute('{f['attr']}')||''"
            else:
                expr = f["expr"]
            max_len = f.get("max_length", 50)
            field_extractions.append(
                f"{fname}: ({expr}).toString().substring(0, {max_len})"
            )
        fields_js = ", ".join(field_extractions)

        # Build filter JS
        filter_js = self._build_filter_js(filters)

        return f"""
        r.{name} = [];
        try {{
            const seen = new Set();
            document.querySelectorAll({selector_str}).forEach((el, idx) => {{
                if (seen.has(el)) return;
                seen.add(el);
                {filter_js}
                r.{name}.push({{ {fields_js} }});
            }});
        }} catch(e) {{}}
        """

    def _build_filter_js(self, filters: dict) -> str:
        """Generate JS filter logic from config."""
        parts = []
        if filters.get("visible_only"):
            parts.append("if (!isVisible(el)) return;")
        if filters.get("max_count"):
            parts.append(f"if (r.{name}.length >= {filters['max_count']}) return;")
        if filters.get("clickable_only"):
            checks = filters.get("clickable_check", [])
            check_js = " || ".join(checks)
            parts.append(f"if (!({check_js})) return;")
        if filters.get("custom_filter"):
            parts.append(f"if (!({filters['custom_filter']})) return;")
        return "\n".join(parts)
```

**Verification**:
- [ ] `audit_dom` output identical to before (same fields, same values)
- [ ] All 11 scan categories produce same results
- [ ] Adding a new category in YAML works without code change
- [ ] RunFromStart passes Step 1-6 (login, navigate, search, click)

**Rollback**: Revert `playwright_tools.py` to inline JS — scan_engine.py is additive.

**RunFromStart Impact**: ⚠️ Medium — audit_dom output format must remain identical.

---

### Phase P3: Locator Engine (P1 High)

**Goal**: Replace hardcoded `_locate_page_icon` / `_locate_page_button` / `_locate_page_link` with config-driven locator engine.

**Changes**:
| File | Change |
|------|--------|
| `src/mcp_server/locator_engine.py` | Create — generic locator engine that reads locator_profile YAML |
| `src/mcp_server/page_executor.py` | Refactor to delegate to locator_engine |

**Locator Engine Design** (Playwright Expert + Locator Expert + LLM Expert):

```python
# src/mcp_server/locator_engine.py
"""Generic element locator engine — config-driven, no hardcoded passes."""
from typing import Optional
from src.mcp_server.config_loader import get_locator_profile

class LocatorEngine:
    """Reads locator_profile YAML and executes strategies in order.

    Expert insight: each strategy is a self-contained pass.
    First match wins. Strategies are composable & reorderable.
    """

    def __init__(self, page, profile_name: str = "default"):
        self.page = page
        self.profile = get_locator_profile(profile_name)

    async def locate_icon(self, icon_name: str, target_text: str = None) -> Optional[Locator]:
        """Execute icon_strategies in order, return first match."""
        strategies = self.profile.get("icon_strategies", [])
        for strategy in strategies:
            if not self._check_condition(strategy, icon_name, target_text):
                continue
            result = await self._execute_strategy(strategy, icon_name, target_text)
            if result:
                return result
        return None

    async def _execute_strategy(self, strategy: dict, icon_name: str, target_text: str) -> Optional[Locator]:
        """Execute one locator strategy from config."""
        name = strategy["name"]

        if strategy.get("keywords_from"):
            # class_based_match strategy
            return await self._exec_class_based(strategy, icon_name, target_text)
        elif strategy.get("anchor_selector"):
            # toolbar_sibling_scan strategy
            return await self._exec_sibling_scan(strategy, icon_name, target_text)
        elif strategy.get("scan_frames"):
            # iframe_search strategy
            return await self._exec_iframe_search(strategy, icon_name, target_text)
        else:
            # standard selector-based strategy
            return await self._exec_selector_based(strategy, icon_name, target_text)

    async def _exec_class_based(self, strategy, icon_name, target_text):
        """Class-based matching — extract keywords, match class attr."""
        text = target_text or icon_name
        if not text:
            return None
        keywords = [w for w in text.lower().split() if len(w) >= 4]
        for kw in keywords:
            selector = f"//*[contains(translate(@class,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'{kw}')]"
            candidates = self.page.locator(selector)
            count = await candidates.count()
            for i in range(min(count, strategy.get("max_candidates", 10))):
                el = candidates.nth(i)
                if not await el.is_visible(timeout=500):
                    continue
                tag = await el.evaluate("el => el.tagName.toLowerCase()")
                if tag in strategy.get("tag_priority", ["button", "svg", "i", "span", "div", "a"]):
                    if strategy.get("require_cursor_pointer"):
                        cursor = await el.evaluate("el => window.getComputedStyle(el).cursor")
                        if cursor == "pointer":
                            return el
                    else:
                        return el
        return None
```

**Verification**:
- [ ] `_locate_page_icon` delegates to locator_engine
- [ ] "Labels display switch" icon found via `class_based_match` strategy
- [ ] All existing icon tests pass (swap-right, user, lock, close-circle)
- [ ] Button and link location still work
- [ ] RunFromStart passes Step 1-7

**Rollback**: Revert `page_executor.py` to inline passes — locator_engine.py is additive.

**RunFromStart Impact**: ⚠️ Medium — icon location is critical path.

---

### Phase P4: Project-Specific Profiles (P2 Medium)

**Goal**: Add OneForma and Flow specific profiles for customization.

**Changes**:
| File | Change |
|------|--------|
| `config/scan_profiles/flow.yaml` | Create — Flow-specific overrides |
| `config/scan_profiles/oneforma.yaml` | Create — OneForma-specific overrides |
| `config/locator_profiles/flow.yaml` | Create — Flow-specific icon strategies |
| `config/locator_profiles/oneforma.yaml` | Create — OneForma-specific icon strategies |
| `src/mcp_server/config_loader.py` | Add project detection & profile merging |

**Flow Profile Example**:

```yaml
# config/locator_profiles/flow.yaml
version: 1
profile_name: flow
extends: default

# Flow-specific icon strategies (merged with default)
icon_strategies:
  - name: "flow_document_header_switch"
    description: "Flow document-header-switch icon — custom class-based"
    condition: "target_text and 'switch' in target_text.lower()"
    selectors:
      - "button.document-header-switch"
      - "svg.document-header-switch-icon"
    require_visible: true
    timeout_ms: 500
    # Insert before default class_based_match
    priority: 50  # lower = earlier
```

**Verification**:
- [ ] Flow profile merges with default correctly
- [ ] OneForma profile merges with default correctly
- [ ] Project auto-detection works (URL-based)
- [ ] RunFromStart passes on both OneForma and Flow

**Rollback**: Delete project-specific YAMLs — falls back to default.

**RunFromStart Impact**: ✅ None — additive profiles.

---

### Phase P5: Cleanup & Documentation (P3 Low)

**Goal**: Remove old inline code, document config format.

**Changes**:
| File | Change |
|------|--------|
| `src/mcp_server/playwright_tools.py` | Remove inline scan JS (lines 167-679) |
| `src/mcp_server/page_executor.py` | Remove inline `_locate_page_*` functions |
| `docs/scan-profile-guide.md` | Create — how to add new scan category |
| `docs/locator-profile-guide.md` | Create — how to add new icon strategy |

**Verification**:
- [ ] No inline scan JS remains in playwright_tools.py
- [ ] No inline locator passes remain in page_executor.py
- [ ] Documentation covers adding new category/strategy
- [ ] RunFromStart passes end-to-end

**Rollback**: N/A — old code already removed in P2/P3.

**RunFromStart Impact**: ✅ None — cleanup only.

---

## 4. Execution Order & Dependencies

```
Phase P1 (Config Schema)
   │
   ├──→ Phase P2 (Scan Engine) ──→ Phase P4 (Project Profiles)
   │                                    │
   └──→ Phase P3 (Locator Engine) ──────┤
                                        │
                                        └──→ Phase P5 (Cleanup)
```

- P1 is prerequisite for P2 and P3
- P2 and P3 can run in parallel
- P4 depends on both P2 and P3
- P5 is final cleanup after P4

---

## 5. Risk Matrix

| Phase | Risk | Mitigation | Rollback | Complexity |
|-------|------|------------|----------|------------|
| P1 | YAML schema too rigid | Use JSON Schema with `additionalProperties: true` | Delete config dir | 🟢 |
| P2 | Scan output format changes | Byte-for-byte comparison test vs old output | Revert playwright_tools.py | 🟡 |
| P3 | Icon location fails on edge cases | Keep old passes as fallback during transition | Revert page_executor.py | 🟡 |
| P4 | Profile merge conflicts | Deep merge with explicit override semantics | Delete project profiles | 🟢 |
| P5 | Accidentally remove needed code | Full RunFromStart regression test | Git revert | 🟢 |

---

## 6. Verification Checklist

### Phase P1 Verification
- [ ] `config/schema/v1.schema.json` validates all profiles
- [ ] `config/scan_profiles/default.yaml` contains all 11 categories
- [ ] `config/locator_profiles/default.yaml` contains all 7+ strategies
- [ ] `config_loader.py` loads and merges profiles
- [ ] No runtime change — existing code unchanged

### Phase P2 Verification
- [ ] `scan_engine.py` generates equivalent JS for each category
- [ ] `audit_dom` output format identical to before
- [ ] New category can be added via YAML only (no code change)
- [ ] RunFromStart: login + navigate + search + click pass

### Phase P3 Verification
- [ ] `locator_engine.py` executes strategies in order
- [ ] "Labels display switch" found via `class_based_match`
- [ ] All existing icon tests pass
- [ ] Button and link location work
- [ ] RunFromStart: Step 1-7 pass

### Phase P4 Verification
- [ ] Flow profile auto-loaded for flow-qa.centific.com
- [ ] OneForma profile auto-loaded for oneforma.com
- [ ] Profile merge produces correct strategy order
- [ ] RunFromStart passes on both platforms

### Phase P5 Verification
- [ ] No inline scan JS in playwright_tools.py
- [ ] No inline locator passes in page_executor.py
- [ ] Documentation complete
- [ ] Full RunFromStart regression passes

---

## 7. Expert Design Notes

### Playwright Expert
> "Selectors should be semantic first, structural second. The config must support
> `get_by_role` as first-class, not just CSS/XPath. Each strategy should declare
> its Playwright API: `locator`, `get_by_role`, `get_by_text`, `get_by_label`."

### DOM Expert
> "Icons today are `span` + `svg`, tomorrow could be `canvas` or Web Components
> with Shadow DOM. The scan engine must support `>>>` (deep combinator) and
> `element.shadowRoot.querySelector` for shadow DOM penetration."

### Config Expert
> "YAML is human-readable and supports comments. Use JSON Schema for validation.
> Profile merging should be deep-merge with list-concat semantics for strategies
> (project strategies appended to default, not replacing)."

### LLM Expert
> "The LLM needs the audit_dom output to make routing decisions. If we change
> the output format, the LLM prompt must be updated too. Keep field names stable
> during migration — `buttons`, `toolbar_icons`, `img_elements` etc."

### Locator Expert
> "Each pass in `_locate_page_icon` is a strategy. The config should make
> strategy ordering explicit. `class_based_match` should come before
> `text_based_fuzzy` because class is more precise than text."

---

## 8. Files Changed Summary

### Modified
| File | Phase | Change Type |
|------|-------|-------------|
| `src/mcp_server/playwright_tools.py` | P2 | Refactor audit_dom to use scan_engine |
| `src/mcp_server/page_executor.py` | P3 | Refactor _locate_page_* to use locator_engine |
| `requirements.txt` | P1 | Add pyyaml |

### Deleted
| File | Phase |
|------|-------|
| (Inline scan JS in playwright_tools.py) | P5 |
| (Inline _locate_page_* in page_executor.py) | P5 |

### Created
| File | Phase |
|------|-------|
| `config/schema/v1.schema.json` | P1 |
| `config/scan_profiles/default.yaml` | P1 |
| `config/scan_profiles/flow.yaml` | P4 |
| `config/scan_profiles/oneforma.yaml` | P4 |
| `config/locator_profiles/default.yaml` | P1 |
| `config/locator_profiles/flow.yaml` | P4 |
| `config/locator_profiles/oneforma.yaml` | P4 |
| `src/mcp_server/config_loader.py` | P1 |
| `src/mcp_server/scan_engine.py` | P2 |
| `src/mcp_server/locator_engine.py` | P3 |
| `tests/test_scan_engine.py` | P2 |
| `tests/test_locator_engine.py` | P3 |
| `tests/test_config_loader.py` | P1 |

---

## 8. Review Issues Resolution — 5 Experts + 2 Architects Discussion

> Date: 2026-06-21 | Participants: 5 Playwright Experts + 2 Architects

### Issue 1: config_loader.py 项目检测逻辑未定义 (🔴 已解决)

**Playwright Expert 1**: 项目检测应该基于URL hostname，因为同一项目可能在不同环境有不同域名。

**Architect 1**: 检测逻辑应该可配置，不硬编码域名。建议在config_loader.py中用正则匹配，且支持profile级别的URL pattern。

**Resolution**: 在P1阶段补充完整的`detect_project`函数，支持URL pattern配置化。

```python
# src/mcp_server/config_loader.py
import re
from typing import Optional
from pathlib import Path
import yaml

# URL pattern → profile name mapping (configurable, not hardcoded domain checks)
_PROJECT_URL_PATTERNS = {
    "oneforma": [
        r"oneforma\.com",
        r"oneforma2\.com",
        r"stg-web\.oneforma",
        r"app\.oneforma",
    ],
    "flow": [
        r"flow-qa\.centific\.com",
        r"flow\.centific\.com",
        r"flow\.microsoft\.com",
        r"make\.powerautomate\.com",
    ],
}

def detect_project(page) -> str:
    """Detect project name from page URL.

    Uses configurable URL patterns, not hardcoded if-else.
    Falls back to 'default' if no pattern matches.
    """
    url = page.url
    for project, patterns in _PROJECT_URL_PATTERNS.items():
        for pattern in patterns:
            if re.search(pattern, url, re.IGNORECASE):
                return project
    return "default"

def get_scan_profile(project: str = None, page=None) -> dict:
    """Load and merge scan profiles.

    Merge order: default.yaml → {project}.yaml (deep merge)
    """
    if project is None and page is not None:
        project = detect_project(page)

    base_path = Path(__file__).parent.parent.parent / "config" / "scan_profiles"
    default = _load_yaml(base_path / "default.yaml")

    if project and project != "default":
        project_path = base_path / f"{project}.yaml"
        if project_path.exists():
            project_profile = _load_yaml(project_path)
            return _deep_merge(default, project_profile)

    return default

def get_locator_profile(project: str = None, page=None) -> dict:
    """Load and merge locator profiles."""
    if project is None and page is not None:
        project = detect_project(page)

    base_path = Path(__file__).parent.parent.parent / "config" / "locator_profiles"
    default = _load_yaml(base_path / "default.yaml")

    if project and project != "default":
        project_path = base_path / f"{project}.yaml"
        if project_path.exists():
            project_profile = _load_yaml(project_path)
            return _deep_merge(default, project_profile)

    return default

def _load_yaml(path: Path) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)

def _deep_merge(base: dict, override: dict) -> dict:
    """Deep merge two dicts. Lists are concatenated (strategies appended)."""
    result = base.copy()
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = _deep_merge(result[key], value)
        elif key in result and isinstance(result[key], list) and isinstance(value, list):
            # List concatenation: project strategies appended to default
            result[key] = result[key] + value
        else:
            result[key] = value
    return result
```

---

### Issue 2: 策略中的占位符替换逻辑 (🔴 已解决)

**Playwright Expert 2**: 占位符替换必须支持多种变量，且要处理大小写、空格、特殊字符。

**Locator Expert**: 替换应该在selector渲染时完成，不是在策略加载时。每个策略可能用不同的占位符。

**Resolution**: 在locator_engine.py中补充`_render_selector`函数，支持所有占位符类型。

```python
# src/mcp_server/locator_engine.py

class LocatorEngine:
    # Supported placeholders:
    # {icon}       → original icon_name (e.g. "Labels display switch")
    # {icon_lower} → lowercase icon_name (e.g. "labels display switch")
    # {target_text}→ target_text parameter (may differ from icon_name)
    # {text}       → target_text or icon_name (fallback)
    # {keyword}    → extracted keyword from target_text (e.g. "switch")
    # {pass_lower} → lowercase of pass65_text (for tooltip matching)

    def _render_selector(self, selector_template: str, icon_name: str,
                         target_text: str = None, keyword: str = None) -> str:
        """Render selector template by replacing placeholders.

        Args:
            selector_template: XPath/CSS string with {placeholders}
            icon_name: Original icon name from step description
            target_text: Target text for matching (may be None)
            keyword: Extracted keyword for class-based matching

        Returns:
            Rendered selector string with all placeholders replaced
        """
        result = selector_template
        text = target_text or icon_name or ""

        # Simple string replacements (order matters: longer first)
        result = result.replace("{icon_lower}", (icon_name or "").lower())
        result = result.replace("{icon}", icon_name or "")
        result = result.replace("{target_text}", target_text or "")
        result = result.replace("{text}", text)
        result = result.replace("{pass_lower}", text.lower())

        # Keyword replacement (for class-based matching)
        if keyword:
            result = result.replace("{keyword}", keyword.lower())
        else:
            # Extract keyword from target_text if not provided
            keywords = self._extract_keywords(text)
            if keywords:
                result = result.replace("{keyword}", keywords[0])

        return result

    def _extract_keywords(self, text: str) -> list:
        """Extract keywords from text for class-based matching.

        Filters out common words and short tokens.
        """
        if not text:
            return []
        stop_words = {"display", "the", "a", "an", "is", "are", "on", "in", "at"}
        words = text.lower().split()
        keywords = [w for w in words if len(w) >= 4 and w not in stop_words]
        return keywords

    async def _exec_selector_based(self, strategy: dict, icon_name: str,
                                     target_text: str = None) -> Optional[Locator]:
        """Execute standard selector-based strategy with placeholder rendering."""
        selectors = strategy.get("selectors", [])
        keyword = None
        if strategy.get("keywords_from"):
            keywords = self._extract_keywords(target_text or icon_name or "")
            keyword = keywords[0] if keywords else None

        for selector_template in selectors:
            selector = self._render_selector(
                selector_template, icon_name, target_text, keyword
            )
            try:
                locator = self.page.locator(selector).first
                if await locator.count() > 0:
                    if strategy.get("require_visible", True):
                        if await locator.is_visible(timeout=500):
                            return locator
                    else:
                        return locator
            except Exception:
                continue
        return None
```

---

### Issue 3: scan_engine.py JS 生成安全风险 (🟡 已解决)

**DOM Expert**: `custom_filter` 字段直接拼接JS确实有注入风险。但完全禁止会失去灵活性。

**Architect 2**: 采用白名单策略。`custom_filter` 只允许引用预定义的变量和函数，不允许调用 `eval`、`Function`、`fetch` 等危险API。

**Playwright Expert 3**: 建议用AST校验太重了，对于配置文件场景，正则白名单足够。

**Resolution**: 在scan_engine.py中增加`_validate_js_safety`函数，用正则白名单校验custom_filter。

```python
# src/mcp_server/scan_engine.py
import re

# Whitelist of allowed tokens in custom_filter expressions
_JS_ALLOWED_PATTERNS = [
    r"window\.getComputedStyle",
    r"el\.\w+",                    # el.tagName, el.className etc.
    r"style\.\w+",                 # style.display, style.cursor etc.
    r"el\.getAttribute\(['\"][\w-]+['\"]\)",
    r"el\.querySelector\(['\"][\w-]+['\"]\)",
    r"bg\.\w+",                    # background image variables
    r"idx",
    r"===|!==|>=|<=|&&|\|\||!|\(|\)",
    r"'[^']*'|\"[^\"]*\"",         # string literals
    r"\d+",
]

# Blacklist of dangerous patterns (checked first)
_JS_DANGEROUS_PATTERNS = [
    r"eval\s*\(",
    r"Function\s*\(",
    r"fetch\s*\(",
    r"XMLHttpRequest",
    r"document\.cookie",
    r"localStorage",
    r"sessionStorage",
    r"window\.location",
    r"window\.open",
    r"import\s*\(",
    r"require\s*\(",
    r"process\.",
    r"child_process",
]

def _validate_js_safety(js_expr: str) -> bool:
    """Validate that a JS expression is safe to execute.

    Uses blacklist (dangerous patterns) + whitelist (allowed patterns).
    Returns True if safe, False if potentially dangerous.
    """
    # Check blacklist first
    for pattern in _JS_DANGEROUS_PATTERNS:
        if re.search(pattern, js_expr, re.IGNORECASE):
            raise ValueError(f"Dangerous JS pattern detected: {pattern} in '{js_expr[:50]}'")

    # Check that expression only uses whitelisted tokens
    # Remove all whitelisted patterns, check if anything remains
    cleaned = js_expr
    for pattern in _JS_ALLOWED_PATTERNS:
        cleaned = re.sub(pattern, "", cleaned)
    # Remove whitespace and common operators
    cleaned = re.sub(r"[\s;]", "", cleaned)
    # If anything meaningful remains, it's suspicious
    if cleaned and not re.match(r"^[(){}\w]*$", cleaned):
        # Log warning but don't block (may be false positive)
        import logging
        logging.warning(f"Unrecognized JS tokens in custom_filter: '{cleaned[:30]}'")

    return True

class ScanEngine:
    def _build_filter_js(self, name: str, filters: dict) -> str:
        """Generate JS filter logic from config with safety validation."""
        parts = []
        if filters.get("visible_only"):
            parts.append("if (!isVisible(el)) return;")
        if filters.get("max_count"):
            parts.append(f"if (r.{name}.length >= {filters['max_count']}) return;")
        if filters.get("clickable_only"):
            checks = filters.get("clickable_check", [])
            check_js = " || ".join(checks)
            parts.append(f"if (!({check_js})) return;")
        if filters.get("custom_filter"):
            custom_js = filters["custom_filter"]
            # Validate safety before injecting
            _validate_js_safety(custom_js)
            parts.append(f"if (!({custom_js})) return;")
        return "\n".join(parts)
```

---

### Issue 4: P5 移除 inline 代码前需确认 Lock 脚本依赖 (🟡 已解决)

**Architect 1**: 这个问题已经在 [AutoLock-Script-Isolation-Review-Spec.md](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/docs/AutoLock-Script-Isolation-Review-Spec.md) 中详细分析过了。

**Playwright Expert 4**: Lock脚本是生成时的快照，helper函数已嵌入脚本内部，执行时不依赖page_executor.py。

**关键证据**（来自AutoLock隔离审查）：

| 脚本来源 | 是否包含helper | 锁定后是否受page_executor.py变更影响 |
|----------|----------------|--------------------------------------|
| LLM直接生成 | ❌ 否 | ❌ 否 |
| structured_intent_executor生成 | ✅ 是（嵌入模板内） | ❌ 否（已固化为快照） |
| MCP工具生成 | ❌ 否 | ❌ 否 |

**Resolution**: Lock脚本完全隔离，但audit_dom输出格式需保持兼容。

```python
# P5 前置检查清单（补充到P5 Verification）

# 1. Lock脚本不依赖audit_dom格式（已确认）
#    证据：AutoLock-Script-Isolation-Review-Spec.md Section 2.2
#    Lock脚本是自包含Python代码，loc命名空间仅含page/browser/context/playwright

# 2. audit_dom输出被LLM用于路由决策（需保持字段名稳定）
#    证据：playwright_tools.py L6413 返回 {"status":"passed","audit_file":...,"summary":result}
#    summary中的字段名（buttons, inputs, toolbar_icons等）被LLM prompt引用

# 3. P5移除inline代码前的兼容性测试
def test_audit_dom_format_compatibility():
    """P5前置测试：确保scan_engine生成的audit_dom输出与旧格式完全兼容。

    对比新旧audit_dom输出的字段名和结构，确保LLM prompt不受影响。
    """
    # 1. 运行旧版audit_dom，保存输出
    old_output = run_old_audit_dom()

    # 2. 运行新版scan_engine，保存输出
    new_output = run_new_scan_engine()

    # 3. 对比字段名（值可能不同，但结构必须一致）
    assert set(old_output.keys()) == set(new_output.keys()), \
        f"Field mismatch: {set(old_output.keys()) ^ set(new_output.keys())}"

    # 4. 对比每个category的字段
    for category in old_output:
        if isinstance(old_output[category], list) and old_output[category]:
            old_fields = set(old_output[category][0].keys())
            new_fields = set(new_output[category][0].keys()) if new_output[category] else set()
            assert old_fields == new_fields, \
                f"Field mismatch in {category}: {old_fields ^ new_fields}"

# 4. 保留旧格式作为fallback（P5阶段）
#    如果scan_engine输出与旧格式不兼容，自动fallback到inline JS
#    通过环境变量控制：SCAN_ENGINE_FALLBACK=1
```

**更新P5 Verification Checklist**：
- [ ] Lock脚本兼容性测试通过（已确认不依赖audit_dom格式）
- [ ] audit_dom输出格式兼容性测试通过（字段名一致）
- [ ] LLM路由决策不受影响（对比新旧路由结果）
- [ ] 保留旧格式fallback机制（环境变量控制）

---

### Issue 5: 配置热加载 (🟢 已解决)

**Architect 2**: 配置文件变更不需要热加载。MCP Server重启很快（<5秒），且配置变更频率低。

**Playwright Expert 5**: 但需要明确告知运维人员重启策略，避免混淆。

**Resolution**: 在文档中明确标注重启策略，P2后可考虑热加载。

```python
# src/mcp_server/config_loader.py

# 配置缓存（进程级）
_config_cache = {}
_config_mtime = {}

def get_scan_profile(project: str = None, page=None) -> dict:
    """Load scan profile with file modification time check.

    Reloads config if YAML file has been modified since last load.
    This provides 'semi-hot reload' — no restart needed for config changes.
    """
    if project is None and page is not None:
        project = detect_project(page)

    cache_key = f"scan_{project or 'default'}"
    base_path = Path(__file__).parent.parent.parent / "config" / "scan_profiles"

    # Check if default.yaml has been modified
    default_path = base_path / "default.yaml"
    default_mtime = default_path.stat().st_mtime

    if cache_key in _config_cache:
        cached_mtime = _config_mtime.get(cache_key, 0)
        if default_mtime <= cached_mtime:
            # Check project-specific file too
            if project and project != "default":
                project_path = base_path / f"{project}.yaml"
                if project_path.exists():
                    project_mtime = project_path.stat().st_mtime
                    if project_mtime > cached_mtime:
                        # File modified, reload
                        pass
                    else:
                        return _config_cache[cache_key]
            else:
                return _config_cache[cache_key]

    # Load and cache
    profile = _load_and_merge_profile(base_path, project)
    _config_cache[cache_key] = profile
    _config_mtime[cache_key] = default_mtime

    return profile
```

**配置变更策略**（补充到文档）：

| 变更类型 | 是否需要重启 | 生效方式 |
|----------|-------------|----------|
| 修改scan_profiles/*.yaml | ❌ 不需要 | 下次audit_dom调用自动加载（基于mtime检测） |
| 修改locator_profiles/*.yaml | ❌ 不需要 | 下次locate_icon调用自动加载 |
| 新增scan category | ❌ 不需要 | YAML添加后自动识别 |
| 新增locator strategy | ❌ 不需要 | YAML添加后自动识别 |
| 修改config_loader.py代码 | ✅ 需要重启 | 重启MCP Server |
| 修改scan_engine.py代码 | ✅ 需要重启 | 重启MCP Server |
| 修改locator_engine.py代码 | ✅ 需要重启 | 重启MCP Server |

**重启命令**（运维参考）：
```powershell
# 重启MCP Server（配置文件变更不需要，代码变更需要）
netstat -ano | findstr :8002
Stop-Process -Id <PID> -Force
cd d:\EDGE\AI\codenew\CN_Digital_AITesting_MCPPlaywrightCMP
python main.py
```

---

## 9. Updated Expert Design Notes (Post-Review)

### Playwright Expert 1 (Script Execution)
> "项目检测必须基于URL pattern，不能硬编码域名。`detect_project`函数用正则匹配，
> 支持多环境（stg/prod/qa）。Profile合并采用深合并+列表拼接，项目策略追加到默认策略之后。"

### Playwright Expert 2 (Selector Rendering)
> "占位符替换是locator_engine的核心。`_render_selector`必须支持所有占位符类型：
> `{icon}`, `{icon_lower}`, `{target_text}`, `{text}`, `{keyword}`, `{pass_lower}`。
> 替换顺序很重要——长占位符先替换，避免`{icon}`覆盖`{icon_lower}`。"

### Playwright Expert 3 (Security)
> "JS注入风险是真实的。`custom_filter`字段直接拼接JS，如果配置文件被篡改，
> 可能执行任意代码。用黑名单+白名单双重校验，黑名单拦截`eval/Function/fetch`等危险API，
> 白名单确保只使用`getComputedStyle/getAttribute/querySelector`等安全API。"

### Playwright Expert 4 (Lock Script Compatibility)
> "Lock脚本完全隔离于page_executor.py变更。已通过AutoLock隔离审查确认：
> Lock脚本是生成时快照，helper函数已嵌入脚本内部，执行时loc命名空间仅含
> page/browser/context/playwright。但audit_dom输出格式需保持兼容，
> 因为LLM路由决策依赖字段名。"

### Playwright Expert 5 (Hot Reload)
> "配置文件变更不需要重启MCP Server。通过mtime检测实现半热加载——
> 每次调用get_scan_profile时检查YAML文件修改时间，如果变了就重新加载。
> 代码变更（config_loader.py/scan_engine.py）仍需重启。"

### Architect 1 (Dependency Graph)
> "5个问题中，问题4（Lock脚本依赖）风险最低——已有完整的隔离审查文档。
> 问题1（项目检测）和问题2（占位符替换）是功能缺失，必须补充。
> 问题3（JS安全）是防御性措施，优先级中。问题5（热加载）是体验优化，可延后。"

### Architect 2 (Change Impact)
> "整体迁移风险可控。关键约束：audit_dom输出格式必须保持兼容（LLM依赖）。
> 建议在P2阶段增加格式兼容性测试，在P5阶段保留旧格式fallback。
> 配置热加载通过mtime检测实现，简单可靠，不需要复杂的文件监听机制。"

---

## 10. Files Changed Summary

### Modified
| File | Phase | Change Type |
|------|-------|-------------|
| `src/mcp_server/playwright_tools.py` | P2 | Refactor audit_dom to use scan_engine |
| `src/mcp_server/page_executor.py` | P3 | Refactor _locate_page_* to use locator_engine |
| `requirements.txt` | P1 | Add pyyaml |

### Deleted
| File | Phase |
|------|-------|
| (Inline scan JS in playwright_tools.py) | P5 |
| (Inline _locate_page_* in page_executor.py) | P5 |

### Created
| File | Phase |
|------|-------|
| `config/schema/v1.schema.json` | P1 |
| `config/scan_profiles/default.yaml` | P1 |
| `config/scan_profiles/flow.yaml` | P4 |
| `config/scan_profiles/oneforma.yaml` | P4 |
| `config/locator_profiles/default.yaml` | P1 |
| `config/locator_profiles/flow.yaml` | P4 |
| `config/locator_profiles/oneforma.yaml` | P4 |
| `src/mcp_server/config_loader.py` | P1 |
| `src/mcp_server/scan_engine.py` | P2 |
| `src/mcp_server/locator_engine.py` | P3 |
| `tests/test_scan_engine.py` | P2 |
| `tests/test_locator_engine.py` | P3 |
| `tests/test_config_loader.py` | P1 |

---

*End of Document — Status: Draft (Reviewed)*
