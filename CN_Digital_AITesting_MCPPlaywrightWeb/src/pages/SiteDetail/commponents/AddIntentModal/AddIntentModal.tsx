import React, { useState, useEffect } from 'react';
import { Modal, Input, Radio, Button, Spin } from 'antd';
import { GetIntentWithMappings } from '@/api/projectApi';
import { PRIMARY_CTA_GRADIENT_CLASS, modalFooterPairedButtonStyle, primaryCtaButtonStyle } from '@/constants';
import './AddIntentModal.less';

interface Step {
  action: string;
  expectation: string;
}

interface Intent {
  id: string;
  name: string;
  steps: Step[];
}

interface IProps {
  visible: boolean;
  onCancel: () => void;
  onConfirm: (intent: Intent, afterStep: number) => void;
  totalSteps: number;
}

const AddIntentModal: React.FC<IProps> = ({ visible, onCancel, onConfirm, totalSteps }) => {
  const [intents, setIntents] = useState<Intent[]>([]);
  const [loading, setLoading] = useState(false);
  const [selectedId, setSelectedId] = useState<string>('');
  const [afterStep, setAfterStep] = useState<number>(totalSteps);
  const [searchQuery, setSearchQuery] = useState('');

  // 每次弹窗打开时拉取数据
  useEffect(() => {
    if (!visible) return;
    setSearchQuery('');
    setAfterStep(totalSteps);
    setLoading(true);
    GetIntentWithMappings()
      .then((res) => {
        const rawList: any[] = res.data?.Data?.Intents ?? [];
        const mapped: Intent[] = rawList.map((item: any) => ({
          id: item.Intent.Id,
          name: item.Intent.IntentName,
          steps: (item.Mappings ?? [])
            .slice()
            .sort((a: any, b: any) => a.SortOrder - b.SortOrder)
            .map((m: any) => ({ action: m.TestStep, expectation: '' })),
        }));
        setIntents(mapped);
        // 默认选中第一条
        if (mapped.length > 0) {
          setSelectedId(mapped[0].id);
        } else {
          setSelectedId('');
        }
      })
      .catch(() => {
        setIntents([]);
        setSelectedId('');
      })
      .finally(() => setLoading(false));
  }, [visible, totalSteps]);

  const selectedIntent = intents.find((i) => i.id === selectedId);

  const handleConfirm = () => {
    if (selectedIntent) {
      onConfirm(selectedIntent, afterStep);
    }
  };

  const filteredIntents = intents.filter((i) =>
    i.name.toLowerCase().includes(searchQuery.toLowerCase())
  );

  return (
    <Modal
      title="Add Intent"
      open={visible}
      onCancel={onCancel}
      width={900}
      footer={null}
      className="add-intent-modal"
      destroyOnHidden
    >
      <div className="modal-content">
        <div className="tagKnowledgeSearch">
          <Input
            prefix={<i className="anticon anticon-search" />}
            placeholder="Search intent"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
          />
        </div>
        <Spin spinning={loading}>
          <div className="tagKnowledgeBody">
            <div className="tagKnowledgeLeft">
              <Radio.Group
                value={selectedId}
                onChange={(e) => setSelectedId(e.target.value)}
                className="intent-radio-group"
              >
                {filteredIntents.map((item) => (
                  <Radio key={item.id} value={item.id} className="intent-radio-item">
                    {item.name}
                  </Radio>
                ))}
                {!loading && filteredIntents.length === 0 && (
                  <div className="no-steps">No intents found.</div>
                )}
              </Radio.Group>
            </div>
            <div className="tagKnowledgeRight">
              <div className="testSteps">Test Steps:</div>
              <div className="testStepsContent">
                {selectedIntent?.steps && selectedIntent.steps.length > 0 ? (
                  selectedIntent.steps.map((item, index) => (
                    <div key={index} className="stepItem">
                      <div className="stepNo">{index + 1}.</div>
                      <div className="action">{item.action}</div>
                    </div>
                  ))
                ) : (
                  <div className="no-steps">No steps for this intent.</div>
                )}
              </div>
            </div>
          </div>
        </Spin>
        <div className="modal-footer">
          <Button onClick={onCancel} style={modalFooterPairedButtonStyle}>
            Cancel
          </Button>
          <div className="confirm-section">
            <Button
              type="primary"
              onClick={handleConfirm}
              className={`confirm-btn ${PRIMARY_CTA_GRADIENT_CLASS}`}
              style={{ ...primaryCtaButtonStyle, ...modalFooterPairedButtonStyle }}
            >
              Confirm
            </Button>
            <span className="after-step-label">Add intent after step:</span>
            <Input
              type="number"
              value={afterStep}
              onChange={(e) => setAfterStep(parseInt(e.target.value, 10) || 0)}
              className="after-step-input"
            />
          </div>
        </div>
      </div>
    </Modal>
  );
};

export default AddIntentModal;

