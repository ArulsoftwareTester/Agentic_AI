/**
 * Spec: visualize-complex-scenario-process ADD 1-4 — "复杂场景 Complex
 * Scenarios" section rendered inside HarnessConsole's page-level tab.
 *
 * Wires the four feature components together:
 *   - YieldMatrixTable      matrix row dropped-count click → drill-down drawer
 *   - DropDrilldownDrawer   stage dropped-count chip click → drill-down drawer
 *   - JourneyDetailModal    case-name click (matrix expanded row) → modal
 *   - NarrativeApprovalPanel P71 candidate approve / revoke (sub-tab)
 */
import { useState, type FC } from 'react';
import { Tabs } from 'antd';
import YieldMatrixTable from './YieldMatrixTable';
import DropDrilldownDrawer from './DropDrilldownDrawer';
import JourneyDetailModal from './JourneyDetailModal';
import NarrativeApprovalPanel from './NarrativeApprovalPanel';

interface Props {
  project: string | null | undefined;
}

interface DrilldownScope {
  scenarioId?: string | null;
  stageName?: string | null;
}

const ScenarioVisibilitySection: FC<Props> = ({ project }) => {
  const [drilldown, setDrilldown] = useState<DrilldownScope | null>(null);
  const [journeyCase, setJourneyCase] = useState<string | null>(null);
  const [journeyOpen, setJourneyOpen] = useState(false);

  return (
    <div>
      <Tabs
        items={[
          {
            key: 'yield',
            label: 'Yield Matrix 产量矩阵',
            children: (
              <YieldMatrixTable
                project={project}
                onOpenScenario={(scenarioId) => setDrilldown({ scenarioId, stageName: null })}
                onOpenStage={(stageName) => setDrilldown({ scenarioId: null, stageName })}
                onOpenCase={(caseName) => {
                  setJourneyCase(caseName);
                  setJourneyOpen(true);
                }}
              />
            ),
          },
          {
            key: 'approval',
            label: 'Journey Approval 旅程审批',
            children: <NarrativeApprovalPanel project={project} />,
          },
        ]}
      />

      <DropDrilldownDrawer
        open={!!drilldown}
        onClose={() => setDrilldown(null)}
        project={project}
        scenarioId={drilldown?.scenarioId ?? null}
        stageName={drilldown?.stageName ?? null}
        onOpenCase={(caseName) => {
          setJourneyCase(caseName);
          setJourneyOpen(true);
        }}
      />

      <JourneyDetailModal
        open={journeyOpen}
        onClose={() => setJourneyOpen(false)}
        project={project}
        caseName={journeyCase}
      />
    </div>
  );
};

export default ScenarioVisibilitySection;
