import React from 'react';
import ReactECharts from 'echarts-for-react';
import styles from './index.module.less';
import { useNavigate } from 'react-router-dom';

// 定义测试用例卡片的数据类型
interface TestCaseCardProps {
  title: string;
  testingPhase: string;
  description: string;
  caseCount: number;
  updateDate: string;
  libraryId?: string; // 新增libraryId属性
  passCount: number; // 新增通过数量
  failCount: number; // 新增失败数量
}

const CaseItem: React.FC<TestCaseCardProps> = ({
  caseCount,
  updateDate,
  libraryId,
  passCount,
  failCount,
  testingPhase
}) => {
  const navigate = useNavigate();

  const handleClick = () => {
    if (libraryId) {
      navigate(`/library?libraryId=${libraryId}`);
    } else {
      navigate('/library');
    }
  };

  // 计算通过率
  const total = passCount + failCount;
  const passRate = total > 0 ? Math.round((passCount / total) * 100) : 0;

  // ECharts 饼图配置
  const chartOption = {
    series: [
      {
        type: 'pie',
        radius: ['60%', '80%'],
        center: ['50%', '50%'],
        avoidLabelOverlap: false,
        itemStyle: {
          borderColor: '#fff',
          borderWidth: 2
        },
        label: {
          show: true,
          position: 'center',
          formatter: `{a|Pass rate}\n{b|${passRate}%}`,
          rich: {
            a: {
              fontSize: 12,
              color: '#3D3D3D',
              fontWeight: 'bold',
              lineHeight: 16
            },
            b: {
              fontSize: 16,
              color: '#3D3D3D',
              fontWeight: 'bold',
              lineHeight: 20
            }
          }
        },
        emphasis: {
          scale: false
        },
        data: [
          {
            value: passCount,
            name: 'Pass',
            itemStyle: {
              color: '#B3E09C'
            }
          },
          {
            value: failCount,
            name: 'Fail',
            itemStyle: {
              color: '#FAB5B5'
            }
          }
        ]
      }
    ]
  };

  return (
    <div
      className={styles.caseItem}
      onClick={handleClick}
      style={{ cursor: 'pointer' }}
    >
      <div className={styles.header}>
        <div className={styles.title}>{testingPhase}</div>
      </div>

      <div className={styles.statsContainer}>
        {/* 左侧饼图 */}
        <div className={styles.chartWrapper}>
          <ReactECharts
            option={chartOption}
            style={{ height: '120px', width: '120px' }}
          />
        </div>

        {/* 右侧统计数据 */}
        <div className={styles.statsWrapper}>
          <div className={styles.statItem}>
            <div className={styles.statLabel}>Pass</div>
            <div className={`${styles.statValue} ${styles.passValue}`}>{passCount}</div>
          </div>
          <div className={styles.statItem}>
            <div className={styles.statLabel}>Fail</div>
            <div className={`${styles.statValue} ${styles.failValue}`}>{failCount}</div>
          </div>
        </div>
      </div>

      <div className={styles.wrap}>
        <div className={styles.total}>Total {caseCount} test case</div>
        <div className={styles.time}>{updateDate} Update</div>
      </div>
    </div>
  );
};

export default CaseItem;