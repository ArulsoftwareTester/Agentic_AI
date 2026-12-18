import React from 'react';
import CustomModal from '@/components/CustomModal/CustomModal';
import SettingsDrawer from './settingDrawer/SettingDrawer';
import StatusModal from './StatusModal/StatusModal';
import ActionModal from '../../../components/CommonActionModal/ActionModal';
import ConfirmModalCreate from '../../Library/components/ConfirmModal/ConfirmModal_create';
import ConfirmModalDU from '../../Library/components/ConfirmModal/ConfirmModal_DU';
import CreateTestCaseDrawer from '@/components/CreateTestCaseDrawer';
import { useProjectDefaultPlatform } from '@/hooks/useProjectDefaultPlatform';
import type { DrawerFormValues, StatusCase, FieldConfig } from '../types';

interface Props {
    // Delete theme modal
    deleteModalOpen: boolean;
    onDeleteCancel: () => void;
    onDeleteConfirm: () => void;

    // Settings drawer
    settingsDrawerVisible: boolean;
    onSettingsClose: () => void;
    onSettingsSave: (values: DrawerFormValues) => void;
    settingsInitialValues: DrawerFormValues;

    // Status modal
    statusModalOpen: boolean;
    statusData: StatusCase[];
    onStatusCancel: () => void;

    // Create suite modal
    createSuiteOpen: boolean;
    createSuiteFields: FieldConfig[];
    createSuiteValues: { name: string; description: string };
    onCreateSuiteOk: (values: Record<string, any>) => void;
    onCreateSuiteCancel: () => void;
    onCreateSuiteChange: (values: any) => void;

    // Batch associate modal
    batchModalVisible: boolean;
    batchFormFields: FieldConfig[];
    batchFormValues: any;
    onBatchOk: (values: any) => void;
    onBatchCancel: () => void;
    onBatchChange: (values: any) => void;

    // Confirm modals (breaking change)
    confirmModalType: 'create' | 'update' | 'delete' | null;
    selectedTestCase: any;
    breakingChangeData: any;
    onConfirmApply: (data: any[]) => void;
    onConfirmSaveDraft: (data: any[]) => void;
    onConfirmCancel: () => void;

    // Create test case drawer
    createDrawerVisible: boolean;
    onCreateDrawerClose: () => void;
    onCreateDrawerSubmit: (values: any) => void;
}

const ModalGroup: React.FC<Props> = (props) => {
    // P0-4 创建默认值继承：当前项目 App 渠道配置 → 抽屉默认平台（未配置为 undefined，抽屉回落 Web）
    const defaultPlatform = useProjectDefaultPlatform();

    const apiResponseData = props.breakingChangeData && props.selectedTestCase
        ? { BreakingChange: props.breakingChangeData, TestCaseList: [props.selectedTestCase] }
        : null;

    return (
        <>
            <CustomModal
                visible={props.deleteModalOpen}
                title="Really Delete？"
                content="The project and all test case suites will be deleted"
                onCancel={props.onDeleteCancel}
                onConfirm={props.onDeleteConfirm}
            />

            <SettingsDrawer
                visible={props.settingsDrawerVisible}
                onClose={props.onSettingsClose}
                onSave={props.onSettingsSave}
                initialValues={props.settingsInitialValues}
            />

            <StatusModal
                visible={props.statusModalOpen}
                statusData={props.statusData || []}
                onCancel={props.onStatusCancel}
            />

            <ActionModal
                title="New Test Suite"
                visible={props.createSuiteOpen}
                onOk={props.onCreateSuiteOk}
                onCancel={props.onCreateSuiteCancel}
                confirmText="Confirm"
                fields={props.createSuiteFields}
                values={props.createSuiteValues}
                onChange={props.onCreateSuiteChange}
            />

            <ActionModal
                title="Associate Suite"
                visible={props.batchModalVisible}
                onOk={props.onBatchOk}
                onCancel={props.onBatchCancel}
                confirmText="Confirm"
                fields={props.batchFormFields}
                values={props.batchFormValues}
                onChange={props.onBatchChange}
            />

            <ConfirmModalCreate
                visible={props.confirmModalType === 'create'}
                onCancel={props.onConfirmCancel}
                onConfirm={props.onConfirmApply}
                onSaveDraft={props.onConfirmSaveDraft}
                testCase={props.selectedTestCase}
                breakingChangeData={props.breakingChangeData}
                apiResponseData={apiResponseData}
            />

            <ConfirmModalDU
                visible={props.confirmModalType === 'update' || props.confirmModalType === 'delete'}
                onCancel={props.onConfirmCancel}
                onConfirm={props.onConfirmApply}
                onSaveDraft={props.onConfirmSaveDraft}
                testCase={props.selectedTestCase}
                breakingChangeData={props.breakingChangeData}
                apiResponseData={apiResponseData}
            />

            <CreateTestCaseDrawer
                visible={props.createDrawerVisible}
                onClose={props.onCreateDrawerClose}
                onSubmit={props.onCreateDrawerSubmit}
                defaultPlatform={defaultPlatform}
            />
        </>
    );
};

export default ModalGroup;
