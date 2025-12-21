import React, { useEffect, useRef } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import axios from 'axios';
import { Loader2 } from 'lucide-react';

const AuthCallbackPage: React.FC<{ platform: string }> = ({ platform }) => {
  const navigate = useNavigate();
  const processedRef = useRef(false);

  useEffect(() => {
    // Prevent double execution in StrictMode
    if (processedRef.current) return;
    processedRef.current = true;

    const params = new URLSearchParams(window.location.search);
    const code = params.get('code');
    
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
      
      await axios.post(`/api/images/auth/${platform}/callback`, formData);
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
