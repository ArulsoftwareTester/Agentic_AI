/**
 * OntologyHealthTab — the OntologyBrowser evaluation-report tab (spec:
 * reflect-ontology-ai-first-dimensions Task 2; a living report regenerated per
 * harness iteration, NOT a one-off document).
 *
 * Data source (same channel as the Elements tab, DB-first + local fallback):
 *   GET /api/harness-artifact/read?project={slug}&artifact=element_registry.json&full=1
 * served by the MCP server (port 8002) — frontend wrapper readHarnessArtifact()
 * in src/api/projectApi.ts. Census per-page visibility comes best-effort from
 * census_reliability_report.json on the SAME channel.
 *
 * Evidence classes (never mix):
 *   1. Registry statistics — RUNTIME-computed here (./registryStats.ts).
 *   2. Session snapshots — frozen constants with as-of stamps
 *      (./evidenceSnapshot.ts).
 *
 * Composition root only: section content lives in small sibling components
 * under ./health/. Delta Run card (Task 5) mounts after the convergence card.
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Alert, Button, Space, Spin, Tag, Typography } from 'antd';
import { ReloadOutlined } from '@ant-design/icons';
import { readHarnessArtifact } from '@/api/projectApi';
import {
  computeCensusSummary,
  computeRegistryStats,
} from './registryStats';
import type {
  CensusPageInfo,
  CensusSummary,
  HealthRegistryEntry,
  RegistryRuntimeStats,
} from './registryStats';
import { C1C2_BASELINE, FAILURE_CLASSIFICATION_SNAPSHOT } from './evidenceSnapshot';
import StrategicPositioningCard from './StrategicPositioningCard';
import AssetInventoryCard from './AssetInventoryCard';
import RelatedWorkCard from './RelatedWorkCard';
import DimensionChapters from './DimensionChapters';
import BacklogCards from './BacklogCards';
import RerunImpactCard from './RerunImpactCard';
import DbCompletenessCard from './DbCompletenessCard';
import VerificationMetricsCard from './VerificationMetricsCard';
import BidirectionalMetricsCard from './BidirectionalMetricsCard';
import TrendBoundaryNote from './TrendBoundaryNote';
import ConvergenceCard from './ConvergenceCard';
import DeltaRunCard from './DeltaRunCard';
import BottomLineCard from './BottomLineCard';

const { Text } = Typography;

/** GET /api/harness-artifact/read response envelope (MCP server, port 8002). */
interface HarnessArtifactPayload {
  project?: string;
  artifact?: string;
  content?: unknown;
  /** "db" (HarnessCanonicalFileEntity mirror) | "local" (notes file cache). */
  source?: string;
  truncated?: boolean;
  size_bytes?: number;
}

