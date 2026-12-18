import React, { useState } from 'react';
import { Modal, Table, Button, Select, Input, Tag, message, Radio } from 'antd';

interface VariableMapping {
  key: string;
  userVariableName: string;
  mcpParameter: string;
  originalValue: string;
}

interface Occurrence {
  id: number;
  text: string;
}

interface VariableMappingModalProps {
  open: boolean;
  onClose: () => void;
  stepNumber: number;
}

const VariableMappingModal: React.FC<VariableMappingModalProps> = ({ open, onClose, stepNumber }) => {
  const [mappings, setMappings] = useState<VariableMapping[]>([
    {
      key: '1',
      userVariableName: 'label',
      mcpParameter: 'label',
      originalValue: 'Please Enter Text'
    },
    {
      key: '2',
      userVariableName: 'action_column_text',
      mcpParameter: 'action_column_text',
      originalValue: 'Apply'
    },
    {
      key: '3',
      userVariableName: 'popup_button_test',
      mcpParameter: 'popup_button_test',
      originalValue: 'View The Text'
    }
  ]);

  const [showOccurrences, setShowOccurrences] = useState(false);
  const [selectedOccurrence, setSelectedOccurrence] = useState<number>(1);

  const occurrences: Occurrence[] = [
    {
      id: 1,
      text: 'I want to create a new project. Can you help me? I need to enter project details in the form. The first field is labeled "Project Name" and the second field is labeled "Please Enter Text".'
    },
    {
      id: 2,
      text: 'To create a new project, follow these steps: 1. Click on the "New Project" button. 2. In the form, enter the project name. 3. In the description field, enter "Please Enter Text". 4. Click "Submit".'
    },
    {
      id: 3,
      text: 'The form has several fields: Project Name, Description, and Status. The Description field has a placeholder text that says "Please Enter Text".'
    }
  ];

  const handleAddMapping = () => {
    const newKey = (mappings.length + 1).toString();
    const newMapping: VariableMapping = {
      key: newKey,
      userVariableName: '',
      mcpParameter: '',
      originalValue: ''
    };
    setMappings([...mappings, newMapping]);
  };

  const handleSaveMapping = () => {
    // 模拟检测到多个匹配项
    setShowOccurrences(true);
  };

  const handleConfirmMapping = () => {
    // 这里可以添加保存映射的逻辑
    message.success('Mapping saved successfully');
    onClose();
  };

  const columns = [
    {
      title: 'User Variable Name',
      dataIndex: 'userVariableName',
      key: 'userVariableName',
      render: (text: string, record: VariableMapping) => (
        <Input 
          value={text} 
          onChange={(e) => {
            setMappings(mappings.map(mapping => 
              mapping.key === record.key ? { ...mapping, userVariableName: e.target.value } : mapping
            ));
          }}
        />
      )
    },
    {
      title: 'MCP Parameter',
      dataIndex: 'mcpParameter',
      key: 'mcpParameter',
      render: (text: string, record: VariableMapping) => (
        <Select 
          style={{ width: '100%' }}
          value={text}
          onChange={(value) => {
            setMappings(mappings.map(mapping => 
              mapping.key === record.key ? { ...mapping, mcpParameter: value } : mapping
            ));
          }}
          options={[
            { value: 'label', label: 'label' },
            { value: 'action_column_text', label: 'action_column_text' },
            { value: 'popup_button_test', label: 'popup_button_test' }
          ]}
        />
      )
    },
    {
      title: 'Original Value',
      dataIndex: 'originalValue',
      key: 'originalValue',
      render: (text: string) => (
        <Tag color="blue">{text}</Tag>
      )
    },
    {
      title: '',
      key: 'action',
      render: (_: any, record: VariableMapping) => (
        <Button 
          danger 
          size="small" 
          onClick={() => {
            setMappings(mappings.filter(mapping => mapping.key !== record.key));
          }}
        >
          ×
        </Button>
      )
    }
  ];

  return (
    <Modal
      title={`Variable Mapping - Step ${stepNumber}`}
      open={open}
      onCancel={onClose}
      footer={null}
      width={800}
      style={{ top: 20 }}
    >
      <div>
        <div style={{ marginBottom: 16, fontSize: 14, lineHeight: 1.5 }}>
          MCP tool: table_row_insert, action: click
          <Tag color="orange" style={{ marginLeft: 8 }}>manual mapping required</Tag>
          {showOccurrences && <Tag color="blue" style={{ marginLeft: 8 }}>Parameters detected</Tag>}
        </div>

        <Table
          columns={columns}
          dataSource={mappings}
          pagination={false}
          bordered
          style={{ marginBottom: 16 }}
        />

        {showOccurrences && (
          <div style={{ 
            backgroundColor: '#e6f7ff', 
            padding: '16px', 
            borderRadius: '4px', 
            marginBottom: 16,
            border: '1px solid #91d5ff'
          }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
              <h4 style={{ margin: 0, fontSize: 14, fontWeight: 600, color: '#1890ff' }}>Multiple occurrences detected</h4>
              <Tag color="green">3 occurrences found</Tag>
            </div>
            <p style={{ margin: 0, marginBottom: 12, fontSize: 12, color: '#666' }}>
              Select which occurrence of "Please Enter Text" you want to replace with the variable
            </p>
            <Radio.Group 
              value={selectedOccurrence} 
              onChange={(e) => setSelectedOccurrence(e.target.value)}
              style={{ width: '100%' }}
            >
              {occurrences.map((occurrence) => (
                <Radio key={occurrence.id} value={occurrence.id} style={{ display: 'block', marginBottom: 12 }}>
                  <div style={{ 
                    padding: '12px', 
                    borderRadius: '4px', 
                    border: '1px solid #d9d9d9',
                    backgroundColor: selectedOccurrence === occurrence.id ? '#f0f9ff' : '#ffffff'
                  }}>
                    <div style={{ fontSize: 12, color: '#666', marginBottom: 4 }}>Pattern {occurrence.id}</div>
                    <div style={{ fontSize: 14, lineHeight: 1.5 }}>
                      {occurrence.text.split('Please Enter Text').map((part, index) => (
                        <React.Fragment key={index}>
                          {part}
                          {index < 1 && <Tag color="blue">Please Enter Text</Tag>}
                        </React.Fragment>
                      ))}
                    </div>
                  </div>
                </Radio>
              ))}
            </Radio.Group>
          </div>
        )}

        <Button 
          type="default" 
          onClick={handleAddMapping}
          style={{ marginBottom: 16 }}
        >
          + Add Mapping
        </Button>

        <div style={{ 
          backgroundColor: '#fff7e6', 
          padding: '10px', 
          borderRadius: '4px', 
          marginBottom: 16,
          fontSize: 12,
          color: '#fa8c16'
        }}>
          <strong>Notice:</strong> Original value appears 3 times. At run, you'll choose which occurrence to replace.
        </div>

        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
          <Button onClick={onClose}>Cancel</Button>
          {showOccurrences ? (
            <Button type="primary" onClick={handleConfirmMapping}>Save Mapping</Button>
          ) : (
            <Button type="primary" onClick={handleSaveMapping}>Save Mapping</Button>
          )}
        </div>
      </div>
    </Modal>
  );
};

export default VariableMappingModal;