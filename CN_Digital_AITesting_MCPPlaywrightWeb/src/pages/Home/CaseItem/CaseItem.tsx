import React from 'react';
import styles from './index.module.less';
import { useNavigate } from 'react-router-dom';
// 定义测试用例卡片的数据类型
interface TestCaseCardProps {
  title: string;
  description: string;
  caseCount: number;
  updateDate: string;
  libraryId?: string; // 新增libraryId属性
}

const CaseItem: React.FC<TestCaseCardProps> = ({ title, description, caseCount, updateDate,libraryId }) => {
  const navigate = useNavigate();
  
  const handleClick = () => {
    if (libraryId) {
      navigate(`/library?libraryId=${libraryId}`);
    } else {
      navigate('/library');
    }
  };
  return (
    <div className={styles.caseItem} 
          onClick={handleClick}
          style={{ cursor: 'pointer' }}>
      <div className={styles.header}>
        <div className={styles.title}>{title}</div>
      </div>
      <div className={styles.description}>{description}</div>
      <div className={styles.wrap}>
        <p>{caseCount} Case</p>
        <p>{updateDate} Update</p>
      </div>
    </div>
  );
};

export default CaseItem;