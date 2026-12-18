/**
 * Phase 4 (Plugin L6): Source-contract tests for the LLM diagnosis badge and
 * Accept/Reject buttons in AiSuggestionModal.
 *
 * Why a source-contract test (not a component render test):
 *   - vitest config uses `environment: 'node'` (no jsdom). Rendering the modal
 *     would require jsdom + @testing-library/react + antd message mocks —
 *     overkill for a behavior contract.
 *   - This test asserts the invariants directly on the source file:
 *       1. AiAnalysisData interface has `source` and `confidence` fields.
 *       2. API response parsing extracts `Source`/`Confidence` (PascalCase)
 *          and `source`/`confidence` (camelCase) with fallback to 'rule'/0.
 *       3. LLM badge renders when source === 'llm' — `isLlmDiagnosis` derived.
 *       4. "LLM-generated" tag text present in the badge markup.
 *       5. "confidence:" text present in the badge markup.
 *       6. Accept button present with `handleAcceptLlm` handler.
 *       7. Reject button present with `handleRejectLlm` handler.
 *       8. acceptLlmDiagnosis API function is imported from projectApi.
 *       9. Accept/Reject buttons hidden after accept or reject.
 *
 * Trade-offs:
 *   - Brittle: if the code is refactored (e.g., badge moves into a helper
 *     component), the test may pass while the contract regresses.
 *   - However, this is the only way to test this contract without jsdom.
 *   - The contract is documented in comments above the relevant code blocks.
 */
import { describe, it, expect } from 'vitest';
import { readFileSync } from 'fs';
import { join } from 'path';

const MODAL_PATH = join(__dirname, '..', 'AiSuggestionModal.tsx');
const SOURCE = readFileSync(MODAL_PATH, 'utf-8');

const API_PATH = join(__dirname, '..', '..', '..', '..', 'api', 'projectApi.ts');
const API_SOURCE = readFileSync(API_PATH, 'utf-8');

describe('AiSuggestionModal — Phase 4 (Plugin L6) LLM badge contract', () => {
  // ----------------------------------------------------------------
  // 1. AiAnalysisData interface has source + confidence fields
  // ----------------------------------------------------------------

  it('AiAnalysisData interface declares source: string', () => {
    expect(SOURCE).toContain('source: string');
    // Verify the comment documents the semantics
    expect(SOURCE).toContain('"rule" (default) or "llm"');
  });

  it('AiAnalysisData interface declares confidence: number', () => {
    expect(SOURCE).toContain('confidence: number');
    expect(SOURCE).toContain('0.0-1.0');
  });

  // ----------------------------------------------------------------
  // 2. API response parsing extracts Source/Confidence with fallbacks
  // ----------------------------------------------------------------

  it('parses Source from API response with fallback to rule', () => {
    expect(SOURCE).toContain("data.Source || data.source || 'rule'");
  });

  it('parses Confidence from API response with fallback to 0', () => {
    expect(SOURCE).toContain('typeof data.Confidence');
    expect(SOURCE).toContain('typeof data.confidence');
  });

  // ----------------------------------------------------------------
  // 3. LLM badge derived from source === "llm"
  // ----------------------------------------------------------------

  it('derives isLlmDiagnosis from source === "llm"', () => {
    expect(SOURCE).toContain("analysis?.source === 'llm'");
  });

  // ----------------------------------------------------------------
  // 4. Badge markup contains "LLM-generated" and "confidence:"
  // ----------------------------------------------------------------

  it('renders "LLM-generated" tag when isLlmDiagnosis is true', () => {
    expect(SOURCE).toContain('LLM-generated');
  });

  it('renders "confidence:" text in the badge', () => {
    expect(SOURCE).toContain('confidence:');
    expect(SOURCE).toContain('Math.round(analysis.confidence * 100)');
  });

  it('uses Progress component to visualize confidence', () => {
    expect(SOURCE).toContain('Progress');
    expect(SOURCE).toContain('percent={Math.round(analysis.confidence * 100)}');
  });

  // ----------------------------------------------------------------
  // 5. Accept/Reject buttons with handlers
  // ----------------------------------------------------------------

  it('defines handleAcceptLlm handler', () => {
    expect(SOURCE).toContain('handleAcceptLlm');
    expect(SOURCE).toContain('acceptLlmDiagnosis');
  });

  it('defines handleRejectLlm handler', () => {
    expect(SOURCE).toContain('handleRejectLlm');
  });

  it('renders Accept button with CheckOutlined icon', () => {
    expect(SOURCE).toContain('Accept');
    expect(SOURCE).toContain('CheckOutlined');
    expect(SOURCE).toContain('onClick={handleAcceptLlm}');
  });

  it('renders Reject button with CloseOutlined icon', () => {
    expect(SOURCE).toContain('Reject');
    expect(SOURCE).toContain('CloseOutlined');
    expect(SOURCE).toContain('onClick={handleRejectLlm}');
  });

  // ----------------------------------------------------------------
  // 6. Accept/Reject buttons hidden after accept or reject
  // ----------------------------------------------------------------

  it('hides Accept/Reject buttons after llmAccepted or llmRejected', () => {
    expect(SOURCE).toContain('!llmAccepted && !llmRejected');
  });

  it('shows Accepted tag when llmAccepted is true', () => {
    expect(SOURCE).toContain('llmAccepted');
    expect(SOURCE).toContain('Accepted');
  });

  it('shows Rejected tag when llmRejected is true', () => {
    expect(SOURCE).toContain('llmRejected');
    expect(SOURCE).toContain('Rejected');
  });

  // ----------------------------------------------------------------
  // 7. acceptLlmDiagnosis API function exists in projectApi.ts
  // ----------------------------------------------------------------

  it('projectApi.ts exports acceptLlmDiagnosis function', () => {
    expect(API_SOURCE).toContain('export const acceptLlmDiagnosis');
    expect(API_SOURCE).toContain('/TestCaseRunResult/AcceptLlmDiagnosis');
  });

  it('projectApi.ts exports AcceptLlmDiagnosisPayload interface', () => {
    expect(API_SOURCE).toContain('AcceptLlmDiagnosisPayload');
    expect(API_SOURCE).toContain('TestCaseId');
    expect(API_SOURCE).toContain('SuiteId');
    expect(API_SOURCE).toContain('Confidence');
  });
});
