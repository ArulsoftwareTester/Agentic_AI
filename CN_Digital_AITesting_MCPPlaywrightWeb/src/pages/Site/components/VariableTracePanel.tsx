import React, { useState, useEffect } from 'react';
import { Modal, Tag, Spin, Alert, Empty } from 'antd';
import { ArrowDownOutlined, WarningOutlined } from '@ant-design/icons';
import { getVariableTrace } from '../../../api/suiteExecution';
import type { VariableTraceInfo } from '../../../types/suite';

interface VariableTracePanelProps {
  visible: boolean;
  onClose: () => void;
  suiteId: string;
  variableName: string;
}

const VariableTracePanel: React.FC<VariableTracePanelProps> = ({
  visible,
  onClose,
  suiteId,
  variableName,
}) => {
  const [traceData, setTraceData] = useState<VariableTraceInfo[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (visible && suiteId) {
      fetchTraceData();
    }
  }, [visible, suiteId]);

  const fetchTraceData = async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await getVariableTrace(suiteId);
      setTraceData(data || []);
    } catch (err) {
      setError('Failed to fetch variable trace');
      console.error('Error fetching variable trace:', err);
    } finally {
      setLoading(false);
    }
  };

  const currentTrace = traceData.find((t) => t.VariableName === variableName);

  const renderProducer = (producer: VariableTraceInfo['Producer']) => {
    if (!producer) {
      return (
        <div style={{ padding: '10px 14px', background: '#fff7e6', borderRadius: 6, border: '1px solid #ffe58f', marginBottom: 8 }}>
          <WarningOutlined style={{ color: '#fa8c16', marginRight: 6 }} />
          <span style={{ color: '#fa8c16', fontWeight: 500 }}>No producer found</span>
        </div>
      );
    }
    return (
      <div style={{ padding: '10px 14px', background: '#e6f7ff', borderRadius: 6, border: '1px solid #91d5ff', marginBottom: 8 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 4 }}>
          <Tag color="blue" style={{ margin: 0 }}>Producer</Tag>
          <span style={{ fontWeight: 600, fontSize: 13 }}>{producer.TestCaseName}</span>
          <span style={{ color: '#999', fontSize: 12 }}>#{producer.TestCaseId}</span>
        </div>
        <div style={{ fontSize: 12, color: '#666', marginLeft: 2 }}>
          Step {producer.StepNo} · {producer.McpParamName}
        </div>
      </div>
    );
  };

  const renderConsumer = (consumer: VariableTraceInfo['Consumers'][0], index: number) => (
    <div key={index} style={{ padding: '10px 14px', background: '#f6ffed', borderRadius: 6, border: '1px solid #b7eb8f', marginBottom: 8 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 4 }}>
        <Tag color="green" style={{ margin: 0 }}>Consumer</Tag>
        <span style={{ fontWeight: 600, fontSize: 13 }}>{consumer.TestCaseName}</span>
        <span style={{ color: '#999', fontSize: 12 }}>#{consumer.TestCaseId}</span>
      </div>
      <div style={{ fontSize: 12, color: '#666', marginLeft: 2 }}>
        Step {consumer.StepNo} · {consumer.McpParamName}
      </div>
    </div>
  );

  const renderContent = () => {
    if (loading) {
      return (
        <div style={{ display: 'flex', justifyContent: 'center', padding: '40px' }}>
          <Spin size="large" />
        </div>
      );
    }

    if (error) {
      return (
        <div>
          <Alert message={error} type="error" showIcon />
          <div style={{ marginTop: 16, textAlign: 'center' }}>
            <a onClick={fetchTraceData}>Retry</a>
          </div>
        </div>
      );
    }

    if (!currentTrace) {
      return <Empty description={`No trace data found for variable "${variableName}"`} />;
    }

    return (
      <div>
        {renderProducer(currentTrace.Producer)}

        <div style={{ display: 'flex', justifyContent: 'center', margin: '4px 0' }}>
          <ArrowDownOutlined style={{ color: '#999', fontSize: 16 }} />
        </div>

        <div style={{ padding: '8px 14px', background: '#fffbe6', borderRadius: 6, border: '1px solid #ffe58f', marginBottom: 8, textAlign: 'center' }}>
          <Tag color="gold" style={{ margin: 0, fontSize: 13, padding: '2px 8px' }}>{currentTrace.VariableName}</Tag>
        </div>

        <div style={{ display: 'flex', justifyContent: 'center', margin: '4px 0' }}>
          <ArrowDownOutlined style={{ color: '#999', fontSize: 16 }} />
        </div>

        {currentTrace.Consumers.length > 0 ? (
          currentTrace.Consumers.map((consumer, idx) => renderConsumer(consumer, idx))
        ) : (
          <div style={{ padding: '10px 14px', background: '#fafafa', borderRadius: 6, border: '1px solid #d9d9d9', textAlign: 'center', color: '#999', fontSize: 12 }}>
            No consumers found
          </div>
        )}
      </div>
    );
  };

  return (
    <Modal
      title={`Variable Trace: ${variableName}`}
      open={visible}
      onCancel={onClose}
      footer={null}
      width={480}
      destroyOnHidden
    >
      {renderContent()}
    </Modal>
  );
};

export default VariableTracePanel;
