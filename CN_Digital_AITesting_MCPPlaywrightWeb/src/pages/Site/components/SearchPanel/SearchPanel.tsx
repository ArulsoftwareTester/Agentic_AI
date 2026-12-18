import React, { useEffect, useState } from 'react';
import { Form, Input, Select, Button, DatePicker } from 'antd';
import styles from './SearchPanel.module.less';
import { GetTestCaseModuleList } from '@/api/projectApi';
import { PRIMARY_CTA_GRADIENT_CLASS, primaryCtaButtonStyle } from '@/constants';

interface TestSuite {
  id: string;
  name: string;
}

const { Option } = Select;
const { RangePicker } = DatePicker;

interface LibraryItem {
  Id: string;
  Name: string;
}

interface SearchFormProps {
  onSearch: (values: any) => void;
  onReset: () => void;
  testSuites?: TestSuite[];
  loading?: boolean;
  libraries?: LibraryItem[];
}

const itemMb0 = { marginBottom: 0 as const };

const SearchForm: React.FC<SearchFormProps> = ({ onSearch, onReset, loading = false, libraries = [] }) => {
  const [form] = Form.useForm();
  const [modules, setModules] = useState<string[]>([]);
  const [moduleLoading, setModuleLoading] = useState(false);

  const getSelectedProject = () => {
    const projectString = localStorage.getItem('selectedProject');
    return projectString ? JSON.parse(projectString) : 0;
  };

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

  const handleSearch = () => {
    form.validateFields().then((values) => {
      const formattedValues = {
        ...values,
        testDateStart: values.testDate?.[0]?.format('YYYY-MM-DD'),
        testDateEnd: values.testDate?.[1]?.format('YYYY-MM-DD'),
      };
      onSearch(formattedValues);
    });
  };

  const handleReset = () => {
    form.resetFields();
    onReset();
  };

  return (
    <Form form={form} layout="vertical" onFinish={handleSearch} className={styles.searchForm}>
      <div className={styles.searchRow}>
        <div className={`${styles.searchField} ${styles.fieldWide}`}>
          <Form.Item label="Test Case ID" name="testCaseId" style={itemMb0}>
            <Input placeholder="Test Case ID" />
          </Form.Item>
        </div>
        <div className={`${styles.searchField} ${styles.fieldWide}`}>
          <Form.Item label="Test Case Name" name="testCaseName" style={itemMb0}>
            <Input placeholder="Test Case Name" />
          </Form.Item>
        </div>
        <div className={styles.searchField}>
          <Form.Item label="Module" name="module" style={itemMb0}>
            <Select placeholder="All" loading={moduleLoading}>
              <Option value="">All</Option>
              {modules.map((mod, index) => (
                <Option key={index} value={mod}>
                  {mod}
                </Option>
              ))}
            </Select>
          </Form.Item>
        </div>
        <div className={styles.searchField}>
          <Form.Item label="Priority" name="priority" style={itemMb0}>
            <Select placeholder="All">
              <Option value="1">High</Option>
              <Option value="2">Medium</Option>
              <Option value="3">Low</Option>
            </Select>
          </Form.Item>
        </div>
        <div className={`${styles.searchField} ${styles.fieldWide}`}>
          <Form.Item label="Test Steps" name="teststep" style={itemMb0}>
            <Input placeholder="Please input" />
          </Form.Item>
        </div>
        <div className={styles.searchField}>
          <Form.Item label="From Library" name="libraryId" style={itemMb0}>
            <Select placeholder="All">
              <Option value="">All</Option>
              {libraries?.map((lib) => (
                <Option key={lib.Id} value={lib.Id}>
                  {lib.Name}
                </Option>
              ))}
            </Select>
          </Form.Item>
        </div>
        <div className={styles.searchField}>
          <Form.Item label="Case Type" name="isAutomation" style={itemMb0}>
            <Select placeholder="All">
              <Option value="">All</Option>
              <Option value="1">Automation</Option>
              <Option value="2">Partial-automation</Option>
              <Option value="0">Manual</Option>
            </Select>
          </Form.Item>
        </div>
        <div className={styles.searchField}>
          <Form.Item label="Status" name="status" style={itemMb0}>
            <Select placeholder="All">
              <Option value="0">NoRun</Option>
              <Option value="1">NoStart</Option>
              <Option value="2">Running</Option>
              <Option value="3">Finished</Option>
            </Select>
          </Form.Item>
        </div>
        <div className={`${styles.searchField} ${styles.fieldDate}`}>
          <Form.Item label="Test Date" name="testDate" style={itemMb0}>
            <RangePicker format="YYYY-MM-DD" className={styles.rangePicker} placeholder={['Start', 'End']} />
          </Form.Item>
        </div>
        <div className={styles.searchActions}>
          {/* 与表单项 label 区同高，保证按钮与 Input/Select 下沿对齐 */}
          <div className={styles.actionLabelSpacer} aria-hidden />
          <div className={styles.actionButtons}>
            <Button type="link" size="small" onClick={handleReset}>
              Reset
            </Button>
            <Button
              type="primary"
              size="small"
              htmlType="submit"
              loading={loading}
              className={PRIMARY_CTA_GRADIENT_CLASS}
              style={primaryCtaButtonStyle}
            >
              Search
            </Button>
          </div>
        </div>
      </div>
    </Form>
  );
};

export default SearchForm;
