import React, { useState, useEffect } from 'react';
import { motion } from 'framer-motion';
import { Play, Loader2, CheckCircle, AlertCircle, FileArchive, Calendar as CalendarIcon, Terminal, Square } from 'lucide-react';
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

interface DisplayStep {
  ts: string;
  kind: 'thought' | 'action' | 'done' | 'error';
  title: string;
  detail?: string;
}

const TOOL_LABELS: Record<string, string> = {
  // deepagents 常见内置工具
  ls: '查看目录结构',
  glob_search: '按模式查找文件',
  grep_search: '搜索关键内容',
  read_file: '读取文件内容',
  edit_file: '编辑文件',
  write_file: '写入文件',
  exec_shell: '执行命令',
  write_todos: '更新执行计划',
  // 业务工具
  parse_documents: '解析素材文档',
  generate_text_with_llm: '生成社媒文案',
  save_posts_to_db: '保存并排期到发布日历',
  get_campaign_posts: '核对已生成帖子',
};

function shortenText(input?: string, max = 120): string {
  if (!input) return '';
  const s = input.replace(/\s+/g, ' ').trim();
  if (s.length <= max) return s;
  return `${s.slice(0, max)}...`;
}

function parseThoughtFromLlmPreview(preview?: string): string | null {
  if (!preview) return null;
  const match = preview.match(/content='([\s\S]*?)'/);
  if (!match) return null;
  const raw = match[1].trim();
  if (!raw) return null;
  // 处理 trace 中常见的转义换行
  const normalized = raw.replace(/\\n/g, '\n').trim();
  return normalized || null;
}

function tryParseToolInput(input?: string): Record<string, any> | null {
  if (!input) return null;
  try {
    return JSON.parse(input);
  } catch {
    return null;
  }
}

function buildToolDetail(toolName: string, toolInputPreview?: string): string {
  const parsed = tryParseToolInput(toolInputPreview);
  if (toolName === 'write_todos' && parsed?.todos && Array.isArray(parsed.todos)) {
    const todos = parsed.todos
      .map((t: any) => (typeof t?.content === 'string' ? `- ${t.content}` : null))
      .filter(Boolean)
      .slice(0, 5)
      .join('\n');
    return todos || '';
  }
  return shortenText(toolInputPreview, 140);
}

function buildDisplaySteps(events: TraceEvent[]): DisplayStep[] {
  const steps: DisplayStep[] = [];
  let currentToolName = '';

  for (const ev of events) {
    if (ev.event_type === 'campaign_start') {
      steps.push({
        ts: ev.ts,
        kind: 'thought',
        title: '收到任务，开始分析目标与约束',
      });
      continue;
    }

    if (ev.event_type === 'llm_end') {
      const thought = parseThoughtFromLlmPreview(ev.response_preview);
      if (thought) {
        const last = steps[steps.length - 1];
        if (!last || last.kind !== 'thought' || last.title !== thought) {
          steps.push({ ts: ev.ts, kind: 'thought', title: thought });
        }
      }
      continue;
    }

    if (ev.event_type === 'tool_start') {
      const toolName = String(ev.tool_name || '');
      currentToolName = toolName;
      const friendly = TOOL_LABELS[toolName] || '执行业务步骤';
      steps.push({
        ts: ev.ts,
        kind: 'action',
        title: `${friendly}（${toolName || 'unknown_tool'}）`,
        detail: buildToolDetail(toolName, ev.tool_input_preview),
      });
      continue;
    }

    if (ev.event_type === 'tool_error') {
      const toolName = currentToolName || String(ev.tool_name || '');
      const friendly = TOOL_LABELS[toolName] || '业务步骤';
      steps.push({
        ts: ev.ts,
        kind: 'error',
        title: `${friendly}失败`,
        detail: shortenText(String(ev.error || ''), 140),
      });
      continue;
    }

    if (ev.event_type === 'campaign_done') {
      steps.push({
        ts: ev.ts,
        kind: 'done',
        title: `已生成并排期 ${ev.post_count || 0} 条社媒帖子`,
      });
      continue;
    }

    if (ev.event_type === 'campaign_error') {
      steps.push({
        ts: ev.ts,
        kind: 'error',
        title: '本次任务执行失败',
        detail: shortenText(String(ev.error || ''), 140),
      });
    }
  }

  return steps;
}

