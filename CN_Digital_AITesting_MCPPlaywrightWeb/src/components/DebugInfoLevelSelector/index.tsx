import React from 'react';
import { Select, Tag } from 'antd';

const LEVEL_OPTIONS = [
  { value: 1, label: 'Level 1 — Variable errors only' },
  { value: 2, label: 'Level 2 — + Dependency errors' },
  { value: 3, label: 'Level 3 — + Execution errors (recommended)' },
  { value: 4, label: 'Level 4 — + Validation errors' },
  { value: 5, label: 'Level 5 — All errors including System' },
];

interface DebugInfoLevelSelectorProps {
  value?: number;
  onChange?: (level: number) => void;
  disabled?: boolean;
}

const DebugInfoLevelSelector: React.FC<DebugInfoLevelSelectorProps> = ({
  value = 5,
  onChange,
  disabled,
}) => {
  return (
    <Select
      value={value}
      onChange={onChange}
      disabled={disabled}
      size="small"
      style={{ width: 280 }}
      options={LEVEL_OPTIONS.map(opt => ({
        value: opt.value,
        label: (
          <span>
            {opt.label}
            {opt.value === 3 && (
              <Tag color="blue" style={{ marginLeft: 6, fontSize: 10 }}>
                recommended
              </Tag>
            )}
          </span>
        ),
      }))}
    />
  );
};

export default DebugInfoLevelSelector;
