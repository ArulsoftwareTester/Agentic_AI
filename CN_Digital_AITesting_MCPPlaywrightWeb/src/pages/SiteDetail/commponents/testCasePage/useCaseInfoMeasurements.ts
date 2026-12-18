/**
 * useCaseInfoMeasurements — owns the dynamic textarea height measurements
 * used by the Test Case Info section when expanded/collapsed.
 *
 * Extracted from testCasePage.tsx (Wave 4 Task 14). The two useLayoutEffect
 * hooks here measure the case-info-left column and the case-info-content
 * container to compute unified textarea heights so the Precondition /
 * Expected Result / Test Step fields align visually in both collapsed
 * (compact) and expanded (spacious) modes.
 *
 * Refs returned MUST be attached to:
 *   - caseInfoLeftColRef: the first .case-info-list (Name/Module/Priority/Role)
 *   - caseInfoContentRef: the .case-info-content wrapper
 */
import { useState, useRef, useLayoutEffect } from 'react';
import type { suiteDetail } from '@/types/suite';

export interface UseCaseInfoMeasurementsParams {
  isCaseInfoExpanded: boolean;
  formValues: suiteDetail;
  /** Triggered on detail.TestId change to re-measure. */
  detailTestId?: string;
}

export interface UseCaseInfoMeasurementsResult {
  caseInfoLeftColRef: React.RefObject<HTMLDivElement | null>;
  caseInfoContentRef: React.RefObject<HTMLDivElement | null>;
  expectedTextareaHeightPx: number | undefined;
  expandedPairHeightPx: number | undefined;
  expandedTestStepHeightPx: number | undefined;
  expandedNameModuleInputHeightPx: number | undefined;
  expandedPriorityRoleInputHeightPx: number | undefined;
}

export function useCaseInfoMeasurements({
  isCaseInfoExpanded,
  formValues,
  detailTestId,
}: UseCaseInfoMeasurementsParams): UseCaseInfoMeasurementsResult {
  const [expectedTextareaHeightPx, setExpectedTextareaHeightPx] = useState<number | undefined>(undefined);
  const caseInfoLeftColRef = useRef<HTMLDivElement>(null);
  const caseInfoContentRef = useRef<HTMLDivElement>(null);
  const [expandedPairHeightPx, setExpandedPairHeightPx] = useState<number | undefined>(undefined);
  const [expandedTestStepHeightPx, setExpandedTestStepHeightPx] = useState<number | undefined>(undefined);
  const [expandedNameModuleInputHeightPx, setExpandedNameModuleInputHeightPx] = useState<number | undefined>(undefined);
  const [expandedPriorityRoleInputHeightPx, setExpandedPriorityRoleInputHeightPx] = useState<number | undefined>(undefined);

  // Collapsed mode: measure the Priority + Role row to size the Expected
  // Result textarea so its height matches the two-row Name/Module + Priority/Role
  // stack on the left.
  useLayoutEffect(() => {
    if (isCaseInfoExpanded) {
      setExpectedTextareaHeightPx(undefined);
      return;
    }
    const left = caseInfoLeftColRef.current;
    if (!left) return;
    const measure = () => {
      const priorityVal = left.querySelector('.case-item:nth-child(3) .case-value') as HTMLElement | null;
      const roleVal = left.querySelector('.case-item:nth-child(4) .case-value') as HTMLElement | null;
      if (!priorityVal || !roleVal) return;
      const h = Math.round(roleVal.getBoundingClientRect().bottom - priorityVal.getBoundingClientRect().top);
      const base = h > 24 ? h : 24;
      setExpectedTextareaHeightPx(base + 29);
    };
    const scheduleMeasure = () => {
      requestAnimationFrame(() => {
        requestAnimationFrame(measure);
      });
    };
    scheduleMeasure();
    const ro = new ResizeObserver(() => scheduleMeasure());
    ro.observe(left);
    return () => ro.disconnect();
  }, [
    isCaseInfoExpanded,
    formValues.TestName,
    formValues.Module,
    formValues.Priority,
    formValues.Role,
    formValues.Preconditions,
    formValues.ExpectedResult,
    detailTestId,
  ]);

  // Expanded mode: measure all textareas in the content container to compute
  // a unified height for the Test Step field (1/5 of the total) and the
  // Precondition/Expected pair (half each). Also compute the Name/Module and
  // Priority/Role input heights so the left column matches.
  useLayoutEffect(() => {
    if (!isCaseInfoExpanded) {
      setExpandedPairHeightPx(undefined);
      setExpandedTestStepHeightPx(undefined);
      setExpandedNameModuleInputHeightPx(undefined);
      setExpandedPriorityRoleInputHeightPx(undefined);
      return;
    }
    const container = caseInfoContentRef.current;
    if (!container) return;
    const measure = () => {
      const textareas = Array.from(container.querySelectorAll('textarea.custom-input')) as HTMLTextAreaElement[];
      if (textareas.length === 0) return;
      const borderH = (el: HTMLTextAreaElement) => {
        const cs = window.getComputedStyle(el);
        return (
          (Number.parseFloat(cs.borderTopWidth || '0') || 0) +
          (Number.parseFloat(cs.borderBottomWidth || '0') || 0)
        );
      };
      const expItem = container.querySelector('.case-info-list:nth-child(2) .case-item:nth-child(2)') as HTMLElement | null;
      const gap = expItem ? Number.parseFloat(window.getComputedStyle(expItem).marginTop || '0') || 0 : 0;
      const needs = textareas.map((el) => el.scrollHeight + borderH(el)).filter((n) => Number.isFinite(n) && n > 0);
      if (needs.length === 0) return;
      const unified = Math.round(Math.max(...needs));
      const testStepH = Math.max(80, Math.round(unified / 5));
      const pairEach = Math.max(60, Math.round((testStepH - gap) / 2));
      setExpandedTestStepHeightPx(testStepH);
      setExpandedPairHeightPx(pairEach);
      const leftCol = caseInfoLeftColRef.current;
      if (leftCol) {
        const moduleItem = leftCol.querySelector('.case-item:nth-child(2)') as HTMLElement | null;
        const roleItem = leftCol.querySelector('.case-item:nth-child(4)') as HTMLElement | null;
        const gapNameModule = moduleItem ? Number.parseFloat(window.getComputedStyle(moduleItem).marginTop || '0') || 0 : 0;
        const gapPriorityRole = roleItem ? Number.parseFloat(window.getComputedStyle(roleItem).marginTop || '0') || 0 : 0;
        setExpandedNameModuleInputHeightPx(Math.max(28, Math.round((pairEach - gapNameModule) / 2)));
        setExpandedPriorityRoleInputHeightPx(Math.max(28, Math.round((pairEach - gapPriorityRole) / 2)));
      }
    };
    const schedule = () => requestAnimationFrame(() => requestAnimationFrame(measure));
    schedule();
    const ro = new ResizeObserver(() => schedule());
    ro.observe(container);
    return () => ro.disconnect();
  }, [isCaseInfoExpanded, formValues.Preconditions, formValues.ExpectedResult, formValues.TestCaseDetail]);

  return {
    caseInfoLeftColRef,
    caseInfoContentRef,
    expectedTextareaHeightPx,
    expandedPairHeightPx,
    expandedTestStepHeightPx,
    expandedNameModuleInputHeightPx,
    expandedPriorityRoleInputHeightPx,
  };
}
