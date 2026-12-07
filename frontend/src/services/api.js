import axios from 'axios';
import { API_BASE_URL } from './runtimeConfig';

const api = axios.create({
  baseURL: API_BASE_URL
});

api.interceptors.request.use(config => {
  const token = localStorage.getItem('token');

  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }

  return config;
});

api.interceptors.response.use(
  response => response,
  error => {
    if (
      error.response?.status === 401 &&
      !location.pathname.startsWith('/login')
    ) {
      localStorage.clear();
      location.href = '/login';
    }

    return Promise.reject(error);
  }
);

export const errMsg = error =>
  error.response?.data?.message || 'Có lỗi xảy ra';

export default api;
