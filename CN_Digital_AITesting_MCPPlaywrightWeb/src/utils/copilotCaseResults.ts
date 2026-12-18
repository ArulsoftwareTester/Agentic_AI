import type { TestStep } from '@/types/suite';
import { decodeActualResult } from './decodeActualResult';

export function normalizeCopilotCaseResults(steps: TestStep[] | null | undefined): {
  isCopilotCaseResult: boolean;
  steps: TestStep[];
} {
  const source = steps || [];
  const isCopilotCaseResult = source.some(
    (step) => decodeActualResult(step.ActualResult)?.execution_source === 'copilot_case',
  );
  if (!isCopilotCaseResult) {
    return { isCopilotCaseResult: false, steps: source };
  }

  const byStepNo = new Map<number, TestStep>();
  source.forEach((step) => {
    const stepNo = Number(step.StepNo);
    if (!Number.isFinite(stepNo) || stepNo <= 0) return;

    const existing = byStepNo.get(stepNo);
    const candidateIsCopilot =
      decodeActualResult(step.ActualResult)?.execution_source === 'copilot_case';
    const existingIsCopilot = existing
      && decodeActualResult(existing.ActualResult)?.execution_source === 'copilot_case';

    // Prefer Copilot's case verdict over a prior runner row with the same step
    // number; for matching sources, keep the last persisted result.
    if (!existing || candidateIsCopilot || !existingIsCopilot) {
      byStepNo.set(stepNo, step);
    }
  });

  const caseSteps = Array.from(byStepNo.values())
    .sort((a, b) => Number(a.StepNo) - Number(b.StepNo));
  return {
    isCopilotCaseResult: true,
    steps: caseSteps.length > 0 ? caseSteps : source,
  };
}