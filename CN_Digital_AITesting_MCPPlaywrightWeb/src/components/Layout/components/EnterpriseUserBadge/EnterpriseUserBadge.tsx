import React, { useEffect } from 'react';
import { Dropdown , message } from 'antd';
import { UserOutlined, DownOutlined } from '@ant-design/icons';
import { useAppContext } from '@/context/AppContext';
import { LOCALSTORAGE_USER, LOCALSTORAGE_USER_INFO } from '@/constants';
import styles from './EnterpriseUserBadge.module.less';
import { useNavigate } from 'react-router-dom';


export const EnterpriseUserBadge: React.FC = () => {
  const { user, setUser } = useAppContext();
  const navigate = useNavigate();

  useEffect(() => {
    if (user === null) {
      try {
        const storedUser = localStorage.getItem(LOCALSTORAGE_USER_INFO);
        if (storedUser) {
          const parsedUser = JSON.parse(storedUser);
          setUser(parsedUser);
        }
      } catch (error) {
        console.error('Error parsing user info from localStorage:', error);
      }
    }
  }, []);
  const handleLogout = () => {
    // 清除本地存储的用户信息和token
    localStorage.removeItem(LOCALSTORAGE_USER);
    localStorage.removeItem(LOCALSTORAGE_USER_INFO);
    // 重置上下文中的用户状态
    setUser(null);
    // 显示退出成功消息
    message.success('Logged out successfully');
    // 跳转到登录页面
    navigate('/login');
  };

  const userMenuItems = [
    { key: '1', label: 'Profile' },
    { 
      key: '2', 
      label: 'Logout',
      onClick: handleLogout
    },
  ];

  return (
    <>
      <span className={styles.headerUserType}>Enterprise user</span>
      <Dropdown
        menu={{ items: userMenuItems }}
        trigger={['click']}
        placement="bottomRight"
        align={{ offset: [0, 4] }}
        overlayClassName="user-badge-dropdown"
      >
        <span className={styles.headerUserDropdown} >
          <UserOutlined style={{ marginRight: 6, color: 'var(--oneforma-purple)' }} />
          {user?.UserName || '.....'}
          <DownOutlined style={{ fontSize: 10, marginLeft: 4, color: 'var(--oneforma-purple)' }} />
        </span>
      </Dropdown>
    </>
  );
};
