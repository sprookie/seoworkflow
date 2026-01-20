import React, { useEffect, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import axios from 'axios';
import { Loader2 } from 'lucide-react';
import { useAuth } from '../context/AuthContext';

const AuthCallbackPage: React.FC<{ platform: string }> = ({ platform }) => {
  const navigate = useNavigate();
  const { token } = useAuth();
  const processedRef = useRef(false);

  useEffect(() => {
    // Prevent double execution in StrictMode
    if (processedRef.current) return;
    processedRef.current = true;

    const params = new URLSearchParams(window.location.search);
    const code = params.get('code');
    const err = params.get('error');
    const errDesc = params.get('error_description');
    
    if (err) {
      alert(`Failed to connect account: ${errDesc || err}`);
      navigate('/settings');
      return;
    }

    if (code) {
      handleCallback(code);
    } else {
      navigate('/settings');
    }
  }, []);

  const handleCallback = async (code: string) => {
    try {
      const formData = new FormData();
      formData.append('code', code);
      const storedToken = token || localStorage.getItem('token');
      const headers: Record<string, string> = {};
      if (storedToken) {
        headers.Authorization = `Bearer ${storedToken}`;
      }

      await axios.post(`/api/images/auth/${platform}/callback`, formData, {
        headers,
        withCredentials: true
      });
      try {
        localStorage.setItem('settings_social_connections_force_refresh', '1');
        localStorage.setItem('settings_social_connections_ts', '0');
      } catch {
      }
      navigate('/settings');
    } catch (err) {
      console.error("Auth callback failed", err);
      alert("Failed to connect account. Check console for details.");
      navigate('/settings');
    }
  };

  return (
    <div className="h-screen flex flex-col items-center justify-center bg-gray-50">
      <Loader2 className="w-10 h-10 animate-spin text-blue-600 mb-4" />
      <h2 className="text-xl font-medium text-gray-800">Connecting to {platform}...</h2>
    </div>
  );
};

export default AuthCallbackPage;
