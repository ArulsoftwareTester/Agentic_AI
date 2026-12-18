import React from 'react';
import { Button, Input, Select, Tooltip } from 'antd';
import {
  AppstoreOutlined, PlusOutlined, CloseCircleOutlined, SaveOutlined,
  EyeOutlined, DeleteOutlined, MenuOutlined,
} from '@ant-design/icons';
import type { IntentType } from './useStepEditor';

interface IntentViewProps {
  intents: IntentType[];
  accountList: any[];
  savingIntentId: string | null;
  getAllSteps: () => any[];
  addIntent: () => void;
  deleteIntent: (intentIdx: number) => void;
  removeStepFromIntent: (intentIdx: number, stepIdx: number) => void;
  updateIntentName: (intentIdx: number, name: string) => void;
  saveIntentMeta: (intentIdx: number) => void;
  previewIntent: (intentIdx: number) => void;
  openAddStepsModal: (intentIdx: number) => void;
  setIntents: React.Dispatch<React.SetStateAction<IntentType[]>>;
}

export const IntentView: React.FC<IntentViewProps> = ({
  intents, accountList, savingIntentId, getAllSteps,
  addIntent, deleteIntent, removeStepFromIntent,
  updateIntentName, saveIntentMeta, previewIntent,
  openAddStepsModal, setIntents,
}) => {
  return (
    <div style={{ padding: '16px' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '16px' }}>
        <h3 style={{ margin: 0, fontSize: '16px', fontWeight: 600 }}>
          <AppstoreOutlined style={{ color: 'var(--oneforma-blue)', marginRight: '8px' }} />
          Intent Groups ({intents.length} intents)
        </h3>
        <Button type="text" onClick={addIntent} style={{ color: 'var(--oneforma-blue)' }}>
          <PlusOutlined /> Add Intent
        </Button>
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
        {(() => {
          const allStepsList = getAllSteps();
          const totalStepsCount = allStepsList.length;
          const stepToIntentMap = new Map<number, { intent: IntentType; idx: number }>();
          intents.forEach((intent, idx) => { intent.steps.forEach(stepIdx => { stepToIntentMap.set(stepIdx, { intent, idx }); }); });
          const renderedIntents = new Set<number>();
          const elements: React.ReactNode[] = [];
          for (let stepIdx = 0; stepIdx < totalStepsCount; stepIdx++) {
            const intentInfo = stepToIntentMap.get(stepIdx);
            if (intentInfo) {
              const intent = intentInfo.intent;
              if (intent.id && !renderedIntents.has(intentInfo.idx)) {
                renderedIntents.add(intentInfo.idx);
                const intentIdx = intentInfo.idx;
                const roleValues = accountList.map((account: any) => account.RoleId || '').filter(Boolean);
                const uniqueRoles = [...new Set(roleValues)];
                const roleOpts = uniqueRoles.map(role => ({ label: role, value: role }));
                const stepsHtml = intent.steps.map((sIdx: number) => {
                  const step = allStepsList[sIdx];
                  return (
                    <div key={`step-${intentIdx}-${sIdx}`} style={{ display: 'flex', alignItems: 'center', gap: '8px', padding: '8px', backgroundColor: '#fafafa', borderRadius: '4px' }}>
                      <MenuOutlined style={{ color: '#d9d9d9' }} />
                      <span style={{ width: '24px', color: '#666' }}>{sIdx + 1}</span>
                      <span style={{ flex: 1 }}>{step?.action || `Step ${sIdx + 1}`}</span>
                      <Button type="text" size="small" onClick={() => removeStepFromIntent(intentIdx, sIdx)} style={{ color: '#999' }}><CloseCircleOutlined /></Button>
                    </div>
                  );
                });
                elements.push(
                  <div key={`intent-${intentIdx}`} style={{ border: '1px solid #e8e8e8', borderRadius: '8px', overflow: 'hidden' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '12px', padding: '12px 16px', backgroundColor: '#fafafa', borderBottom: '1px solid #e8e8e8' }}>
                      <span style={{ backgroundColor: '#1890ff', color: '#fff', padding: '2px 8px', borderRadius: '12px', fontSize: '12px' }}>Intent</span>
                      <Input value={intent.name || ''} onChange={(e) => updateIntentName(intentIdx, e.target.value)} placeholder="Intent name" style={{ width: '300px' }} />
                      <Select value={intent.role || ''} onChange={(value) => { setIntents(prev => { const newIntents = [...prev]; newIntents[intentIdx].role = value; return newIntents; }); }} style={{ width: '200px' }} placeholder="Select Role" options={roleOpts} />
                      <div style={{ marginLeft: 'auto', display: 'flex', gap: '8px' }}>
                        <Tooltip title="Save intent"><Button type="text" size="small" loading={savingIntentId === intent.id} onClick={() => saveIntentMeta(intentIdx)} style={{ color: 'var(--oneforma-purple)' }} icon={<SaveOutlined />} /></Tooltip>
                        <Button type="text" size="small" onClick={() => previewIntent(intentIdx)} style={{ color: '#999' }}><EyeOutlined /></Button>
                        <Button type="text" size="small" onClick={() => deleteIntent(intentIdx)} style={{ color: '#999' }}><DeleteOutlined /></Button>
                      </div>
                    </div>
                    <div style={{ padding: '16px' }}>
                      {stepsHtml.length > 0 ? stepsHtml : (<p style={{ textAlign: 'center', color: '#999', padding: '16px 0' }}>No steps yet.</p>)}
                      <Button type="text" size="small" onClick={() => openAddStepsModal(intentIdx)} style={{ width: '100%', marginTop: '8px', border: '2px dashed #d9d9d9', borderRadius: '6px', padding: '8px', textAlign: 'center', color: '#999' }}><PlusOutlined /> Add steps</Button>
                    </div>
                  </div>
                );
              }
            } else {
              const step = allStepsList[stepIdx];
              elements.push(
                <div key={`ungrouped-${stepIdx}`} style={{ display: 'flex', alignItems: 'center', gap: '8px', padding: '12px 16px', backgroundColor: '#fff7e6', border: '1px solid #ffe58f', borderRadius: '8px' }}>
                  <span style={{ backgroundColor: '#faad14', color: '#fff', padding: '2px 8px', borderRadius: '12px', fontSize: '12px' }}>Step</span>
                  <MenuOutlined style={{ color: '#d9d9d9' }} />
                  <span style={{ width: '24px', color: '#666' }}>{stepIdx + 1}</span>
                  <span style={{ flex: 1 }}>{step?.action || `Step ${stepIdx + 1}`}</span>
                </div>
              );
            }
          }
          intents.forEach((intent, idx) => {
            if (intent.id && intent.steps.length === 0 && !renderedIntents.has(idx)) {
              renderedIntents.add(idx);
              const roleValues = accountList.map((account: any) => account.RoleId || '').filter(Boolean);
              const uniqueRoles = [...new Set(roleValues)];
              const roleOpts = uniqueRoles.map(role => ({ label: role, value: role }));
              elements.push(
                <div key={`empty-intent-${idx}`} style={{ border: '1px solid #e8e8e8', borderRadius: '8px', overflow: 'hidden' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '12px', padding: '12px 16px', backgroundColor: '#fafafa', borderBottom: '1px solid #e8e8e8' }}>
                    <span style={{ backgroundColor: '#1890ff', color: '#fff', padding: '2px 8px', borderRadius: '12px', fontSize: '12px' }}>Intent</span>
                    <Input value={intent.name || ''} onChange={(e) => updateIntentName(idx, e.target.value)} placeholder="Intent name" style={{ width: '300px' }} />
                    <Select value={intent.role || ''} onChange={(value) => { setIntents(prev => { const newIntents = [...prev]; newIntents[idx].role = value; return newIntents; }); }} style={{ width: '200px' }} placeholder="Select Role" options={roleOpts} />
                    <div style={{ marginLeft: 'auto', display: 'flex', gap: '8px' }}>
                      <Tooltip title="Save intent"><Button type="text" size="small" loading={savingIntentId === intent.id} onClick={() => saveIntentMeta(idx)} style={{ color: '#1890ff' }} icon={<SaveOutlined />} /></Tooltip>
                      <Button type="text" size="small" onClick={() => previewIntent(idx)} style={{ color: '#999' }}><EyeOutlined /></Button>
                      <Button type="text" size="small" onClick={() => deleteIntent(idx)} style={{ color: '#999' }}><DeleteOutlined /></Button>
                    </div>
                  </div>
                  <div style={{ padding: '16px' }}>
                    <p style={{ textAlign: 'center', color: '#999', padding: '16px 0' }}>No steps yet.</p>
                    <Button type="text" size="small" onClick={() => openAddStepsModal(idx)} style={{ width: '100%', marginTop: '8px', border: '2px dashed #d9d9d9', borderRadius: '6px', padding: '8px', textAlign: 'center', color: '#999' }}><PlusOutlined /> Add steps</Button>
                  </div>
                </div>
              );
            }
          });
          if (elements.length === 0) {
            elements.push(<div key="no-intents" style={{ textAlign: 'center', padding: '40px', color: '#999' }}>No intents yet. Switch to Detailed Steps view to select and group steps.</div>);
          }
          return elements;
        })()}
      </div>
    </div>
  );
};

export default IntentView;
