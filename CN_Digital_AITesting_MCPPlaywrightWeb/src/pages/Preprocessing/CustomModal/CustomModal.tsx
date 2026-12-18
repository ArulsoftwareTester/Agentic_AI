import React, { useState, useEffect } from 'react';
import { Input,Modal } from 'antd';
import styles from './CustomModal.module.less';


// 定义组件属性类型
interface DeleteConfirmModalProps {
  visible: boolean;
  title: string;
  content: string;
  onConfirm: (reason: string) => void; // 修改：增加reason参数
  onCancel: () => void;
  confirmLoading?: boolean;
}

const DeleteConfirmModal: React.FC<DeleteConfirmModalProps> = ({
  visible,
  title,
  content,
  onConfirm,
  onCancel,
  confirmLoading = false,
}) => {
  const [reason, setReason] = useState('');
  const [error, setError] = useState(false);

  // 重置状态当弹窗关闭或打开
  useEffect(() => {
    if (visible) {
      setReason('');
      setError(false);
    }
  }, [visible]);

  const handleConfirm = () => {
    if (!reason.trim()) {
      setError(true);
      return;
    }
    onConfirm(reason);
  };

  const handleCancel = () => {
    setReason('');
    setError(false);
    onCancel();
  };

  return (
    <Modal
      width="400px"
      open={visible}
      onCancel={handleCancel}
      confirmLoading={confirmLoading}
      footer={null}
      className={styles.customModal}
      closeIcon={null}
    >
      <div className={styles.icon}></div>
      <div className={styles.title}>{title}</div>
      <div className={styles.content}>{content}</div>
      
      {/* 新增Reason输入框 */}
      <div className={styles.reasonSection}>
        <div className={styles.reasonLabel}>
          Reason <span className={styles.requiredStar}>*</span>
        </div>
        <Input.TextArea
          value={reason}
          onChange={(e) => {
            setReason(e.target.value);
            if (error) setError(false);
          }}
          placeholder="Please enter the reason for revoking"
          rows={3}
          maxLength={500}
          className={`${styles.reasonInput} ${error ? styles.errorInput : ''}`}
        />
        {error && (
          <div className={styles.errorText}>Reason is required</div>
        )}
      </div>
      
      <div className={styles.btns}>
        <div 
          className={`${styles.btn} ${styles.confirmBtn}`} 
          onClick={handleConfirm}
          style={{
            opacity: !reason.trim() ? 0.5 : 1,
            cursor: !reason.trim() ? 'not-allowed' : 'pointer'
          }}
        >
          Confirm
        </div>
        <div 
          className={`${styles.btn} ${styles.cancelBtn}`} 
          onClick={handleCancel}
        >
          Cancel
        </div>
      </div>
    </Modal>
  );
};

export default DeleteConfirmModal;