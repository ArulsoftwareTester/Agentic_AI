"""
scan_engine.py — Generic DOM scan engine (config-driven).

Design:
    - Reads scan_profile YAML and generates JavaScript for page.evaluate()
    - Replaces 11 hardcoded scan blocks in playwright_tools.py
    - Supports: standard scan, row scan, anchor scan, iframe scan
    - Safety: validates custom_filter JS expressions (blacklist + whitelist)

Usage:
    from src.mcp_server.scan_engine import ScanEngine

    engine = ScanEngine(profile_name="default")
    js_code = engine.generate_scan_js()
    result = await page.evaluate(js_code)
"""
import re
import json
import logging
from typing import Dict, List, Any, Optional

from src.mcp_server.config_loader import get_scan_profile

logger = logging.getLogger(__name__)

# === JS Safety Validation ===

# Blacklist of dangerous JS patterns (checked first)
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

# Whitelist of allowed tokens in custom_filter expressions
_JS_ALLOWED_PATTERNS = [
    r"window\.getComputedStyle",
    r"el\.\w+",
    r"style\.\w+",
    r"el\.getAttribute\(['\"][\w-]+['\"]\)",
    r"el\.querySelector\(['\"][\w-]+['\"]\)",
    r"bg\.\w+",
    r"idx",
    r"===|!==|>=|<=|&&|\|\||!|\(|\)",
    r"'[^']*'|\"[^\"]*\"",
    r"\d+",
]


def validate_js_safety(js_expr: str) -> bool:
    """Validate that a JS expression is safe to execute.

    Uses blacklist (dangerous patterns) + whitelist (allowed patterns).
    Returns True if safe, raises ValueError if dangerous pattern detected.
    """
    # Check blacklist first
    for pattern in _JS_DANGEROUS_PATTERNS:
        if re.search(pattern, js_expr, re.IGNORECASE):
            raise ValueError(
                f"Dangerous JS pattern detected: {pattern} in '{js_expr[:50]}'"
            )

    # Check that expression only uses whitelisted tokens
    cleaned = js_expr
    for pattern in _JS_ALLOWED_PATTERNS:
        cleaned = re.sub(pattern, "", cleaned)
    cleaned = re.sub(r"[\s;]", "", cleaned)
    if cleaned and not re.match(r"^[(){}\w]*$", cleaned):
        logger.warning(
            f"Unrecognized JS tokens in custom_filter: '{cleaned[:30]}'"
        )

    return True


def _js_string(val: str) -> str:
    """Return a JS string literal safe for embedding in generated code."""
    return json.dumps(val)


