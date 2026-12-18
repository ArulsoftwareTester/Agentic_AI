/**
 * Source-contract tests for harnessService.ts (Task 6 SubTask 6.5).
 *
 * Why a source-contract test (not a unit test with mocked axios):
 *   - The harness service layer is a thin wrapper over axios. Mocking axios
 *     would just verify that axios.post was called with the right URL — which
 *     is the same as inspecting the source for the URL string.
 *   - This test asserts the invariants directly on the source file: every
 *     API method exists, hits the right endpoint, and returns the documented
 *     type. Future refactors that rename a method or change an endpoint will
 *     break the test immediately.
 *
 * Contracts under test (Spec: restore-llm-fallback-with-throttling-and-
 * incremental-harness, Task 6 SubTask 6.5):
 *
 *  1. The service exports 8 API methods (mirroring the 8 backend endpoints):
 *       - runSuite            → POST /api/Harness/RunSuite
 *       - runCase             → POST /api/Harness/RunCase
 *       - runStage            → POST /api/Harness/RunStage
 *       - reProbe             → POST /api/Harness/ReProbe
 *       - getHarnessJobStatus → GET  /api/Harness/Status/{runId}
 *       - getIntentHints      → GET  /TestCase/GetIntentHints
 *       - updateIntentHints   → POST /TestCase/UpdateIntentHints
 *       - updateLlmEligible   → POST /TestCase/SetLlmFallbackEligible
 *
 *  2. The service exports 3 helper functions for UI display:
 *       - formatLastHarnessed       — formats ISO timestamp → "Last harnessed: ..."
 *       - formatIntentHintsJson     — pretty-prints IntentHintEntry[] for the
 *                                      read-only panel.
 *       - parseDiagnosticReport     — JSON.parse with null fallback.
 *
 *  3. The service exports the HARNESS_SUITE_STRATEGY_ITEMS constant with 4
 *     entries (harness_suite / reprobe_source / reprecheck / full_reharness).
 *     Each entry has key + label + tooltip — driving the TestSuite dropdown.
 *
 *  4. The service exports TypeScript interfaces for all request/response
 *     shapes so the UI components are type-safe:
 *       - RunSuiteParams / RunCaseParams / RunStageParams / ReProbeParams
 *       - HarnessJobStartResult / HarnessJobStatus
 *       - IntentHintEntry / UpdateIntentHintsBody / SetLlmFallbackEligibleBody
 *       - DiagnosticReport
 *
 *  5. Request bodies use PascalCase keys (SuiteId / CaseId / Stages / etc.)
 *     to match the backend DTOs — NOT camelCase. This is critical because
 *     ASP.NET Core's default JSON deserialization is case-insensitive but the
 *     backend DTOs use PascalCase by convention.
 */
import { describe, it, expect } from 'vitest';
import { readFileSync } from 'fs';
import { join } from 'path';

const SERVICE_PATH = join(__dirname, '..', 'harnessService.ts');
const SOURCE = readFileSync(SERVICE_PATH, 'utf-8');

