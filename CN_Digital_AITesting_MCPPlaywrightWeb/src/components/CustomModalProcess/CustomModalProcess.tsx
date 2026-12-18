import React from 'react';
import { Modal } from 'antd';
import styles from './CustomModalProcess.module.less';
// 定义组件属性类型
interface DeleteConfirmModalProps {
  visible: boolean;
  title: string;
  content: string;
  buttonText: string;
  onConfirm: () => void;
  confirmLoading?: boolean;
}

const DeleteConfirmModal: React.FC<DeleteConfirmModalProps> = ({
  visible,
  title,
  content,
  buttonText,
  onConfirm,
  confirmLoading = false,
}) => {
  return (
    <Modal
      width="340px"
      open={visible}
      onOk={onConfirm}
      confirmLoading={confirmLoading}
      footer={null}
      className={styles.customModal}
      closeIcon={null}
    >
      <div className={styles.icon}></div>
      <div className={styles.title}>{title}</div>
      <div className={styles.content}>{content}</div>
      <div className={styles.btns}>
          <div className={styles.btn} onClick={onConfirm} >{buttonText}</div>
          {/* <div className={styles.btn} onClick={onCancel}>Cancel</div> */}
      </div>
    </Modal>
  );
};

export default DeleteConfirmModal;