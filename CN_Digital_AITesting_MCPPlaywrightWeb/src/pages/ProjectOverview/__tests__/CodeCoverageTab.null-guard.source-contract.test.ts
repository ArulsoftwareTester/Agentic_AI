/**
 * Source-contract tests for CodeCoverageTab.tsx null-guard rendering
 * (G14: 7 per-page coverage rows showed a bare "null / N" instead of a
 * semantic label).
 *
 * Why a source-contract test (not a render test):
 *   - vitest config uses `environment: 'node'` (no jsdom). Rendering the
 *     heatmap table would need antd mocks + axios mocks + echarts mocks —
 *     overkill for verifying display-branch invariants, following the same
 *     convention as TestCaseHarnessBar.source-contract.test.ts.
 *
 * Root cause under test (packager.py _build_code_coverage):
 *   - guarded pages (RBAC access guard, e.g. RolesView / UsersView /
 *     DictionaryPage / TeamsView) emit element_hit: null, element_ratio:
 *     null, guarded: true, unreliable: false — so the old render fell
 *     through the unreliable-only branch and interpolated the literal
 *     string "null / 4".
 *   - zero-element pages (e.g. ExecSummaryView / GovernancePage /
 *     WinLossView) emit element_total: 0, element_hit: null,
 *     element_ratio: null, guarded: false — same bare-null symptom.
 *
 * Contracts:
 *  1. The "Elements hit" column handles guarded and null element_hit
 *     before the numeric template fallback — the literal string "null"
 *     can never be interpolated.
 *  2. The "Element cov" column shows "excluded" for guarded rows and
 *     "n/a" (with tooltip) for null ratio rows, reserving the colored
 *     percent for real measurements.
 *  3. The "Page" column tags guarded rows with an RBAC tag so the reason
 *     is visible without hovering the cells.
 *  4. The CoveragePageRow type reflects the wire format: guarded: boolean
 *     and element_hit: number | null (element_hit is null exactly when
 *     excluded from measurement).
 */
import { describe, it, expect } from 'vitest';
import { readFileSync } from 'fs';
import { join } from 'path';

const COMPONENT_PATH = join(__dirname, '..', 'CodeCoverageTab.tsx');
const SOURCE = readFileSync(COMPONENT_PATH, 'utf-8');
const API_PATH = join(__dirname, '..', '..', '..', 'api', 'codeCoverageApi.ts');
const API_SOURCE = readFileSync(API_PATH, 'utf-8');