const OntologyHealthTab: React.FC<{ project: string }> = ({ project }) => {
  const [loading, setLoading] = useState(false);
  /** Non-404 fetch error; 404 (registry not generated yet) is a degraded state, not an error. */
  const [errorMsg, setErrorMsg] = useState('');
  const [entries, setEntries] = useState<HealthRegistryEntry[]>([]);
  const [artifactSource, setArtifactSource] = useState('');
  const [truncated, setTruncated] = useState(false);
  const [pageCensus, setPageCensus] = useState<Record<string, CensusPageInfo> | null>(null);

  // ─── Load the element registry (404 = not generated yet → degraded stats) ──
  const load = useCallback(async (projectName: string) => {
    if (!projectName) return;
    setLoading(true);
    setErrorMsg('');
    try {
      const res: any = await readHarnessArtifact(projectName, 'element_registry.json', {
        full: true,
      });
      const payload = (res?.data ?? res) as HarnessArtifactPayload;
      const content = payload?.content;
      setEntries(Array.isArray(content) ? (content as HealthRegistryEntry[]) : []);
      setArtifactSource(String(payload?.source || ''));
      setTruncated(Boolean(payload?.truncated));
    } catch (err: any) {
      if (err?.response?.status === 404) {
        // Expected state — registry pipeline stage has not run for this project.
        setEntries([]);
      } else {
        setErrorMsg(err?.message || String(err));
        setEntries([]);
      }
      setArtifactSource('');
      setTruncated(false);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load(project);
  }, [project, load]);

  // ─── Census per-page visibility — best-effort, must never fail the tab ──
  useEffect(() => {
    if (!project) return;
    let cancelled = false;
    (async () => {
      try {
        const res: any = await readHarnessArtifact(project, 'census_reliability_report.json');
        const payload = (res?.data ?? res) as HarnessArtifactPayload;
        const pages = (payload?.content as { pages?: unknown })?.pages;
        if (!cancelled) {
          setPageCensus(
            pages && typeof pages === 'object' ? (pages as Record<string, CensusPageInfo>) : null,
          );
        }
      } catch {
        if (!cancelled) setPageCensus(null);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [project]);

  const stats: RegistryRuntimeStats | null = useMemo(() => {
    if (loading || entries.length === 0) return null;
    return computeRegistryStats(entries);
  }, [loading, entries]);

  const census: CensusSummary | null = useMemo(() => computeCensusSummary(pageCensus), [pageCensus]);

  const degraded = !stats;

  return (
    <div>
      {/* Compact toolbar — the parent OntologyBrowser owns the project selector */}
      <Space style={{ marginBottom: 12 }} wrap>
        <Tag color="blue">
          Report as-of: snapshot {FAILURE_CLASSIFICATION_SNAPSHOT.asOf} · C1/C2{' '}
          {C1C2_BASELINE.asOf} · registry stats computed at runtime
        </Tag>
        {stats && (
          <Tag color="blue">
            {stats.totalEntries} elements · {stats.pageCount} pages
          </Tag>
        )}
        {artifactSource && (
          <Tag color={artifactSource === 'db' ? 'green' : 'default'}>source: {artifactSource}</Tag>
        )}
        {truncated && <Tag color="red">truncated</Tag>}
        <Button size="small" icon={<ReloadOutlined />} onClick={() => load(project)}>
          Refresh
        </Button>
      </Space>

      {errorMsg && (
        <Alert
          type="error"
          showIcon
          style={{ marginBottom: 12 }}
          message="Failed to load element registry — snapshot evidence still renders"
          description={errorMsg}
          action={
            <Button size="small" onClick={() => load(project)}>
              Retry
            </Button>
          }
        />
      )}
      {degraded && !errorMsg && (
        <Alert
          type="warning"
          showIcon
          style={{ marginBottom: 12 }}
          message={
            <Text>
              No element registry for this project yet — runtime statistics are degraded; snapshot
              evidence still renders.
            </Text>
          }
          action={
            <Button size="small" onClick={() => load(project)}>
              Retry
            </Button>
          }
        />
      )}

      <Spin spinning={loading}>
        {/* Bottom-line verdict: the "is the ontology good?" answer (frozen batch snapshot) */}
        <BottomLineCard />

        {/* §1 Strategic positioning: flywheel + meta-verification principle */}
        <StrategicPositioningCard />

        {/* §2 Asset inventory (Layer 1 / Layer 2 / consumption loops / two-layer finding) */}
        <AssetInventoryCard stats={stats} census={census} />

        {/* §2b Real relationship to existing specs / skills */}
        <RelatedWorkCard />

        {/* §3 Six-dimension reflection chapters (core body) */}
        <DimensionChapters stats={stats} />

        {/* §4 P0/P1 backlog cards (chartered only — future independent specs) */}
        <BacklogCards />

        {/* §5a Rerun impact + §5b DB structure completeness */}
        <RerunImpactCard />
        <DbCompletenessCard />

        {/* §6 Ontology verification metrics (meta-verification) */}
        <VerificationMetricsCard stats={stats} />

        {/* §7 Bidirectional enablement metrics */}
        <BidirectionalMetricsCard stats={stats} />

        {/* §9 Trend area v1 boundary — rendered once in the metrics area */}
        <TrendBoundaryNote />

        {/* §8 Convergence criteria C1–C6 + conflict arbitration rules */}
        <ConvergenceCard stats={stats} />

        {/* Task 5 (spec reflect-ontology-ai-first-dimensions): Delta Run card —
            thin launch point for scripts/ops/delta_run.py (default dry-run,
            execute on explicit confirm only). */}
        <DeltaRunCard project={project} />
      </Spin>
    </div>
  );
};

export default OntologyHealthTab;
