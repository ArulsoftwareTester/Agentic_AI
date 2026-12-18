import React, { useEffect, useState } from 'react';
import { useLocation } from 'react-router-dom';
import { createStyles } from 'antd-style';

const useStyle = createStyles(() => ({
  container: {
    padding: 20,
    backgroundColor: '#f0f2f5',
    minHeight: '100vh',
  },
  contentBox: {
    maxWidth: 1000,
    margin: '0 auto',
    backgroundColor: '#fff',
    borderRadius: 8,
    boxShadow: '0 2px 8px rgba(0, 0, 0, 0.15)',
    padding: 24,
  },
  title: {
    fontSize: 24,
    fontWeight: 'bold',
    marginBottom: 24,
    color: 'var(--oneforma-purple)',
    borderBottom: '1px solid #e8e8e8',
    paddingBottom: 12,
  },
  richTextContent: {
    maxHeight: '80vh',
    overflow: 'auto',
    fontSize: 16,
    lineHeight: 1.6,
    
    '& p': {
      margin: '12px 0',
    },
    '& ul, & ol': {
      paddingLeft: 24,
      margin: '12px 0',
    },
    '& li': {
      margin: '8px 0',
    },
    '& pre': {
      backgroundColor: 'var(--oneforma-purple)',
      padding: 16,
      borderRadius: 4,
      overflow: 'auto',
    }
  },
}));

const TableDetail: React.FC = () => {
  const { styles } = useStyle();
  const location = useLocation();
  const [content, setContent] = useState('');
  const [title, setTitle] = useState('');

  useEffect(() => {
    // 从URL查询参数中获取内容
    const queryParams = new URLSearchParams(location.search);
    const contentParam = queryParams.get('content');
    const titleParam = queryParams.get('title');

    if (contentParam) {
      setContent(decodeURIComponent(contentParam));
    }
    
    if (titleParam) {
      setTitle(decodeURIComponent(titleParam));
    }
  }, [location]);

  return (
    <div className={styles.container}>
      <div className={styles.contentBox}>
        <h1 className={styles.title}>{title || 'Content Detail'}</h1>
        <div 
          className={styles.richTextContent}
          dangerouslySetInnerHTML={{ __html: content || 'No content available' }} 
        />
      </div>
    </div>
  );
};

export default TableDetail;