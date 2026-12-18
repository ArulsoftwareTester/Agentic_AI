/**
 * Spec: visualize-complex-scenario-process — shared artifact-read hook.
 *
 * All ScenarioVisibility components load harness JSON artifacts through the
 * SAME channel the rest of HarnessConsole uses: `readHarnessArtifact`
 * (MCP server on port 8002, GET /api/harness-artifact/read?project=&artifact=).
 *
 * Response envelope (matches DrilldownArtifactRow in HarnessConsole.tsx):
 *   axios res.data → possibly { Data: { project, artifact, content, ... } }
 *   where `content` is the parsed JSON object — or a raw JSON string on some
 *   server variants (parsed here; unparseable strings surface as 'corrupt').
 */
import { useCallback, useEffect, useState } from 'react';
import { readHarnessArtifact } from '@/api/projectApi';

export type ArtifactStatus =
  | 'idle' // not enabled / no project selected
  | 'loading'
  | 'ready'
  | 'missing' // HTTP 404 from the MCP endpoint — file does not exist yet
  | 'error'; // server down, network failure, or corrupt JSON

export interface ArtifactState<T> {
  data: T | null;
  status: ArtifactStatus;
  reload: () => void;
}

/** Unwrap the MCP artifact-read envelope and parse string payloads. */
export const unwrapArtifactContent = (payload: unknown): unknown => {
  const data = (payload as { data?: unknown } | null)?.data ?? payload;
  const inner = (data as { Data?: unknown } | null)?.Data ?? data;
  if (inner && typeof inner === 'object' && 'content' in (inner as Record<string, unknown>)) {
    const content = (inner as Record<string, unknown>).content;
    if (typeof content === 'string') {
      try {
        return JSON.parse(content);
      } catch {
        // Corrupt JSON — return the raw string so callers can detect it.
        return content;
      }
    }
    return content;
  }
  return inner;
};

/**
 * Load one harness artifact for a project. Re-fetches when project/artifact
 * changes, when `enabled` flips on, when `opts.full` flips, or when
 * `reload()` is called.
 */
export function useHarnessArtifact<T>(
  project: string | null | undefined,
  artifact: string,
  enabled = true,
  opts?: { full?: boolean },
): ArtifactState<T> {
  const { full = false } = opts ?? {};
  const [data, setData] = useState<T | null>(null);
  const [status, setStatus] = useState<ArtifactStatus>('idle');
  const [tick, setTick] = useState(0);
  const reload = useCallback(() => setTick((t) => t + 1), []);

  useEffect(() => {
    if (!enabled || !project || project === 'Unknown') {
      setStatus('idle');
      setData(null);
      return;
    }
    let cancelled = false;
    setStatus('loading');
    readHarnessArtifact(project, artifact, { full })
      .then((res) => {
        if (cancelled) return;
        setData(unwrapArtifactContent(res) as T);
        setStatus('ready');
      })
      .catch((err) => {
        if (cancelled) return;
        const httpStatus = (err as { response?: { status?: number } })?.response?.status;
        setStatus(httpStatus === 404 ? 'missing' : 'error');
      });
    return () => {
      cancelled = true;
    };
  }, [project, artifact, enabled, tick, full]);

  return { data, status, reload };
}
