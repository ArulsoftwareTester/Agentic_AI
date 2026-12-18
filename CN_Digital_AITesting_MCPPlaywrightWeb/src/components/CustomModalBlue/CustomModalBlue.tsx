import React from 'react';
import { Modal, Button } from 'antd';
import styles from './CustomModalBlue.module.less';
import { CommonButton } from '@/components/CommonButton/CommonButton';
// 定义组件属性类型
interface DeleteConfirmModalProps {
  visible: boolean;
  title: string;
  content: string;
  onConfirm: () => void;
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
  return (
    <Modal
      width="340px"
      open={visible}
      onOk={onConfirm}
      onCancel={onCancel}
      confirmLoading={confirmLoading}
      footer={null}
      className={styles.customModal}
      closeIcon={null}
    >
      <div className={styles.icon}></div>
      <div className={styles.title}>{title}</div>
      <div className={styles.content}>{content}</div>
      <div className={styles.btns}>
          <CommonButton className={styles.confirmBtn} onClick={onConfirm} loading={confirmLoading}>Confirm</CommonButton>
          <Button className={styles.cancelBtn} onClick={onCancel}>Cancel</Button>
      </div>
    </Modal>
  );
};

export default DeleteConfirmModal;