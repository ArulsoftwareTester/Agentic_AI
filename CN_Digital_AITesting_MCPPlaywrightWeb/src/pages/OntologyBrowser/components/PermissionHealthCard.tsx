/**
 * PermissionHealthCard — Overview-tab health summary for the write-permission
 * matrix (permission-matrix Phase P0).
 *
 * Four-state count badges (probed_readonly_403 / probed_write_noop /
 * probed_writable / unknown, plus drift_suspected when present) + matrix
 * version + last probe time (max evidence timestamp across pages).
 * Renders NOTHING when the payload carries no write_permissions section
 * (projects without a mounted matrix degrade silently).
 */
import React from 'react';
import { Card, Col, Row, Space, Statistic, Tag, Typography } from 'antd';
import {
  CheckCircleOutlined,
  LockOutlined,
  QuestionCircleOutlined,
  SafetyOutlined,
  StopOutlined,
} from '@ant-design/icons';
import type { WritePermissions } from '@/api/ontology';
import { computePermissionHealth } from './permissionUtils';

const { Text } = Typography;

const PermissionHealthCard: React.FC<{ writePermissions?: WritePermissions | null }> = ({
  writePermissions,
}) => {
  if (!writePermissions) return null;
  const health = computePermissionHealth(writePermissions);
  const accountCount = writePermissions.accounts
    ? Object.keys(writePermissions.accounts).length
    : 0;

  return (
    <Card
      size="small"
      title={
        <Space>
          <SafetyOutlined />
          <span>Write Permission Health</span>
        </Space>
      }
      style={{ marginBottom: 16 }}
      extra={
        health.version ? <Tag color="blue">matrix {health.version}</Tag> : undefined
      }
    >
      <Row gutter={16}>
        <Col span={6}>
          <Statistic
            title="403 Read-only"
            value={health.counts.readonly403}
            prefix={<LockOutlined style={{ color: '#cf1322' }} />}
            valueStyle={{ color: '#cf1322' }}
          />
        </Col>
        <Col span={6}>
          <Statistic
            title="Write-noop"
            value={health.counts.writeNoop}
            prefix={<StopOutlined style={{ color: '#fa8c16' }} />}
            valueStyle={{ color: '#fa8c16' }}
          />
        </Col>
        <Col span={6}>
          <Statistic
            title="Writable"
            value={health.counts.writable}
            prefix={<CheckCircleOutlined style={{ color: '#52c41a' }} />}
            valueStyle={{ color: '#52c41a' }}
          />
        </Col>
        <Col span={6}>
          <Statistic
            title="Unknown"
            value={health.counts.unknown}
            prefix={<QuestionCircleOutlined style={{ color: '#8c8c8c' }} />}
          />
        </Col>
      </Row>

      {health.counts.driftSuspected > 0 && (
        <Tag color="gold" style={{ marginTop: 12 }}>
          ⚡ Drift suspected: {health.counts.driftSuspected}
        </Tag>
      )}

      <Space wrap size={[16, 4]} style={{ marginTop: 12 }}>
        <Text type="secondary" style={{ fontSize: 12 }}>
          Pages: <Text strong>{health.counts.total}</Text>
        </Text>
        <Text type="secondary" style={{ fontSize: 12 }}>
          Last probe:{' '}
          <Text code style={{ fontSize: 11 }}>
            {health.lastProbeAt || '—'}
          </Text>
        </Text>
        {health.generatedAt && (
          <Text type="secondary" style={{ fontSize: 12 }}>
            Generated:{' '}
            <Text code style={{ fontSize: 11 }}>
              {health.generatedAt}
            </Text>
          </Text>
        )}
        {accountCount > 0 && (
          <Text type="secondary" style={{ fontSize: 12 }}>
            Accounts: <Text strong>{accountCount}</Text>
          </Text>
        )}
      </Space>
    </Card>
  );
};

export default PermissionHealthCard;