class ScanEngine:
    """Generic DOM scan engine — config-driven, no hardcoded selectors.

    Reads scan_profile YAML and generates JavaScript for page.evaluate().
    Each scan category is a self-contained unit with selectors, filters, and fields.
    """

    def __init__(self, profile_name: str = "default", project: str = None):
        """Initialize scan engine with profile.

        Args:
            profile_name: Profile name (deprecated, use project)
            project: Project name for profile selection
        """
        self.project = project or profile_name
        self.profile = get_scan_profile(project=self.project)
        self.categories = self.profile.get("categories", {})

    def generate_scan_js(self) -> str:
        """Generate complete JavaScript scan code from YAML config.

        Returns:
            JavaScript string for page.evaluate()
        """
        # Header: common utilities
        js_parts = [self._generate_header_js()]

        # Generate each category
        for cat_name, cat_config in self.categories.items():
            try:
                js_parts.append(self._generate_category_js(cat_name, cat_config))
            except Exception as e:
                logger.error(f"Failed to generate JS for category '{cat_name}': {e}")
                js_parts.append(f"r.{cat_name} = []; // ERROR: {e}")

        return "\n".join(js_parts)

    def _generate_header_js(self) -> str:
        """Generate common header JS (isVisible, countAll, countVisible, ICON_SEMANTICS)."""
        return """
        const isVisible = (el) => {
            if (!el) return false;
            const style = window.getComputedStyle(el);
            if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
            // P-Fix: 不再用 offsetParent !== null（对 position:fixed/transform 容器内的元素会误判 false）
            // 改用 getBoundingClientRect() 判断实际尺寸 > 0（更准确，覆盖 fixed/sticky/transform 场景）
            const rect = el.getBoundingClientRect();
            return rect.width > 0 && rect.height > 0;
        };
        const countAll = (sel) => {
            try { return document.querySelectorAll(sel).length; } catch(e) { return -1; }
        };
        const countVisible = (sel) => {
            try {
                const all = document.querySelectorAll(sel);
                let n = 0;
                all.forEach(el => { if (isVisible(el)) n++; });
                return n;
            } catch(e) { return -1; }
        };
        """

    def _generate_category_js(self, name: str, config: dict) -> str:
        """Generate JS for one scan category from config.

        Dispatches to specialized generators based on category type.
        """
        # Special category types
        if config.get("static_counts"):
            return self._generate_static_counts_js(name, config)
        elif config.get("is_row_scan"):
            return self._generate_row_scan_js(name, config)
        elif config.get("is_anchor_scan"):
            return self._generate_anchor_scan_js(name, config)
        elif config.get("is_iframe_scan"):
            return self._generate_iframe_scan_js(name, config)
        else:
            return self._generate_standard_scan_js(name, config)

    def _generate_static_counts_js(self, name: str, config: dict) -> str:
        """Generate JS for static selector counts (framework detection)."""
        counts = config.get("static_counts", {})
        lines = [f"r.selectors = r.selectors || {{}};"]
        for count_name, (sel, only_visible) in counts.items():
            fn = "countVisible" if only_visible else "countAll"
            lines.append(
                f"r.selectors[{_js_string(count_name)}] = {fn}({_js_string(sel)});"
            )
        return "\n".join(lines)

    def _generate_standard_scan_js(self, name: str, config: dict) -> str:
        """Generate JS for standard scan category.

        Handles: selectors, filters (visible_only, max_count, clickable_only, custom_filter),
        fields (attr/expr), pre_compute, filter_condition.
        """
        selectors = config.get("selectors", [])
        fields = config.get("fields", [])
        filters = config.get("filters", {})
        pre_compute = config.get("pre_compute", "")
        filter_condition = config.get("filter_condition", "")
        icon_semantics = config.get("icon_semantics", {})

        if not selectors:
            return f"r.{name} = [];"

        selector_str = "`" + ", ".join(selectors) + "`"

        # Build icon semantics JS object if present
        icon_semantics_js = ""
        if icon_semantics:
            entries = ", ".join(
                f"'{k}': '{v}'" for k, v in icon_semantics.items()
            )
            icon_semantics_js = f"const ICON_SEMANTICS = {{{entries}}};"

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
        filter_parts = []
        if filters.get("visible_only"):
            filter_parts.append("if (!isVisible(el)) return;")
        max_count = filters.get("max_count", 50)
        filter_parts.append(f"if (r.{name}.length >= {max_count}) return;")

        if filters.get("clickable_only"):
            checks = filters.get("clickable_check", [])
            if checks:
                check_js = " || ".join(checks)
                filter_parts.append(f"if (!({check_js})) return;")

        if filters.get("deduplicate"):
            filter_parts.append("if (seen.has(el)) return; seen.add(el);")

        if filters.get("custom_filter"):
            custom_js = filters["custom_filter"]
            validate_js_safety(custom_js)
            filter_parts.append(f"if (!({custom_js})) return;")

        filter_js = "\n".join(filter_parts)

        # Build filter_condition JS (only capture elements with some identifier)
        condition_js = ""
        if filter_condition:
            condition_js = f"if (!({filter_condition})) return;"

        # Build pre_compute JS
        pre_compute_js = pre_compute if pre_compute else ""

        return f"""
        r.{name} = [];
        try {{
            {icon_semantics_js}
            const seen = new Set();
            document.querySelectorAll({selector_str}).forEach((el, idx) => {{
                try {{
                    {filter_js}
                    {pre_compute_js}
                    {condition_js}
                    r.{name}.push({{ {fields_js} }});
                }} catch(e) {{}}
            }});
        }} catch(e) {{}}
        """

    def _generate_row_scan_js(self, name: str, config: dict) -> str:
        """Generate JS for row-based scan (table_actions, table_row_texts)."""
        selectors = config.get("selectors", [])
        fields = config.get("fields", [])
        max_count = config.get("filters", {}).get("max_count", 5)
        row_hover = config.get("row_hover", False)
        action_selectors = config.get("action_selectors", [])
        is_actions = bool(action_selectors)

        if not selectors:
            return f"r.{name} = [];"

        selector_str = "`" + ", ".join(selectors) + "`"

        # Build field extraction for row text
        if not is_actions:
            field_extractions = []
            for f in fields:
                fname = f["name"]
                expr = f["expr"]
                max_len = f.get("max_length", 50)
                field_extractions.append(
                    f"{fname}: ({expr}).toString().substring(0, {max_len})"
                )
            fields_js = ", ".join(field_extractions)
            return f"""
            r.{name} = [];
            try {{
                document.querySelectorAll({selector_str}).forEach((row, rowIdx) => {{
                    try {{
                        if (rowIdx >= {max_count}) return;
                        r.{name}.push({{ {fields_js} }});
                    }} catch(e) {{}}
                }});
            }} catch(e) {{}}
            """
        else:
            # table_actions scan
            action_selector_str = "`" + ", ".join(action_selectors) + "`"
            return f"""
            r.{name} = [];
            try {{
                const rowSelectors = {selector_str};
                const rows = document.querySelectorAll(rowSelectors);
                rows.forEach((row, rowIdx) => {{
                    try {{
                        if (rowIdx >= {max_count}) return;
                        {'try { row.dispatchEvent(new MouseEvent("mouseenter", {bubbles: true})); } catch(e) {}' if row_hover else ''}
                        {'try { row.dispatchEvent(new MouseEvent("mouseover", {bubbles: true})); } catch(e) {}' if row_hover else ''}
                        const allCells = row.querySelectorAll('td, .list-table-item-cell, .list-table-item-action, [class*="action"], [class*="operation"]');
                        allCells.forEach(cell => {{
                            const btns = cell.querySelectorAll({action_selector_str});
                            btns.forEach(btn => {{
                                const text = (btn.innerText || '').trim();
                                const ariaLabel = btn.getAttribute('aria-label') || '';
                                const titleAttr = btn.getAttribute('title') || '';
                                const iconClass = btn.className.substring(0, 60);
                                if (text || ariaLabel || titleAttr || iconClass || btn.tagName.toLowerCase() === 'i' || btn.tagName.toLowerCase() === 'svg') {{
                                    const hrefAttr = btn.getAttribute('href') || '';
                                    const outerHtml = btn.outerHTML ? btn.outerHTML.substring(0, 200) : '';
                                    r.{name}.push({{
                                        row: rowIdx,
                                        text: text.substring(0, 30),
                                        aria_label: ariaLabel.substring(0, 30),
                                        title: titleAttr.substring(0, 30),
                                        icon_class: iconClass,
                                        class: btn.className.substring(0, 80),
                                        tag: btn.tagName.toLowerCase(),
                                        href: hrefAttr.substring(0, 150),
                                        outer_html: outerHtml,
                                        visible: isVisible(btn)
                                    }});
                                }}
                            }});
                        }});
                    }} catch(e) {{}}
                }});
            }} catch(e) {{}}
            """

    def _generate_anchor_scan_js(self, name: str, config: dict) -> str:
        """Generate JS for anchor-based scan (search_button_area)."""
        anchor_selector = config.get("anchor_selector", "")
        anchor_text_fallback = config.get("anchor_text_fallback", "")
        max_depth = config.get("max_depth", 3)
        max_siblings = config.get("max_siblings_per_level", 20)
        fields = config.get("fields", [])

        field_extractions = []
        for f in fields:
            fname = f["name"]
            if "attr" in f:
                expr = f"sib.getAttribute('{f['attr']}')||''"
            else:
                expr = f["expr"]
            max_len = f.get("max_length", 50)
            field_extractions.append(
                f"{fname}: ({expr}).toString().substring(0, {max_len})"
            )
        fields_js = ", ".join(field_extractions)

        anchor_js = f"document.querySelector(`{anchor_selector}`)"
        if anchor_text_fallback:
            anchor_js += f" || Array.from(document.querySelectorAll('button')).find(b => b.innerText && b.innerText.trim() === `{anchor_text_fallback}`)"

        return f"""
        r.{name} = [];
        try {{
            const searchBtn = {anchor_js};
            if (searchBtn) {{
                let parent = searchBtn.parentElement;
                for (let level = 0; level < {max_depth} && parent; level++) {{
                    const children = parent.children;
                    for (let i = 0; i < children.length && i < {max_siblings}; i++) {{
                        const sib = children[i];
                        const style = window.getComputedStyle(sib);
                        const visible = style.display !== 'none' && style.visibility !== 'hidden';
                        if (visible) {{
                            r.{name}.push({{ {fields_js} }});
                        }}
                    }}
                    parent = parent.parentElement;
                }}
            }}
        }} catch(e) {{}}
        """

    def _generate_iframe_scan_js(self, name: str, config: dict) -> str:
        """Generate JS for iframe content scan."""
        inner_selectors = config.get("iframe_inner_selectors", [])
        max_elements = config.get("iframe_max_elements", 30)
        keywords = config.get("iframe_keywords", [])

        inner_selector_str = "`" + ", ".join(inner_selectors) + "`"
        keywords_js = ", ".join(f"'{k}'" for k in keywords)

        return f"""
        r.{name} = [];
        try {{
            const iframes = document.querySelectorAll('iframe');
            iframes.forEach((iframe, iframeIdx) => {{
                try {{
                    const doc = iframe.contentDocument || (iframe.contentWindow && iframe.contentWindow.document);
                    if (!doc) {{
                        r.{name}.push({{index: iframeIdx, src: (iframe.src||'').substring(0,100), error: 'cross-origin or no document'}});
                        return;
                    }}
                    const iframeInfo = {{
                        index: iframeIdx,
                        src: (iframe.src||'').substring(0,100),
                        title: (doc.title||'').substring(0,50),
                        url: (doc.location ? doc.location.href : '').substring(0,150),
                        buttons: [],
                        icons: [],
                        links: [],
                        texts_with_label: []
                    }};
                    doc.querySelectorAll({inner_selector_str}).forEach((el, idx) => {{
                        if (idx >= {max_elements}) return;
                        try {{
                            const text = (el.innerText || '').trim().substring(0, 50);
                            const ariaLabel = el.getAttribute('aria-label') || '';
                            const titleAttr = el.getAttribute('title') || '';
                            const className = (el.className || '').substring(0, 80);
                            const tagName = el.tagName.toLowerCase();
                            if (text || ariaLabel || titleAttr || className.indexOf('icon') >= 0) {{
                                iframeInfo.buttons.push({{
                                    index: idx,
                                    tag: tagName,
                                    text: text,
                                    aria_label: ariaLabel.substring(0, 50),
                                    title: titleAttr.substring(0, 50),
                                    class: className,
                                    visible: isVisible(el)
                                }});
                            }}
                        }} catch(e) {{}}
                    }});
                    try {{
                        const allText = (doc.body ? doc.body.innerText : '') || '';
                        if (allText) {{
                            const lowerText = allText.toLowerCase();
                            [{keywords_js}].forEach(keyword => {{
                                const idx = lowerText.indexOf(keyword);
                                if (idx >= 0) {{
                                    iframeInfo.texts_with_label.push({{
                                        keyword: keyword,
                                        context: allText.substring(Math.max(0, idx-30), idx+60).trim()
                                    }});
                                }}
                            }});
                        }}
                    }} catch(e) {{}}
                    r.{name}.push(iframeInfo);
                }} catch(e) {{
                    r.{name}.push({{index: iframeIdx, error: e.message}});
                }}
            }});
        }} catch(e) {{}}
        """

    def get_category_names(self) -> List[str]:
        """Get list of all category names in profile."""
        return list(self.categories.keys())

    def get_category_config(self, name: str) -> Optional[dict]:
        """Get configuration for a specific category."""
        return self.categories.get(name)
