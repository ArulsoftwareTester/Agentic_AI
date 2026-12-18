import React from 'react';
import { Form, Input, Select, Button } from 'antd';
import styles from './SearchPanel.module.less';
import { PRIMARY_CTA_GRADIENT_CLASS, primaryCtaButtonStyle } from '@/constants';

const { Option } = Select;

interface SearchFormProps {
  onSearch: (values: any) => void;
  onReset?: () => void;
}

const SearchPanel: React.FC<SearchFormProps> = ({ onSearch, onReset }) => {
  const [form] = Form.useForm();

  const handleSearch = () => {
    form.validateFields().then((values) => {
      onSearch(values);
    });
  };

  const handleReset = () => {
    form.resetFields();
    if (onReset) {
      onReset();
    }
  };

  return (
    <Form form={form} layout="vertical" className={styles.searchForm}>
      <div className={styles.searchRow}>
        <Form.Item
          label="Account Name"
          name="accountName"
          style={{ marginBottom: 0, minWidth: 160 }}
          className={styles.formItem}
        >
          <Input placeholder="Please input" className={styles.inputField} />
        </Form.Item>

        <Form.Item label="Role" name="roleId" style={{ marginBottom: 0, minWidth: 160 }} className={styles.formItem}>
          <Input placeholder="Please input" className={styles.inputField} />
        </Form.Item>

        <Form.Item label="Is Default" name="isDefault" style={{ marginBottom: 0, minWidth: 140 }} className={styles.formItem}>
          <Select placeholder="All" className={styles.selectField}>
            <Option value="">All</Option>
            <Option value="true">true</Option>
            <Option value="false">false</Option>
          </Select>
        </Form.Item>

        <div className={styles.searchActions}>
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
        </div>
      </div>
    </Form>
  );
};

export default SearchPanel;
