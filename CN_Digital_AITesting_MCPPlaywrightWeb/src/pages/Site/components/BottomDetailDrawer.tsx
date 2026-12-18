import React from 'react';
import { CloseOutlined } from '@ant-design/icons';

interface Props {
    open: boolean;
    title: string;
    content: string;
    styles: Record<string, string>;
    onClose: () => void;
}

const BottomDetailDrawer: React.FC<Props> = ({ open, title, content, styles, onClose }) => {
    if (!open) return null;
    return (
        <div className={`${styles.bottomDrawer} ${open ? 'open' : ''}`}>
            <div className={styles.bottomDrawerHeader}>
                <h3>{title}</h3>
                <CloseOutlined className={styles.bottomDrawerCloseBtn} onClick={onClose} />
            </div>
            <div className={styles.bottomDrawerContent} dangerouslySetInnerHTML={{ __html: content || '' }} />
        </div>
    );
};

export default BottomDetailDrawer;
