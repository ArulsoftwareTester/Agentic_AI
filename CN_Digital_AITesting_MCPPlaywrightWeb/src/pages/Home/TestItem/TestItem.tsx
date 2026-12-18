import React from 'react';
import styles from './index.module.less';
import { useNavigate } from 'react-router-dom';

// 定义测试用例卡片的数据类型
interface TestCaseCardProps {
  title: string;        // 名称
  description?: string; // 描述（Role）
  caseCount: number;    // 用例数量
  updateDate: string;   // 更新时间
  
  passCount: number;    // 通过数量
  failCount: number;    // 失败数量
  pendingCount: number; // 待处理数量
  runningCount: number; // 运行中数量
  suiteId:string
}

const TestItem: React.FC<TestCaseCardProps> = ({ title, description, caseCount, updateDate,passCount,failCount,pendingCount,suiteId }) => {
  const navigate = useNavigate();
    
    const handleClick = () => {
      console.log("111",suiteId);
      if (suiteId) {
        navigate(`/suite?suiteId=${suiteId}`);
      } else {
        navigate('/suite');
      }
    };
  return (
    <div className={styles.testItem}
          onClick={handleClick}
          style={{ cursor: 'pointer' }}
        >
      <div className={styles.header}>
        <div className={styles.title}>
          {/* <Link to={`/site/${suiteId}`}>{title}</Link>  */}
          {title}
        </div>
        <div className={styles.author}>{description || 'Unknown'}</div>
        <div className={styles.date}>{updateDate} Update</div>
      </div>
      <div className={styles.totalCase}>Total {caseCount} test case</div>
      <div className={styles.wrap}>
        <div className={styles.wrapItem}>{passCount} Pass</div>
        <div className={styles.wrapItem}>{failCount} Fail</div>
        <div className={styles.wrapItem}>{pendingCount} Pedding</div>
      </div>
    </div>
  );
};

export default TestItem;