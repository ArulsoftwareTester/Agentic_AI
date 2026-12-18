import React, { useEffect, useState } from 'react';
import { message, Spin } from 'antd';
import { ExclamationCircleOutlined } from '@ant-design/icons';
import { getBreakingChangeStatistics, getVersionList } from '../../../../api/projectApi';
import styles from './StatisticsInfo.module.less';

interface StatisticsData {
  totalBreakingChange: number;
  newCreated: number;
  updated: number;
  deleted: number;
  newCreatedConfirmed?: number;
  updatedConfirmed?: number;
  deletedConfirmed?: number;
}

interface StatisticsInfoProps {
  data?: StatisticsData;
  className?: string;
  style?: React.CSSProperties;
  releaseVersion?: string; // 用户选择的 version 字符串（如 "v1.2.0"）
  mapType?: number;
  onMapTypeChange?: (mapType: number | undefined) => void;
  /** 紧跟 Tips 时使用：收紧与表头间距 */
  compactBelowTips?: boolean;
}

interface VersionData {
  version: string;
  changeStatus: number;
  batchId: string;
}

const emptyStatistics: StatisticsData = {
  totalBreakingChange: 0,
  newCreated: 0,
  updated: 0,
  deleted: 0,
  newCreatedConfirmed: 0,
  updatedConfirmed: 0,
  deletedConfirmed: 0,
};

const StatisticsInfo: React.FC<StatisticsInfoProps> = ({
  data,
  className,
  style,
  releaseVersion,
  mapType: propMapType,
  onMapTypeChange,
  compactBelowTips = false,
}) => {
  const [statisticsData, setStatisticsData] = useState<StatisticsData>(emptyStatistics);
  const [loading, setLoading] = useState(false);
  const [localMapType, setLocalMapType] = useState<number | undefined>(propMapType);
  const [versions, setVersions] = useState<VersionData[]>([]);

  // 获取本地存储的项目信息
  const getSelectedProject = () => {
    const projectString = localStorage.getItem('selectedProject');
    return projectString ? JSON.parse(projectString) : 0;
  };

  const fetchVersions = async () => {
    try {
      const response = await getVersionList({
        module: 'Data Import Function',
        projectId: getSelectedProject()
      });

      if (response.data?.Data) {
        const formattedData = response.data.Data.map((item: any) => ({
          version: item.Version,
          changeStatus: item.ChangeStatus,
          batchId: item.batchId,
        }));
        setVersions(formattedData);
      }
    } catch (error) {
      console.error('Failed to fetch versions:', error);
      message.error('Failed to load version list');
    }
  };

  const fetchStatistics = async (version?: string) => {
    setLoading(true);
    try {
      let batchId = '';
      let effectiveVersion = version;

      if (version && version !== 'all') {
        const matched = versions.find(v => v.version === version);
        if (matched) {
          batchId = matched.batchId;
        } else {
          // 与版本列表对不上时不应静默跳过，否则界面永远无数据
          effectiveVersion = 'all';
        }
      }

      const response = await getBreakingChangeStatistics({ releaseVersion: effectiveVersion, batchId });

      if (response.data?.Data) {
        const apiData = response.data.Data;
        const formattedData: StatisticsData = {
          totalBreakingChange: apiData.TotalBreakingChangeImpactedTestCases || 0,
          newCreated: apiData.NewCreatedTestCases || 0,
          updated: apiData.UpdatedTestCases || 0,
          deleted: apiData.DeletedTestCases || 0,
          newCreatedConfirmed: 0,
          updatedConfirmed: 0,
          deletedConfirmed: 0,
        };
        setStatisticsData(formattedData);
      }
    } catch (error) {
      console.error('获取统计数据失败:', error);
      message.error('获取统计数据失败');
      setStatisticsData(data || emptyStatistics);
    } finally {
      setLoading(false);
    }
  };


  useEffect(() => {
    fetchVersions();
  }, []);


  useEffect(() => {
    if (versions.length > 0) {
      fetchStatistics(releaseVersion);
    }
  }, [releaseVersion, versions]); // 注意：必须等 versions 加载完成

  // 当外部 data 变化且无 releaseVersion 时使用
  useEffect(() => {
    if (data && !releaseVersion) {
      setStatisticsData(data);
    }
  }, [data, releaseVersion]);

  // 同步外部 mapType
  useEffect(() => {
    setLocalMapType(propMapType);
  }, [propMapType]);

  const { totalBreakingChange, newCreated, updated, deleted } = statisticsData;

  const handleItemClick = (type: number) => {
    const newMapType = localMapType === type ? undefined : type;
    setLocalMapType(newMapType);
    if (onMapTypeChange) {
      onMapTypeChange(newMapType);
    }
  };

  const getSelectedClass = (type: number) => {
    return localMapType === type ? styles.selected : '';
  };

  const hasBreakdown =
    statisticsData.newCreated > 0 ||
    statisticsData.updated > 0 ||
    statisticsData.deleted > 0;
  if (!hasBreakdown) {
    return null;
  }

  return (
    <div className={`${className} ${styles.statisticsInfo}`} style={style}>
      <Spin spinning={loading}>
        <div
          className={`${styles.statisticsContainer}${
            compactBelowTips ? ` ${styles.statisticsContainerCompact}` : ''
          }`}
        >
          <div className={styles.statisticsRow}>
            <div className={styles.totalSection}>
              <span className={styles.totalText}>
                Total breaking change impacted test cases:
                <span className={styles.totalNumber}>{totalBreakingChange}</span>
              </span>
            </div>

            <div
              className={`${styles.newCreatedSection} ${getSelectedClass(1)}`}
              onClick={() => handleItemClick(1)}
            >
              <ExclamationCircleOutlined />
              <span>
                <span style={{ color: 'inherit', marginLeft: '4px', fontWeight: '600' }}>
                  New Created Test Cases:
                </span>
                {newCreated} unconfirmed
              </span>
            </div>

            <div
              className={`${styles.updatedSection} ${getSelectedClass(0)}`}
              onClick={() => handleItemClick(0)}
            >
              <ExclamationCircleOutlined />
              <span style={{ fontWeight: '600' }}>Updated Test Cases:</span>
              <span> {updated} unconfirmed</span>
            </div>

            <div
              className={`${styles.deletedSection} ${getSelectedClass(2)}`}
              onClick={() => handleItemClick(2)}
            >
              <ExclamationCircleOutlined />
              <span>
                <span style={{ fontWeight: '600' }}>Deleted Test Cases</span>: {deleted} unconfirmed
              </span>
            </div>
          </div>
        </div>
      </Spin>
    </div>
  );
};

export default StatisticsInfo;