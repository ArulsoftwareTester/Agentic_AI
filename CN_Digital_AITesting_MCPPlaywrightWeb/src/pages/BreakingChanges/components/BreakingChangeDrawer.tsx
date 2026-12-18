import React from 'react';
import { Drawer } from 'antd';
import { CloseOutlined } from '@ant-design/icons';
import styles from './BreakingChangeDrawer.module.less';

interface ChangeItem {
    type: 'change';
    changeId: string;
    module: string;
    changeTitle: string;
    changeDescription: string;
}

interface NewFeatureItem {
    type: 'newFeature';
    newFeatureName: string;
    newFeatureDescription: string;
}

type BreakingChangeItem = ChangeItem | NewFeatureItem;

interface BreakingChangeDrawerProps {
    open: boolean;
    onClose: () => void;
    data: BreakingChangeItem | null;
}

const BreakingChangeDrawer: React.FC<BreakingChangeDrawerProps> = ({
    open,
    onClose,
    data
}) => {
    if (!data) return null;

    const renderChangeContent = (item: ChangeItem) => (
        <div className={styles.drawerContent}>
            <div className={styles.header}>
                <h2 className={styles.title}>Breaking Change</h2>
                <CloseOutlined className={styles.closeIcon} onClick={onClose} />
            </div>
            
            <div className={styles.content}>
                <div className={styles.field}>
                    <div className={styles.label}>Change ID</div>
                    <div className={styles.value}>{item.changeId}</div>
                </div>
                
                <div className={styles.field}>
                    <div className={styles.label}>Module</div>
                    <div className={styles.value}>{item.module}</div>
                </div>
                
                <div className={styles.field}>
                    <div className={styles.label}>Change Title</div>
                    <div className={styles.value}>{item.changeTitle}</div>
                </div>
                
                <div className={styles.field}>
                    <div className={styles.label}>Change Description</div>
                    <div className={styles.value}>{item.changeDescription}</div>
                </div>
            </div>
        </div>
    );

    const renderNewFeatureContent = (item: NewFeatureItem) => (
        <div className={styles.drawerContent}>
            <div className={styles.header}>
                <h2 className={styles.title}>New Feature</h2>
                <CloseOutlined className={styles.closeIcon} onClick={onClose} />
            </div>
            
            <div className={styles.content}>
                <div className={styles.field}>
                    <div className={styles.label}>New Feature Name</div>
                    <div className={styles.value}>{item.newFeatureName}</div>
                </div>
                
                <div className={styles.field}>
                    <div className={styles.label}>New Feature Description</div>
                    <div className={styles.value}>{item.newFeatureDescription}</div>
                </div>
            </div>
        </div>
    );

    return (
        <Drawer
            title={null}
            placement="right"
            onClose={onClose}
            open={open}
            width={400}
            closable={false}
            className={styles.breakingChangeDrawer}
        >
            {data.type === 'change' 
                ? renderChangeContent(data) 
                : renderNewFeatureContent(data)
            }
        </Drawer>
    );
};

export default BreakingChangeDrawer;