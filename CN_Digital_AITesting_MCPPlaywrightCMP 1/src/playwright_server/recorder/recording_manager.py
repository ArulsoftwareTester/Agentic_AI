"""RecordingManager — core recording engine for Interactive Case Recorder.

Injects JS event listeners (click/input/change) into an existing Playwright page
via ``page.expose_function`` + ``page.evaluate``. User actions are collected as
element-feature dicts and isolated per ``runGuid`` (supports 3 concurrent
recordings via ``threading.Lock`` + ``dict``).

Technical verification:
    OneForma pages already inject JS via ``page.evaluate`` (oneforma_handler.py
    L72/92/121, page_diagnoser.py L162). The CDP channel used by Playwright is
    not affected by page CSP, so ``expose_function`` + ``evaluate`` work
    reliably across OneForma / Flow / UPS / Intune projects.

Usage:
    manager = RecordingManager(playwright_controller)
    await manager.start_recording(runGuid)    # injects JS listeners
    # ... user interacts with the page ...
    result = await manager.stop_recording(runGuid)  # returns actions list
    await manager.cleanup_recording(runGuid)  # clears state

步步沉淀概念映射：
    本文件负责：录制（用户操作 → 采集特征 → 生成 IntentHint + 语义映射）
        - 录制：用户操作浏览器 → JS 监听器采集 element features → 下游 NLConverter 转 IntentHint
    关键方法：
        - start_recording(runGuid) — 注入 JS 监听器（click/input/change）到 page，开启 __recorder_active
        - stop_recording(runGuid) — 停止监听，返回采集到的 features list
        - cleanup_recording(runGuid) — 清理 per-runGuid 状态
    技术细节：
        - 通过 page.expose_function + page.evaluate 注入 JS（CDP 通道，不受 CSP 影响）
        - 3 并发录制隔离：threading.Lock + dict 按 runGuid 隔离状态
        - JS 采集的特征：tag/type/class/text/aria_label/role/placeholder/id/name/value/
          label_for/label_aria_labelledby/parent_*/url/timestamp
    输入：用户在浏览器上的真实操作（click/input/change 事件）
    输出：element features list（每条 = 一个用户操作的结构化特征 dict）
    例子：
        用户点击 "提交" 按钮 → JS handler 采集
        → {event:"click", tag:"button", aria_label:"提交", role:"button", ...}
        → 下游 NLConverter.convert_single_step → intent_hint
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from src.log import logger


# ─── JS injected into the page ──────────────────────────────────────────────

# Install listeners (idempotent — safe to call on every start_recording).
# Sets ``window.__recorder_active = true`` so the handler starts emitting.
# Returns ``{iframe_warning: bool}`` so Python can surface a frontend notice.
_RECORDER_INSTALL_JS = r"""
(() => {
    window.__recorder_active = true;

    // P-Fix-AncestorRecordable-Reload: force re-install when the JS source
    // changes. Previously, `if (window.__recorder_installed) return {...}`
    // skipped re-installation on the same page, so bug fixes to handler/
    // isRecordable/resolveRecordableTarget never reached the browser until
    // a full page reload. This caused recordings to silently use stale JS.
    //
    // Fix: compare _RECORDER_INSTALL_JS_VERSION (bumped on every bug fix)
    // with the installed version. If different, re-install.
    //
    // Evidence: runGuid=b5b2c117 — resolveRecordableTarget was added to
    // source but page still had old __recorder_installed=true → new
    // function never injected → clicks on shadcn combobox still dropped.
    var _VERSION = 10;  // bump this when _RECORDER_INSTALL_JS changes
    if (window.__recorder_installed && window.__recorder_version === _VERSION) {
        return {iframe_warning: window.__recorder_iframe_warning || false};
    }
    window.__recorder_installed = true;
    window.__recorder_version = _VERSION;
    window.__recorder_iframe_warning = false;

    // P-Fix-ContainerAnchor: find the nearest heading (h1-h6) ancestor and
    // its enclosing card-like container. This lets us locate no-label
    // controls (e.g., shadcn Switch button.peer.h-6.w-11) inside a card by
    // using the card's h3 title as an anchor — Playwright's official
    // "Chained Locators" pattern (container:has(heading) child-selector).
    //
    // Strategy:
    //   1. Walk up to 5 ancestors from the clicked element.
    //   2. At each level, check for h1-h6 descendants (the heading).
    //   3. Identify the "card" container: the ancestor div whose class
    //      contains card-like signatures (bg-card, rounded-lg, border, etc).
    //   4. Return {heading, heading_tag, card_class, card_selector}.
    //
    // card_selector is a CSS selector that can be used by Playwright:
    //   div.rounded-lg.border:has(h3:has-text("QA"))
    //
    // Returns null if no heading found (the element is not inside a
    // card-like container with a heading anchor).
    function getContainerAnchor(el) {
        try {
            // P-Fix-ContainerAnchorLeak: walk ancestor chain and for each
            // ancestor check three sources of heading text —
            //   1. The ancestor itself (if it IS a heading h1-h6)
            //   2. Descendant headings of the ancestor (card structure: div > div > h3 + button)
            //   3. Previous sibling headings (sibling card/section heading)
            // The previous logic only checked descendants, which missed:
            //   - Click on the heading itself (h3 click → no descendant h3)
            //   - Click on the card root whose heading is a sibling
            //   - Icon-only buttons whose parent has a heading as a previous sibling
            let node = el;
            for (let depth = 0; depth < 6 && node; depth++) {
                // Source 1: node itself is a heading
                const nodeTag = (node.tagName || '').toLowerCase();
                if (/^h[1-6]$/.test(nodeTag)) {
                    const headingText = (node.innerText || node.textContent || '').trim().substring(0, 80);
                    if (headingText) {
                        return _buildContainerAnchor(node, headingText, nodeTag, node);
                    }
                }

                // Source 2: descendant headings (card body wrapping heading)
                const headings = node.querySelectorAll('h1, h2, h3, h4, h5, h6');
                if (headings && headings.length > 0) {
                    const heading = headings[0];
                    const headingText = (heading.innerText || heading.textContent || '').trim().substring(0, 80);
                    if (!headingText) { node = node.parentElement; continue; }
                    return _buildContainerAnchor(heading, headingText, (heading.tagName || '').toLowerCase(), node);
                }

                // Source 3: previous sibling headings (sibling card section)
                let sib = node.previousElementSibling;
                while (sib) {
                    const sibTag = (sib.tagName || '').toLowerCase();
                    if (/^h[1-6]$/.test(sibTag)) {
                        const headingText = (sib.innerText || sib.textContent || '').trim().substring(0, 80);
                        if (headingText) {
                            return _buildContainerAnchor(sib, headingText, sibTag, node.parentElement || node);
                        }
                    }
                    // Also check sibling's descendant headings (e.g., sibling div containing h3)
                    const sibHeadings = sib.querySelectorAll('h1, h2, h3, h4, h5, h6');
                    if (sibHeadings && sibHeadings.length > 0) {
                        const sibHeading = sibHeadings[0];
                        const headingText = (sibHeading.innerText || sibHeading.textContent || '').trim().substring(0, 80);
                        if (headingText) {
                            return _buildContainerAnchor(sibHeading, headingText, (sibHeading.tagName || '').toLowerCase(), node.parentElement || node);
                        }
                    }
                    sib = sib.previousElementSibling;
                }

                node = node.parentElement;
            }
        } catch (e) {
            // Non-fatal: container anchor is optional
        }
        return null;
    }

    // Helper: build the container_anchor return value.
    // heading: the heading element found
    // headingText: extracted heading text
    // headingTag: lowercase tag (h1-h6)
    // cardNode: the container element to derive card_selector from
    function _buildContainerAnchor(heading, headingText, headingTag, cardNode) {
        // Determine the card container: prefer cardNode if it looks like a card
        // (div with card-like classes), otherwise walk up one more level.
        let containerNode = cardNode;
        let cardClass = '';
        if (containerNode && typeof containerNode.className === 'string') {
            cardClass = containerNode.className;
        }
        const looksLikeCard = containerNode
            && containerNode.tagName
            && containerNode.tagName.toLowerCase() === 'div'
            && /card|rounded|border|shadow|p-/.test(cardClass);
        if (!looksLikeCard && containerNode && containerNode.parentElement) {
            const parentNode = containerNode.parentElement;
            const parentClass = (parentNode && typeof parentNode.className === 'string') ? parentNode.className : '';
            if (/card|rounded|border|shadow|p-/.test(parentClass)) {
                containerNode = parentNode;
                cardClass = parentClass;
            }
        }

        // Build a card_selector: extract the most distinctive classes
        // (avoid long Tailwind strings) and combine with the heading text
        // for a unique anchor.
        // Example: div.rounded-lg.border:has(h3:has-text("QA"))
        const headingEscaped = headingText.replace(/"/g, '\\"').replace(/'/g, "\\'");
        const cardTag = (containerNode && containerNode.tagName) ? containerNode.tagName.toLowerCase() : 'div';
        // Extract up to 3 distinctive classes (short, non-utility ones preferred)
        let cardClasses = [];
        if (cardClass) {
            const allClasses = cardClass.split(/\s+/).filter(c => c);
            // Prefer classes that match card signatures
            const cardSigs = allClasses.filter(c =>
                /^(bg-card|rounded|border|shadow|p-\d|text-card)/.test(c)
            );
            cardClasses = cardSigs.slice(0, 3);
            if (cardClasses.length === 0) {
                // Fall back to first 2 classes
                cardClasses = allClasses.slice(0, 2);
            }
        }
        const cardClassSelector = cardClasses.length > 0
            ? '.' + cardClasses.join('.')
            : '';
        const cardSelector = `${cardTag}${cardClassSelector}:has(${headingTag}:has-text("${headingEscaped}"))`;

        return {
            heading: headingText,
            heading_tag: headingTag,
            card_class: cardClass.substring(0, 200),
            card_selector: cardSelector,
        };
    }

    // P-Fix-RecordedLocator: capture ordinal position of el among its parent's
    // children of the SAME tag name. Used as a fallback locator when the
    // element has no stable identifier (e.g., icon-only buttons). Returns 0
    // if el has no parent or on any error (defensive — never throws).
    function getOrdinalIndex(el) {
        try {
            if (!el || !el.parentElement) return 0;
            const tag = (el.tagName || '').toLowerCase();
            const siblings = el.parentElement.children;
            let index = 0;
            for (let i = 0; i < siblings.length; i++) {
                const sib = siblings[i];
                if (sib === el) return index;
                if (sib.tagName && sib.tagName.toLowerCase() === tag) index++;
            }
            return index;
        } catch (e) {
            return 0;
        }
    }

    // P-Fix-RecordedLocator: build a compact DOM path from el up to body/main.
    // Format: main>div:nth-child(2)>button:nth-child(3)
    // - Stops at body or main (whichever comes first); root has no nth-child
    // - Caps at 6 levels to avoid overly long, fragile paths
    // - Uses 1-based nth-child for resilience against class-name changes
    // - Returns '' on any error (defensive — never throws)
    function getDepthPath(el) {
        try {
            if (!el) return '';
            const parts = [];
            let node = el;
            let depth = 0;
            while (node && depth < 6) {
                const tag = (node.tagName || '').toLowerCase();
                if (tag === 'body' || tag === 'main') {
                    parts.unshift(tag);
                    break;
                }
                // Compute 1-based nth-child position among element siblings
                let nth = 1;
                let sib = node.previousElementSibling;
                while (sib) {
                    nth++;
                    sib = sib.previousElementSibling;
                }
                parts.unshift(tag + ':nth-child(' + nth + ')');
                node = node.parentElement;
                depth++;
            }
            return parts.join('>');
        } catch (e) {
            return '';
        }
    }

    // P-Fix-RecordedLocator: build a composite dedup key for EAD sedimentation.
    // Format: tag|classSignature|ordinalIndex|containerHeading
    // - classSignature: first 2 stable classes joined by '.' (caller computes)
    // - containerHeading: heading text of the container card (or '' if none)
    // Used by EAD table to match handwritten NL steps to recorded elements by
    // heuristic (tag + container heading) without the recording context.
    function buildCompositeKey(tag, classSignature, ordinalIndex, containerHeading) {
        try {
            return [
                tag || '',
                classSignature || '',
                String(ordinalIndex == null ? 0 : ordinalIndex),
                containerHeading || '',
            ].join('|');
        } catch (e) {
            return [tag || '', '', '0', ''].join('|');
        }
    }

    function getFeatures(el, event) {
        const tag = (el.tagName || '').toLowerCase();
        const type = el.getAttribute('type') || '';
        const cls = typeof el.className === 'string' ? el.className : '';
        const text = ((el.innerText || el.textContent || '').trim()).substring(0, 200);
        const ariaLabel = el.getAttribute('aria-label') || '';
        const role = el.getAttribute('role') || '';
        const placeholder = el.getAttribute('placeholder') || '';
        const id = el.id || '';
        const name = el.getAttribute('name') || '';
        const value = el.value || '';
        const href = el.getAttribute('href') || '';

        // P-Fix-LabelFallback: extend label sources to avoid fallback to tag
        // name for icon-only / shadcn / tooltip-driven buttons.
        // New sources (in priority order):
        //   1. title attribute (native HTML tooltip)
        //   2. data-tooltip / data-tip (shadcn Tooltip)
        //   3. aria-labelledby target text (explicit label reference)
        //   4. SVG title or aria-label inside the element (icon buttons)
        //   5. inner <span>/<div> with meaningful text (e.g., icon button with sr-only text)
        const titleAttr = el.getAttribute('title') || '';
        // P-Fix-TooltipCache: read shadcn/Radix tooltip text from hover cache.
        // At click time the Radix Tooltip Content is already unmounted from
        // DOM (Portal closes on mouseleave), so el.getAttribute('data-tooltip')
        // returns empty. The cache was populated on the earlier pointerenter
        // event by the tooltip listener above. Falls back to native
        // data-tooltip/data-tip attributes for non-Radix tooltips.
        var dataTooltip = '';
        try {
            if (window.__recorder_tooltip_cache) {
                var cached = window.__recorder_tooltip_cache.get(el);
                if (cached) dataTooltip = cached;
            }
        } catch (e) { /* non-fatal */ }
        if (!dataTooltip) {
            dataTooltip = el.getAttribute('data-tooltip') || el.getAttribute('data-tip') || '';
        }

        // Label associated via <label for="<id>">
        let labelFor = '';
        if (id) {
            try {
                const labelEl = document.querySelector('label[for="' + id.replace(/"/g, '\\"') + '"]');
                if (labelEl) labelFor = (labelEl.innerText || '').trim();
            } catch (e) {}
        }

        // Label via aria-labelledby
        let labelAriaLabelledby = '';
        const labelledBy = el.getAttribute('aria-labelledby');
        if (labelledBy) {
            // Multiple ids allowed (space-separated) — concatenate text from each
            const ids = labelledBy.split(/\s+/);
            const texts = [];
            for (const lid of ids) {
                if (!lid) continue;
                try {
                    const labelEl = document.getElementById(lid);
                    if (labelEl) {
                        const t = (labelEl.innerText || labelEl.textContent || '').trim();
                        if (t) texts.push(t);
                    }
                } catch (e) {}
            }
            labelAriaLabelledby = texts.join(' ').substring(0, 120);
        }

        // P-Fix-IconLabel: extract text from inner SVG title, SVG aria-label,
        // or sr-only / visually-hidden span inside the element (icon-only buttons)
        let iconLabel = '';
        try {
            const svgEl = el.querySelector('svg');
            if (svgEl) {
                const svgTitle = svgEl.querySelector('title');
                if (svgTitle && svgTitle.textContent) {
                    iconLabel = svgTitle.textContent.trim();
                }
                if (!iconLabel) {
                    const svgAriaLabel = svgEl.getAttribute('aria-label') || '';
                    if (svgAriaLabel) iconLabel = svgAriaLabel;
                }
                // P-Fix-IconOnlyButton: when SVG has no <title> and no
                // aria-label, infer the icon name from CSS class. Many icon
                // libraries encode the icon name in the class:
                //   Lucide:  class="lucide lucide-pencil"  → "pencil"
                //   Heroicons: class="heroicon-pencil"     → "pencil"
                //   Font Awesome: class="fa fa-pencil"    → "pencil"
                // The inferred name is mapped to a human-readable action verb
                // by _inferIconAction in nl_converter.py (pencil→Edit, trash→Delete, etc.)
                if (!iconLabel) {
                    const svgClass = svgEl.getAttribute('class') || '';
                    if (svgClass) {
                        // Extract the icon-name part after the library prefix
                        // (lucide-pencil → pencil, heroicon-pencil → pencil)
                        const m = svgClass.match(/(?:lucide|heroicon|hero|fa|fas|far|fal|fat|fab)[-_]([a-z0-9-]+)/i);
                        if (m && m[1]) {
                            iconLabel = m[1].toLowerCase();
                        }
                    }
                }
            }
            if (!iconLabel) {
                // sr-only / visually-hidden text companion (shadcn pattern)
                const srOnly = el.querySelector('.sr-only, .visually-hidden, [class*="sr-only"]');
                if (srOnly && srOnly.textContent) {
                    const srText = srOnly.textContent.trim();
                    if (srText) iconLabel = srText;
                }
            }
        } catch (e) {}

        // P-Fix-RowLabel: when a button is icon-only (no aria-label, no text,
        // no SVG title), capture contextual text from the enclosing row/cell.
        // Common case: a table row's Edit/Delete button has no accessible name
        // but the row's first cell identifies the entity (e.g., "QA duties").
        // Without this, the step becomes "Click '' button" — unusable for
        // replay. row_label gives Python _resolve_label a meaningful fallback
        // so the step reads "Click 'QA duties' row edit button" or similar.
        // Also captures dialog_heading: nearest [role=dialog] / .modal heading.
        let rowLabel = '';
        let dialogHeading = '';
        try {
            if (tag === 'button' || tag === 'a') {
                // Strategy 1: table row → first cell text
                // Extended to match shadcn/div-based table rows (div with role=row,
                // or div with table-row-like class patterns)
                const rowEl = el.closest('tr, [role="row"], [class*="table-row"], [class*="grid-row"]');
                if (rowEl) {
                    const firstCell = rowEl.querySelector('td, th, [role="cell"], [role="rowheader"], [role="columnheader"], [class*="table-cell"], [class*="grid-cell"]');
                    if (firstCell) {
                        const cellText = (firstCell.innerText || firstCell.textContent || '').trim();
                        if (cellText) rowLabel = cellText.substring(0, 60);
                    }
                }
                // Strategy 2: dialog/modal heading (h2/h3 inside [role=dialog])
                if (!rowLabel) {
                    const dialogEl = el.closest('[role="dialog"], [role="alertdialog"], .modal, .ant-modal, .el-dialog');
                    if (dialogEl) {
                        const dialogTitle = dialogEl.querySelector('h1, h2, h3, h4, h5, h6, [role="heading"], .ant-modal-title, .el-dialog__title');
                        if (dialogTitle) {
                            const t = (dialogTitle.innerText || dialogTitle.textContent || '').trim();
                            if (t) dialogHeading = t.substring(0, 60);
                        }
                    }
                }
            }
        } catch (e) {}

        // Parent features
        // P-Fix-ParentTextAncestorWalk: when the direct parent's innerText is
        // empty (e.g., icon-only button wrapped in an empty <div>), walk up
        // to 3 ancestors to find the first one with non-empty innerText.
        // Skip table-related ancestors (tr/td/tbody/thead/table) so row-icon
        // buttons don't pick up row data as parent_text (which previously
        // produced labels like "QA332221\nQA — applies a 1.13x... multiplier").
        // Also skip ancestors whose innerText is too long (>80 chars, likely
        // card body or section content, not a meaningful button label).
        const _TABLE_TAGS = { tr: 1, td: 1, th: 1, tbody: 1, thead: 1, table: 1 };
        function resolveParentText(el) {
            let node = el.parentElement;
            for (let depth = 0; depth < 3 && node; depth++) {
                const tag = (node.tagName || '').toLowerCase();
                if (_TABLE_TAGS[tag]) {
                    node = node.parentElement;
                    continue;
                }
                const txt = (node.innerText || '').trim();
                if (txt) {
                    return txt.substring(0, 80);
                }
                node = node.parentElement;
            }
            return '';
        }
        const parent = el.parentElement;
        const parentTag = parent ? (parent.tagName || '').toLowerCase() : '';
        const parentText = parent ? resolveParentText(el) : '';
        const parentClass = parent && typeof parent.className === 'string' ? parent.className : '';
        const parentAriaLabel = parent ? (parent.getAttribute('aria-label') || '') : '';

        // P-Fix-ContainerAnchor: capture ancestor chain to identify container
        // context (e.g., shadcn Card with h3 title "QA"). This enables
        // locating no-label controls like shadcn Switch inside a card by
        // using the card's h3 heading as an anchor.
        // Returns {heading, heading_tag, card_class} or null if no heading found.
        const containerAnchor = getContainerAnchor(el);

        // Build CSS selector for capability learning (SelectorHash dedup)
        // Priority: data-testid > #id > tag.class > tag[aria-label] > tag:has-text
        const selector = buildSelector(el, tag, type, id, cls, ariaLabel, text, role, labelFor, placeholder);

        // P-Fix-RecordedLocator: build recorded_locator object carrying the
        // recorder's best CSS selector + ordinal position + DOM depth path +
        // composite dedup key + container anchor. Execution templates use this
        // as the FIRST priority location strategy (Selector-First Location
        // spec), falling back to NL-driven _locate_xxx on miss.
        // Defensive: wrap in try/catch so a single bad capture never crashes
        // the whole recorder — recordedLocator falls back to null on error.
        let recordedLocator = null;
        try {
            const ordinalIndex = getOrdinalIndex(el);
            const depthPath = getDepthPath(el);
            const containerHeading = containerAnchor ? (containerAnchor.heading || '') : '';
            const classSig = (function() {
                const stableClasses = (cls.split(/\s+/).filter(c => c && !c.startsWith('css-') && !c.startsWith('sc-'))).slice(0, 2);
                return stableClasses.join('.');
            })();
            const compositeKey = buildCompositeKey(tag, classSig, ordinalIndex, containerHeading);
            recordedLocator = {
                css_selector: selector,
                ordinal_index: ordinalIndex,
                depth_path: depthPath,
                composite_key: compositeKey,
                container_anchor: containerAnchor,
            };
        } catch (e) {
            // Non-fatal: recorded_locator is optional, downstream falls back
            // to NL-driven location strategies when this is null.
            recordedLocator = null;
        }

        // ── Filter 1: valueChanged detection ──────────────────────────────
        // For input/select/textarea (incl. checkbox/radio), only record when
        // the value actually changed. Calendar page-flips and dropdown
        // expansions don't change values → filtered out by handler.
        // For checkbox/radio we track .checked instead of .value.
        // For all other elements (button, a, div, …) default to true so
        // normal clicks are never blocked by this filter.
        let valueChanged = true;
        if (tag === 'input' && (type === 'checkbox' || type === 'radio')) {
            const oldChecked = !!el.__lastRecordedChecked;
            const newChecked = !!el.checked;
            valueChanged = (oldChecked !== newChecked);
            el.__lastRecordedChecked = newChecked;
        } else if (tag === 'input' || tag === 'select' || tag === 'textarea') {
            const oldValue = el.__lastRecordedValue || '';
            const newValue = el.value || '';
            valueChanged = (oldValue !== newValue);
            el.__lastRecordedValue = newValue;
        }

        // P-Fix-TargetTypeRecognition: infer control type (switch/radio/
        // checkbox/icon_button/slider/button) so the RAW features JSON
        // carries a recognized target_type for diagnostics. nl_converter
        // independently re-derives target_type in Python; this JS-side
        // value is additive and does not override the Python path.
        const targetType = inferTargetType(el);

        return {
            event: event.type,
            tag: tag, type: type, class: cls, text: text, aria_label: ariaLabel,
            role: role, placeholder: placeholder, id: id, name: name,
            value: value, href: href,
            selector: selector,
            label_for: labelFor,
            label_aria_labelledby: labelAriaLabelledby,
            // P-Fix-LabelFallback: new label sources — consumed by Python
            // _resolve_label with priority: title_attr > data_tooltip >
            // icon_label (between placeholder and parent_text). Without these,
            // icon-only buttons fall back to tag name → "Click 'button' button".
            title_attr: titleAttr,
            data_tooltip: dataTooltip,
            icon_label: iconLabel,
            // P-Fix-RowLabel: contextual labels for icon-only buttons —
            // consumed by Python _resolve_label as fallback when all other
            // label sources are empty (priority: row_label > dialog_heading).
            row_label: rowLabel,
            dialog_heading: dialogHeading,
            parent_tag: parentTag, parent_text: parentText,
            parent_class: parentClass, parent_aria_label: parentAriaLabel,
            container_anchor: containerAnchor,
            recorded_locator: recordedLocator,
            // P-Fix-TargetTypeRecognition: recognized control type for
            // diagnostics (empty string when no specific control matched).
            target_type: targetType,
            url: location.href,
            timestamp: Date.now(),
            valueChanged: valueChanged,
        };
    }

    // ── Filter 2: auxiliary click blacklist ──────────────────────────────
    // Calendar nav arrows, modal close/confirm, dropdown expand arrows —
    // these are helper UI elements whose clicks don't represent user intent.
    // Matching any selector here (or being a descendant) → click is dropped.
    // P-Fix: removed .ant-picker-cell / .ant-picker-time-panel-cell-inner —
    // date cell clicks need special handling (see handler below) because Ant
    // Design DatePicker sets input.value programmatically, so the standard
    // input/change listener never fires and the selected date was lost.
    const IGNORE_SELECTORS = [
        '.ant-picker-next-icon',                 // calendar next-month arrow
        '.ant-picker-prev-icon',                 // calendar prev-month arrow
        '.ant-picker-ok',                        // time picker OK button
        '.ant-modal-close',                      // modal close X
        '.ant-modal-confirm',                    // modal confirm/cancel wrapper
        '.ant-select-arrow',                     // dropdown expand arrow
        '.ant-dropdown-trigger',                 // dropdown trigger wrapper
        // P-Fix-DialogLastButton: REMOVED '[role="dialog"] button:last-child'
        // — this filter was meant to drop Ant Design's modal OK button, but it
        // also dropped shadcn Dialog's Update button (the legitimate submit
        // button at the end of the dialog footer). The OK button is already
        // covered by the .ant-modal-confirm selector above, so this generic
        // filter is redundant and harmful. Removing it lets Update/Save
        // buttons through.
        // Element Plus equivalents
        '.el-picker-panel__icon-btn',            // el-date-picker prev/next arrow
        '.el-time-panel__btn',                    // el-time-picker confirm/cancel
    ];

    function isIgnored(el) {
        try {
            return IGNORE_SELECTORS.some(function (sel) {
                return el.matches(sel) || el.closest(sel);
            });
        } catch (e) {
            return false;
        }
    }

    // P1-Whitelist: gate that decides whether an element is "recordable".
    // Recording is failure-triggered: the user only records when a step
    // failed, so they expect every captured action to be a real business
    // operation that can be replayed. Layout containers (div/span/p/li/td)
    // and decorative elements produce noise steps like "Click '' button"
    // that can never be replayed. This whitelist drops them at the source
    // before getFeatures() runs, so no per-symptom filter is needed later.
    //
    // Whitelist (record):
    //   - Core interactive tags: button, a, select, textarea
    //   - input (except type=hidden / file which need special handling)
    //   - ARIA interactive roles: switch, tab, menuitem, option, checkbox,
    //     radio, slider, combobox, link, button, treeitem, menuitemcheckbox,
    //     menuitemradio, spinbutton, textbox, searchbox, listbox
    //   - contenteditable elements
    //   - [role=dialog]/[role=alertdialog] heading clicks (modal dismissal)
    //
    // Blacklist (drop):
    //   - Layout tags: div, span, p, li, td, th, tr, section, article,
    //     header, footer, nav, main, form, label, h1-h6 (plain text clicks)
    //   - body, html (page background clicks)
    //   - input[type=hidden], input[type=file]
    //   - svg, path, circle (icon internals — handled by parent button)
    //
    // Notes:
    //   - Date picker cells bypass this gate (isDatePickerCell handles them
    //     earlier in the handler).
    //   - Menu submenu titles (.ant-menu-submenu-title) are <li> but should
    //     be recorded — we check for menu wrapper ancestry as an exception.
    function isRecordable(el) {
        try {
            var tag = (el.tagName || '').toLowerCase();
            var type = (el.getAttribute('type') || '').toLowerCase();
            var role = (el.getAttribute('role') || '').toLowerCase();

            // Blacklist: body/html (page background)
            if (tag === 'body' || tag === 'html') return false;

            // Blacklist: input[type=hidden] / input[type=file]
            if (tag === 'input' && (type === 'hidden' || type === 'file')) return false;

            // Whitelist: core interactive tags
            if (tag === 'button' || tag === 'a' || tag === 'select' || tag === 'textarea') return true;
            if (tag === 'input') return true;  // type=hidden/file already excluded above

            // Whitelist: contenteditable (rich text editors)
            if (el.isContentEditable) return true;

            // Whitelist: ARIA interactive roles
            var interactiveRoles = [
                'switch', 'tab', 'menuitem', 'option', 'checkbox', 'radio',
                'slider', 'combobox', 'link', 'button', 'treeitem',
                'menuitemcheckbox', 'menuitemradio', 'spinbutton',
                'textbox', 'searchbox', 'listbox', 'menu', 'menubar'
            ];
            if (interactiveRoles.indexOf(role) >= 0) return true;

            // Whitelist exception: Ant Design / Element Plus menu submenu
            // titles are <li> tags but represent real user actions (expand
            // menu). Detect by closest() to the menu title wrapper.
            if (el.closest('.ant-menu-submenu-title, .el-submenu__title, .ant-menu-item, .el-menu-item')) return true;

            // Whitelist exception: Ant Design / Element Plus select option
            // items (rendered as <div> with class but no ARIA role).
            if (el.closest('.ant-select-item-option, .el-select-dropdown__item')) return true;

            // P-Fix-InteractiveDiv (v3): broaden to capture interactive divs
            // that lack semantic tags/roles. Without this, clicks on shadcn/ui
            // Command items, Radix popper wrappers, and custom div-based
            // dropdowns are silently dropped.
            //
            // Evidence: runGuid=150564f5 — 4 clicks on tag=div role= (empty)
            // were dropped; user was selecting from "Filter by Service Type"
            // shadcn/ui combobox. The combobox trigger is button[role=combobox]
            // (detected by audit-dom), but the user's clicks landed on plain
            // divs (likely popover content wrappers or command items without
            // role="option").
            //
            // New checks (attribute-based, no getComputedStyle — fast):
            //   - [tabindex]: keyboard-focusable elements (including tabindex="-1"
            //     which means programmatically focusable — still interactive)
            //   - [aria-haspopup]: elements explicitly marked as opening a popup
            //     (dropdown, dialog, listbox, etc.)
            //   - [aria-expanded]: expandable/collapsible controls
            //   - [cmdk-item]: shadcn/ui Command items (cmdk library)
            //   - [data-cmdk-item]: alternative cmdk attribute
            //   - [data-radix-popper-content-wrapper]: Radix Popover/Tooltip wrapper
            //   - [onclick]: inline onclick handler (legacy but explicit)
            if (el.hasAttribute && el.hasAttribute('tabindex')) return true;
            if (el.hasAttribute && el.hasAttribute('aria-haspopup')) return true;
            if (el.hasAttribute && el.hasAttribute('aria-expanded')) return true;
            if (el.hasAttribute && (el.hasAttribute('cmdk-item') || el.hasAttribute('data-cmdk-item'))) return true;
            if (el.hasAttribute && el.hasAttribute('data-radix-popper-content-wrapper')) return true;
            if (el.hasAttribute && el.hasAttribute('onclick')) return true;

            // Blacklist: everything else (div, span, p, li, td, th, tr,
            // section, article, header, footer, nav, main, form, label,
            // h1-h6, svg, path, circle, etc.)
            return false;
        } catch (e) {
            // On any error, default to recordable (don't lose user actions)
            return true;
        }
    }

    // P-Fix-ProbeInteractivity: deep-probe an element that failed the
    // fast-path isRecordable() check AND the ancestor closest() search.
    //
    // Why: isRecordable checks semantic tags + ARIA roles (fast-path).
    // resolveRecordableTarget walks ancestors looking for the same.
    // Both miss a common case in modern UI libraries (shadcn/ui, Radix,
    // Headless UI, Ant Design, Element Plus): option/menu items rendered
    // as plain <div> with NO semantic attributes at all — they're only
    // recognizable by being inside an interaction container.
    //
    // This function is the "last-chance probe": when the fast-path and
    // ancestor search both fail, check if the element is inside a known
    // interaction container. If so, the element itself is likely a
    // selectable option / menu item / dialog content — return it.
    //
    // Performance: called ONLY after isRecordable + closest both fail,
    // so the vast majority of clicks (buttons, links, inputs) never reach
    // here. The single closest() call is O(depth) but bounded by document.
    //
    // Universal: no framework-specific option selectors — only semantic
    // container roles + framework dropdown wrappers. Works for any
    // library that puts options inside a listbox/menu/dialog/popper.
    //
    // Evidence: runGuid=150564f5 — 4 clicks on tag=div role=(empty) inside
    // a Radix popper wrapper were dropped by isRecordable + closest.
    function probeForInteractivity(el) {
        if (!el || el.nodeType !== 1) return null;
        try {
            // Tier A: non-semantic interaction attributes on the element itself.
            // These are "soft" signals kept out of isRecordable to keep the
            // fast-path pure. They're rare on real noise (layout divs don't
            // have tabindex/aria-haspopup), so checking them here is cheap.
            if (el.hasAttribute('tabindex')) return el;
            if (el.hasAttribute('aria-haspopup')) return el;
            if (el.hasAttribute('aria-expanded')) return el;
            if (el.hasAttribute('aria-selected')) return el;
            if (el.hasAttribute('cmdk-item') || el.hasAttribute('data-cmdk-item')) return el;
            if (el.hasAttribute('data-radix-popper-content-wrapper')) return el;
            if (el.hasAttribute('onclick')) return el;
            if (el.isContentEditable) return el;

            // Tier B: semantic container context. If the element is inside a
            // known interaction container, treat the element itself as
            // interactive — it's likely a selectable option, menu item, or
            // dialog content that the user clicked.
            //
            // Containers detected (semantic roles + framework wrappers):
            //   [role="listbox"]      — combobox option list (shadcn/ui, Radix)
            //   [role="list"]         — generic list items
            //   [role="menu"]         — dropdown menu items
            //   [role="dialog"]       — modal content (interactive area)
            //   [role="alertdialog"]  — alert dialog content
            //   [role="tree"]         — tree node items
            //   [role="grid"]         — grid cell items
            //   [data-radix-popper-content-wrapper] — Radix Popover/Select portal
            //   .ant-select-dropdown — Ant Design select dropdown
            //   .el-select-dropdown  — Element Plus select dropdown
            //   .ant-select-item-option, .el-select-dropdown__item — framework options
            var container = el.closest(
                '[role="listbox"], [role="list"], [role="menu"], ' +
                '[role="dialog"], [role="alertdialog"], [role="tree"], [role="grid"], ' +
                '[data-radix-popper-content-wrapper], ' +
                '.ant-select-dropdown, .el-select-dropdown, ' +
                '.ant-select-item-option, .el-select-dropdown__item'
            );
            if (container) return el;

            return null;
        } catch (e) {
            return null;
        }
    }

    // P-Fix-AncestorRecordable: resolve target to nearest recordable ancestor.
    //
    // Why: shadcn/ui combobox and other modern component libraries render
    // interactive controls as nested structures where the real interactive
    // element is an ancestor <button role="combobox"> but the user's click
    // lands on an inner <span>, <svg>, or <div> (icon, text label).
    // Browsers set event.target to the innermost element, so isRecordable
    // sees a layout tag and drops the event — losing the user's real action.
    //
    // Fix: when isRecordable(target) is false, walk up the ancestor chain
    // (via closest()) to find the nearest recordable element. If found,
    // return that ancestor; the caller uses it as the effective target.
    // If no ancestor is recordable, return null (event is dropped).
    //
    // Evidence: runGuid=d71ff6e1 Step3 — user clicked shadcn/ui combobox
    // (page has shadcn-combobox:1 per audit-dom), but event.target was
    // <html> and <div> → isRecordable returned false → event dropped →
    // stop_recording returned 0 steps.
    //
    // Safety:
    //   - The selector list mirrors isRecordable's whitelist (tags + roles
    //     + framework classes), so the same noise filter applies — we just
    //     apply it to the ancestor chain instead of the target alone.
    //   - isIgnored() is still checked upstream on the original target, so
    //     IGNORE_SELECTORS (calendar nav, modal close, etc.) still drop
    //     events even if an ancestor is recordable.
    //   - Bounded by closest(), which stops at document — no infinite loop.
    function resolveRecordableTarget(el) {
        if (!el || el.nodeType !== 1) return null;
        if (isRecordable(el)) return el;
        try {
            // Build selector mirroring isRecordable whitelist:
            //   - core interactive tags
            //   - input (exclude hidden/file via :not)
            //   - ARIA interactive roles
            //   - framework-specific class exceptions
            //   - P-Fix-InteractiveDiv (v3): interactive div attributes
            var sel = [
                'button', 'a', 'select', 'textarea',
                'input:not([type="hidden"]):not([type="file"])',
                '[role="switch"], [role="tab"], [role="menuitem"], [role="option"]',
                '[role="checkbox"], [role="radio"], [role="slider"], [role="combobox"]',
                '[role="link"], [role="button"], [role="treeitem"]',
                '[role="menuitemcheckbox"], [role="menuitemradio"], [role="spinbutton"]',
                '[role="textbox"], [role="searchbox"], [role="listbox"], [role="menu"], [role="menubar"]',
                '[contenteditable="true"]',
                '.ant-menu-submenu-title, .el-submenu__title, .ant-menu-item, .el-menu-item',
                '.ant-select-item-option, .el-select-dropdown__item',
                // P-Fix-InteractiveDiv (v3): interactive div attributes
                '[tabindex]',
                '[aria-haspopup]',
                '[aria-expanded]',
                '[cmdk-item], [data-cmdk-item]',
                '[data-radix-popper-content-wrapper]',
                '[onclick]'
            ].join(', ');
            var ancestor = el.closest(sel);
            if (ancestor && ancestor.nodeType === 1) return ancestor;

            // P-Fix-ProbeInteractivity: last-chance probe for elements that
            // failed both the fast-path (isRecordable) and ancestor search
            // (closest). Checks for non-semantic interaction attributes and
            // interaction container context (listbox, menu, dialog, popper).
            // See probeForInteractivity() for details.
            var probed = probeForInteractivity(el);
            if (probed) return probed;

            return null;
        } catch (e) {
            return null;
        }
    }

    // P0-Semantic: Map HTML tag + type to ARIA implicit role (ARIA 1.2).
    // Playwright role selectors use these roles - they survive React
    // re-renders because role is semantic, not visual (Tailwind classes
    // change between builds, role does not).
    function getImplicitRole(tag, type) {
        type = (type || '').toLowerCase();
        if (tag === 'button') return 'button';
        if (tag === 'a') return 'link';
        if (tag === 'textarea') return 'textbox';
        if (tag === 'select') return 'combobox';
        if (tag === 'input') {
            if (['text', 'email', 'password', 'tel', 'url', 'date', 'time', 'datetime-local', 'month', 'week', 'color'].indexOf(type) >= 0) return 'textbox';
            if (type === 'checkbox') return 'checkbox';
            if (type === 'radio') return 'radio';
            if (type === 'submit' || type === 'button' || type === 'reset' || type === 'image') return 'button';
            if (type === 'search') return 'searchbox';
            if (type === 'number') return 'spinbutton';
            if (type === 'range') return 'slider';
            return 'textbox';
        }
        if (tag === 'h1' || tag === 'h2' || tag === 'h3' || tag === 'h4' || tag === 'h5' || tag === 'h6') return 'heading';
        return '';
    }

    // P-Fix-TargetTypeRecognition: infer target_type from element heuristics
    // so the RAW features JSON carries a recognized control type for
    // diagnostics and downstream consumers. Recognizes (in priority order,
    // first match wins):
    //   1. switch     — shadcn Switch: button.peer.h-6.w-11 or role="switch"
    //   2. radio      — button[role="radio"] or peer.h-4.w-4 (NOT rounded-sm)
    //   3. checkbox   — button[role="checkbox"] or peer.h-4.w-4.rounded-sm
    //   4. icon_button — BUTTON with no visible text and only an svg child
    //   5. slider     — role="slider" or SPAN with "slider" in class
    //   6. button     — default fallback for BUTTON / role="button"
    // Returns '' for non-button elements (nl_converter re-derives via
    // _infer_target_type in Python — Task 10 extends that path separately).
    function inferTargetType(el) {
        try {
            var tag = (el.tagName || '').toLowerCase();
            var role = (el.getAttribute('role') || '').toLowerCase();
            var cls = typeof el.className === 'string' ? el.className.toLowerCase() : '';
            var classTokens = cls.split(/\s+/);
            function hasClass(token) { return classTokens.indexOf(token) >= 0; }

            // 1. switch — shadcn Switch (button.peer.h-6.w-11) or WAI-ARIA switch
            if (role === 'switch') return 'switch';
            if (tag === 'button' && hasClass('peer') && hasClass('h-6') && hasClass('w-11')) return 'switch';

            // 2. radio — shadcn RadioGroup item: button[role="radio"] or
            // peer.h-4.w-4. Distinguished from checkbox by absence of
            // rounded-sm (shadcn radio uses rounded-full).
            if (role === 'radio') return 'radio';
            if (tag === 'button' && hasClass('peer') && hasClass('h-4') && hasClass('w-4') && !hasClass('rounded-sm')) return 'radio';

            // 3. checkbox — shadcn Checkbox: button[role="checkbox"] or
            // peer.h-4.w-4.rounded-sm.
            if (role === 'checkbox') return 'checkbox';
            if (tag === 'button' && hasClass('peer') && hasClass('h-4') && hasClass('w-4') && hasClass('rounded-sm')) return 'checkbox';

            // 4. icon_button — BUTTON whose only visible content is an icon.
            // No direct text (innerText empty/whitespace) AND has an svg
            // descendant whose class is empty or contains "lucide" (shadcn's
            // default icon library). Other icon libraries (Heroicons / FA)
            // are handled by nl_converter's _infer_target_type fallback.
            if (tag === 'button') {
                var innerText = (el.innerText || '').trim();
                if (!innerText) {
                    var svgEl = el.querySelector('svg');
                    if (svgEl) {
                        var svgClass = (svgEl.getAttribute('class') || '').toLowerCase();
                        if (!svgClass || svgClass.indexOf('lucide') >= 0) {
                            return 'icon_button';
                        }
                    }
                }
            }

            // 5. slider — WAI-ARIA slider (works for span/button hosts) or
            // SPAN whose class contains "slider" (custom slider implementations).
            if (role === 'slider') return 'slider';
            if (tag === 'span' && cls.indexOf('slider') >= 0) return 'slider';

            // 6. button — default fallback
            if (tag === 'button' || role === 'button') return 'button';

            return '';
        } catch (e) {
            return '';
        }
    }

    function buildSelector(el, tag, type, id, cls, ariaLabel, text, role, labelFor, placeholder) {
        // P0-Semantic: selector priority revised to produce Playwright role
        // selectors first (most stable for React apps):
        //   1. data-testid > 2. role[name] > 3. aria-label CSS > 4. placeholder CSS
        //   > 5. #id(filtered) > 6. tag.class(filtered) > 7. tag:has-text > 8. tag
        //
        // Why role selectors are #2:
        //   role=button[name="Submit"] matches by ARIA role + accessible name.
        //   React re-renders change Tailwind classes (inline-flex, items-center)
        //   but never change role or accessible name.

        // 1. data-testid (highest priority - explicitly for testing)
        const testId = el.getAttribute('data-testid');
        if (testId) return `[data-testid="${testId}"]`;

        // 2. P0-Semantic: Playwright role selector
        //    Format: role=<role>[name="<accessible name>"]
        //    Playwright resolves accessible name via the same algorithm as
        //    screen readers: aria-label > aria-labelledby > label[for] > text.
        var effectiveRole = role || getImplicitRole(tag, type);
        if (effectiveRole) {
            var accName = ariaLabel || labelFor || '';
            if (!accName && text && text.length <= 80) accName = text;
            if (!accName && placeholder) accName = placeholder;
            if (accName) {
                var escaped = accName.substring(0, 60).replace(/"/g, '\\"').replace(/[\n\r]+/g, ' ');
                return 'role=' + effectiveRole + '[name="' + escaped + '"]';
            }
            // No accessible name -> role only (ordinal_index disambiguates)
            return 'role=' + effectiveRole;
        }

        // 3. aria-label (CSS - backup when role not applicable)
        if (ariaLabel) return `${tag}[aria-label="${ariaLabel.substring(0, 50)}"]`;

        // 4. placeholder (CSS - text inputs without label)
        if (placeholder) return `${tag}[placeholder="${placeholder.substring(0, 50)}"]`;

        // 5. #id (DEPRIORITIZED - only if NOT a known dynamic ID pattern)
        if (id) {
            const isDynamic = id.startsWith('rc-') ||
                              id.startsWith('form_item_') ||
                              id.startsWith('__react_component__') ||
                              /^.+-\d{4,}$/.test(id) ||
                              /^[\w-]{16,}$/.test(id);
            if (!isDynamic) return `#${id}`;
        }

        // 6. tag.class (filter out CSS-in-JS hash classes - last resort)
        if (cls) {
            const classList = cls.split(/\\s+/).filter(c => c);
            const stableClasses = classList.filter(c =>
                !c.startsWith('css-') &&
                !c.startsWith('sc-') &&
                !c.startsWith('__react')
            );
            if (stableClasses.length > 0) {
                const classes = stableClasses.slice(0, 2).join('.');
                return `${tag}.${classes}`;
            }
        }

        // 7. tag:has-text("...") (Playwright text selector - last resort)
        if (text) {
            const shortText = text.substring(0, 30).replace(/"/g, '\\"');
            return `${tag}:has-text("${shortText}")`;
        }

        // 8. fallback: just tag
        return tag || 'element';
    }

    // P-Fix: detect date picker cell clicks (Ant Design + Element Plus).
    // When a date cell is clicked, the picker sets input.value programmatically
    // (no DOM input/change event fires). We defer-read the input value after
    // React/Vue updates, then emit a synthetic 'date_pick' event.
    function isDatePickerCell(el) {
        // P-Fix: cover ALL Ant Design + Element Plus picker cell types.
        // Returns the cell subtype string ('date'/'time'/'year'/'month'/
        // 'decade'/'quarter'/'week') or null if not a date picker cell.
        // Previously returned boolean — callers could not distinguish subtypes.
        var typeMap = [
            ['.ant-picker-cell', 'date'],
            ['.ant-picker-time-panel-cell-inner', 'time'],
            ['.ant-picker-year-panel-cell', 'year'],
            ['.ant-picker-month-panel-cell', 'month'],
            ['.ant-picker-decade-panel-cell', 'decade'],
            ['.ant-picker-quarter-panel-cell', 'quarter'],
            ['.ant-picker-week-panel-row', 'week'],
            ['.el-date-table-cell', 'date'],
            ['.el-time-spinner__item', 'time'],
            ['.el-year-table-cell', 'year'],
            ['.el-month-table-cell', 'month'],
        ];
        for (var i = 0; i < typeMap.length; i++) {
            var sel = typeMap[i][0];
            var subtype = typeMap[i][1];
            if (el.matches(sel) || el.closest(sel)) {
                return subtype;
            }
        }
        return null;
    }

    function findPickerInput() {
        // P-Fix: query all visible picker inputs and return the one that's
        // currently active (focus) or the first visible one. Previously only
        // queried '.ant-picker:not(.ant-picker-dropdown) input' which missed
        // pickers inside dropdown panels and RangePicker's dual inputs.
        // P-Fix-Subtype: detect picker subtype (date/datetime/range/time) from
        // container class so downstream can distinguish execution paths.
        function detectAntdSubtype(container) {
            if (!container) return 'date';
            var cls = container.className || '';
            if (cls.indexOf('ant-picker-range') >= 0) return 'range';
            // antd has no explicit datetime class on the container; detect by
            // presence of time panel in dropdown or format attribute on input
            var input = container.querySelector('input');
            if (input) {
                var fmt = input.getAttribute('format') || '';
                if (fmt && fmt.indexOf('HH') >= 0) return 'datetime';
            }
            return 'date';
        }
        var antInputs = document.querySelectorAll('.ant-picker input, .ant-picker-input input');
        for (var i = 0; i < antInputs.length; i++) {
            var inp = antInputs[i];
            // Skip inputs inside dropdown panels (those are part of the popup)
            if (inp.closest('.ant-picker-dropdown')) continue;
            // Prefer the focused input (RangePicker has two inputs)
            if (document.activeElement === inp) {
                var c = inp.closest('.ant-picker');
                return { input: inp, framework: 'antd', container: '.ant-picker', subtype: detectAntdSubtype(c) };
            }
        }
        // No focused input — return first visible antd picker input
        for (var i = 0; i < antInputs.length; i++) {
            var inp = antInputs[i];
            if (inp.closest('.ant-picker-dropdown')) continue;
            var rect = inp.getBoundingClientRect();
            if (rect.width > 0 && rect.height > 0) {
                var c = inp.closest('.ant-picker');
                return { input: inp, framework: 'antd', container: '.ant-picker', subtype: detectAntdSubtype(c) };
            }
        }
        // Element Plus fallback
        var elInput = document.querySelector('.el-date-editor input, .el-date-editor .el-input__inner');
        if (elInput) {
            var ec = elInput.closest('.el-date-editor');
            var esubtype = 'date';
            if (ec) {
                var ecls = ec.className || '';
                if (ecls.indexOf('el-date-editor--datetime') >= 0) esubtype = 'datetime';
                else if (ecls.indexOf('el-date-editor--daterange') >= 0) esubtype = 'range';
                else if (ecls.indexOf('el-date-editor--time') >= 0) esubtype = 'time';
            }
            return { input: elInput, framework: 'elp', container: '.el-date-editor', subtype: esubtype };
        }
        return null;
    }

    function handleDateCellClick(cellEl, cellSubtype) {
        var pickerInfo = findPickerInput();
        if (!pickerInfo) return; // no visible picker input — silently drop
        var inputEl = pickerInfo.input;
        // P-Fix-Subtype: capture cell subtype (from isDatePickerCell) and picker
        // subtype (from findPickerInput) so downstream NLConverter + executor
        // can distinguish date/datetime/range/time/year/month/week paths.
        var pickerSubtype = pickerInfo.subtype || 'date';
        var cellType = cellSubtype || 'date';
        // Defer reading value — React/Vue state update + re-render hasn't
        // completed yet at click time. 200ms is safe for even slow SPAs.
        setTimeout(function() {
            try {
                var value = inputEl.value || '';
                var ariaLabel = inputEl.getAttribute('aria-label') || '';
                var placeholder = inputEl.getAttribute('placeholder') || '';
                // Label via <label for>
                var labelFor = '';
                var inputId = inputEl.id;
                if (inputId) {
                    var labelEl = document.querySelector('label[for="' + inputId.replace(/"/g, '\\"') + '"]');
                    if (labelEl) labelFor = (labelEl.innerText || '').trim();
                }
                // Label via aria-labelledby
                var labelAriaLabelledby = '';
                var labelledBy = inputEl.getAttribute('aria-labelledby');
                if (labelledBy) {
                    var labelEl2 = document.getElementById(labelledBy);
                    if (labelEl2) labelAriaLabelledby = (labelEl2.innerText || '').trim();
                }
                var features = {
                    event: 'date_pick',
                    tag: 'input',
                    type: 'text',
                    class: inputEl.className || '',
                    text: '',
                    aria_label: ariaLabel,
                    role: '',
                    placeholder: placeholder,
                    id: inputId || '',
                    name: inputEl.getAttribute('name') || '',
                    value: value,
                    href: '',
                    selector: buildSelector(inputEl, 'input', inputId, inputEl.className, ariaLabel, ''),
                    label_for: labelFor,
                    label_aria_labelledby: labelAriaLabelledby,
                    parent_tag: 'div',
                    parent_text: '',
                    parent_class: pickerInfo.container,
                    parent_aria_label: '',
                    url: location.href,
                    timestamp: Date.now(),
                    valueChanged: true,
                    // P-Fix: aggregation key — same picker container merges
                    // month-flip + day-pick into one step
                    picker_container: pickerInfo.container,
                    // P-Fix-Subtype: cell + picker subtype for downstream routing
                    picker_subtype: pickerSubtype,
                    cell_type: cellType,
                };
                if (window.__recorder_callback) {
                    window.__recorder_callback(JSON.stringify(features));
                }
            } catch (e) {
                // Silent — must not disrupt user interaction
            }
        }, 200);
    }

    // P-Fix: detect menu context for submenu expansion vs leaf click.
    // Returns { is_submenu_title: bool, menu_path: string } or null.
    function detectMenuContext(el) {
        var submenuTitle = el.closest('.ant-menu-submenu-title, .el-submenu__title');
        if (!submenuTitle) return null;
        // Walk up the menu tree to build the full path.
        // Guard against infinite loops with a max depth (5 levels is enough
        // for any nested menu; previously this could freeze the browser if
        // querySelector returned the same element on each iteration).
        var pathParts = [];
        var current = submenuTitle;
        var visited = []; // track visited nodes to detect cycles
        var depth = 0;
        while (current && depth < 5) {
            // Cycle detection
            if (visited.indexOf(current) !== -1) break;
            visited.push(current);

            var titleEl = current.querySelector('.ant-menu-title-content, .el-submenu__title span, span');
            var title = titleEl ? (titleEl.innerText || '').trim() : '';
            if (!title) title = (current.innerText || '').trim();
            if (title) pathParts.unshift(title);

            var parent = current.parentElement;
            if (!parent) break;
            var submenuWrap = parent.closest('.ant-menu-submenu, .el-submenu');
            if (!submenuWrap || submenuWrap === current) break;
            current = submenuWrap.querySelector('.ant-menu-submenu-title, .el-submenu__title');
            if (!current || current === submenuWrap) break;
            depth++;
        }
        return { is_submenu_title: true, menu_path: pathParts.join(' > ') };
    }

    // P-Fix-PointerdownPreSnapshot: pre-record click target on pointerdown.
    //
    // Problem: Radix Popover/Command (shadcn/ui) and Headless UI remove the
    // option element from the DOM on mousedown — BEFORE the click event fires.
    // When click finally fires, the option is gone and the browser retargets
    // the click to whatever element is now under the cursor (often <html> or
    // the underlying panel). The recorder sees a click on <html>, not on the
    // option the user actually clicked.
    //
    // Evidence (runGuid=fddf05bb, 2026-07-24):
    //   - User selected an option from "Filter by Service Type" combobox
    //   - DEBUG showed: click tag=html, then click tag=div role=tabpanel
    //   - Both clicks had no connection to the option the user picked
    //   - stop_recording returned 1 step (the tabpanel click), missing the
    //     dropdown selection entirely
    //
    // Universal fix (industry standard for Radix/Headless UI):
    //   - Listen for pointerdown (fires BEFORE mousedown/click, while the
    //     option element is still in the DOM)
    //   - If pointerdown target is inside a dropdown/menu/listbox, snapshot
    //     the element + its features
    //   - When the subsequent click fires, if click.target !== pointerdown
    //     target (meaning DOM was removed), use the snapshotted element
    //
    // This is the same approach used by Playwright's official recorder and
    // Testing Library's userEvent.pointer — they capture the real target
    // before the DOM mutation can hide it.
    window.__recorder_pointerdown_snapshot = null;
    // P-Fix-ComboboxTriggerLabel: stores the label text of the most recently
    // clicked combobox trigger button. Used when an option is selected to
    // provide the dropdown label (e.g., "Filter by Service Type" instead
    // of the current value "RLHF").
    window.__recorder_combobox_trigger_label = '';
    window.__recorder_combobox_trigger_ts = 0;

    function _onPointerDown(event) {
        if (!window.__recorder_active) return;
        if (!event || !event.isTrusted) return;
        if (event.target.nodeType !== 1) return;

        // P-Debug: log all pointerdown events to diagnose dropdown capture.
        // This is critical for diagnosing Radix/Headless UI option clicks.
        try {
            var _dbgTag = (event.target.tagName || '').toLowerCase();
            var _dbgRole = event.target.getAttribute('role') || '';
            var _dbgText = (event.target.textContent || '').trim().substring(0, 80);
            // Check what container (if any) the target is inside
            var _dbgContainer = event.target.closest(
                '[role="listbox"], [role="list"], [role="menu"], ' +
                '[role="option"], [role="menuitem"], [role="menuitemradio"], [role="menuitemcheckbox"], ' +
                '[data-radix-popper-content-wrapper], [cmdk-root], [data-radix-select-content], ' +
                '.ant-select-dropdown, .el-select-dropdown, ' +
                '.ant-select-item-option, .el-select-dropdown__item'
            );
            var _dbgContainerTag = _dbgContainer
                ? ((_dbgContainer.tagName || '').toLowerCase() +
                   '[' + (_dbgContainer.getAttribute('role') || '') + ']' +
                   '[' + (_dbgContainer.getAttribute('data-radix-popper-content-wrapper') !== null ? 'popper-wrapper' : '') + ']')
                : 'none';
            if (window.__recorder_callback) {
                window.__recorder_callback(JSON.stringify({
                    __debug: true,
                    __pointerdown: true,
                    tag: _dbgTag,
                    role: _dbgRole,
                    text: _dbgText,
                    container: _dbgContainerTag,
                    has_snapshot: !!window.__recorder_pointerdown_snapshot,
                    timestamp: Date.now()
                }));
            }
        } catch (_dbgE) {}

        // P-Fix-ComboboxTriggerLabel: when user clicks a combobox trigger
        // button, snapshot the trigger + its nearby label text. When the
        // user later selects an option, we use this label as the dropdown
        // label (e.g., "Select 'X' from 'Filter by Service Type' dropdown").
        //
        // Problem: Radix/shadcn combobox options have no label association
        // to the trigger. The trigger button's text is the CURRENT VALUE
        // (e.g., "RLHF"), not the field label (e.g., "Filter by Service
        // Type"). Without this snapshot, the recorder uses the option's
        // text as both the value AND the label → "Select 'RLHF' from 'RLHF'
        // dropdown" (wrong — should be "Filter by Service Type").
        //
    // P-Fix-TriggerLabelAlign: align with executor-side strategy 9
    // (form_template.py.tpl _locate_combobox JS scan). Both sides now use
    // the same DOM traversal: 3 ancestor levels × all previous siblings,
    // short-text candidates (< 80 chars), tag whitelist + data-slot attrs.
    //
    // Why align: recording, manual creation, and import must produce the
    // same label for the same combobox. If recording uses a stricter/different
    // traversal than execution, the recorded case text diverges from what
    // execution can re-resolve. Aligning the traversal keeps the three
    // case-sources consistent.
    //
    // Evidence (runGuid=d157f95d, 2026-07-24):
    //   Before: "Select 'RLHF' from 'RLHF' dropdown" (findTriggerLabel
    //           returned '' → nl_converter fell back to option text)
    //   Expected: "Select 'RLHF' from 'Filter by Service Type' dropdown"
    //
    // Tag whitelist (priority order):
    //   1. <label>             — explicit form label
    //   2. [data-slot='form-label'] / [data-slot='label'] — shadcn label
    //   3. <legend>            — fieldset legend
    //   4. h1-h6               — heading text
    //   5. <p> / <span>        — short paragraph/span
    //   6. <div>               — last resort (short text only)
    //
    // Excluded: <button>, <input>, <select>, <textarea>, <svg>, <img>,
    //           combobox itself (avoids capturing the trigger's current value
    //           like "RLHF" as the label).
    function _isLabelLike(el) {
        if (!el || !el.tagName) return false;
        var tag = el.tagName.toLowerCase();
        if (tag === 'label') return true;
        if (tag === 'legend') return true;
        if (/^h[1-6]$/.test(tag)) return true;
        if (tag === 'p' || tag === 'span') return true;
        // shadcn data-slot labels
        var slot = el.getAttribute && (el.getAttribute('data-slot') || '');
        if (slot === 'form-label' || slot === 'label') return true;
        // div only if it has short text AND no block-level children
        // (avoids matching container divs with long body text)
        if (tag === 'div') {
            var txt = (el.textContent || '').trim();
            if (txt.length === 0 || txt.length > 80) return false;
            // Reject if it contains block-level children (likely a container, not a label)
            var blockChild = el.querySelector('div, p, h1, h2, h3, h4, h5, h6, ul, ol, table');
            if (blockChild) return false;
            return true;
        }
        return false;
    }

    function findTriggerLabel(triggerEl) {
        try {
            if (!triggerEl) return '';
            // P-Fix-Debug: collect candidates for diagnostics
            var _candidates = [];
            var node = triggerEl;
            // P-Fix-Align: 3 ancestor levels — matches executor strategy 9
            for (var depth = 0; depth < 3 && node && node !== document.body; depth++) {
                // Walk all previous siblings at this level
                var sib = node.previousElementSibling;
                while (sib) {
                    if (_isLabelLike(sib)) {
                        var sibText = (sib.textContent || '').trim();
                        // P-Fix-Align: executor uses < 80; we use 1-80 to stay consistent
                        if (sibText.length >= 1 && sibText.length <= 80) {
                            _candidates.push({
                                text: sibText.substring(0, 80),
                                tag: (sib.tagName || '').toLowerCase(),
                                depth: depth
                            });
                        }
                    }
                    sib = sib.previousElementSibling;
                }
                node = node.parentElement;
            }
            // P-Fix-Priority: return the highest-priority candidate
            // (label > data-slot form-label > legend > h* > p > span > div)
            if (_candidates.length === 0) {
                window.__recorder_trigger_label_debug = {
                    found: false,
                    reason: 'no label-like previous sibling within 3 ancestor levels',
                    ts: Date.now()
                };
                return '';
            }
            var _priority = { 'label': 0, 'legend': 1, 'h1': 2, 'h2': 2, 'h3': 2, 'h4': 2, 'h5': 2, 'h6': 2, 'p': 3, 'span': 4, 'div': 5 };
            _candidates.sort(function(a, b) {
                var pa = _priority[a.tag] !== undefined ? _priority[a.tag] : 99;
                var pb = _priority[b.tag] !== undefined ? _priority[b.tag] : 99;
                if (pa !== pb) return pa - pb;
                // Same priority: prefer shallower depth (closer to trigger)
                return a.depth - b.depth;
            });
            var _best = _candidates[0];
            window.__recorder_trigger_label_debug = {
                found: true,
                text: _best.text,
                tag: _best.tag,
                depth: _best.depth,
                candidate_count: _candidates.length,
                ts: Date.now()
            };
            return _best.text;
        } catch (e) {
            window.__recorder_trigger_label_debug = { found: false, reason: 'exception: ' + (e.message || e), ts: Date.now() };
            return '';
        }
    }

        // Check if pointerdown target is a combobox trigger
        var isComboboxTrigger = event.target.getAttribute &&
            (event.target.getAttribute('role') === 'combobox' ||
             event.target.getAttribute('aria-haspopup') === 'listbox' ||
             event.target.getAttribute('aria-haspopup') === 'true');

        if (isComboboxTrigger) {
            var triggerLabel = findTriggerLabel(event.target);
            if (triggerLabel) {
                window.__recorder_combobox_trigger_label = triggerLabel;
                window.__recorder_combobox_trigger_ts = Date.now();
            }
            // P-Fix-Debug: emit trigger label diagnostic for troubleshooting.
            // Without this log we cannot tell whether findTriggerLabel found
            // the right label, returned empty, or was never called.
            try {
                window.__recorder_callback(JSON.stringify({
                    __debug: true,
                    __combobox_trigger: true,
                    target_tag: (event.target.tagName || '').toLowerCase(),
                    target_role: event.target.getAttribute('role') || '',
                    target_text: (event.target.textContent || '').trim().substring(0, 80),
                    found_label: triggerLabel || '',
                    debug_info: window.__recorder_trigger_label_debug || null,
                    timestamp: Date.now()
                }));
            } catch (_cbE) {}
        }

        // Only snapshot if the target is inside a dropdown container —
        // otherwise pointerdown snapshots are noise and waste memory.
        // P-Fix: expanded to include [cmdk-root] (shadcn/ui Command) and
        // [data-radix-select-content] (Radix Select) which were missing.
        var dropdownContainer = event.target.closest(
            '[role="listbox"], [role="list"], [role="menu"], ' +
            '[role="option"], [role="menuitem"], [role="menuitemradio"], [role="menuitemcheckbox"], ' +
            '[data-radix-popper-content-wrapper], [data-radix-select-content], ' +
            '[cmdk-root], [cmdk-list], [cmdk-item], [data-cmdk-item], ' +
            '.ant-select-dropdown, .el-select-dropdown, ' +
            '.ant-select-item-option, .el-select-dropdown__item'
        );
        if (!dropdownContainer) {
            // P-Fix: do NOT clear the snapshot here! Radix/Headless UI close
            // the dropdown on option-select, which triggers a second
            // pointerdown on the background (e.g., the tabpanel). If we
            // clear the snapshot here, the subsequent click (which fires
            // after the background pointerdown) won't find the snapshot.
            //
            // The snapshot is cleared in the click handler after use, and
            // has a 500ms timeout check in the click handler anyway.
            //
            // Evidence (runGuid=fcbf6ef3):
            //   13:05:31  pointerdown on div[role=option] → snapshot created
            //   13:05:33  pointerdown on div (background) → snapshot CLEARED
            //   13:05:34  click on div role=tabpanel → no snapshot → missed!
            return;
        }

        // Resolve the actual recordable target (may be the element itself or
        // an ancestor like [role="option"])
        var resolved = resolveRecordableTarget(event.target) || event.target;
        if (!resolved) return;

        // Snapshot the element + minimal features for later click matching.
        // We store the element reference + a fallback text snapshot in case
        // the element is detached before click fires.
        window.__recorder_pointerdown_snapshot = {
            element: resolved,
            text: (resolved.textContent || '').trim().substring(0, 200),
            tag: (resolved.tagName || '').toLowerCase(),
            role: resolved.getAttribute('role') || '',
            timestamp: Date.now()
        };
    }

    function handler(event) {
        if (!window.__recorder_active) return;
        // P-Fix-SyntheticEventNoise: drop events not generated by a real user
        // action. Per DOM spec, isTrusted=false for events dispatched via
        // dispatchEvent() or HTMLElement.click() — these are synthetic events
        // fired by page scripts (React state resync, Vue controlled-component
        // re-dispatch, radix focus-trap restoration after modal close, etc.).
        // This is the canonical Playwright recorder filter (see
        // packages/injected/src/recorder/recorder.ts _onClick/_onInput/
        // _onKeyDown — all start with `if (!event.isTrusted) return;`).
        //
        // Effect on the 3 known noise sources:
        //   1. Recording-start "residual value" change on a search box —
        //      fired by page state restore, isTrusted=false → DROPPED.
        //   2. Post-Update dialog-close focus move triggering select change —
        //      radix focus-trap release calls .focus(), whose resulting
        //      blur/change cascade is isTrusted=true (caveat — see below).
        //      However, when the focus move is accompanied by a synthetic
        //      change dispatch (Vue/React), that dispatch is isTrusted=false
        //      → DROPPED. The remaining trusted-change-on-blur case is
        //      handled by the input-pairing filter below.
        //   3. Real user clicks/inputs/changes are all isTrusted=true and
        //      pass through unchanged → gap/capability pipeline unaffected.
        // P-Fix-Debug: log ALL events (including filtered) to diagnose
        // missing select change events. Enhanced (v3) to include outerHTML +
        // parent chain so we can see exactly what element the user clicked
        // when resolveRecordableTarget returns null.
        try {
            var _dbgEl = event.target;
            var _dbgTag = (_dbgEl && _dbgEl.tagName) ? _dbgEl.tagName.toLowerCase() : '';
            var _dbgType = (_dbgEl && _dbgEl.getAttribute) ? (_dbgEl.getAttribute('type') || '') : '';
            var _dbgRole = (_dbgEl && _dbgEl.getAttribute) ? (_dbgEl.getAttribute('role') || '') : '';
            // P-Fix-DebugV3: capture outerHTML (truncated) + parent chain so
            // dropped clicks can be diagnosed without a second test run.
            // Evidence: runGuid=150564f5 — 4 clicks on tag=div role= (empty)
            // were dropped by resolveRecordableTarget; without outerHTML we
            // could not determine if they were popover wrappers, command items,
            // or layout containers.
            var _dbgOuter = '';
            try { _dbgOuter = (_dbgEl && _dbgEl.outerHTML) ? _dbgEl.outerHTML.substring(0, 200) : ''; } catch (_oe) {}
            var _dbgParents = [];
            try {
                var _p = _dbgEl;
                for (var _pi = 0; _pi < 3 && _p; _pi++) {
                    _p = _p.parentElement;
                    if (!_p) break;
                    var _pTag = (_p.tagName || '').toLowerCase();
                    var _pRole = '';
                    var _pClass = '';
                    try { _pRole = _p.getAttribute('role') || ''; } catch (_re) {}
                    try { _pClass = (typeof _p.className === 'string') ? _p.className.substring(0, 80) : ''; } catch (_ce) {}
                    _dbgParents.push(_pTag + ( _pRole ? '[role=' + _pRole + ']' : '') + (_pClass ? '[class=' + _pClass + ']' : ''));
                }
            } catch (_pe) {}
            if (window.__recorder_callback) {
                window.__recorder_callback(JSON.stringify({
                    __debug: true,
                    event_type: event.type,
                    is_trusted: event.isTrusted,
                    tag: _dbgTag,
                    type: _dbgType,
                    role: _dbgRole,
                    outer_html: _dbgOuter,
                    parents: _dbgParents.join(' > '),
                    timestamp: Date.now()
                }));
            }
        } catch (_dbgE) {}
        // P-Fix-ControlledSelect: allow isTrusted=false change events on
        // <select> elements. Framework-controlled <select> (React/Vue/Angular
        // controlled components) re-dispatch change events after user picks
        // an option via a custom dropdown UI (radix-select, el-select,
        // a-select). The framework sets select.value programmatically then
        // calls dispatchEvent(new Event('change')) — which is isTrusted=false.
        //
        // Evidence: centrifuge_pricing "Adjustor Type" dropdown — MCP log
        // shows "DEBUG event_type=change is_trusted=False tag=select" but
        // no RAW event was emitted, causing stop_recording to return 0
        // steps for the select action.
        //
        // Safety: <select> elements don't suffer from the "recording-start
        // residual value" noise that text inputs do (residual text is set
        // by page state restore on focus, not by framework re-dispatch).
        // <select> change events are always user-intent (user picked an
        // option), regardless of isTrusted. The isTrusted filter was
        // designed for text inputs where frameworks re-dispatch input/change
        // during state resync — for <select> this is not a concern.
        //
        // Scope: ONLY <select> + change event. All other isTrusted=false
        // events (synthetic click, synthetic input) are still dropped.
        if (!event.isTrusted) {
            var _ctrlTag = (event.target && event.target.tagName)
                ? event.target.tagName.toLowerCase() : '';
            if (!(_ctrlTag === 'select' && event.type === 'change')) {
                return;
            }
            // Controlled-<select> change: log for traceability
            try {
                if (window.__recorder_callback) {
                    window.__recorder_callback(JSON.stringify({
                        __debug: true,
                        __controlled_select: true,
                        event_type: event.type,
                        is_trusted: event.isTrusted,
                        tag: _ctrlTag,
                        timestamp: Date.now()
                    }));
                }
            } catch (_ctrlLogE) {}
        }
        try {
            if (!event || !event.target || event.target.nodeType !== 1) return;
            const originalTarget = event.target;
            // Filter 2: drop auxiliary clicks (calendar nav, modal close,
            // dropdown expand arrows, dialog OK button). Checked before
            // getFeatures so we don't even pay the feature-extraction cost.
            // P-Fix-AncestorRecordable: isIgnored is checked on the ORIGINAL
            // target, not the resolved ancestor. This preserves the original
            // noise filter: if the user clicked on a calendar nav arrow,
            // isIgnored returns true even if there's a button ancestor above.
            if (isIgnored(originalTarget)) return;

            // P-Fix-PointerdownPreSnapshot: when a click fires after a
            // pointerdown that was inside a dropdown, check if the click
            // target was retargeted (DOM removed between pointerdown and
            // click). If so, use the snapshotted element instead.
            //
            // Why: Radix Popover/Command remove the option element on
            // mousedown, before click fires. The browser retargets click
            // to whatever is now under the cursor (e.g., <html> or the
            // underlying tabpanel). The snapshot captures the real clicked option.
            //
            // Match window: 5 seconds. Radix closes the dropdown on
            // option-select, which may trigger a background pointerdown
            // before the click fires. The gap between the option pointerdown
            // and the final click can be 1-3 seconds in practice.
            // Evidence (runGuid=fcbf6ef3):
            //   13:05:31  pointerdown on div[role=option] "Data Annotation"
            //   13:05:33  pointerdown on div (background, Radix closed dropdown)
            //   13:05:34  click on div role=tabpanel (retargeted)
            //   → gap = 2.6 seconds. 500ms window missed it. 5s window catches it.
            var clickEl = resolveRecordableTarget(originalTarget);
            if (window.__recorder_pointerdown_snapshot &&
                event.type === 'click' &&
                Date.now() - window.__recorder_pointerdown_snapshot.timestamp < 5000) {

                var snap = window.__recorder_pointerdown_snapshot;
                // Check if click target was retargeted: the resolved click
                // element is null (no recordable ancestor) OR is a generic
                // container (html/body/div without role) that doesn't match
                // the pointerdown target, OR is a large container like
                // tabpanel/dialog that swallows retargeted clicks.
                var _clickTag = (clickEl && clickEl.tagName) ? clickEl.tagName.toLowerCase() : '';
                var _clickRole = clickEl ? (clickEl.getAttribute('role') || '') : '';
                var clickIsRetargeted = !clickEl ||
                    (clickEl === document.body) ||
                    (clickEl === document.documentElement) ||
                    (_clickTag === 'div' && !_clickRole && clickEl !== snap.element) ||
                    // tabpanel/dialog/main swallow retargeted clicks when
                    // the dropdown closes and the click lands on the panel
                    (_clickRole === 'tabpanel' || _clickRole === 'dialog' ||
                     _clickRole === 'alertdialog' || _clickTag === 'main');

                if (clickIsRetargeted && snap.element) {
                    // Verify the snapshotted element is still valid (may be
                    // detached). If detached, build a synthetic features dict
                    // from the snapshot text.
                    var snapEl = snap.element;
                    var snapStillConnected = snapEl && snapEl.isConnected &&
                        document.body.contains(snapEl);
                    if (snapStillConnected) {
                        // Element still in DOM — use it directly
                        clickEl = snapEl;
                    } else {
                        // Element was detached by the framework — emit a
                        // synthetic event with snapshot data so the recorder
                        // still captures the user's selection.
                        try {
                            var syntheticFeatures = getFeatures(snapEl, event);
                            // Override with snapshot text (the element may
                            // have been detached with empty textContent)
                            if (!syntheticFeatures.text || syntheticFeatures.text.length === 0) {
                                syntheticFeatures.text = snap.text;
                            }
                            if (!syntheticFeatures.value || syntheticFeatures.value.length === 0) {
                                syntheticFeatures.value = snap.text;
                            }
                            // P-Fix-ComboboxTriggerLabel: attach the trigger
                            // label so NLConverter can use it as the dropdown
                            // label instead of the option text.
                            if (window.__recorder_combobox_trigger_label &&
                                Date.now() - window.__recorder_combobox_trigger_ts < 30000) {
                                syntheticFeatures.combobox_trigger_label = window.__recorder_combobox_trigger_label;
                            }
                            // Mark for traceability
                            syntheticFeatures.__pointerdown_snapshot = true;
                            if (window.__recorder_callback) {
                                window.__recorder_callback(JSON.stringify(syntheticFeatures));
                            }
                        } catch (_synthE) {}
                        // Clear snapshot and return — synthetic event emitted
                        window.__recorder_pointerdown_snapshot = null;
                        return;
                    }
                }
                // Clear snapshot after use
                window.__recorder_pointerdown_snapshot = null;
            }
            if (!clickEl) return;  // No recordable element in ancestor chain
            const el = clickEl;

            // P-Fix-ChangePairing: change events on text-like inputs often
            // fire on blur, and blur can be caused by programmatic focus
            // moves (radix focus-trap release, modal close autofocus restore)
            // which produce isTrusted=true blur/change cascades. Per MDN:
            // HTMLElement.focus() generates trusted focus/blur events, so
            // isTrusted alone cannot filter these. Canonical fix from the
            // Playwright recorder pattern: require a preceding trusted
            // 'input' event on the same element during the current focus
            // session — real user changes are always preceded by trusted
            // 'input' events; programmatic focus-move changes are not.
            //
            // We track lastInputElement globally. A 'change' event is
            // considered user-initiated only if:
            //   (a) the element is <select> or checkbox/radio/date/color/range
            //       (these fire change as primary signal, no preceding input), OR
            //   (b) the element received a trusted 'input' event while
            //       focused (lastInputElement === el).
            // Otherwise drop the change as a focus-move artifact.
            if (event.type === 'change') {
                var _ct = (el.tagName || '').toLowerCase();
                var _cType = (el.getAttribute('type') || '').toLowerCase();
                var _isSelect = (_ct === 'select');
                var _isCheckboxLike = (_ct === 'input' && (
                    _cType === 'checkbox' || _cType === 'radio' ||
                    _cType === 'date' || _cType === 'file' ||
                    _cType === 'color' || _cType === 'range'
                ));
                if (!_isSelect && !_isCheckboxLike) {
                    // Text-like input/textarea change — require preceding input
                    if (window.__recorder_last_input_el !== el) {
                        return;
                    }
                }
            }
            // Update lastInputElement on trusted input events (for pairing)
            if (event.type === 'input') {
                window.__recorder_last_input_el = el;
            }
            // Clear lastInputElement on focus shift away from an input
            // (focus events are also trusted for real user focus moves)
            if (event.type === 'blur' && window.__recorder_last_input_el === el) {
                window.__recorder_last_input_el = null;
            }

            // P1-Whitelist: gate that decides whether an element is recordable.
            // Replaces the per-symptom filters (body click, focus click, switch
            // dedup) with a single whitelist check at the source. Layout
            // containers (div/span/p/li/td) and body/html are dropped here
            // before getFeatures() runs, so the step list stays clean.
            // Exception: date picker cells bypass this gate below.
            //
            // P-Fix-AncestorRecordable: this check is now a redundant safety
            // net. resolveRecordableTarget() above already guarantees `el`
            // is recordable (either directly, via ancestor, or via
            // probeForInteractivity). Keep it as defense-in-depth in case
            // resolveRecordableTarget is bypassed.
            // P-Fix-ProbeInteractivity: also accept elements that passed
            // the probe (non-semantic attributes or container context).
            if (!isRecordable(el) && !probeForInteractivity(el)) return;

            // P-Fix-FocusClick: drop "focus clicks" on input/textarea fields.
            // Even though input/textarea are whitelisted, a click on them is
            // not a real operation — the actual fill is captured by the
            // subsequent 'input' event. Exception: checkbox/radio/button/
            // submit/image types and role="switch" are real click operations.
            // Note: isRecordable already whitelists input, so this filter
            // runs only for input/textarea and only for click events.
            if (event.type === 'click') {
                var _tag = (el.tagName || '').toLowerCase();
                var _type = (el.getAttribute('type') || '').toLowerCase();
                var _role = el.getAttribute('role') || '';
                var _isFocusClick = (_tag === 'input' || _tag === 'textarea')
                    && _type !== 'checkbox' && _type !== 'radio'
                    && _type !== 'button' && _type !== 'submit'
                    && _type !== 'image' && _type !== 'reset'
                    && _role !== 'switch';
                if (_isFocusClick) return;
            }

            // P-Fix-SwitchDedup: shadcn Switch is <button role="switch">
            // wrapping a hidden <input type="checkbox">. A single user
            // toggle fires BOTH a click on the button AND a click (plus
            // input/change) on the inner checkbox within ~2ms. Without dedup,
            // the recorder emits two steps for one toggle.
            //
            // Canonical Playwright pattern (recorder.ts RecordActionTool):
            // handle checkbox/radio in the click handler only, and skip them
            // in input/change handlers. We go one step further: skip the
            // inner checkbox entirely across ALL event types when its ancestor
            // is a button[role="switch"] — the switch button click is the
            // canonical action and is already captured in the click branch.
            // This applies to click, input, AND change events.
            var __tag = (el.tagName || '').toLowerCase();
            var __type = (el.getAttribute('type') || '').toLowerCase();
            if (__tag === 'input' && __type === 'checkbox') {
                var __switchBtn = el.closest('button[role="switch"]');
                if (__switchBtn) return;
            }

            // P-Fix: date picker cell click — defer-read input value
            // P-Fix-Subtype: isDatePickerCell now returns subtype string or null
            var _dateCellSubtype = isDatePickerCell(el);
            if (event.type === 'click' && _dateCellSubtype) {
                handleDateCellClick(el, _dateCellSubtype);
                return; // don't run default handler for date cells
            }

            const features = getFeatures(el, event);
            // Filter 1: for input/select/textarea/checkbox/radio, only emit
            // when the value actually changed. valueChanged defaults to true
            // for all other element types so normal clicks are unaffected.
            if (features.valueChanged === false) return;

            // P-Fix: enrich with menu context for submenu handling
            if (event.type === 'click') {
                var menuCtx = detectMenuContext(el);
                if (menuCtx) {
                    features.menu_context = menuCtx.is_submenu_title ? 'submenu_title' : 'menu_item';
                    features.menu_path = menuCtx.menu_path;
                }
            }

            if (window.__recorder_callback) {
                window.__recorder_callback(JSON.stringify(features));
            }
        } catch (e) {
            // Silent — must not disrupt user interaction
        }
    }

    // Capture phase (3rd arg = true) bypasses stopPropagation on the target.
    // P-Fix-AncestorRecordable-Reload: before adding new listener, remove the
    // previous one (if any). Without this, re-installation (e.g., after a
    // _VERSION bump) would stack multiple handlers on the same event, causing
    // duplicate step emission. We store the previous handler reference in
    // window.__recorder_prev_handler and remove it before adding the new one.
    if (window.__recorder_prev_handler) {
        try {
            document.removeEventListener('click', window.__recorder_prev_handler, true);
            document.removeEventListener('input', window.__recorder_prev_handler, true);
            document.removeEventListener('change', window.__recorder_prev_handler, true);
            document.removeEventListener('pointerdown', _onPointerDown, true);
        } catch (_e) {}
    }
    window.__recorder_prev_handler = handler;
    document.addEventListener('click', handler, true);
    document.addEventListener('input', handler, true);
    document.addEventListener('change', handler, true);
    // P-Fix-PointerdownPreSnapshot: capture real click target before Radix/
    // Headless UI removes it on mousedown. Fires BEFORE mousedown/click,
    // while the option element is still in the DOM.
    document.addEventListener('pointerdown', _onPointerDown, true);

    // P-Fix-TooltipCache: shadcn/Radix Tooltip renders Content in a Portal at
    // document.body, and UNMOUNTS it when the tooltip closes. At click time
    // the tooltip is usually already gone (mouseleave fires before click on
    // fast clicks), so the button's aria-label/title/data-tooltip are all
    // empty and the recorder falls back to icon_label='pencil' instead of
    // the meaningful "Edit Multiplier" tooltip text.
    //
    // Strategy A (hover-cached map): listen for pointerenter/focusin on
    // tooltip triggers, wait for Radix to render [role="tooltip"] in body,
    // verify ownership via aria-describedby, cache the text in a WeakMap
    // keyed by the trigger element. At click time, read from cache.
    //
    // This is decoupled from click timing — even a 0ms mouseleave→click
    // sequence is handled because the cache was populated on the earlier
    // hover/focus. Falls back gracefully when no tooltip exists.
    if (!window.__recorder_tooltip_cache) {
        window.__recorder_tooltip_cache = new WeakMap();
        var _cache = window.__recorder_tooltip_cache;

        function _recordTooltipFor(triggerEl) {
            try {
                if (!triggerEl || triggerEl.nodeType !== 1) return;
                // Defer to allow Radix to render the tooltip Content in body
                setTimeout(function() {
                    try {
                        // Find all visible tooltip contents in body
                        var tips = document.querySelectorAll(
                            '[role="tooltip"][data-state="delayed-open"], ' +
                            '[role="tooltip"][data-state="instant-open"]'
                        );
                        for (var i = 0; i < tips.length; i++) {
                            var tip = tips[i];
                            // Verify ownership: trigger.aria-describedby === tip.id
                            var describedBy = triggerEl.getAttribute('aria-describedby') || '';
                            if (describedBy && tip.id && describedBy === tip.id) {
                                var text = (tip.innerText || tip.textContent || '').trim();
                                if (text) {
                                    _cache.set(triggerEl, text.substring(0, 120));
                                }
                                return;
                            }
                        }
                        // Fallback: if no aria-describedby link, take the
                        // only visible tooltip in body (rare but possible
                        // when Radix doesn't set aria-describedby).
                        if (tips.length === 1) {
                            var text2 = (tips[0].innerText || tips[0].textContent || '').trim();
                            if (text2) {
                                _cache.set(triggerEl, text2.substring(0, 120));
                            }
                        }
                    } catch (e) { /* non-fatal */ }
                }, 120);
            } catch (e) { /* non-fatal */ }
        }

        document.addEventListener('pointerenter', function(ev) {
            if (!window.__recorder_active) return;
            if (!ev.isTrusted) return;
            _recordTooltipFor(ev.target);
        }, true);
        document.addEventListener('focusin', function(ev) {
            if (!window.__recorder_active) return;
            if (!ev.isTrusted) return;
            _recordTooltipFor(ev.target);
        }, true);
    }

    // Cross-origin iframe detection + best-effort listener installation
    const iframes = document.querySelectorAll('iframe');
    for (const iframe of iframes) {
        try {
            // Throws on cross-origin — that's how we detect it
            const _ = iframe.contentWindow.location.href;
            // Same-origin: install listeners inside the iframe too
            if (iframe.contentDocument) {
                iframe.contentDocument.addEventListener('click', handler, true);
                iframe.contentDocument.addEventListener('input', handler, true);
                iframe.contentDocument.addEventListener('change', handler, true);
            }
        } catch (e) {
            window.__recorder_iframe_warning = true;
        }
    }

    return {iframe_warning: window.__recorder_iframe_warning};
})();
"""

# Deactivate recording (listener stays installed but no-ops via the flag).
_RECORDER_DEACTIVATE_JS = "window.__recorder_active = false;"


# ─── Data structures ────────────────────────────────────────────────────────

@dataclass
class RecordingState:
    """Per-runGuid recording state (supports 3 concurrent recordings)."""
    is_recording: bool = False
    actions: List[Dict[str, Any]] = field(default_factory=list)
    started_at: float = 0.0
    iframe_warning: bool = False
    # Snapshot of actions at stop time (so get_recorded_steps works after stop)
    final_actions: List[Dict[str, Any]] = field(default_factory=list)
    # Filter 3: 2-second aggregation state.
    # Consecutive operations on the same control within 2s merge into a
    # single step, keeping only the final value. This collapses noisy
    # multi-click sequences (e.g. calendar month-flip → day-pick → confirm)
    # into one representative step.
    last_step_time: float = 0.0
    last_target: str = ""


# ─── RecordingManager ───────────────────────────────────────────────────────

class RecordingManager:
    """Manages recording state per runGuid and injects JS listeners into pages.

    Thread-safe via ``threading.Lock``. The playwright_controller is passed in
    at construction time to avoid circular imports (recorder/ has no dependency
    on mcp_server).
    """

    # expose_function callback name (must match JS)
    CALLBACK_NAME = "__recorder_callback"

    def __init__(self, playwright_controller):
        """
        Args:
            playwright_controller: AsyncPlaywrightController instance (from
                mcp_server.playwright_tools). Provides ``session_pool`` access.
        """
        self._controller = playwright_controller
        self._lock = threading.Lock()
        self._states: Dict[str, RecordingState] = {}
        # Track page objects that already had expose_function called (by id()).
        # expose_function throws if called twice with the same name on the
        # same page, so we skip the second call and just re-inject the JS.
        self._exposed_pages: set = set()
        # 步步沉淀 v2.0：注入 SedimentationService（失败不影响录制）
        self._sediment = None
        try:
            from src.mcp_server.sedimentation_service import get_sedimentation_service
            self._sediment = get_sedimentation_service()
        except Exception as ex:
            logger.warning(f"[Recorder] sedimentation service unavailable (non-blocking): {ex}")

    # ─── Public API ─────────────────────────────────────────────────────────

    async def start_recording(self, runGuid: str) -> Dict[str, Any]:
        """Start recording user actions on ``session_pool[runGuid].page``.

        Returns:
            ``{"status": "success", "runGuid": ..., "iframe_warning": bool}``
            on success, ``{"status": "error", "error": "..."}`` on failure.
        """
        if not runGuid:
            return {"status": "error", "error": "runGuid is required"}

        session = self._controller.session_pool.get(runGuid)
        if not session:
            return {"status": "error", "error": f"Session not found for runGuid={runGuid}"}
        if not session.page or session.page.is_closed():
            return {"status": "error", "error": f"Page is closed or missing for runGuid={runGuid}"}

        # Reject duplicate start
        with self._lock:
            existing = self._states.get(runGuid)
            if existing and existing.is_recording:
                return {"status": "error", "error": f"Already recording for runGuid={runGuid}"}
            # (Re)initialise state
            self._states[runGuid] = RecordingState(
                is_recording=True,
                actions=[],
                started_at=time.time(),
            )

        page = session.page
        page_id = id(page)

        # expose_function can only be called once per name per page.
        if page_id not in self._exposed_pages:
            try:
                # Closure captures runGuid so the callback knows where to route.
                # Each page belongs to exactly one runGuid (One-Case-One-Browser),
                # so the closure is stable for the page's lifetime.
                async def _callback(payload: str, _rg: str = runGuid):
                    # 1. Sync append to actions (existing behavior, unchanged)
                    features = self._on_user_action(_rg, payload)
                    if features is None:
                        return
                    # 2. Capture element-level screenshot for human-in-the-loop
                    #    review. features is the same dict object stored in
                    #    state.actions[-1] (appended or merged via aggregation),
                    #    so adding screenshot_bytes here makes it visible in the
                    #    recorded actions. Must NEVER block recording — all
                    #    failures are swallowed.
                    session = self._controller.session_pool.get(_rg)
                    if session and session.page and not session.page.is_closed():
                        try:
                            screenshot_bytes = await self._capture_screenshot(
                                session.page, features
                            )
                        except Exception as ex:
                            logger.warning(
                                f"[Recorder] screenshot capture failed runGuid={_rg}: {ex!r}"
                            )
                            screenshot_bytes = b""
                    else:
                        screenshot_bytes = b""
                    features["screenshot_bytes"] = screenshot_bytes
                    # 3. Stepwise sedimentation v2.0: enqueue only, return
                    #    immediately (guard 1 - deadlock prevention)
                    if self._sediment is not None:
                        try:
                            sediment_features = {
                                **features,
                                "page_url": features.get("url", ""),
                                "project": self._detect_project(features.get("url", "")),
                            }
                            await self._sediment.on_step_recorded(sediment_features)
                        except Exception as e:
                            logger.warning(f"[Recorder] sedimentation enqueue failed (non-blocking): {e}")

                await page.expose_function(self.CALLBACK_NAME, _callback)
                self._exposed_pages.add(page_id)
                logger.info(f"[Recorder] expose_function registered runGuid={runGuid} page_id={page_id}")
            except Exception as ex:
                # Page may have been exposed previously (e.g., page reused after
                # close_current_page created a new page object with the same id
                # after GC). Log and continue — the JS re-injection will still
                # toggle the active flag.
                logger.warning(f"[Recorder] expose_function skipped runGuid={runGuid}: {ex}")

        # Inject JS listeners (idempotent — sets active flag + installs if needed)
        try:
            result = await page.evaluate(_RECORDER_INSTALL_JS)
            iframe_warning = bool(result.get("iframe_warning", False)) if isinstance(result, dict) else False
        except Exception as ex:
            # JS injection failed — recording cannot proceed
            with self._lock:
                if runGuid in self._states:
                    self._states[runGuid].is_recording = False
            logger.error(f"[Recorder] JS injection failed runGuid={runGuid}: {ex}")
            return {"status": "error", "error": f"JS injection failed: {ex}"}

        with self._lock:
            self._states[runGuid].iframe_warning = iframe_warning

        # 步步沉淀 v2.0：启动 queue worker（幂等 — 已运行则直接返回）
        if self._sediment is not None:
            try:
                await self._sediment.start()
                logger.info(f"[Recorder] sedimentation service started runGuid={runGuid}")
            except Exception as ex:
                logger.warning(f"[Recorder] sedimentation start failed (non-blocking): {ex}")

        logger.info(f"[Recorder] Recording started runGuid={runGuid} iframe_warning={iframe_warning}")
        return {
            "status": "success",
            "runGuid": runGuid,
            "iframe_warning": iframe_warning,
        }

    async def stop_recording(self, runGuid: str) -> Dict[str, Any]:
        """Stop recording and return the collected actions.

        The actions are snapshotted into ``final_actions`` so
        ``get_recorded_steps`` can still serve them after stop. Call
        ``cleanup_recording`` to release the snapshot.

        Returns:
            ``{"status": "success", "actions": [...], "count": N}`` on success.
        """
        if not runGuid:
            return {"status": "error", "error": "runGuid is required", "actions": [], "count": 0}

        # Deactivate JS listener
        session = self._controller.session_pool.get(runGuid)
        if session and session.page and not session.page.is_closed():
            try:
                await session.page.evaluate(_RECORDER_DEACTIVATE_JS)
            except Exception as ex:
                logger.warning(f"[Recorder] deactivate JS skipped runGuid={runGuid}: {ex}")

        # Snapshot actions
        with self._lock:
            state = self._states.get(runGuid)
            if not state:
                return {"status": "error", "error": f"No recording in progress for runGuid={runGuid}", "actions": [], "count": 0}
            state.is_recording = False
            state.final_actions = list(state.actions)
            actions_copy = list(state.final_actions)
            count = len(actions_copy)

        # 步步沉淀 v2.0：停止 worker + flush yaml（如其他录制仍在进行，重启 worker）
        if self._sediment is not None:
            try:
                await self._sediment.stop()
                if self._has_other_active_recordings(runGuid):
                    await self._sediment.start()
                    logger.info(f"[Recorder] sedimentation worker restarted (other recordings active) runGuid={runGuid}")
                else:
                    logger.info(f"[Recorder] sedimentation service stopped + yaml flushed runGuid={runGuid}")
            except Exception as ex:
                logger.warning(f"[Recorder] sedimentation stop failed (non-blocking): {ex}")

        logger.info(f"[Recorder] Recording stopped runGuid={runGuid} count={count}")
        return {
            "status": "success",
            "actions": actions_copy,
            "count": count,
        }

    def get_recorded_steps(self, runGuid: str) -> Dict[str, Any]:
        """Return the recorded actions for a runGuid (without clearing).

        Works both during and after recording. Returns the live ``actions``
        list while recording, or the ``final_actions`` snapshot after stop.
        """
        if not runGuid:
            return {"status": "error", "error": "runGuid is required", "actions": [], "count": 0}

        with self._lock:
            state = self._states.get(runGuid)
            if not state:
                return {"status": "error", "error": f"No recording data for runGuid={runGuid}", "actions": [], "count": 0}
            if state.is_recording:
                actions = list(state.actions)
            else:
                actions = list(state.final_actions)

        return {
            "status": "success",
            "actions": actions,
            "count": len(actions),
        }

    def cleanup_recording(self, runGuid: str) -> Dict[str, Any]:
        """Clear all recording state for a runGuid.

        Call this after the orchestrator has consumed the recorded steps to
        prevent stale data from leaking into the next run.
        """
        if not runGuid:
            return {"status": "error", "error": "runGuid is required"}

        with self._lock:
            existed = runGuid in self._states
            self._states.pop(runGuid, None)

        logger.info(f"[Recorder] Cleanup runGuid={runGuid} existed={existed}")
        return {"status": "success", "runGuid": runGuid, "cleared": existed}

    # ─── Internal ───────────────────────────────────────────────────────────

    def _on_user_action(self, runGuid: str, payload: str) -> Optional[Dict[str, Any]]:
        """Callback invoked by the JS listener via expose_function.

        Appends the parsed feature dict to ``_states[runGuid].actions`` and
        returns it so the async ``_callback`` wrapper can enqueue it to the
        sedimentation service. Sync + threading.Lock — fast enough to not
        block the Playwright event loop (just a dict parse + list append).

        Filter 3 (2s aggregation): consecutive operations on the same control
        within 2 seconds merge into a single step, replacing the previous one
        so only the final value is kept. This collapses noisy multi-click
        sequences (calendar flips, dropdown expansions) into one step.
        """
        try:
            features = json.loads(payload) if isinstance(payload, str) else payload
        except (json.JSONDecodeError, TypeError) as ex:
            logger.warning(f"[Recorder] Failed to parse action payload runGuid={runGuid}: {ex}")
            return None

        if not isinstance(features, dict):
            logger.warning(f"[Recorder] Non-dict payload runGuid={runGuid}: {type(features)}")
            return None

        # P-Fix-Debug: temporary debug log for ALL events (including those
        # filtered by isTrusted). Enhanced (v3) to include outerHTML + parent
        # chain for diagnosing dropped clicks on non-semantic divs.
        if features.get("__debug"):
            if features.get("__pointerdown"):
                # P-Debug: pointerdown event for diagnosing dropdown option capture
                logger.info(
                    f"[Recorder] DEBUG_POINTERDOWN tag={features.get('tag')} "
                    f"role={features.get('role')} text={str(features.get('text', ''))[:80]!r} "
                    f"container={features.get('container')} "
                    f"has_snapshot={features.get('has_snapshot')} ts={features.get('timestamp')}"
                )
            elif features.get("__combobox_trigger"):
                # P-Fix-Debug: combobox trigger label diagnostic.
                # Logs whether findTriggerLabel found the label, and the
                # candidate details (tag/depth) so we can see why it
                # succeeded or failed without a second test run.
                _dbg = features.get("debug_info") or {}
                logger.info(
                    f"[Recorder] DEBUG_COMBOBOX_TRIGGER target_tag={features.get('target_tag')} "
                    f"target_role={features.get('target_role')} "
                    f"target_text={str(features.get('target_text', ''))[:80]!r} "
                    f"found_label={str(features.get('found_label', ''))!r} "
                    f"debug={_dbg} ts={features.get('timestamp')}"
                )
            else:
                logger.info(
                    f"[Recorder] DEBUG event_type={features.get('event_type')} "
                    f"is_trusted={features.get('is_trusted')} "
                    f"tag={features.get('tag')} type={features.get('type')} "
                    f"role={features.get('role')} ts={features.get('timestamp')}"
                )
                if features.get("outer_html") or features.get("parents"):
                    logger.info(
                        f"[Recorder] DEBUG_DETAIL outer_html={features.get('outer_html', '')!r} "
                        f"parents={features.get('parents', '')!r}"
                    )
            return None

        # P-Debug: log raw event features to diagnose label/anchor capture.
        # Include all label sources + container_anchor so we can see why
        # _resolve_label falls back to tag name on icon-only / no-label controls.
        _anchor = features.get("container_anchor")
        _anchor_heading = (_anchor or {}).get("heading", "") if isinstance(_anchor, dict) else ""
        _pointerdown_marker = " [POINTERDOWN_SNAPSHOT]" if features.get("__pointerdown_snapshot") else ""
        _trigger_label = features.get("combobox_trigger_label") or ""
        logger.info(
            f"[Recorder] RAW event={features.get('event')} tag={features.get('tag')} "
            f"role={features.get('role')} selector={features.get('selector')} "
            f"value={features.get('value')} picker_container={features.get('picker_container')} | "
            f"LABELS aria_label={features.get('aria_label')!r} label_for={features.get('label_for')!r} "
            f"label_aria_labelledby={features.get('label_aria_labelledby')!r} placeholder={features.get('placeholder')!r} "
            f"title_attr={features.get('title_attr')!r} data_tooltip={features.get('data_tooltip')!r} "
            f"icon_label={features.get('icon_label')!r} text={features.get('text')!r} "
            f"parent_text={str(features.get('parent_text', ''))[:80]!r} | "
            f"ANCHOR heading={_anchor_heading!r} card_selector={(_anchor or {}).get('card_selector', '') if isinstance(_anchor, dict) else ''!r}"
            f"{_pointerdown_marker}"
            + (f" [TRIGGER_LABEL='{_trigger_label}']" if _trigger_label else "")
        )

        with self._lock:
            state = self._states.get(runGuid)
            if not state or not state.is_recording:
                # Recording was stopped or cleaned up — silently drop
                return None

            # Filter 3: 2s aggregation — same control within 2s merges to one
            # step, keeping only the final value (replace last action).
            target = self._aggregation_key(features)
            now = time.time()
            if (
                state.last_target
                and target == state.last_target
                and (now - state.last_step_time) < 2.0
                and state.actions
            ):
                # Merge: replace last step with current (keep final value).
                # Update last_step_time so the 2s window resets from this
                # operation, allowing long rapid-click sequences to fully
                # collapse (not just every other step).
                state.actions[-1] = features
                state.last_step_time = now
            else:
                state.actions.append(features)
                state.last_target = target
                state.last_step_time = now
        return features

    async def _capture_screenshot(self, page, features: Dict[str, Any]) -> bytes:
        """Capture element-level screenshot, fallback to full page.

        Priority:
            1. Element-level screenshot via selector (see "clicked where")
            2. Full-page screenshot (fallback if element not found)
            3. Empty bytes (last resort, never block recording)

        Captured immediately after DOM features so the page state matches
        what the user saw. Any failure is logged and swallowed so recording
        continues unaffected.
        """
        try:
            selector = features.get("selector", "")
            if selector:
                try:
                    element = page.locator(selector).first
                    if await element.count() > 0:
                        return await element.screenshot(type="png")
                except Exception as ex:
                    logger.debug(
                        f"[Recorder] element screenshot failed "
                        f"selector={selector}: {ex!r}"
                    )
            # Fallback: viewport-only full page screenshot (not full_page —
            # full_page is slow and the element is usually in the viewport)
            return await page.screenshot(type="png", full_page=False)
        except Exception as ex:
            logger.warning(f"[Recorder] screenshot failed entirely: {ex!r}")
            return b""

    @staticmethod
    def _aggregation_key(features: Dict[str, Any]) -> str:
        """Build a stable control-identity key for 2s aggregation.

        P-Fix: previously used only ``selector``, which caused distinct menu
        items with the same CSS class (e.g. ``.ant-menu-item``) to merge into
        one step. Now includes ``text`` so each menu item is its own key.

        Date picker cell clicks use ``picker_container`` as the key so that
        month-flip + day-pick sequences collapse into one final-value step.
        """
        # Date picker — aggregate by container, not selector
        if features.get("event") == "date_pick" or features.get("picker_container"):
            return features.get("picker_container", "")
        selector = features.get("selector", "")
        text = (features.get("text", "") or "")[:30]
        if selector:
            # P-Fix: skip trailing "|" when text is empty to keep keys clean.
            # Without this, key for {selector:"#btn", text:""} becomes "#btn|"
            # which collides with the bare-selector form and breaks equality
            # assertions in tests and downstream aggregation.
            return f"{selector}|{text}" if text else selector
        tag = features.get("tag", "")
        return f"{tag}|{text}"

    # ─── Sedimentation helpers ──────────────────────────────────────────────

    def _detect_project(self, url: str) -> str:
        """Detect project name from page URL (for sedimentation features).

        Mirrors ``config_loader.detect_project`` with a safe fallback to
        ``"default"`` so recording never breaks on detection failure.
        """
        if not url:
            return "default"
        try:
            from src.mcp_server.config_loader import detect_project
            return detect_project(url=url)
        except Exception:
            return "default"

    def _has_other_active_recordings(self, exclude_runGuid: str) -> bool:
        """Check if any recording other than ``exclude_runGuid`` is still active.

        Used by ``stop_recording`` to decide whether to restart the shared
        sedimentation worker after stopping it (3-concurrent-recordings guard).
        """
        with self._lock:
            return any(
                s.is_recording for rg, s in self._states.items()
                if rg != exclude_runGuid
            )

    # ─── Diagnostics ────────────────────────────────────────────────────────

    def get_status(self) -> Dict[str, Any]:
        """Return a snapshot of all recording states (for debugging)."""
        with self._lock:
            states = {
                rg: {
                    "is_recording": s.is_recording,
                    "action_count": len(s.actions),
                    "started_at": s.started_at,
                    "iframe_warning": s.iframe_warning,
                }
                for rg, s in self._states.items()
            }
        return {
            "status": "ok",
            "recording_count": len(states),
            "states": states,
        }
