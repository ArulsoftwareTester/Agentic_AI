import React, { useEffect, useState } from 'react';
import { Form, Input, Select, Button, Space } from 'antd';
import styles from './TopPanel.module.less';
import { PRIMARY_CTA_GRADIENT_CLASS, primaryCtaButtonStyle } from '@/constants';
import { GetTestCaseModuleList } from '@/api/projectApi'; // 假设接口路径如此，请按你实际路径调整


interface TestSuite {
  id: string;
  name: string;
}

const { Option } = Select;
// const { RangePicker } = DatePicker;

interface SearchFormProps {
  onSearch: (values: any) => void;
  testSuites?: TestSuite[];
  loading?: boolean;
  onReset?: () => void; // 新增：重置回调函数
  /** Initial tag filter (deep-link: /library?tag=ui-drift). */
  initialTag?: string;
}

const SearchForm: React.FC<SearchFormProps> = ({ onSearch, onReset, initialTag }) => {
  const [form] = Form.useForm();
  const [modules, setModules] = useState<string[]>([]);
  const [moduleLoading, setModuleLoading] = useState(false);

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

  const getSelectedProject = () => {
    const projectString = localStorage.getItem('selectedProject');
    return projectString ? JSON.parse(projectString) : 0;
  };

  // 获取 Module 列表
  useEffect(() => {
    const fetchModules = async () => {
      setModuleLoading(true);
      try {
        const res = await GetTestCaseModuleList({ projectId: getSelectedProject() });
        if (res?.data?.Tag === 1 && Array.isArray(res.data.Data)) {
          setModules(res.data.Data);
        } else {
          setModules([]);
        }
      } catch (error) {
        console.error('Failed to fetch modules:', error);
        setModules([]);
      } finally {
        setModuleLoading(false);
      }
    };

    fetchModules();
  }, []);

  return (
    <Form
      form={form}
      layout="vertical"
      className={styles.searchForm}
      initialValues={initialTag ? { tag: initialTag } : undefined}
      style={{ marginBottom: '20px', marginTop: '0px', backgroundColor: '#f0f2f2' }}
    >
      <Space align="start" style={{ width: '100%', flexWrap: 'wrap' }} className={styles.searchSpace}>
        {/* Test Case ID */}
        <Form.Item label="Test Case ID" name="testCaseId" style={{ marginBottom: 0 }} className={styles.formItem}>
          <Input placeholder="Test Case ID" className={styles.inputField} />
        </Form.Item>

        {/* Test Case Name */}
        <Form.Item label="Test Case Name" name="testCaseName" style={{ marginBottom: 0 }} className={styles.formItem}>
          <Input placeholder="Test Case Name" className={styles.inputField} />
        </Form.Item>

        {/* Module */}
        <Form.Item label="Module" name="module" style={{ marginBottom: 0 }} className={styles.formItem}>
          <Select placeholder="All" className={styles.selectField} loading={moduleLoading}>
            <Option value="">All</Option>
            {modules.map((mod, index) => (
              <Option key={index} value={mod}>
                {mod}
              </Option>
            ))}
          </Select>
        </Form.Item>
        <Form.Item label="Test Steps" name="teststep" style={{ marginBottom: 0 }} className={styles.formItem}>
          <Input placeholder="Test Steps" className={styles.inputField} />
        </Form.Item>

        {/* Tag — filter cases by tag (e.g. "ui-drift" for drift-generated review-required smoke cases) */}
        <Form.Item label="Tag" name="tag" style={{ marginBottom: 0 }} className={styles.formItem}>
          <Input placeholder="Tag" className={styles.inputField} />
        </Form.Item>

        <div className={styles.buttonContainer}>
          <Space>
            <Button onClick={handleReset} shape="round" className={styles.resetButton}>
              Reset
            </Button>
            <Button
              type="primary"
              htmlType="submit"
              shape="round"
              onClick={handleSearch}
              className={`${styles.searchButton} ${PRIMARY_CTA_GRADIENT_CLASS}`}
              style={primaryCtaButtonStyle}
            >
              Search
            </Button>
          </Space>
        </div>
        {/* Priority */}
        {/* <Form.Item label="Priority" name="priority" style={{ marginBottom: 0 }} className={styles.formItem}>
          <Select placeholder="All" className={styles.selectField}>
            <Option value="">All</Option>
            <Option value="high">High</Option>
            <Option value="medium">Medium</Option>
            <Option value="low">Low</Option>
          </Select>
        </Form.Item> */}

        {/* Status */}
        {/* <Form.Item label="Status" name="status" style={{ marginBottom: 0 }} className={styles.formItem}>
          <Select placeholder="All" className={styles.selectField}>
            <Option value="">All</Option>
            <Option value="0">No Run</Option>
            <Option value="1">No Start</Option>
            <Option value="2">Running</Option>
            <Option value="3"> Finished</Option>
          </Select>
        </Form.Item> */}

        {/* Test Date */}
        {/* <Form.Item label="Test Date" name="testDate" style={{ marginBottom: 0 }} className={styles.formItem}>
          <RangePicker format="YYYY-MM-DD" style={{ width: '100%' }} placeholder={['Start', 'End']} className={styles.datePickerField} />
        </Form.Item> */}
      </Space>
    </Form>
  );
};

export default SearchForm;