import React, { useState, useEffect, useMemo } from 'react';
import { Drawer, Typography, Table, Button, Tag, Spin, Alert } from 'antd';
import { GlobalOutlined } from '@ant-design/icons';
import { useNavigate } from 'react-router-dom';
import { getGlobalVariables } from '../../../api/suiteExecution';
import { buildCaseDetailUrl, getProjectIdFromUrlOrStorage } from '@/utils/routeContext';
import './GlobalVariableDrawer.less';

const { Paragraph } = Typography;

interface Variable {
  key: string;
  variable: string;
  source: number;
  testCaseId?: string | number;
  testCaseName?: string;
  originalValue: string;
  resolvedValue?: string;
}

interface GlobalVariableModalProps {
  visible: boolean;
  onClose: () => void;
  suiteId: string;
  environmentId?: string;
}

const GlobalVariableModal: React.FC<GlobalVariableModalProps> = ({ visible, onClose, suiteId, environmentId }) => {
  const navigate = useNavigate();
  const [variables, setVariables] = useState<Variable[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (visible && suiteId) {
      fetchGlobalVariables();
    }
    if (!visible) {
      setError(null);
    }
  }, [visible, suiteId]);

  const fetchGlobalVariables = async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await getGlobalVariables(suiteId);
      const formattedVariables = data.map((item: any, index: number) => ({
        key: (index + 1).toString(),
        variable: item.UserVarName,
        source: item.Source,
        testCaseId: item.TestCaseId,
        testCaseName: item.TestCaseName || '',
        originalValue: item.OriginalValue || '',
        resolvedValue: item.ResolvedValue || '',
      }));
      setVariables(formattedVariables);
    } catch (err) {
      setError('Failed to fetch global variables');
      console.error('Error fetching global variables:', err);
    } finally {
      setLoading(false);
    }
  };

  const columns = useMemo(() => [
    {
      title: 'Variable',
      dataIndex: 'variable',
      key: 'variable',
      width: 130,
      render: (text: string) => (
        <span style={{ fontWeight: 500 }}>{text}</span>
      )
    },
    {
      title: 'Source',
      dataIndex: 'source',
      key: 'source',
      width: 120,
      render: (source: number) => {
        if (source === 1) {
          return <Tag color="green">from test case</Tag>;
        } else if (source === 2) {
          return <Tag color="yellow">temporary variable</Tag>;
        } else {
          return <Tag>{source}</Tag>;
        }
      }
    },
    {
      title: 'Test Case Name',
      dataIndex: 'testCaseName',
      key: 'testCaseName',
      width: 180,
      render: (text: string, record: Variable) => {
        if (!text || !record.testCaseId) {
          return <span style={{ color: '#595959' }}>{text || '\u2014'}</span>;
        }

        const url = buildCaseDetailUrl({
          caseId: record.testCaseId,
          projectId: getProjectIdFromUrlOrStorage(window.location.search),
          suiteId,
          environmentId,
        });

        return (
          <a
            href={url}
            onClick={(e) => {
              if (!e.ctrlKey && !e.metaKey) {
                e.preventDefault();
                navigate(url);
              }
            }}
            style={{ color: 'var(--oneforma-purple)', textDecoration: 'underline', cursor: 'pointer' }}
          >
            {text}
          </a>
        );
      }
    },
    {
      title: 'Original Value',
      dataIndex: 'originalValue',
      key: 'originalValue',
      width: 140,
      render: (text: string) => (
        <span style={{ color: '#8c8c8c' }}>{text || '\u2014'}</span>
      )
    },
    {
      title: 'Resolved Value',
      dataIndex: 'resolvedValue',
      key: 'resolvedValue',
      width: 160,
      render: (text: string) => (
        <span style={{ color: '#595959' }}>{text || '\u2014'}</span>
      )
    }
  ], [navigate, suiteId]);

  return (
    <Drawer
      title={<div className="gv-drawer-title"><GlobalOutlined /> Global Variable</div>}
      placement="right"
      width={800}
      open={visible}
      onClose={onClose}
      footer={
        <div className="gv-drawer-footer">
          <Button onClick={onClose}>Close</Button>
        </div>
      }
    >
      {error && (
        <Alert
          message={error}
          type="error"
          showIcon
          closable
          onClose={() => setError(null)}
          action={<Button size="small" onClick={fetchGlobalVariables}>Retry</Button>}
          style={{ marginBottom: 12 }}
        />
      )}

      {loading ? (
        <div className="gv-drawer-loading">
          <Spin size="large" />
        </div>
      ) : (
        <>
          <Paragraph className="gv-drawer-hint">
            Variables are read-only. Values are resolved during preprocessing at Run time.
          </Paragraph>

          <Table
            columns={columns}
            dataSource={variables}
            pagination={false}
            bordered
            size="small"
            className="gv-drawer-table"
          />
        </>
      )}
    </Drawer>
  );
};

export default GlobalVariableModal;
