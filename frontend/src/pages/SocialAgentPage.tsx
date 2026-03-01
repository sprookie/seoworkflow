import React, { useState, useEffect } from 'react';
import { motion } from 'framer-motion';
import { Play, Loader2, CheckCircle, AlertCircle, FileArchive, Calendar as CalendarIcon, Terminal } from 'lucide-react';
import axios from 'axios';
import { useAuth } from '../context/AuthContext';

interface SocialAgentPageProps {
  isActive?: boolean;
}

interface TraceEvent {
  ts: string;
  event_type: string;
  tool_name?: string;
  tool_input_preview?: string;
  tool_output_preview?: string;
  [key: string]: any;
}

export default function SocialAgentPage({ isActive }: SocialAgentPageProps) {
  const { token } = useAuth();
  const [file, setFile] = useState<File | null>(null);
  const [platforms, setPlatforms] = useState<string[]>(['linkedin', 'twitter']);
  const [startDate, setStartDate] = useState<string>('');
  const [name, setName] = useState<string>('');
  
  const [loading, setLoading] = useState(false);
  const [campaignId, setCampaignId] = useState<number | null>(null);
  const [status, setStatus] = useState<string>('idle'); // idle, pending, running, done, error
  const [events, setEvents] = useState<TraceEvent[]>([]);
  const [logs, setLogs] = useState<string>('');

  // 挂载时尝试加载最近的 Campaign
  useEffect(() => {
    if (!isActive || !token) return;
    
    const fetchLatestCampaign = async () => {
      try {
        const res = await axios.get('/api/social/campaigns', {
          headers: { Authorization: `Bearer ${token}` }
        });
        const campaigns = res.data.campaigns || [];
        if (campaigns.length > 0) {
          const latest = campaigns[0];
          setCampaignId(latest.id);
          setStatus(latest.status);
          
          // 顺便拉取一下 trace
          const traceRes = await axios.get(`/api/social/campaigns/${latest.id}/trace`, {
            headers: { Authorization: `Bearer ${token}` }
          });
          setEvents(traceRes.data.events || []);
          
          const campRes = await axios.get(`/api/social/campaigns/${latest.id}`, {
            headers: { Authorization: `Bearer ${token}` }
          });
          setLogs(campRes.data.agent_log || '');
        }
      } catch (err) {
        console.error("Failed to fetch latest campaign", err);
      }
    };
    
    // 只有在没 campaignId 时才去拉取最新的，防止覆盖正在运行的任务
    if (!campaignId) {
      fetchLatestCampaign();
    }
  }, [isActive, token, campaignId]);

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files[0]) {
      setFile(e.target.files[0]);
      if (!name) {
        setName(e.target.files[0].name.replace(/\.[^/.]+$/, ""));
      }
    }
  };

  const handlePlatformToggle = (platform: string) => {
    setPlatforms(prev => 
      prev.includes(platform) ? prev.filter(p => p !== platform) : [...prev, platform]
    );
  };

  const startAgent = async (useDemo: boolean = false) => {
    try {
      setLoading(true);
      setEvents([]);
      setLogs('');
      
      const headers = { Authorization: `Bearer ${token}` };
      let res;

      if (useDemo) {
        const params = new URLSearchParams();
        params.append('target_platforms', platforms.join(','));
        params.append('name', name || 'MECO Demo');
        if (startDate) params.append('start_date', startDate);
        
        res = await axios.post(`/api/social/campaigns/meco-demo?${params.toString()}`, {}, { headers });
      } else {
        if (!file) {
          alert('请先上传素材压缩包');
          setLoading(false);
          return;
        }
        
        const formData = new FormData();
        formData.append('file', file);
        
        const params = new URLSearchParams();
        params.append('name', name || file.name);
        params.append('target_platforms', platforms.join(','));
        if (startDate) params.append('start_date', startDate);
        
        res = await axios.post(`/api/social/campaigns/upload?${params.toString()}`, formData, { headers });
      }

      setCampaignId(res.data.campaign_id);
      setStatus(res.data.status);
    } catch (err: any) {
      alert('启动失败: ' + (err.response?.data?.detail || err.message));
      setStatus('error');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    let interval: NodeJS.Timeout;
    if (campaignId && isActive && (status === 'pending' || status === 'running')) {
      interval = setInterval(async () => {
        try {
          const headers = { Authorization: `Bearer ${token}` };
          const [campRes, traceRes] = await Promise.all([
            axios.get(`/api/social/campaigns/${campaignId}`, { headers }),
            axios.get(`/api/social/campaigns/${campaignId}/trace`, { headers })
          ]);
          
          setStatus(campRes.data.status);
          setLogs(campRes.data.agent_log || '');
          setEvents(traceRes.data.events || []);
          
          if (campRes.data.status === 'done' || campRes.data.status === 'error') {
            clearInterval(interval);
          }
        } catch (err) {
          console.error("轮询状态失败", err);
        }
      }, 3000);
    }
    return () => clearInterval(interval);
  }, [campaignId, isActive, status, token]);

  if (!isActive) return null;

  return (
    <div className="h-full flex flex-col gap-6 max-w-6xl mx-auto">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">社媒 Agent</h1>
          <p className="text-gray-500 mt-1">上传企业素材，由 AI Agent 自动分析并排期多平台社媒内容</p>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 h-full min-h-0">
        {/* Left Column: Config */}
        <div className="lg:col-span-1 flex flex-col gap-6 overflow-y-auto pr-2">
          {/* File Upload */}
          <div className="bg-white rounded-2xl p-6 shadow-sm border border-gray-100">
            <h2 className="text-lg font-semibold text-gray-900 mb-4">1. 素材包上传</h2>
            <div className="mb-4">
              <label className="block text-sm font-medium text-gray-700 mb-1">Campaign 名称</label>
              <input 
                type="text" 
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="例如：2026 Q1 产品推广"
                className="w-full px-4 py-2 border border-gray-200 rounded-xl focus:ring-2 focus:ring-[#F5C344] focus:border-transparent outline-none transition-all"
              />
            </div>
            
            <div className="border-2 border-dashed border-gray-200 rounded-xl p-6 flex flex-col items-center justify-center bg-gray-50 hover:bg-gray-100 transition-colors cursor-pointer relative">
              <input 
                type="file" 
                accept=".zip,.tar.gz" 
                onChange={handleFileChange}
                className="absolute inset-0 w-full h-full opacity-0 cursor-pointer"
              />
              <FileArchive className="w-8 h-8 text-gray-400 mb-2" />
              <p className="text-sm text-gray-600 font-medium">
                {file ? file.name : "点击或拖拽上传 .zip 素材包"}
              </p>
              <p className="text-xs text-gray-400 mt-1">支持 zip, tar.gz</p>
            </div>
          </div>

          {/* Config */}
          <div className="bg-white rounded-2xl p-6 shadow-sm border border-gray-100">
            <h2 className="text-lg font-semibold text-gray-900 mb-4">2. 排期配置</h2>
            
            <div className="mb-5">
              <label className="block text-sm font-medium text-gray-700 mb-2">目标平台</label>
              <div className="flex flex-wrap gap-2">
                {['linkedin', 'twitter', 'facebook', 'instagram'].map(p => (
                  <button
                    key={p}
                    onClick={() => handlePlatformToggle(p)}
                    className={`px-4 py-2 rounded-lg text-sm font-medium transition-all ${
                      platforms.includes(p) 
                        ? 'bg-[#1A1A1A] text-white' 
                        : 'bg-gray-100 text-gray-600 hover:bg-gray-200'
                    }`}
                  >
                    {p.charAt(0).toUpperCase() + p.slice(1)}
                  </button>
                ))}
              </div>
            </div>

            <div className="mb-5">
              <label className="block text-sm font-medium text-gray-700 mb-2">排期起始时间 (可选)</label>
              <div className="relative">
                <CalendarIcon className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
                <input 
                  type="datetime-local" 
                  value={startDate}
                  onChange={(e) => setStartDate(e.target.value)}
                  className="w-full pl-10 pr-4 py-2 border border-gray-200 rounded-xl focus:ring-2 focus:ring-[#F5C344] focus:border-transparent outline-none transition-all"
                />
              </div>
            </div>

            <div className="flex flex-col gap-3 mt-6">
              <button
                onClick={() => startAgent(false)}
                disabled={loading || status === 'running'}
                className="w-full flex items-center justify-center gap-2 py-3 bg-[#F5C344] text-black font-semibold rounded-xl hover:bg-[#E5B53C] transition-all disabled:opacity-50"
              >
                {loading || status === 'running' ? <Loader2 className="w-5 h-5 animate-spin" /> : <Play className="w-5 h-5" />}
                {status === 'running' ? 'Agent 执行中...' : '启动社媒 Agent'}
              </button>
              
              <button
                onClick={() => startAgent(true)}
                disabled={loading || status === 'running'}
                className="w-full flex items-center justify-center gap-2 py-3 bg-gray-900 text-white font-semibold rounded-xl hover:bg-black transition-all disabled:opacity-50"
              >
                使用 Meco Demo 素材测试
              </button>
            </div>
          </div>
        </div>

        {/* Right Column: Execution Trace */}
        <div className="lg:col-span-2 flex flex-col gap-4 bg-gray-900 rounded-2xl shadow-xl overflow-hidden border border-gray-800 relative">
          <div className="h-12 bg-gray-950 flex items-center px-4 border-b border-gray-800 sticky top-0 z-10">
            <Terminal className="w-4 h-4 text-[#F5C344] mr-2" />
            <span className="text-gray-300 font-mono text-sm">Agent Execution Trace</span>
            {status === 'running' && (
              <div className="ml-auto flex items-center">
                <span className="relative flex h-2 w-2 mr-2">
                  <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-[#F5C344] opacity-75"></span>
                  <span className="relative inline-flex rounded-full h-2 w-2 bg-[#F5C344]"></span>
                </span>
                <span className="text-[#F5C344] text-xs font-mono">Running</span>
              </div>
            )}
            {status === 'done' && (
              <div className="ml-auto flex items-center text-green-400 text-xs font-mono">
                <CheckCircle className="w-3 h-3 mr-1" />
                Completed
              </div>
            )}
            {status === 'error' && (
              <div className="ml-auto flex items-center text-red-400 text-xs font-mono">
                <AlertCircle className="w-3 h-3 mr-1" />
                Error
              </div>
            )}
          </div>
          
          <div className="flex-1 overflow-y-auto p-4 font-mono text-sm space-y-3">
            {events.length === 0 && !logs && (
              <div className="h-full flex items-center justify-center text-gray-600">
                Waiting for agent to start...
              </div>
            )}
            
            {events.map((ev, i) => (
              <motion.div 
                key={i} 
                initial={{ opacity: 0, x: -10 }} 
                animate={{ opacity: 1, x: 0 }}
                className="border-l-2 border-gray-700 pl-3 py-1"
              >
                <div className="flex items-center text-xs text-gray-500 mb-1">
                  <span>{new Date(ev.ts).toLocaleTimeString()}</span>
                  <span className="mx-2">|</span>
                  <span className={`px-1.5 py-0.5 rounded text-[10px] uppercase font-bold
                    ${ev.event_type === 'tool_start' ? 'bg-blue-900/30 text-blue-400' : ''}
                    ${ev.event_type === 'tool_end' ? 'bg-green-900/30 text-green-400' : ''}
                    ${ev.event_type === 'tool_error' ? 'bg-red-900/30 text-red-400' : ''}
                    ${ev.event_type === 'llm_start' ? 'bg-purple-900/30 text-purple-400' : ''}
                    ${ev.event_type === 'campaign_start' ? 'bg-yellow-900/30 text-yellow-400' : ''}
                    ${ev.event_type === 'campaign_done' ? 'bg-green-900/50 text-green-300' : ''}
                  `}>
                    {ev.event_type}
                  </span>
                </div>
                
                {ev.event_type === 'tool_start' && (
                  <div className="text-gray-300">
                    <span className="text-[#F5C344]">▶ Calling tool: </span>
                    <span className="font-semibold text-white">{ev.tool_name}</span>
                    {ev.tool_input_preview && (
                      <div className="mt-1 text-gray-500 text-xs bg-gray-950 p-2 rounded break-all whitespace-pre-wrap">
                        Input: {ev.tool_input_preview}
                      </div>
                    )}
                  </div>
                )}
                
                {ev.event_type === 'tool_end' && (
                  <div className="text-gray-400">
                    <span className="text-green-500">✓ Tool returned</span>
                    {ev.tool_output_preview && (
                      <div className="mt-1 text-gray-500 text-xs bg-gray-950 p-2 rounded break-all whitespace-pre-wrap max-h-32 overflow-y-auto">
                        Output: {ev.tool_output_preview}
                      </div>
                    )}
                  </div>
                )}

                {ev.event_type === 'campaign_done' && (
                  <div className="text-green-400 mt-2 font-bold">
                    ✨ Campaign Finished! {ev.post_count} posts scheduled.
                  </div>
                )}
                
                {ev.event_type === 'campaign_error' && (
                  <div className="text-red-400 mt-2 font-bold">
                    ❌ Error: {ev.error}
                  </div>
                )}
              </motion.div>
            ))}
            
            {logs && (
              <div className="mt-4 pt-4 border-t border-gray-800 text-gray-400 text-xs whitespace-pre-wrap">
                <div className="text-gray-500 mb-2 font-bold">Agent Logs:</div>
                {logs}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
