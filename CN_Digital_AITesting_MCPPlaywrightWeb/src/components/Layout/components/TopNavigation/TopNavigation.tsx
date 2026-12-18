import React from 'react';
import { Dropdown } from 'antd';
import { DownOutlined } from '@ant-design/icons';
import styles from './TopNavigation.module.less';

interface NavItem {
  key: string;
  label: string;
  icon?: React.ReactNode;
  children?: NavItem[];
}

interface IProps {
  activeKey?: string;
  onNavClick?: (key: string) => void;
  dropdownItems?: NavItem[];
}

const TopNavigation: React.FC<IProps> = ({
  activeKey = '',
  onNavClick,
  dropdownItems = [],
}) => {
  // P-DocsDropdown: 判断 item 是否 active（子项 active 时父项也 active）
  const isItemActive = (item: NavItem): boolean => {
    if (item.key === activeKey) return true;
    if (item.children?.some(child => child.key === activeKey)) return true;
    return false;
  };

  return (
    <div className={styles.navContainer}>
      <div className={styles.navList}>
        {dropdownItems.map((item, idx) => (
          item.children ? (
            <Dropdown
              key={item.key}
              menu={{
                items: item.children.map(child => ({
                  key: child.key,
                  label: child.label,
                })),
                onClick: ({ key }) => onNavClick?.(key),
                selectedKeys:
                  activeKey && item.children.some(c => c.key === activeKey)
                    ? [activeKey]
                    : [],
              }}
              trigger={['hover']}
            >
              <button
                className={
                  isItemActive(item)
                    ? `${styles.navItem} ${styles.active}`
                    : styles.navItem
                }
                style={{ marginRight: idx === dropdownItems.length - 1 ? 0 : 24 }}
              >
                {item.label} <DownOutlined style={{ fontSize: '10px', marginLeft: '4px' }} />
              </button>
            </Dropdown>
          ) : (
            <button
              key={item.key}
              className={
                isItemActive(item)
                  ? `${styles.navItem} ${styles.active}`
                  : styles.navItem
              }
              style={{ marginRight: idx === dropdownItems.length - 1 ? 0 : 24 }}
              onClick={() => onNavClick?.(item.key)}
            >
              {item.label}
            </button>
          )
        ))}
      </div>
    </div>
  );
};

export { TopNavigation };
