import React from 'react';
import { Input } from 'antd';

interface Props {
    open: boolean;
    tagName: string;
    position: { top: number; left: number };
    onTagNameChange: (value: string) => void;
    onCancel: () => void;
    onConfirm: () => void;
}

const TagNameEditor: React.FC<Props> = ({ open, tagName, position, onTagNameChange, onCancel, onConfirm }) => {
    if (!open) return null;
    return (
        <div
            className="tagNameDrawer"
            style={{
                position: 'fixed',
                top: `${position.top}px`,
                left: `${position.left}px`,
                transform: 'none',
                zIndex: 1000,
                backgroundColor: 'white',
                border: '1px solid #d9d9d9',
                borderRadius: '6px',
                boxShadow: '0 4px 12px rgba(0, 0, 0, 0.15)',
                padding: '16px',
                minWidth: '220px',
            }}
        >
            <div className="tagNameTitle">Tag Name</div>
            <div>
                <Input placeholder="please input tag name" value={tagName} onChange={(e) => onTagNameChange(e.target.value)} />
            </div>
            <div className="tagFooter">
                <div className="tagCancel" onClick={onCancel}>Cancel</div>
                <div className="tagConfirm" onClick={onConfirm}>Confirm</div>
            </div>
        </div>
    );
};

export default TagNameEditor;
