import axiosInstance from './axiosInstance';
import type { Response } from '@/types/api';
import type { LoginParams, User } from '@/types/user';

export const login: (params: LoginParams) => Promise<Response<User>> = async (
  params,
) => {
  const { data } = await axiosInstance.post<Response<User>>(
    '/User/Login',
    null,
    {
      params,
    },
  );

  return data;
};
