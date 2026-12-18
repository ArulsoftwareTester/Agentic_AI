import React from 'react';
import { Button } from 'antd';
import { CodeOutlined } from '@ant-design/icons';
import GlobalVariableModal from '@/pages/Site/components/GlobalVariableModal';

interface VariablePanelProps {
  isGlobalVariableModalVisible: boolean;
  openGlobalVariableModal: () => void;
  closeGlobalVariableModal: () => void;
  currentSuiteId: string;
  isRunActionLocked: boolean;
}

export const VariablePanel: React.FC<VariablePanelProps> = ({
  isGlobalVariableModalVisible,
  openGlobalVariableModal,
  closeGlobalVariableModal,
  currentSuiteId,
  isRunActionLocked,
}) => {
  return (
    <>
      <Button type="link" size="small" icon={<CodeOutlined />} onClick={openGlobalVariableModal} disabled={isRunActionLocked}>
        Variable
      </Button>
      <GlobalVariableModal
        visible={isGlobalVariableModalVisible}
        onClose={closeGlobalVariableModal}
        suiteId={currentSuiteId}
      />
    </>
  );
};

export default VariablePanel;