describe('CodeCoverageTab null-guard source contract', () => {
  it('component file exists and is non-empty', () => {
    expect(SOURCE.length).toBeGreaterThan(1000);
  });

  // ─── Contract 1: "Elements hit" column never renders a bare null ──────
  describe('Elements hit column', () => {
    it('handles guarded rows with an "excluded" label + tooltip', () => {
      // Guard branch must appear before the numeric fallback.
      const hitRender = SOURCE.match(
        /title:\s*'Elements hit'[\s\S]*?render:[\s\S]*?\n    \},\n  \},/,
      );
      expect(hitRender).not.toBeNull();
      const body = hitRender![0];
      expect(body).toMatch(/if\s*\(record\.guarded\)/);
      expect(body).toContain('excluded');
      expect(body).toMatch(/RBAC-guarded page cannot render its elements/);
    });

    it('handles null element_hit (0-element pages) before the numeric fallback', () => {
      const hitRender = SOURCE.match(
        /title:\s*'Elements hit'[\s\S]*?render:[\s\S]*?\n    \},\n  \},/,
      );
      expect(hitRender).not.toBeNull();
      const body = hitRender![0];
      expect(body).toMatch(
        /record\.element_hit\s*===\s*null\s*\|\|\s*record\.element_hit\s*===\s*undefined/,
      );
      expect(body).toContain('No elements registered for this page');
      // The fallback renders "0 / <total>" for null rows, never the raw null.
      expect(body).toMatch(/0\s*\/\s*\{record\.element_total\}/);
      // Numeric template fallback is the LAST branch and reads the
      // non-null element_hit (guarded + null checks appear before it).
      const fallbackIdx = body.indexOf(
        'return `${record.element_hit} / ${record.element_total}`;',
      );
      expect(fallbackIdx).toBeGreaterThan(
        body.indexOf('record.element_hit === null'),
      );
      expect(fallbackIdx).toBeGreaterThan(body.indexOf('if (record.guarded)'));
    });

    it('keeps the unreliable "-" branch first (unchanged behavior)', () => {
      const hitRender = SOURCE.match(
        /title:\s*'Elements hit'[\s\S]*?render:[\s\S]*?\n    \},\n  \},/,
      );
      expect(hitRender).not.toBeNull();
      const body = hitRender![0];
      const unreliableIdx = body.indexOf("if (record.unreliable) return '-'");
      const guardedIdx = body.indexOf('if (record.guarded)');
      expect(unreliableIdx).toBeGreaterThan(-1);
      expect(guardedIdx).toBeGreaterThan(unreliableIdx);
    });
  });

  // ─── Contract 2: "Element cov" column semantic labels ─────────────────
  describe('Element cov column', () => {
    it('shows "excluded" for guarded rows and "n/a" for null ratio rows', () => {
      const ratioRender = SOURCE.match(
        /title:\s*'Element cov'[\s\S]*?render:\s*\(v: number \| null, record\)\s*=>\s*\{[\s\S]*?\n    \},\n  \},/,
      );
      expect(ratioRender).not.toBeNull();
      const body = ratioRender![0];
      expect(body).toMatch(/if\s*\(record\.unreliable\)\s*return/);
      expect(body).toMatch(/if\s*\(record\.guarded\)/);
      expect(body).toContain('excluded');
      expect(body).toMatch(/if\s*\(v\s*===\s*null\s*\|\|\s*v\s*===\s*undefined\)/);
      expect(body).toContain('No elements registered for this page');
    });

    it('reserves the colored percent Text for real measurements only', () => {
      const ratioRender = SOURCE.match(
        /title:\s*'Element cov'[\s\S]*?render:\s*\(v: number \| null, record\)\s*=>\s*\{[\s\S]*?\n    \},\n  \},/,
      );
      expect(ratioRender).not.toBeNull();
      const body = ratioRender![0];
      expect(body).toMatch(/coverageColor\(v\)/);
      expect(body).toMatch(/formatPercent\(v\)/);
    });
  });

  // ─── Contract 3: "Page" column RBAC tag ────────────────────────────────
  describe('Page column', () => {
    it('tags guarded rows with an RBAC tag + explanation tooltip', () => {
      const pageRender = SOURCE.match(
        /title:\s*'Page'[\s\S]*?render:\s*\(v: string, record\)\s*=>\s*\([\s\S]*?\n    \),\n  \},/,
      );
      expect(pageRender).not.toBeNull();
      const body = pageRender![0];
      expect(body).toMatch(/record\.guarded\s*\?/);
      expect(body).toMatch(/<Tag color="purple"/);
      expect(body).toContain('RBAC');
      expect(body).toMatch(/Access-guarded page/);
    });
  });

  // ─── Contract 4: wire-format type reflects nullable fields ────────────
  describe('CoveragePageRow wire format', () => {
    it('declares element_hit as number | null with the exclusion rationale', () => {
      expect(API_SOURCE).toMatch(/element_hit:\s*number\s*\|\s*null/);
      expect(API_SOURCE).toMatch(
        /Null when excluded from measurement: guarded pages \(RBAC\) and pages\s*\*?\s*with 0 registered elements/,
      );
    });

    it('declares guarded: boolean with the RBAC-exclusion rationale', () => {
      expect(API_SOURCE).toMatch(/guarded:\s*boolean/);
      expect(API_SOURCE).toMatch(/access-guarded \(RBAC\)/);
    });
  });
});
