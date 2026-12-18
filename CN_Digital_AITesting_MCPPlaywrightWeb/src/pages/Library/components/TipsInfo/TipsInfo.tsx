import React from 'react';
import { Alert } from 'antd';
import { WarningOutlined } from '@ant-design/icons';
import styles from './TipsInfo.module.less';

interface TipsInfoProps {
  message?: string;
  className?: string;
  style?: React.CSSProperties;
  selectedVersion?: string;
}

const TipsInfo: React.FC<TipsInfoProps> = ({
  message,
  className,
  style,
  selectedVersion = 'all'
}) => {
  // 根据selectedVersion生成默认消息
  const defaultMessage = selectedVersion === 'all' 
    ? "The following test cases are those changed due to the import of breaking changes."
    : `The following test cases are those changed due to the import of ${selectedVersion} breaking changes.`;
  
  const displayMessage = message || defaultMessage;
  return (
    <div className={`${className} ${styles.tipsInfo}`} style={{
      ...style,
      marginTop: '20px',
      marginBottom: 0,
      color:'#000000'
    }}>
      <Alert
        message={
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px'}}>
            <WarningOutlined style={{ color: '#F7CD5A', fontSize: '16px' }} />
            <span style={{ fontSize: '14px' }}>
              <strong style={{ color: '#F29202' }}>Tips</strong> {displayMessage}
            </span>
          </div>
        }
        type="info"
        showIcon={false}
        className={styles.alertContainer}
        style={{
          backgroundColor: '#FFF0DA',
          border: 'none',
          borderRadius: '8px',
          padding: '8px 12px',
          margin: 0
        }}
      />
    </div>
  );
};

export default TipsInfo;