import React from 'react';
import { Form, Input, Select, Button, DatePicker, Space } from 'antd';
import { CommonButton } from '@/components/CommonButton/CommonButton';


interface TestSuite {
  id: string;
  name: string;
}

const { Option } = Select;
const { RangePicker } = DatePicker;

interface SearchFormProps {
  onSearch: (values: any) => void;
  testSuites?: TestSuite[];
  loading?: boolean;
  onReset?: () => void; // 新增：重置回调函数
}

const SearchForm: React.FC<SearchFormProps> = ({ onSearch, onReset }) => {
  const [form] = Form.useForm();

  const handleSearch = () => {
    form.validateFields().then((values) => {
      onSearch(values);
    });
  };

  const handleReset = () => {
    form.resetFields();
    // 调用父组件的重置函数
    if (onReset) {
      onReset();
    }
  };

  return (
    <Form form={form} layout="vertical" style={{ marginBottom: '20px', marginTop: '-30px', backgroundColor: '#f0f2f5' }}>
      <Space align="start" style={{ width: '100%', flexWrap: 'wrap' }}>
        {/* Test Case ID */}
        <Form.Item label="Test Case ID" name="testCaseId" style={{ marginBottom: 0, minWidth: 200 }}>
          <Input placeholder="Test Case ID" />
        </Form.Item>

        {/* Test Case Name */}
        <Form.Item label="Test Case Name" name="testCaseName" style={{ marginBottom: 0, minWidth: 200 }}>
          <Input placeholder="Test Case Name" />
        </Form.Item>

        {/* Module */}
        <Form.Item label="Module" name="module" style={{ marginBottom: 0, minWidth: 150 }}>
          <Select placeholder="All">
            <Option value="">All</Option>
            <Option value="login">Login</Option>
            <Option value="dashboard">Dashboard</Option>
          </Select>
        </Form.Item>
        <Form.Item label="Test Steps" name="teststep" style={{ marginBottom: 0, minWidth: 150 }}>
          <Input placeholder="Test Steps" />
        </Form.Item>
        {/* Priority */}
        <Form.Item label="Priority" name="priority" style={{ marginBottom: 0, minWidth: 150 }}>
          <Select placeholder="All">
            <Option value="">All</Option>
            <Option value="high">High</Option>
            <Option value="medium">Medium</Option>
            <Option value="low">Low</Option>
          </Select>
        </Form.Item>

        {/* Status */}
        <Form.Item label="Status" name="status" style={{ marginBottom: 0, minWidth: 150 }}>
          <Select placeholder="All">
            <Option value="">All</Option>
            <Option value="0">No Run</Option>
            <Option value="1">No Start</Option>
            <Option value="2">Running</Option>
            <Option value="3"> Finished</Option>
          </Select>
        </Form.Item>

        {/* Test Date */}
        <Form.Item label="Test Date" name="testDate" style={{ marginBottom: 0, minWidth: 200 }}>
          <RangePicker format="YYYY-MM-DD" style={{ width: '100%' }} placeholder={['Start', 'End']} />
        </Form.Item>

        {/* Buttons */}
        <div style={{ display: 'flex', flexDirection: 'column', justifyContent: 'bottom', height: '100%', marginTop: '30px' }}>
          <Space>
            <Button onClick={handleReset} shape="round">Reset</Button>
            <CommonButton htmlType="submit" shape="round"
              onClick={handleSearch} 
              style={{ border:'none'}}>
              Search
            </CommonButton>
          </Space>
        </div>
      </Space>
    </Form>
  );
};

export default SearchForm;