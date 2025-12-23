import React, { useEffect, useState } from 'react';
import axios from 'axios';
import { Linkedin, Instagram, CheckCircle } from 'lucide-react';

interface Connection {
  platform: string;
  connected: boolean;
  account_name?: string;
}

const SettingsPage: React.FC = () => {
  const [connections, setConnections] = useState<Connection[]>([]);
  const [loading, setLoading] = useState(false);

  const [notionKey, setNotionKey] = useState('');
  const [notionPageId, setNotionPageId] = useState('');
  const [showNotionForm, setShowNotionForm] = useState(false);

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

  const handleNotionConnect = async (e: React.FormEvent) => {
      e.preventDefault();
      setLoading(true);
      try {
          const formData = new FormData();
          formData.append('api_key', notionKey);
          formData.append('page_id', notionPageId);
          await axios.post('/api/images/auth/notion/save', formData);
          setShowNotionForm(false);
          setNotionKey('');
          setNotionPageId('');
          fetchConnections();
      } catch (err) {
          console.error("Failed to connect Notion", err);
          alert("Failed to connect Notion. Check API Key.");
      } finally {
          setLoading(false);
      }
  };

  const handleNotionDisconnect = async () => {
      if(!confirm("Disconnect Notion?")) return;
      try {
          await axios.post('/api/images/auth/notion/disconnect');
          fetchConnections();
      } catch (err) {
          console.error(err);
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

          {/* Notion */}
          <div className="p-6">
            <div className="flex items-center justify-between">
                <div className="flex items-center gap-4">
                <div className="w-12 h-12 bg-gray-100 rounded-full flex items-center justify-center text-gray-600">
                    <svg viewBox="0 0 24 24" fill="currentColor" className="w-6 h-6">
                        <path d="M4.459 4.208c.746.606 1.026.56 2.428.466l13.215-.793c.28 0 .047-.28.047-.653 0-.186-.047-.373-.093-.56-.187-.56-.607-.887-1.447-.887L6.046 2.293c-1.307.094-1.634.373-1.587 1.915zm3.174 4.572L5.859 21.75c-.093.84.28 1.167 1.073 1.167h8.865c1.026 0 1.307-.747 1.307-1.634V6.988c0-.7-.28-1.073-1.073-1.026L7.633 8.78z"/>
                    </svg>
                </div>
                <div>
                    <h3 className="font-medium text-gray-900">Notion</h3>
                    <div className="text-sm text-gray-500 flex items-center gap-2">
                    {getConnectionStatus('notion') ? (
                        <span className="text-green-600 flex items-center gap-1">
                        <CheckCircle size={14} /> Connected as {getConnectionStatus('notion')?.account_name}
                        </span>
                    ) : (
                        <span className="text-gray-400">Not connected</span>
                    )}
                    </div>
                </div>
                </div>
                {getConnectionStatus('notion') ? (
                    <button
                        onClick={handleNotionDisconnect}
                        className="px-4 py-2 rounded-lg font-medium bg-gray-100 text-red-500 hover:bg-red-50 transition-colors"
                    >
                        Disconnect
                    </button>
                ) : (
                    <button
                        onClick={() => setShowNotionForm(!showNotionForm)}
                        className="px-4 py-2 rounded-lg font-medium bg-gray-800 text-white hover:bg-gray-900 transition-colors"
                    >
                        {showNotionForm ? 'Cancel' : 'Connect'}
                    </button>
                )}
            </div>
            
            {showNotionForm && !getConnectionStatus('notion') && (
                <form onSubmit={handleNotionConnect} className="mt-4 p-4 bg-gray-50 rounded-lg border border-gray-200">
                    <div className="space-y-4">
                        <div>
                            <label className="block text-sm font-medium text-gray-700 mb-1">Integration Token (Secret)</label>
                            <input 
                                type="password" 
                                required
                                value={notionKey}
                                onChange={e => setNotionKey(e.target.value)}
                                className="w-full px-3 py-2 border rounded-md focus:ring-2 focus:ring-gray-200 outline-none"
                                placeholder="secret_..."
                            />
                        </div>
                        <div>
                            <label className="block text-sm font-medium text-gray-700 mb-1">Database/Page ID (Target)</label>
                            <input 
                                type="text" 
                                required
                                value={notionPageId}
                                onChange={e => setNotionPageId(e.target.value)}
                                className="w-full px-3 py-2 border rounded-md focus:ring-2 focus:ring-gray-200 outline-none"
                                placeholder="32-char ID or URL"
                            />
                            <p className="text-xs text-gray-500 mt-1">Copy from the URL of the page/database where you want posts to appear.</p>
                        </div>
                        <div className="flex justify-end">
                            <button 
                                type="submit" 
                                disabled={loading}
                                className="px-4 py-2 bg-gray-800 text-white rounded-lg hover:bg-gray-900 disabled:opacity-50"
                            >
                                {loading ? 'Verifying...' : 'Save Integration'}
                            </button>
                        </div>
                    </div>
                </form>
            )}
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
