/**
 * StepDetailsModal — the step details table modal (overlay + drawer).
 *
 * Extracted from testCasePage.tsx (Wave 4 Task 14). Shows a table of test
 * steps with their actual results, pass/fail status, and expected results.
 * Rendered when `isTableModalVisible` is true.
 *
 * The modal uses a custom overlay (not antd Modal) to match the existing
 * testCaseModalDrawer styling.
 */
import React from 'react';
import closeIcon from '@/assets/icon/close.png';

export interface StepDetailRow {
  TestSteps: string;
  ActualResult: string;
  IsSuccess: boolean;
  ExpectResult: string;
}

export interface StepDetailsModalProps {
  visible: boolean;
  tableData: StepDetailRow[];
  onClose: () => void;
}

export const StepDetailsModal: React.FC<StepDetailsModalProps> = ({ visible, tableData, onClose }) => {
  if (!visible) return null;

  return (
    <>
      <div className="testCaseModalOverlay" onClick={onClose}></div>
      <div className="testCaseModalDrawer">
        <div className="testCaseModalTitle">
          Step Details
          <img src={closeIcon} alt="close" className="testCaseModalClose" onClick={onClose} />
        </div>
        <div className="testCaseModalBody">
          <div
            className="case-header"
            style={{
              display: 'flex',
              backgroundColor: '#fafafa',
              borderBottom: '2px solid #f0f0f0',
              fontWeight: 600,
              padding: '12px 16px',
            }}
          >
            <div style={{ flex: 2, textAlign: 'left', paddingRight: '8px' }}>Test Step</div>
            <div style={{ flex: 2, textAlign: 'left', paddingRight: '8px' }}>Actual Result</div>
            <div style={{ flex: 1, textAlign: 'left' }}>Run Result</div>
            <div style={{ flex: 2, textAlign: 'left' }}>Expected Result</div>
          </div>
          <div className="testCaseModalContent" style={{ maxHeight: '60vh', overflowY: 'auto' }}>
            {tableData.length > 0 ? (
              tableData.map((step, index) => (
                <div
                  key={index}
                  className="head-list"
                  style={{
                    display: 'flex',
                    padding: '12px 16px',
                    borderBottom: '1px solid #f0f0f0',
                    alignItems: 'center',
                    backgroundColor: index % 2 === 0 ? '#ffffff' : '#fafafa',
                  }}
                >
                  <div className="headItem" style={{ flex: 2, wordBreak: 'break-word', paddingRight: '8px', textAlign: 'left' }}>
                    {step.TestSteps}
                  </div>
                  <div className="headItem" style={{ flex: 2, wordBreak: 'break-word', paddingRight: '8px', textAlign: 'left' }}>
                    {step.ActualResult}
                  </div>
                  <div className="headItem" style={{ flex: 1, textAlign: 'left' }}>
                    {step.IsSuccess ? (
                      <span className="pass btn" style={{ display: 'inline-block', padding: '4px 8px', borderRadius: '12px', background: '#4FC2B0', color: '#fff' }}>
                        Pass
                      </span>
                    ) : (
                      <span className="btn fail" style={{ display: 'inline-block', padding: '4px 8px', borderRadius: '12px', background: '#F17A22', color: '#fff' }}>
                        Fail
                      </span>
                    )}
                  </div>
                  <div className="headItem" style={{ flex: 2, wordBreak: 'break-word', textAlign: 'left' }}>
                    {step.ExpectResult === '' ? step.TestSteps : step.ExpectResult}
                  </div>
                </div>
              ))
            ) : (
              <div style={{ textAlign: 'center', padding: '40px', color: '#999' }}>No data available</div>
            )}
          </div>
        </div>
      </div>
    </>
  );
};

export default StepDetailsModal;
