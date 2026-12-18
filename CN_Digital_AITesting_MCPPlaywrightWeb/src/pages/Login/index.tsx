import { Row, Col, Flex, Typography } from 'antd';
import logo from '@/assets/logo.png';
import loginBg1 from '@/assets/login-bg1.png';
import loginBg2 from '@/assets/login-bg2.png';
import loginBg3 from '@/assets/login-bg3.png';
import loginBg4 from '@/assets/login-bg4.png';
import LoginForm from './components/loginForm';
import './index.less';
import type React from 'react';

const { Title } = Typography;

const Login: React.FC = () => {
  return (
    <Row className="login">
      <Col span={12}>
        <div className="left">
          <Title className="left-title" level={1}>
            Innovate with automated testing and significantly reduce the
            difficulty of testing.
          </Title>
          <Title className="left-subTitle" level={4}>
            With the power of AI, integrating MCP and Playwright, an efficient
            automated processing solution is crafted for a huge number of test
            cases.
          </Title>
          <img className="left-bg-1" src={loginBg1} alt="" />
          <img className="left-bg-2" src={loginBg2} alt="" />
          <img className="left-bg-3" src={loginBg3} alt="" />
          <img className="left-bg-4" src={loginBg4} alt="" />
        </div>
      </Col>
      <Col span={12}>
        <div className="right">
          <img src={logo} />
          <Flex
            vertical
            flex={1}
            justify="center"
            align="center"
            className="right-content"
          >
            <Flex vertical align="center">
              <Title level={2} className="right-title">
                MCP+Playwright
              </Title>
              <LoginForm />
            </Flex>
          </Flex>
        </div>
      </Col>
    </Row>
  );
};

export default Login;
