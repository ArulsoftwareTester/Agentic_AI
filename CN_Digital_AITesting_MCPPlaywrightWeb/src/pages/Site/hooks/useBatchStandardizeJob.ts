/**
 * useBatchStandardizeJob — suite-level "Batch Standardize" job state machine
 * (P-Fix-BatchStandardize-StatusUI, 2026-09-10).
 *
 * Extracted from Site.tsx so the trigger button AND the status Drawer share a
 * single job instance. Owns:
 *   - start(suiteId, caseIds?): POST /api/Harness/RunSuite
 *     (standardize_resolver_only, optional explicit case-id allow-list —
 *     P-Fix-BatchStandardize-Scope), then poll GET /api/Harness/Status
 *     every 3s with incremental fromIndex.
 *   - Log accumulation (logs) — the Drawer renders a live tail and derives
 *     per-case persistence verdicts from these lines.
 *   - caseCount — parsed from the job's own
 *     "[HarnessStandardize] case_count=N — dispatching to BatchStandardizer"
 *     dispatch line, so the toolbar badge can show the real case total
 *     (the suite case list in the frontend is paginated and cannot provide it).
 *
 * Re-entry protection (P-Fix-BatchStandardize-Reentry): the synchronous ref
 * lock closes the same-frame double-click race; the running-status guard
 * covers the whole job duration.
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { message } from 'antd';
import { runSuite, getHarnessJobStatus } from '@/api/harnessService';

export type StandardizePerCaseVerdict = 'ok' | 'failed';

/**
 * Per-case persistence verdicts from accumulated job logs.
 *
 * batch_standardizer._persist_to_db emits, per case:
 *   "[HarnessStandardize] case_id=<id> — persisted N IntentHint entries (...)"  → ok
 *   "[HarnessStandardize] case_id=<id> — persist failed: ..."                   → failed
 *
 * Case ids absent from the map were gate-skipped / LLM-empty (their DB hints
 * were intentionally preserved untouched by the incremental gates).
 */
export const parseStandardizePerCaseResults = (
    logs: string[],
): Map<string, StandardizePerCaseVerdict> => {
    const verdicts = new Map<string, StandardizePerCaseVerdict>();
    for (const line of logs) {
        const okMatch = line.match(
            /\[HarnessStandardize\] case_id=(\d+).*persisted \d+ IntentHint entries/,
        );
        if (okMatch) {
            verdicts.set(okMatch[1], 'ok');
            continue;
        }
        const failMatch = line.match(
            /\[HarnessStandardize\] case_id=(\d+).*persist failed/,
        );
        if (failMatch) {
            verdicts.set(failMatch[1], 'failed');
        }
    }
    return verdicts;
};

/** True case total from the job's dispatch line (first match wins). */
export const parseStandardizeCaseCount = (logs: string[]): number => {
    for (const line of logs) {
        const m = line.match(/\[HarnessStandardize\] case_count=(\d+)/);
        if (m) return parseInt(m[1], 10);
    }
    return 0;
};

export interface UseBatchStandardizeJobOptions {
    /** Fired once when the job reaches a terminal state (e.g. refetch suite). */
    onFinished?: (status: string) => void;
}

export const useBatchStandardizeJob = (options: UseBatchStandardizeJobOptions = {}) => {
    const [status, setStatus] = useState('');
    const [stage, setStage] = useState('');
    const [startedAt, setStartedAt] = useState('');
    const [finishedAt, setFinishedAt] = useState('');
    const [error, setError] = useState('');
    const [logs, setLogs] = useState<string[]>([]);
    const [caseCount, setCaseCount] = useState(0);

    const mountedRef = useRef(true);
    // Same-frame double-click lock (state updates are batched).
    const lockRef = useRef(false);
    // Incremental Status poll cursor (fromIndex).
    const fromIndexRef = useRef(0);
    // case_count dispatch line consumed for the current job?
    const caseCountParsedRef = useRef(false);
    // Latest options (poll chain must not capture a stale onFinished).
    const optionsRef = useRef(options);
    optionsRef.current = options;

    useEffect(() => {
        mountedRef.current = true;
        return () => { mountedRef.current = false; };
    }, []);

    const ingestLogs = useCallback((newLines: string[]) => {
        if (newLines.length === 0) return;
        setLogs((prev) => [...prev, ...newLines]);
        if (!caseCountParsedRef.current) {
            const n = parseStandardizeCaseCount(newLines);
            if (n > 0) {
                caseCountParsedRef.current = true;
                setCaseCount(n);
            }
        }
    }, []);

    const start = useCallback(async (suiteId: string, caseIds?: string[]) => {
        if (lockRef.current || status === 'running') return;
        lockRef.current = true;
        setStatus('running');
        setStage('starting...');
        setStartedAt(new Date().toISOString());
        setFinishedAt('');
        setError('');
        setLogs([]);
        setCaseCount(0);
        fromIndexRef.current = 0;
        caseCountParsedRef.current = false;
        try {
            // P-Fix-BatchStandardize-Scope: forward the checked case ids so
            // the backend scope filter applies once it lands (today the
            // server ignores CaseIds and standardizes the whole suite).
            const res = await runSuite({ suiteId, strategy: 'standardize_resolver_only', caseIds });
            message.info('Batch Standardize started');
            const runId = res.jobId;
            const poll = async () => {
                try {
                    const st = await getHarnessJobStatus(runId, fromIndexRef.current);
                    if (!mountedRef.current) return;
                    if (st.Logs && st.Logs.length > 0) {
                        ingestLogs(st.Logs.map((l) => l?.Text ?? ''));
                    }
                    if (typeof st.NextFromIndex === 'number') {
                        fromIndexRef.current = st.NextFromIndex;
                    } else if (st.Logs) {
                        fromIndexRef.current += st.Logs.length;
                    }
                    if (st.CurrentStage) setStage(st.CurrentStage);
                    if (st.Status === 'running') {
                        setTimeout(poll, 3000);
                    } else {
                        setStatus(st.Status);
                        setFinishedAt(new Date().toISOString());
                        setError(st.Error ?? '');
                        if (st.Status === 'success') {
                            message.success('Batch Standardize completed');
                        } else {
                            message.error(`Batch Standardize ${st.Status}: ${st.Error ?? 'unknown error'}`);
                        }
                        optionsRef.current.onFinished?.(st.Status);
                    }
                } catch {
                    if (!mountedRef.current) return;
                    setStatus('failed');
                    setFinishedAt(new Date().toISOString());
                    setError('status poll failed');
                }
            };
            poll();
        } catch {
            if (mountedRef.current) {
                setStatus('failed');
                setFinishedAt(new Date().toISOString());
                setError('failed to start batch standardize');
            }
            message.error('Failed to start Batch Standardize');
        } finally {
            // Release the sub-frame lock once the start request settles; the
            // job itself stays guarded by the running-status check.
            lockRef.current = false;
        }
    }, [status, ingestLogs]);

    return { status, stage, startedAt, finishedAt, error, logs, caseCount, start };
};
