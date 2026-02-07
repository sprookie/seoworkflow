import React, { useState } from 'react';
import axios from 'axios';
import { useAuth } from '../context/AuthContext';
import { useNavigate, Link } from 'react-router-dom';

const LoginPage: React.FC = () => {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const { login, sessionExpired, clearSessionExpired } = useAuth();
  const navigate = useNavigate();

  // 清除会话过期标记当用户开始输入
  const handleInputChange = () => {
    if (sessionExpired) {
      clearSessionExpired();
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const formData = new FormData();
      formData.append('username', username);
      formData.append('password', password);
      
      const res = await axios.post('/api/images/token', formData);
      login(res.data.access_token, res.data.refresh_token, username);
      navigate('/');
    } catch (err: any) {
      const detail = err?.response?.data?.detail || err?.message || 'Login failed';
      setError(detail);
    }
  };

  return (
    <div className="flex items-center justify-center h-screen bg-gray-100">
      <div className="bg-white p-8 rounded-xl shadow-md w-96">
        <h2 className="text-2xl font-bold mb-6 text-center text-gray-800">Login</h2>
        {sessionExpired && (
          <div className="bg-yellow-50 text-yellow-700 p-3 rounded mb-4 text-sm border border-yellow-200">
            Your session has expired. Please log in again.
          </div>
        )}
        {error && <div className="bg-red-50 text-red-500 p-3 rounded mb-4 text-sm">{error}</div>}
        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="block text-sm font-medium text-gray-700">Username</label>
            <input 
              type="text" 
              className="w-full border p-2 rounded mt-1"
              value={username}
              onChange={e => { setUsername(e.target.value); handleInputChange(); }}
              required
            />
          </div>
          <div>
            <label className="block text-sm font-medium text-gray-700">Password</label>
            <input 
              type="password" 
              className="w-full border p-2 rounded mt-1"
              value={password}
              onChange={e => { setPassword(e.target.value); handleInputChange(); }}
              required
            />
          </div>
          <button type="submit" className="w-full bg-blue-600 text-white p-2 rounded hover:bg-blue-700">
            Sign In
          </button>
        </form>
        <p className="mt-4 text-center text-sm text-gray-600">
          Don't have an account? <Link to="/register" className="text-blue-600">Register</Link>
        </p>
      </div>
    </div>
  );
};

export default LoginPage;
