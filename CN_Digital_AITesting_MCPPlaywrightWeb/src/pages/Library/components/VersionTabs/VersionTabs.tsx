import React, { useState, useEffect } from 'react';
import { getVersionList } from '../../../../api/projectApi';
import styles from './VersionTabs.module.less';

interface VersionTabsProps {
  activeKey?: string;
  onChange?: (key: string) => void;
  className?: string;
  style?: React.CSSProperties;
}

interface TabItem {
  key: string;
  label: React.ReactNode;
}

interface VersionData {
  version: string;
  changeStatus: number;
}


const VersionTabs: React.FC<VersionTabsProps> = ({
  activeKey = 'all',
  onChange,
  className,
  style
}) => {
  const [currentTab, setCurrentTab] = useState(activeKey);
  const [versions, setVersions] = useState<VersionData[]>([]);

  const handleTabChange = (key: string) => {
    setCurrentTab(key);
    onChange?.(key);
  };

  // 根据changeStatus获取状态标签和样式
  const getStatusInfo = (changeStatus: number) => {
    switch (changeStatus) {
      case 0:
        return {
          text: 'Not start',
          className: styles.tagNotStart
        };
      case 1:
        return {
          text: 'Processing',
          className: styles.tagProcessing
        };
      case 2:
        return {
          text: 'Completed',
          className: styles.tagCompleted
        };
      default:
        return {
          text: 'Not start',
          className: styles.tagNotStart
        };
    }
  };

  // 获取本地存储的项目信息
  const getSelectedProject = () => {
    const projectString = localStorage.getItem('selectedProject');
    return projectString ? JSON.parse(projectString) : 0;
  };

  // 获取版本列表数据
  const fetchVersions = async () => {
    try {
      const response = await getVersionList({
        module: "Data Import Function",
        projectId: getSelectedProject()
      });

      if (response.data && response.data.Data) {
        const formattedData = response.data.Data.map((item: any) => ({
          version: item.Version,
          changeStatus: item.ChangeStatus
        }));
        setVersions(formattedData);
      }
    } catch (error) {
      console.error('Failed to fetch versions:', error);
    } finally {
    }
  };

  useEffect(() => {
    fetchVersions();
  }, []);

  // 当外部传入的activeKey变化时，同步到本地状态
  useEffect(() => {
    if (activeKey !== undefined) {
      setCurrentTab(activeKey);
    }
  }, [activeKey]);

  // 动态生成items数组
  const items: TabItem[] = [
    {
      key: 'all',
      label: (
        <div className={styles.allTabLabel}>
          <span>All</span>
        </div>
      ),
    },
    ...versions.map((version) => {
      const statusInfo = getStatusInfo(version.changeStatus);
      return {
        key: version.version,
        label: (
          <div className={styles.releaseTag}>
            <span>{version.version}</span>
            <span className={`${styles.tag} ${styles.tagAbsolute} ${statusInfo.className}`}>
              {statusInfo.text}
            </span>
          </div>
        ),
      };
    })
  ];

  return (
    <div
      className={`${styles.versionTabsContainer} ${className || ''}`}
      style={style}
    >
      <div className={styles.customTabs}>
        <div className={styles.tabsNav}>
          {items.map((item) => (
            <button
              key={item.key}
              className={`${styles.tabItem} ${currentTab === item.key ? styles.active : ''}`}
              onClick={() => handleTabChange(item.key)}
            >
              {item.label}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
};

export default VersionTabs;