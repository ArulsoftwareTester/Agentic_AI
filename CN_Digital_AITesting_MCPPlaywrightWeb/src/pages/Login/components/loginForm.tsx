import React from 'react';
import { CommonButton } from '@/components';
import { Form, Input, notification } from 'antd';
import { useAppContext } from '@/context/AppContext';
import { useMutation } from 'react-query';
import { login } from '@/api/login';
import { useNavigate } from 'react-router-dom';
import iconAccount from '@/assets/icon-account.png';
import iconPassword from '@/assets/icon-password.png';
import { LOCALSTORAGE_USER, LOCALSTORAGE_USER_INFO } from '@/constants';
import type { FormProps } from 'antd';
import type { Response } from '@/types/api';
import type { LoginParams, User } from '@/types/user';
import './loginForm.less';

type FieldType = {
  userName?: string;
  password?: string;
};

const LoginForm: React.FC = () => {
  const { setUser } = useAppContext();
  const navigate = useNavigate();

  const [form] = Form.useForm<LoginParams>();

  const { mutate, isLoading } = useMutation<Response<User>, any, LoginParams>({
    mutationFn: (credentials) => login(credentials),
    onSuccess(response) {
      const { Data, Message } = response;

      if (Data) {
        localStorage.setItem(LOCALSTORAGE_USER, Data.ApiToken || '');
        localStorage.setItem(LOCALSTORAGE_USER_INFO, JSON.stringify(Data));
        setUser(Data);
        navigate('/home', { replace: true });
        notification.success({ message: '登录成功' });
      } else {
        notification.error({
          message: Message || '登录失败',
        });
      }
    },
  });

  const onFinish: FormProps<LoginParams>['onFinish'] = (values) => {
    mutate(values);
  };

  return (
    <Form
      form={form}
      className="login-form"
      name="login"
      initialValues={{ remember: true }}
      onFinish={onFinish}
      autoComplete="off"
      validateTrigger="onBlur"
    >
      <Form.Item<FieldType>
        name="userName"
        rules={[
          { required: true, message: 'Please input your account!' },
          // {
          //   type: 'email',
          //   message: 'The input is not valid E-mail!',
          // },
        ]}
      >
        <Input
          allowClear
          placeholder="Admin Email Account"
          prefix={<img className="login-form-input-prefix" src={iconAccount} />}
        />
      </Form.Item>

      <Form.Item<FieldType>
        name="password"
        rules={[{ required: true, message: 'Please input your password!' }]}
      >
        <Input.Password
          allowClear
          prefix={
            <img className="login-form-input-prefix" src={iconPassword} />
          }
          placeholder="Password"
        />
      </Form.Item>

      <Form.Item>
        <CommonButton
          className="submit"
          type="primary"
          htmlType="submit"
          block
          shape="round"
          loading={isLoading}
        >
          登录
        </CommonButton>
      </Form.Item>
    </Form>
  );
};

export default LoginForm;
