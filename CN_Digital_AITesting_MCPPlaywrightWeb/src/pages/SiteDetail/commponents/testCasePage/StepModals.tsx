import React from 'react';
import { Button, Input, Modal, Form, Select } from 'antd';
import { PRIMARY_CTA_GRADIENT_CLASS, modalFooterPairedButtonStyle, primaryCtaButtonStyle } from '@/constants';
import closeIcon from '@/assets/icon/close.png';
import AddIntentModal from '../AddIntentModal/AddIntentModal';
import type { IntentType } from './useStepEditor';

const { TextArea } = Input;

const roleOptions = [
  { value: 'admin', label: 'Admin' },
  { value: 'user', label: 'User' },
  { value: 'guest', label: 'Guest' },
  { value: 'manager', label: 'Manager' }
];

interface StepModalsProps {
  isAddStepModalVisible: boolean;
  handleAddStepModalClose: () => void;
  stepValidationError: string;
  newStepAction: string;
  setNewStepAction: (v: string) => void;
  setStepValidationError: (v: string) => void;
  newStepExpectation: string;
  setNewStepExpectation: (v: string) => void;
  handleAddStepConfirm: () => void;
  selectedStepsArray: number[];
  isGroupModalVisible: boolean;
  handleCreateIntent: () => void;
  setIsGroupModalVisible: (v: boolean) => void;
  intentName: string;
  setIntentName: (v: string) => void;
  selectedRole: string;
  setSelectedRole: (v: string) => void;
  getAllSteps: () => any[];
  isViewModalVisible: boolean;
  setIsViewModalVisible: (v: boolean) => void;
  groupInfo: any;
  intents: IntentType[];
  isAddStepsModalVisible: boolean;
  setIsAddStepsModalVisible: (v: boolean) => void;
  handleAddSteps: () => void;
  stepsToAdd: Set<number>;
  isStepAlreadyAdded: (stepIdx: number) => boolean;
  handleStepSelect: (stepIdx: number) => void;
  isAddIntentModalVisible: boolean;
  setIsAddIntentModalVisible: (v: boolean) => void;
  handleConfirmAddIntent: (intent: any, afterStep: number) => void;
  selectTestCases: any[];
  maximizeStepModal: { itemIndex: number; stepIndex: number; field: 'action' | 'expectation' } | null;
  maximizeStepValue: string;
  setMaximizeStepModal: (v: { itemIndex: number; stepIndex: number; field: 'action' | 'expectation' } | null) => void;
  setMaximizeStepValue: (v: string) => void;
  setSelectTestCases: React.Dispatch<React.SetStateAction<any[]>>;
}