export default function SocialAgentPage({ isActive }: SocialAgentPageProps) {
  const { token } = useAuth();
  const [file, setFile] = useState<File | null>(null);
  const [platforms, setPlatforms] = useState<string[]>(['linkedin', 'twitter']);
  const [startDate, setStartDate] = useState<string>(() => {
    const now = new Date();
    now.setHours(10, 0, 0, 0);
    if (now.getTime() <= Date.now() + 5 * 60 * 1000) {
      now.setDate(now.getDate() + 1);
    }
    return new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
  });
  const [name, setName] = useState<string>('');
  
  const [loading, setLoading] = useState(false);
  const [campaignId, setCampaignId] = useState<number | null>(null);
  const [status, setStatus] = useState<string>('idle'); // idle, pending, running, done, error, stopped
  const [events, setEvents] = useState<TraceEvent[]>([]);
  const [logs, setLogs] = useState<string>('');
  const displaySteps = buildDisplaySteps(events);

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

  const stopAgent = async () => {
    if (!campaignId) return;
    try {
      setLoading(true);
      const headers = { Authorization: `Bearer ${token}` };
      const res = await axios.post(`/api/social/campaigns/${campaignId}/stop`, {}, { headers });
      setStatus(res.data.status || 'stopped');
    } catch (err: any) {
      alert('终止失败: ' + (err.response?.data?.detail || err.message));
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
          
          if (['done', 'error', 'stopped'].includes(campRes.data.status)) {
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

              {(status === 'pending' || status === 'running') && campaignId && (
                <button
                  onClick={stopAgent}
                  disabled={loading}
                  className="w-full flex items-center justify-center gap-2 py-3 bg-red-50 text-red-700 font-semibold rounded-xl hover:bg-red-100 transition-all disabled:opacity-50 border border-red-200"
                >
                  <Square className="w-4 h-4" />
                  手动终止当前任务
                </button>
              )}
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
            {status === 'stopped' && (
              <div className="ml-auto flex items-center text-orange-300 text-xs font-mono">
                <Square className="w-3 h-3 mr-1" />
                Stopped
              </div>
            )}
          </div>
          
          <div className="flex-1 overflow-y-auto p-4 font-mono text-sm space-y-3">
            {displaySteps.length === 0 && !logs && (
              <div className="h-full flex items-center justify-center text-gray-600">
                Waiting for agent to start...
              </div>
            )}
            
            {displaySteps.map((step, i) => (
              <motion.div 
                key={i} 
                initial={{ opacity: 0, x: -10 }} 
                animate={{ opacity: 1, x: 0 }}
                className="border-l-2 border-gray-700 pl-3 py-1"
              >
                <div className="flex items-center text-xs text-gray-500 mb-1">
                  <span>{new Date(step.ts).toLocaleTimeString()}</span>
                  <span className="mx-2">|</span>
                  <span className={`px-1.5 py-0.5 rounded text-[10px] font-bold
                    ${step.kind === 'thought' ? 'bg-purple-900/30 text-purple-400' : ''}
                    ${step.kind === 'action' ? 'bg-blue-900/30 text-blue-400' : ''}
                    ${step.kind === 'done' ? 'bg-green-900/50 text-green-300' : ''}
                    ${step.kind === 'error' ? 'bg-red-900/30 text-red-400' : ''}
                  `}>
                    {step.kind === 'thought' ? '思考' : ''}
                    {step.kind === 'action' ? '工具调用' : ''}
                    {step.kind === 'done' ? '已完成' : ''}
                    {step.kind === 'error' ? '异常' : ''}
                  </span>
                </div>
                <div
                  className={`${
                    step.kind === 'done'
                      ? 'text-green-300'
                      : step.kind === 'error'
                      ? 'text-red-300'
                      : 'text-gray-200'
                  }`}
                >
                  {step.title}
                </div>
                {step.detail && (
                  <div className="mt-1 text-gray-500 text-xs bg-gray-950 p-2 rounded break-all whitespace-pre-wrap">
                    {step.detail}
                  </div>
                )}
              </motion.div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