describe('harnessService source contract (Task 6 SubTask 6.5)', () => {
  it('service file exists and is non-empty', () => {
    expect(SOURCE.length).toBeGreaterThan(1000);
  });

  // ─── Contract 1: 8 API methods + endpoints ────────────────────────────
  describe('API method → endpoint mapping', () => {
    it('runSuite → POST /api/Harness/RunSuite with PascalCase body', () => {
      expect(SOURCE).toMatch(/export const runSuite\s*=/);
      expect(SOURCE).toContain("'/api/Harness/RunSuite'");
      // Body must use PascalCase keys to match backend DTO.
      expect(SOURCE).toMatch(/SuiteId:\s*params\.suiteId/);
      expect(SOURCE).toMatch(/Strategy:\s*params\.strategy/);
      expect(SOURCE).toMatch(/CaseStatus:\s*params\.caseStatus/);
      expect(SOURCE).toMatch(/LlmEligible:\s*params\.llmEligible/);
      expect(SOURCE).toMatch(/StaleBefore:\s*params\.staleBefore/);
      expect(SOURCE).toMatch(/Tag:\s*params\.tag/);
    });

    it('runCase → POST /api/Harness/RunCase with PascalCase body', () => {
      expect(SOURCE).toMatch(/export const runCase\s*=/);
      expect(SOURCE).toContain("'/api/Harness/RunCase'");
      expect(SOURCE).toMatch(/CaseId:\s*params\.caseId/);
      expect(SOURCE).toMatch(/Stages:\s*params\.stages/);
      expect(SOURCE).toMatch(/extractHarnessJobId/);
    });

    it('extractHarnessJobId reads jobId or JobId', () => {
      expect(SOURCE).toMatch(/export const extractHarnessJobId/);
      expect(SOURCE).toMatch(/rec\.jobId\s*\?\?\s*rec\.JobId/);
    });

    it('runStage → POST /api/Harness/RunStage with PascalCase body', () => {
      expect(SOURCE).toMatch(/export const runStage\s*=/);
      expect(SOURCE).toContain("'/api/Harness/RunStage'");
      expect(SOURCE).toMatch(/ProjectId:\s*params\.projectId/);
      expect(SOURCE).toMatch(/Stage:\s*params\.stage/);
    });

    it('reProbe → POST /api/Harness/ReProbe with PascalCase body', () => {
      expect(SOURCE).toMatch(/export const reProbe\s*=/);
      expect(SOURCE).toContain("'/api/Harness/ReProbe'");
      expect(SOURCE).toMatch(/ProjectId:\s*params\.projectId/);
    });

    it('getHarnessJobStatus → GET /api/Harness/Status/{runId}', () => {
      expect(SOURCE).toMatch(/export const getHarnessJobStatus\s*=/);
      expect(SOURCE).toContain("`/api/Harness/Status/${runId}`");
      // Accepts fromIndex param.
      expect(SOURCE).toMatch(/fromIndex\s*=\s*0/);
    });

    it('getIntentHints → GET /TestCase/GetIntentHints with caseId param', () => {
      expect(SOURCE).toMatch(/export const getIntentHints\s*=/);
      expect(SOURCE).toContain("'/TestCase/GetIntentHints'");
      expect(SOURCE).toMatch(/params:\s*\{\s*caseId\s*\}/);
    });

    it('updateIntentHints → POST /TestCase/UpdateIntentHints with caseId query', () => {
      expect(SOURCE).toMatch(/export const updateIntentHints\s*=/);
      expect(SOURCE).toContain("'/TestCase/UpdateIntentHints'");
      // The caseId must be sent as a query param, not in the body.
      expect(SOURCE).toMatch(/params:\s*\{\s*caseId\s*\}/);
      // Body must use PascalCase keys.
      expect(SOURCE).toMatch(/IntentHints:\s*body\.intentHints/);
      expect(SOURCE).toMatch(/ObtainedAtIso:\s*body\.obtainedAtIso/);
      expect(SOURCE).toMatch(/Source:\s*body\.source/);
    });

    it('updateLlmEligible → POST /TestCase/SetLlmFallbackEligible with caseId query', () => {
      expect(SOURCE).toMatch(/export const updateLlmEligible\s*=/);
      expect(SOURCE).toContain("'/TestCase/SetLlmFallbackEligible'");
      expect(SOURCE).toMatch(/params:\s*\{\s*caseId\s*\}/);
      // Body must use PascalCase Eligible key.
      expect(SOURCE).toMatch(/\{\s*Eligible:\s*eligible\s*\}/);
    });
  });

  // ─── Contract 2: 3 helper functions ───────────────────────────────────
  describe('helper functions', () => {
    it('formatLastHarnessed returns "Last harnarsed: YYYY-MM-DD HH:mm" or "Not yet harnessed"', () => {
      expect(SOURCE).toMatch(/export const formatLastHarnessed\s*=/);
      expect(SOURCE).toContain("'Not yet harnessed'");
      expect(SOURCE).toMatch(/Last harnessed:/);
      // Rejects epoch sentinel (1970).
      expect(SOURCE).toMatch(/1970/);
    });

    it('formatIntentHintsJson pretty-prints with 2-space indent', () => {
      expect(SOURCE).toMatch(/export const formatIntentHintsJson\s*=/);
      expect(SOURCE).toMatch(/JSON\.stringify\(entries,\s*null,\s*2\)/);
      // Returns '[]' for empty/null/undefined input.
      expect(SOURCE).toContain("'[]'");
    });

    it('parseDiagnosticReport returns null on empty / unparseable input', () => {
      expect(SOURCE).toMatch(/export const parseDiagnosticReport\s*=/);
      expect(SOURCE).toMatch(/JSON\.parse\(raw\)/);
      // Must return null (not throw) on parse failure.
      expect(SOURCE).toMatch(/return null/);
    });
  });

  // ─── Contract 3: HARNESS_SUITE_STRATEGY_ITEMS (4 entries) ─────────────
  describe('HARNESS_SUITE_STRATEGY_ITEMS constant', () => {
    it('exports the constant with 4 strategy entries', () => {
      expect(SOURCE).toMatch(/export const HARNESS_SUITE_STRATEGY_ITEMS/);
      // Each strategy key must appear in the source.
      expect(SOURCE).toContain("'harness_suite'");
      expect(SOURCE).toContain("'reprobe_source'");
      expect(SOURCE).toContain("'reprecheck'");
      expect(SOURCE).toContain("'full_reharness'");
    });

    it('each entry has key + label + tooltip', () => {
      // Verify each entry shape by checking the labels.
      // P1 (MCPPlaywright-Harness-Button-Chain-And-Drift-Spec): default item
      // label now carries "(Batch Standardize)" so its primary action is
      // obvious; tooltips state the exact stage chains.
      expect(SOURCE).toContain("label: 'Harness Suite (Batch Standardize)'");
      expect(SOURCE).toContain("label: 'Standardize + Resolver Only'");
      expect(SOURCE).toContain("label: 'Re-probe Source'");
      expect(SOURCE).toContain("label: 'Re-precheck After Edit'");
      expect(SOURCE).toContain("label: 'Full Re-harness'");
    });

    it('P1 tooltips state the exact stage chains', () => {
      // Default strategy: standardize → resolver → scenario coverage check.
      expect(SOURCE).toContain('Batch Standardize chain');
      expect(SOURCE).toContain('scenario coverage check');
      // reprecheck: browser precheck + DB write-back (P0-3 closed loop).
      expect(SOURCE).toContain('Results written back to DB');
      // reprobe_source: live_ui_overrides refresh.
      expect(SOURCE).toContain('live_ui_overrides');
    });

    it('full_reharness tooltip warns about regeneration (destructive)', () => {
      expect(SOURCE).toMatch(/DANGEROUS/);
    });
  });

  // ─── Contract 4: exported TypeScript interfaces ───────────────────────
  describe('exported interfaces (type safety for UI)', () => {
    it('exports 4 request param interfaces', () => {
      expect(SOURCE).toMatch(/export interface RunSuiteParams/);
      expect(SOURCE).toMatch(/export interface RunCaseParams/);
      expect(SOURCE).toMatch(/export interface RunStageParams/);
      expect(SOURCE).toMatch(/export interface ReProbeParams/);
    });

    it('exports 2 response interfaces', () => {
      expect(SOURCE).toMatch(/export interface HarnessJobStartResult/);
      expect(SOURCE).toMatch(/export interface HarnessJobStatus/);
    });

    it('exports IntentHintEntry interface with per-step fields', () => {
      expect(SOURCE).toMatch(/export interface IntentHintEntry/);
      expect(SOURCE).toMatch(/StepNo:\s*number/);
      expect(SOURCE).toMatch(/Action:\s*string/);
      expect(SOURCE).toMatch(/LlmFallbackEligible\?:\s*boolean/);
      expect(SOURCE).toMatch(/Source\?:\s*string/);
    });

    it('exports UpdateIntentHintsBody + SetLlmFallbackEligibleBody', () => {
      expect(SOURCE).toMatch(/export interface UpdateIntentHintsBody/);
      expect(SOURCE).toMatch(/export interface SetLlmFallbackEligibleBody/);
    });

    it('exports DiagnosticReport interface', () => {
      expect(SOURCE).toMatch(/export interface DiagnosticReport/);
      expect(SOURCE).toMatch(/what_failed\?:/);
      expect(SOURCE).toMatch(/why_it_failed\?:/);
      expect(SOURCE).toMatch(/quick_fix\?:/);
      expect(SOURCE).toMatch(/timeline\?:/);
    });

    it('exports HarnessSuiteStrategy type as a 4-key union', () => {
      expect(SOURCE).toMatch(
        /export type HarnessSuiteStrategy\s*=\s*\|?\s*'harness_suite'\s*\|\s*'reprobe_source'\s*\|\s*'reprecheck'\s*\|\s*'full_reharness'/,
      );
    });
  });

  // ─── Contract 5: response unwrapping pattern ──────────────────────────
  describe('response unwrapping (Data envelope defense)', () => {
    it('all API methods unwrap res.data?.Data ?? res.data', () => {
      // Every API method must handle both the { Tag, Data } envelope shape
      // (legacy) and the bare response shape. We count the occurrences of
      // the unwrapping pattern — there should be at least 8 (one per method).
      const unwrapMatches = SOURCE.match(/res\.data\?\.Data\s*\?\?\s*res\.data/g);
      expect(unwrapMatches).not.toBeNull();
      expect(unwrapMatches!.length).toBeGreaterThanOrEqual(8);
    });
  });
});
