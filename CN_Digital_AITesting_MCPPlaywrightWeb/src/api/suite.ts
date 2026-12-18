import axiosInstance from './axiosInstance';

export const createOrUpdateSuite = async (params: any) => {
  const { data } = await axiosInstance.post('/Suite/CreateOrUpdate', params);
  return data.Data;
};

export const getSuite = async (id: any) => {
  const { data } = await axiosInstance.get('/Suite/Get', {
    params: { id },
  });
  return data.Data;
};
