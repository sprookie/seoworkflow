import React, { useEffect, useRef, useState } from 'react';
import axios from 'axios';
import { Linkedin, CheckCircle, Trash2, FileText } from 'lucide-react';
import { useLocation } from 'react-router-dom';

interface Connection {
  platform: string;
  connected: boolean;
  account_name?: string;
  expires_at?: string | null;
  expired?: boolean;
}

interface BrandProfileItem {
  id: number;
  name: string;
  created_at: string;
}

const SettingsPage: React.FC = () => {
  const [connections, setConnections] = useState<Connection[]>([]);
  const [brandProfiles, setBrandProfiles] = useState<BrandProfileItem[]>([]);
  const [loading, setLoading] = useState(false);
  const initializedRef = useRef(false);

  const [notionKey, setNotionKey] = useState('');
  const [notionPageId, setNotionPageId] = useState('');
  const [showNotionForm, setShowNotionForm] = useState(false);

  const [brandProfileName, setBrandProfileName] = useState('');
  const [brandProfileJson, setBrandProfileJson] = useState('');
  const [brandProfileSaving, setBrandProfileSaving] = useState(false);
  const location = useLocation();

  useEffect(() => {
    if (initializedRef.current) return;
    initializedRef.current = true;

    const ttlMs = 10 * 60 * 1000;
    const now = Date.now();
    let connectionsFresh = false;
    let profilesFresh = false;
    let forceRefreshConnections = false;

    try {
      const cachedConnections = localStorage.getItem('settings_social_connections');
      if (cachedConnections) setConnections(JSON.parse(cachedConnections));
      const connectionsTs = Number(localStorage.getItem('settings_social_connections_ts') || 0);
      forceRefreshConnections = localStorage.getItem('settings_social_connections_force_refresh') === '1';
      connectionsFresh = !forceRefreshConnections && Boolean(connectionsTs) && now - connectionsTs < ttlMs;

      const cachedProfiles = localStorage.getItem('settings_brand_profiles');
      if (cachedProfiles) setBrandProfiles(JSON.parse(cachedProfiles));
      const profilesTs = Number(localStorage.getItem('settings_brand_profiles_ts') || 0);
      profilesFresh = Boolean(profilesTs) && now - profilesTs < ttlMs;
    } catch {
    }

    if (forceRefreshConnections) {
      try {
        localStorage.removeItem('settings_social_connections_force_refresh');
      } catch {
      }
    }

    if (!connectionsFresh) fetchConnections();
    if (!profilesFresh) fetchBrandProfiles();
  }, []);

  useEffect(() => {
    if (location.pathname !== '/settings') return;
    const ttlMs = 10 * 60 * 1000;
    const now = Date.now();
    let connectionsFresh = false;
    let forceRefreshConnections = false;

    try {
      const connectionsTs = Number(localStorage.getItem('settings_social_connections_ts') || 0);
      forceRefreshConnections = localStorage.getItem('settings_social_connections_force_refresh') === '1';
      connectionsFresh = !forceRefreshConnections && Boolean(connectionsTs) && now - connectionsTs < ttlMs;
    } catch {
    }

    if (forceRefreshConnections) {
      try {
        localStorage.removeItem('settings_social_connections_force_refresh');
      } catch {
      }
    }

    if (!connectionsFresh) fetchConnections();
  }, [location.pathname]);

  const fetchConnections = async () => {
    try {
      const res = await axios.get('/api/images/api/social/connections');
      const data = Array.isArray(res.data) ? res.data : [];
      setConnections(data);
      localStorage.setItem('settings_social_connections', JSON.stringify(data));
      localStorage.setItem('settings_social_connections_ts', String(Date.now()));
    } catch (err) {
      console.error("Failed to fetch connections", err);
    }
  };

  const fetchBrandProfiles = async () => {
    try {
      const res = await axios.get('/api/images/api/brand-profiles');
      const data = Array.isArray(res.data) ? res.data : [];
      setBrandProfiles(data);
      localStorage.setItem('settings_brand_profiles', JSON.stringify(data));
      localStorage.setItem('settings_brand_profiles_ts', String(Date.now()));
    } catch (err) {
      console.error("Failed to fetch brand profiles", err);
    }
  };

  const handleDeleteBrandProfile = async (id: number) => {
    if (!confirm("Are you sure you want to delete this brand profile?")) return;
    try {
      await axios.delete(`/api/images/api/brand-profiles/${id}`);
      const next = brandProfiles.filter(p => p.id !== id);
      setBrandProfiles(next);
      localStorage.setItem('settings_brand_profiles', JSON.stringify(next));
    } catch (err) {
      console.error("Failed to delete brand profile", err);
      alert("Failed to delete brand profile");
    }
  };

  const parseBrandProfileJson = (raw: string) => {
    const trimmed = (raw || '').trim();
    if (!trimmed) return null;
    return JSON.parse(trimmed);
  };

  const handleCreateBrandProfile = async () => {
    const name = (brandProfileName || '').trim();
    if (!name) {
      alert("Please enter a brand profile name.");
      return;
    }

    let profile: any;
    try {
      profile = parseBrandProfileJson(brandProfileJson);
    } catch (e: any) {
      alert(e?.message || "Invalid JSON");
      return;
    }
    if (!profile || typeof profile !== 'object') {
      alert("Brand profile JSON must be an object.");
      return;
    }

    setBrandProfileSaving(true);
    try {
      await axios.post('/api/images/api/brand-profiles', { name, profile });
      setBrandProfileName('');
      setBrandProfileJson('');
      await fetchBrandProfiles();
    } catch (err: any) {
      console.error("Failed to create brand profile", err);
      alert(err.response?.data?.detail || err.message || "Failed to create brand profile");
    } finally {
      setBrandProfileSaving(false);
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

  const handleLinkedinDisconnect = async () => {
    if (!confirm("Disconnect LinkedIn?")) return;
    try {
      await axios.post('/api/images/auth/linkedin/disconnect');
      fetchConnections();
    } catch (err) {
      console.error(err);
      alert("Failed to disconnect LinkedIn");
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
  const linkedinConnection = getConnectionStatus('linkedin');
  const linkedinExpired = Boolean(linkedinConnection?.expired);
  const linkedinReady = Boolean(linkedinConnection && !linkedinExpired);

  return (
    <div className="max-w-4xl mx-auto">
      <h1 className="text-3xl font-bold text-gray-800 mb-2">Settings</h1>
      <p className="text-gray-500 mb-8">Manage your social media integrations and preferences.</p>

      <div className="bg-white rounded-xl shadow-sm border border-gray-100 overflow-hidden mb-8">
        <div className="p-6 border-b bg-gray-50">
          <h2 className="text-lg font-semibold text-gray-800">Brand Profiles</h2>
          <p className="text-sm text-gray-500">Manage your saved brand tones and profiles.</p>
        </div>
        <div className="p-6">
          <div className="p-4 bg-gray-50 rounded-lg border border-gray-200 space-y-3 mb-6">
            <div className="flex items-center justify-between">
              <div className="text-sm font-medium text-gray-700">Add Brand Profile</div>
              <button
                type="button"
                onClick={fetchBrandProfiles}
                className="text-xs px-2 py-1 rounded border bg-white hover:bg-gray-50"
              >
                Refresh
              </button>
            </div>
            <div className="space-y-2">
              <label className="block text-xs font-medium text-gray-600">Brand Profile Name</label>
              <input
                type="text"
                value={brandProfileName}
                onChange={(e) => setBrandProfileName(e.target.value)}
                className="w-full px-3 py-2 border rounded-lg focus:ring-2 focus:ring-blue-500 outline-none text-sm"
                placeholder="e.g. Brand Tone v1"
              />
            </div>
            <div className="space-y-2">
              <label className="block text-xs font-medium text-gray-600">Brand Profile JSON</label>
              <textarea
                value={brandProfileJson}
                onChange={(e) => setBrandProfileJson(e.target.value)}
                rows={8}
                spellCheck={false}
                className="w-full px-3 py-2 border rounded-lg focus:ring-2 focus:ring-blue-500 outline-none text-sm font-mono"
                placeholder='{"brand_name":"...","positioning":"..."}'
              />
            </div>
            <div className="flex justify-end">
              <button
                type="button"
                onClick={handleCreateBrandProfile}
                disabled={brandProfileSaving}
                className="px-3 py-2 rounded-lg text-white bg-gray-900 hover:bg-gray-800 disabled:opacity-60 text-sm font-medium"
              >
                {brandProfileSaving ? 'Saving...' : 'Save to Brand Library'}
              </button>
            </div>
          </div>

          {brandProfiles.length === 0 ? (
            <div className="text-center py-8 text-gray-500">
              <div className="mx-auto h-12 w-12 text-gray-300 mb-3 flex items-center justify-center">
                <FileText size={48} />
              </div>
              <p>No brand profiles saved yet.</p>
            </div>
          ) : (
            <div className="grid gap-4">
              {brandProfiles.map((profile) => (
                <div key={profile.id} className="flex items-center justify-between p-4 border rounded-lg hover:bg-gray-50 transition-colors">
                  <div className="flex items-center gap-4">
                    <div className="w-10 h-10 bg-indigo-100 rounded-lg flex items-center justify-center text-indigo-600">
                      <FileText size={20} />
                    </div>
                    <div>
                      <h3 className="font-medium text-gray-900">{profile.name}</h3>
                      <p className="text-xs text-gray-500">
                        Created: {profile.created_at ? new Date(profile.created_at).toLocaleDateString() : 'Unknown'}
                      </p>
                    </div>
                  </div>
                  <button 
                    onClick={() => handleDeleteBrandProfile(profile.id)}
                    className="p-2 text-gray-400 hover:text-red-600 hover:bg-red-50 rounded-full transition-colors"
                    title="Delete Profile"
                  >
                    <Trash2 size={18} />
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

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
                  {linkedinConnection ? (
                    linkedinExpired ? (
                      <span className="text-amber-600 flex items-center gap-1">
                        Session expired. Please reconnect.
                      </span>
                    ) : (
                      <span className="text-green-600 flex items-center gap-1">
                        <CheckCircle size={14} /> Connected as {linkedinConnection?.account_name}
                      </span>
                    )
                  ) : (
                    <span className="text-gray-400">Not connected</span>
                  )}
                </div>
              </div>
            </div>
            <div className="flex items-center gap-2">
              {linkedinConnection ? (
                <button
                  onClick={handleLinkedinDisconnect}
                  disabled={loading}
                  className="px-4 py-2 rounded-lg font-medium bg-gray-100 text-red-500 hover:bg-red-50 transition-colors"
                >
                  Disconnect
                </button>
              ) : null}
              <button
                onClick={() => handleConnect('linkedin')}
                disabled={loading || linkedinReady}
                className={`px-4 py-2 rounded-lg font-medium transition-colors ${
                  linkedinReady
                    ? 'bg-gray-100 text-gray-400 cursor-default'
                    : 'bg-blue-600 text-white hover:bg-blue-700'
                }`}
              >
                {linkedinConnection ? (linkedinExpired ? 'Reconnect' : 'Connected') : 'Connect'}
              </button>
            </div>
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
      

    </div>
  );
};

export default SettingsPage;