export const StepModals: React.FC<StepModalsProps> = ({
  isAddStepModalVisible, handleAddStepModalClose,
  stepValidationError, newStepAction, setNewStepAction,
  setStepValidationError, newStepExpectation, setNewStepExpectation,
  handleAddStepConfirm,
  selectedStepsArray, isGroupModalVisible, handleCreateIntent,
  setIsGroupModalVisible, intentName, setIntentName,
  selectedRole, setSelectedRole, getAllSteps,
  isViewModalVisible, setIsViewModalVisible, groupInfo, intents,
  isAddStepsModalVisible, setIsAddStepsModalVisible, handleAddSteps,
  stepsToAdd, isStepAlreadyAdded, handleStepSelect,
  isAddIntentModalVisible, setIsAddIntentModalVisible,
  handleConfirmAddIntent, selectTestCases,
  maximizeStepModal, maximizeStepValue, setMaximizeStepModal,
  setMaximizeStepValue, setSelectTestCases,
}) => {
  return (
    <>
      {isAddStepModalVisible && (
        <>
          <div className='addStepModalOverlay' onClick={handleAddStepModalClose}></div>
          <div className='addStepModalDrawer'>
            <div className='addStepModalTitle'>Add Step<img src={closeIcon} alt="close" className='addStepModalClose' onClick={handleAddStepModalClose} /></div>
            <div className="addStepModalBody">
              {stepValidationError && (<div style={{ color: '#ff4d4f', backgroundColor: '#fff2f0', border: '1px solid #ffccc7', borderRadius: '6px', padding: '8px 12px', marginBottom: '16px', fontSize: '14px' }}>{stepValidationError}</div>)}
              <div className="addStepFormItem">
                <label className="addStepLabel"><span style={{ color: 'red', marginRight: '4px' }}>*</span>Action:</label>
                <TextArea className="addStepInput" placeholder="Test Step" value={newStepAction}
                  onChange={(e) => { setNewStepAction(e.target.value); if (stepValidationError) setStepValidationError(''); }} rows={3} />
              </div>
              <div className="addStepFormItem">
                <label className="addStepLabel">Expectation:</label>
                <TextArea className="addStepInput" placeholder="Expectation" value={newStepExpectation} onChange={(e) => setNewStepExpectation(e.target.value)} rows={3} />
              </div>
            </div>
            <div className="addStepModalFooter">
              <Button className="addStepCancel" style={modalFooterPairedButtonStyle} onClick={handleAddStepModalClose}>Cancel</Button>
              <Button type="primary" className={`addStepConfirm ${PRIMARY_CTA_GRADIENT_CLASS}`} style={{ ...primaryCtaButtonStyle, ...modalFooterPairedButtonStyle }} onClick={handleAddStepConfirm}>Confirm</Button>
            </div>
          </div>
        </>
      )}

      <Modal title={selectedStepsArray.length > 0 ? 'Create New Intent' : 'Add New Intent'} open={isGroupModalVisible}
        onOk={handleCreateIntent} onCancel={() => setIsGroupModalVisible(false)} okText="Save" cancelText="Cancel"
        cancelButtonProps={{ style: modalFooterPairedButtonStyle }}
        okButtonProps={{ type: 'primary', className: PRIMARY_CTA_GRADIENT_CLASS, style: { ...primaryCtaButtonStyle, ...modalFooterPairedButtonStyle } }}>
        <Form layout="vertical">
          <Form.Item label="Intent Name" rules={[{ required: true, message: 'Please enter intent name' }]}>
            <Input value={intentName} onChange={(e) => setIntentName(e.target.value)} placeholder="e.g., project.create_project" />
          </Form.Item>
          <Form.Item label="Role" rules={[{ required: true, message: 'Please select a role' }]}>
            <Select value={selectedRole} onChange={(value) => setSelectedRole(value)} placeholder="Please select a role" options={roleOptions} />
          </Form.Item>
          {selectedStepsArray.length > 0 && (
            <Form.Item label="Selected Steps">
              <div style={{ maxHeight: '200px', overflowY: 'auto' }}>
                {selectedStepsArray.map((idx) => {
                  try { const allStepsList = getAllSteps(); return <div key={idx}>{idx + 1}. {allStepsList[idx]?.action || ''}</div>; }
                  catch (e) { return <div key={idx}>{idx + 1}. Step</div>; }
                })}
              </div>
            </Form.Item>
          )}
        </Form>
      </Modal>

      <Modal title="Group Case Details" open={isViewModalVisible} onCancel={() => setIsViewModalVisible(false)}
        footer={[<Button key="close" onClick={() => setIsViewModalVisible(false)}>Close</Button>]}>
        {groupInfo && (
          <div>
            <div style={{ marginBottom: '16px' }}><h4 style={{ fontWeight: 600 }}>Group: {groupInfo.name}</h4></div>
            <div style={{ marginBottom: '16px' }}>
              <h4 style={{ fontWeight: 600 }}>Intents:</h4>
              <div style={{ marginTop: '8px', display: 'flex', flexDirection: 'column', gap: '8px' }}>
                {groupInfo.intents.map((i: any, idx: number) => (
                  <div key={idx} style={{ padding: '8px', border: '1px solid #e8e8e8', borderRadius: '4px' }}>
                    <div style={{ fontWeight: 500 }}>{i.name}</div>
                    <div style={{ fontSize: '12px', color: '#666' }}>{i.steps.length} steps, role: {i.role}</div>
                  </div>
                ))}
              </div>
            </div>
            <div>
              <h4 style={{ fontWeight: 600 }}>Data flow:</h4>
              <div style={{ marginTop: '8px', fontSize: '14px' }}>
                {intents.map((_, i: number) => 'Case' + (i + 1) + '.' + (intents[i]?.role || 'none')).join(' → ')}
              </div>
            </div>
          </div>
        )}
      </Modal>

      <Modal title="Add Steps" open={isAddStepsModalVisible} onCancel={() => setIsAddStepsModalVisible(false)}
        onOk={handleAddSteps} okText="Add" cancelText="Cancel"
        cancelButtonProps={{ style: modalFooterPairedButtonStyle }}
        okButtonProps={{ type: 'primary', className: PRIMARY_CTA_GRADIENT_CLASS, style: { ...primaryCtaButtonStyle, ...modalFooterPairedButtonStyle } }}>
        <div style={{ maxHeight: '320px', overflowY: 'auto' }}>
          {(() => {
            try {
              const allStepsList = getAllSteps();
              return allStepsList.map((step: any, idx: number) => {
                const isSelected = stepsToAdd.has(idx);
                const isAdded = isStepAlreadyAdded(idx);
                return (
                  <div key={idx} style={{ display: 'flex', alignItems: 'center', gap: '8px', padding: '8px', backgroundColor: isSelected ? '#e6f7ff' : 'transparent', opacity: isAdded ? 0.5 : 1, cursor: isAdded ? 'not-allowed' : 'pointer' }}
                    onClick={() => !isAdded && handleStepSelect(idx)}>
                    <input type="checkbox" checked={isSelected} onChange={() => !isAdded && handleStepSelect(idx)} disabled={isAdded} />
                    <span style={{ width: '24px', height: '24px', backgroundColor: '#f0f0f0', color: '#666', borderRadius: '50%', display: 'flex', alignItems: 'center', justifyContent: 'center', fontWeight: 500 }}>{idx + 1}</span>
                    <span style={{ flex: 1, fontSize: '14px' }}>{step?.action || ''}</span>
                    {isAdded && <span style={{ color: '#52c41a', fontSize: '12px' }}>Added</span>}
                  </div>
                );
              });
            } catch (error) { console.error('Error rendering add steps modal:', error); return <div>Error loading steps</div>; }
          })()}
        </div>
      </Modal>

      <AddIntentModal visible={isAddIntentModalVisible} onCancel={() => setIsAddIntentModalVisible(false)}
        onConfirm={handleConfirmAddIntent}
        totalSteps={selectTestCases.reduce((acc, cur) => acc + (cur.TestStepComplete?.length || 0), 0)}
      />

      <Modal title={maximizeStepModal ? `Edit ${maximizeStepModal.field === 'action' ? 'Action' : 'Expectation'}` : ''}
        open={maximizeStepModal !== null}
        onCancel={() => { setMaximizeStepModal(null); setMaximizeStepValue(''); }}
        onOk={() => {
          if (maximizeStepModal) {
            const tc = selectTestCases[maximizeStepModal.itemIndex];
            const steps = [...(tc.TestStepComplete || [])];
            const step = steps[maximizeStepModal.stepIndex];
            const updatedStep = { ...step, [maximizeStepModal.field]: maximizeStepValue };
            if (maximizeStepModal.field === 'action' || maximizeStepModal.field === 'expectation') {
              const braceRegex = /\{([^{}]+)\}/g;
              const matches = [...maximizeStepValue.matchAll(braceRegex)];
              const braceContents = matches.map((m: RegExpMatchArray) => m[1]);
              const parameter = updatedStep.parameter || step.parameter;
              if (parameter) {
                const matchedBrace = braceContents.find((c: string) => c === parameter || c.includes(parameter));
                if (matchedBrace) {
                  updatedStep.originalValue = `{${matchedBrace}}`;
                }
              } else if (braceContents.length > 0) {
                updatedStep.originalValue = `{${braceContents[0]}}`;
              }
            }
            steps[maximizeStepModal.stepIndex] = updatedStep;
            const updatedCases = [...selectTestCases];
            updatedCases[maximizeStepModal.itemIndex] = { ...tc, TestStepComplete: steps };
            setSelectTestCases(updatedCases);
          }
          setMaximizeStepModal(null); setMaximizeStepValue('');
        }}
        okText="Save" width="90vw" style={{ top: 20 }} styles={{ body: {  padding: '16px' } }}>
        {maximizeStepModal && (<TextArea value={maximizeStepValue} onChange={(e) => setMaximizeStepValue(e.target.value)} autoSize={{ minRows: 8, maxRows: 30 }} style={{ fontSize: '14px' }} />)}
      </Modal>
    </>
  );
};

export default StepModals;
