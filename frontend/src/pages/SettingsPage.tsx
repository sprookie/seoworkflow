import React, { useEffect, useState } from 'react';
import axios from 'axios';
import { useAuth } from '../context/AuthContext';
import { Linkedin, Instagram, CheckCircle, XCircle, ExternalLink } from 'lucide-react';

interface Connection {
  platform: string;
  connected: boolean;
  account_name?: string;
}

const SettingsPage: React.FC = () => {
  const [connections, setConnections] = useState<Connection[]>([]);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    fetchConnections();
  }, []);

  const fetchConnections = async () => {
    try {
      const res = await axios.get('/api/images/api/social/connections');
      setConnections(res.data);
    } catch (err) {
      console.error("Failed to fetch connections", err);
    }
  };

  const handleConnect = async (platform: string) => {
    try {
      setLoading(true);
      const res = await axios.get(`/api/images/auth/${platform}/url`);
      // Redirect to auth URL
      window.location.href = res.data.url;
    } catch (err) {
      console.error(`Failed to get auth url for ${platform}`, err);
      alert("Failed to initiate connection");
    } finally {
      setLoading(false);
    }
  };

  const getConnectionStatus = (platform: string) => {
    const conn = connections.find(c => c.platform === platform);
    return conn;
  };

  return (
    <div className="max-w-4xl mx-auto">
      <h1 className="text-3xl font-bold text-gray-800 mb-2">Settings</h1>
      <p className="text-gray-500 mb-8">Manage your social media integrations and preferences.</p>

      <div className="bg-white rounded-xl shadow-sm border border-gray-100 overflow-hidden">
        <div className="p-6 border-b bg-gray-50">
          <h2 className="text-lg font-semibold text-gray-800">Social Accounts</h2>
          <p className="text-sm text-gray-500">Connect your accounts to enable automated publishing.</p>
        </div>
        
        <div className="divide-y">
          {/* LinkedIn */}
          <div className="p-6 flex items-center justify-between">
            <div className="flex items-center gap-4">
              <div className="w-12 h-12 bg-blue-100 rounded-full flex items-center justify-center text-blue-600">
                <Linkedin size={24} />
              </div>
              <div>
                <h3 className="font-medium text-gray-900">LinkedIn</h3>
                <div className="text-sm text-gray-500 flex items-center gap-2">
                  {getConnectionStatus('linkedin') ? (
                    <span className="text-green-600 flex items-center gap-1">
                      <CheckCircle size={14} /> Connected as {getConnectionStatus('linkedin')?.account_name}
                    </span>
                  ) : (
                    <span className="text-gray-400">Not connected</span>
                  )}
                </div>
              </div>
            </div>
            <button
              onClick={() => handleConnect('linkedin')}
              disabled={loading || !!getConnectionStatus('linkedin')}
              className={`px-4 py-2 rounded-lg font-medium transition-colors ${
                getConnectionStatus('linkedin')
                  ? 'bg-gray-100 text-gray-400 cursor-default'
                  : 'bg-blue-600 text-white hover:bg-blue-700'
              }`}
            >
              {getConnectionStatus('linkedin') ? 'Connected' : 'Connect'}
            </button>
          </div>

          {/* Instagram */}
          <div className="p-6 flex items-center justify-between">
            <div className="flex items-center gap-4">
              <div className="w-12 h-12 bg-pink-100 rounded-full flex items-center justify-center text-pink-600">
                <Instagram size={24} />
              </div>
              <div>
                <h3 className="font-medium text-gray-900">Instagram (via Facebook)</h3>
                <div className="text-sm text-gray-500 flex items-center gap-2">
                  {getConnectionStatus('instagram') ? (
                    <span className="text-green-600 flex items-center gap-1">
                      <CheckCircle size={14} /> Connected as {getConnectionStatus('instagram')?.account_name}
                    </span>
                  ) : (
                    <span className="text-gray-400">Not connected</span>
                  )}
                </div>
              </div>
            </div>
            <button
              onClick={() => handleConnect('instagram')}
              disabled={loading || !!getConnectionStatus('instagram')}
              className={`px-4 py-2 rounded-lg font-medium transition-colors ${
                getConnectionStatus('instagram')
                  ? 'bg-gray-100 text-gray-400 cursor-default'
                  : 'bg-pink-600 text-white hover:bg-pink-700'
              }`}
            >
              {getConnectionStatus('instagram') ? 'Connected' : 'Connect'}
            </button>
          </div>
        </div>
      </div>
      
      <div className="mt-8 bg-blue-50 border border-blue-200 rounded-lg p-4 text-sm text-blue-800">
          <strong>Note on Callbacks:</strong> Ensure your app callback URLs are configured in LinkedIn Developer Portal and Meta App Dashboard:
          <ul className="list-disc ml-5 mt-2 space-y-1">
              <li>LinkedIn Redirect URI: <code>http://localhost:5173/settings/callback/linkedin</code></li>
              <li>Instagram/Facebook Redirect URI: <code>http://localhost:5173/settings/callback/instagram</code></li>
          </ul>
      </div>
    </div>
  );
};

export default SettingsPage;
