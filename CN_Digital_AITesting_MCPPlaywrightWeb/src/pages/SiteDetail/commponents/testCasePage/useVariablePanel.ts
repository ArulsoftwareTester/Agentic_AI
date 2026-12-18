import { useState, useCallback } from 'react';

interface UseVariablePanelParams {
  currentSuiteId: string | undefined;
}

export function useVariablePanel({ currentSuiteId }: UseVariablePanelParams) {
  const [isGlobalVariableModalVisible, setIsGlobalVariableModalVisible] = useState(false);

  const openGlobalVariableModal = useCallback(() => {
    setIsGlobalVariableModalVisible(true);
  }, []);

  const closeGlobalVariableModal = useCallback(() => {
    setIsGlobalVariableModalVisible(false);
  }, []);

  return {
    isGlobalVariableModalVisible,
    openGlobalVariableModal,
    closeGlobalVariableModal,
    currentSuiteId: currentSuiteId || '',
  };
}
