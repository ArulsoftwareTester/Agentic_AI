/**
 * PipelineRunReport — shared component barrel.
 *
 * Re-exports the compact summary block component and all associated
 * TypeScript interfaces so consumers can import from a single path:
 *
 *   import PipelineRunReportBlock, {
 *     type PipelineRunReport,
 *     type PipelineStage,
 *   } from '@/components/PipelineRunReport';
 *
 * Originally located at src/pages/Home/PipelineRunReportBlock.tsx.
 * Extracted on 2026-08-23 to enable reuse across Home, HarnessConsole,
 * and future pages.
 */
export { default } from './PipelineRunReportBlock';
export type {
  PipelineStage,
  ConsistencyArtifactEntry,
  SchemaAlignment,
  ConsistencyAudit,
  ByRepairAction,
  ByPattern,
  SampleRepairedCase,
  ActiveRepairSummary,
  StandardizeAmbiguitySummary,
  TemplateAstWarningSummary,
  ManifestDuplicateWarningSummary,
  FailureClassificationSummary,
  ConsistencyKpis,
  PipelineRunReport,
} from './PipelineRunReportBlock';
