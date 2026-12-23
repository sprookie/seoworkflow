import React, { useCallback, useEffect, useRef, useState } from 'react';
import axios from 'axios';
import { Send, Plus, Upload, Download, CheckCircle, XCircle, Square, FileText, Sparkles, Share2, Loader2 } from 'lucide-react';

interface ThreadItem {
  thread_id: string;
  title: string;
  status: string;
  run_status?: string | null;
  created_at: string;
}

interface MessageItem {
  role: string;
  content: string;
}

interface ArticleItem {
  id: number;
  title: string;
  slug?: string;
  main_keyword?: string;
  created_at: string;
}

interface InterruptItem {
  interrupt_id?: string;
  value?: any;
  action_requests?: any[];
}

const QUICK_PROMPTS = [
  { label: '写 SEO 博客', icon: <FileText className="w-4 h-4" />, text: '请围绕关键词「soil pH meter」写一篇 1500 词左右的英文 E-E-A-T 第一人称博客长文，写完后保存文章并告诉我 article_id 和 Markdown 导出方式。' },
  { label: '生成社媒帖子', icon: <Share2 className="w-4 h-4" />, text: '请根据我的品牌档案和已上传素材，为 LinkedIn 生成 7 条产品推广帖子并排期入库，给出 post_ids 与时间范围。' },
  { label: '博客改写社媒', icon: <Sparkles className="w-4 h-4" />, text: '请先写一篇关于土壤 pH 检测的 SEO 博客，再把这篇文章改写成 5 条 LinkedIn 帖子并排期入库。' },
];

function authHeaders(): Record<string, string> {
  const token = localStorage.getItem('token');
  return token ? { Authorization: `Bearer ${token}` } : {};
}

async function consumeSse(
  url: string,
  body: Record<string, any>,
  onEvent: (event: string, data: any) => void,
  signal?: AbortSignal,
): Promise<void> {
  const res = await fetch(url, {
    method: 'POST',
    headers: { ...authHeaders(), 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal,
  });
  if (!res.ok || !res.body) {
    let detail = `请求失败 (${res.status})`;
    try {
      const j = await res.json();
      detail = j.detail || detail;
    } catch { /* ignore */ }
    throw new Error(detail);
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder('utf-8');
  let buffer = '';
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split('\n\n');
    buffer = parts.pop() || '';
    for (const part of parts) {
      let event = 'message';
      let dataStr = '';
      for (const line of part.split('\n')) {
        if (line.startsWith('event:')) event = line.slice(6).trim();
        else if (line.startsWith('data:')) dataStr += line.slice(5).trim();
      }
      if (!dataStr) continue;
      try { onEvent(event, JSON.parse(dataStr)); } catch { /* ignore malformed */ }
    }
  }
}

const AgentChatPage: React.FC<{ isActive?: boolean }> = ({ isActive }) => {
  const [threads, setThreads] = useState<ThreadItem[]>([]);
  const [threadId, setThreadId] = useState<string>('');
  const [messages, setMessages] = useState<MessageItem[]>([]);
  const [interrupts, setInterrupts] = useState<InterruptItem[]>([]);
  const [articles, setArticles] = useState<ArticleItem[]>([]);
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const [steps, setSteps] = useState<string[]>([]);
  const [error, setError] = useState<string>('');
  const [activeRunId, setActiveRunId] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  const loadThreads = useCallback(async () => {
    try {
      const r = await axios.get('/api/agent/threads');
      setThreads(r.data.threads || []);
    } catch (e: any) { setError(e?.response?.data?.detail || e.message); }
  }, []);

  const loadArticles = useCallback(async () => {
    try {
      const r = await axios.get('/api/articles');
      setArticles(r.data || []);
    } catch { /* ignore */ }
  }, []);

  const loadMessages = useCallback(async (tid: string) => {
    if (!tid) return;
    try {
      const r = await axios.get(`/api/agent/threads/${tid}/messages`);
      setMessages(r.data.messages || []);
      setInterrupts(r.data.interrupts || []);
    } catch (e: any) { setError(e?.response?.data?.detail || e.message); }
  }, []);

  useEffect(() => {
    if (isActive !== false) {
      loadThreads();
      loadArticles();
    }
  }, [isActive, loadThreads, loadArticles]);

  useEffect(() => { bottomRef.current?.scrollIntoView({ behavior: 'smooth' }); }, [messages, steps, interrupts]);

  const createThread = async () => {
    setError('');
    try {
      const r = await axios.post('/api/agent/threads', { title: '新会话' });
      setThreadId(r.data.thread_id);
      setMessages([]);
      setInterrupts([]);
      setSteps([]);
      await loadThreads();
    } catch (e: any) { setError(e?.response?.data?.detail || e.message); }
  };

  const selectThread = async (tid: string) => {
    if (busy) return;
    setThreadId(tid);
    setError('');
    setSteps([]);
    await loadMessages(tid);
  };

  const handleEvents = (event: string, data: any) => {
    if (event === 'step') {
      setSteps((s) => [...s.slice(-5), data.node || 'step']);
    } else if (event === 'final') {
      setMessages((m) => [...m, { role: 'assistant', content: data.reply || '（已完成）' }]);
      setSteps([]);
      setActiveRunId(null);
      loadThreads();
      loadArticles();
    } else if (event === 'interrupt') {
      setInterrupts(data.interrupts || []);
      setSteps([]);
      setActiveRunId(null);
      loadThreads();
    } else if (event === 'error') {
      setError(data.message || 'Agent 执行出错');
      setSteps([]);
      setActiveRunId(null);
    } else if (event === 'cancelled') {
      setSteps([]);
      setActiveRunId(null);
      loadThreads();
    }
  };

  const sendMessage = async (text: string) => {
    if (!text.trim() || busy) return;
    let tid = threadId;
    if (!tid) {
      try {
        const r = await axios.post('/api/agent/threads', { title: text.slice(0, 40) });
        tid = r.data.thread_id;
        setThreadId(tid);
        await loadThreads();
      } catch (e: any) { setError(e?.response?.data?.detail || e.message); return; }
    }
    setInput('');
    setError('');
    setSteps([]);
    setMessages((m) => [...m, { role: 'user', content: text }]);
    setBusy(true);
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    try {
      await consumeSse(`/api/agent/threads/${tid}/stream`, { message: text }, handleEvents, ctrl.signal);
    } catch (e: any) {
      if (e.name !== 'AbortError') setError(e.message);
    } finally {
      setBusy(false);
      abortRef.current = null;
    }
  };

  const resumeWithDecision = async (type: 'approve' | 'reject') => {
    if (!threadId || busy) return;
    setBusy(true);
    setError('');
    setSteps([]);
    try {
      await consumeSse(`/api/agent/threads/${threadId}/resume`, {
        decisions: [{ type }],
        interrupt_id: interrupts[0]?.interrupt_id,
      }, handleEvents);
      setInterrupts([]);
    } catch (e: any) { setError(e.message); }
    finally { setBusy(false); }
  };

  const cancelCurrent = async () => {
    abortRef.current?.abort();
    if (activeRunId) {
      await axios.post(`/api/agent/runs/${activeRunId}/cancel`).catch(() => {});
    }
    setBusy(false);
    setActiveRunId(null);
    setSteps([]);
  };

  const uploadMaterial = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setError('');
    try {
      const fd = new FormData();
      fd.append('file', file);
      const r = await axios.post('/api/materials/upload', fd, { headers: { 'Content-Type': 'multipart/form-data' } });
      setMessages((m) => [...m, { role: 'system', content: `已解析并导入 ${r.data.parsed_count} 份素材文档：${file.name}` }]);
    } catch (err: any) { setError(err?.response?.data?.detail || err.message); }
    e.target.value = '';
  };

  return (
    <div className="flex gap-5 h-[calc(100vh-11rem)]">
      {/* 左栏：会话 + 文章 Markdown 导出 */}
      <div className="w-64 flex-shrink-0 flex flex-col gap-4">
        <button onClick={createThread} className="flex items-center justify-center gap-2 py-2.5 rounded-xl bg-[#1A1A1A] text-white text-sm font-medium hover:bg-black">
          <Plus className="w-4 h-4" /> 新建内容会话
        </button>
        <div className="flex-1 overflow-y-auto bg-white rounded-2xl border border-gray-100 p-3">
          <div className="text-xs font-semibold text-gray-400 mb-2 px-2">历史会话</div>
          {threads.map((t) => (
            <button key={t.thread_id} onClick={() => selectThread(t.thread_id)}
              className={`w-full text-left px-3 py-2 rounded-lg text-sm mb-1 truncate ${threadId === t.thread_id ? 'bg-[#F5C344]/30 font-medium' : 'hover:bg-gray-50 text-gray-700'}`}>
              {t.title || t.thread_id.slice(0, 16)}
            </button>
          ))}
        </div>
        <div className="bg-white rounded-2xl border border-gray-100 p-3 max-h-52 overflow-y-auto">
          <div className="text-xs font-semibold text-gray-400 mb-2 px-1">文章库 · Markdown 导出</div>
          {articles.length === 0 && <div className="text-xs text-gray-400 px-1">暂无文章</div>}
          {articles.map((a) => (
            <a key={a.id} href={`/api/articles/${a.id}/export`} download
              className="flex items-center justify-between gap-2 px-2 py-1.5 rounded-lg hover:bg-gray-50 text-xs text-gray-700">
              <span className="truncate">{a.title}</span>
              <Download className="w-3.5 h-3.5 flex-shrink-0 text-[#B8860B]" />
            </a>
          ))}
        </div>
      </div>

      {/* 主对话区 */}
      <div className="flex-1 bg-white rounded-2xl border border-gray-100 flex flex-col overflow-hidden">
        <div className="px-6 py-3 border-b border-gray-100 flex items-center justify-between">
          <div>
            <div className="font-semibold text-[#1A1A1A]">内容 Agent · 写作 / 社媒双专家</div>
            <div className="text-xs text-gray-400">SEO 长文与社媒帖子由两个独立 subagent 协作完成，文章可导出 Markdown</div>
          </div>
          <label className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-gray-200 text-xs cursor-pointer hover:bg-gray-50">
            <Upload className="w-3.5 h-3.5" /> 上传素材包
            <input type="file" className="hidden" accept=".zip,.tar.gz,.tgz,.pdf,.docx,.md,.txt,.html,.csv" onChange={uploadMaterial} />
          </label>
        </div>

        <div className="flex-1 overflow-y-auto px-6 py-5 space-y-4">
          {messages.length === 0 && (
            <div className="text-center pt-16">
              <div className="text-lg font-semibold text-[#1A1A1A] mb-2">开始一次内容任务</div>
              <div className="text-sm text-gray-400 mb-6">主 Agent 会按任务自动委派给 seo-writer 或 social-media 子代理</div>
              <div className="flex flex-wrap justify-center gap-2">
                {QUICK_PROMPTS.map((p) => (
                  <button key={p.label} onClick={() => sendMessage(p.text)}
                    className="flex items-center gap-2 px-4 py-2 rounded-xl border border-[#F5C344] bg-[#F5C344]/10 text-sm text-[#1A1A1A] hover:bg-[#F5C344]/25">
                    {p.icon} {p.label}
                  </button>
                ))}
              </div>
            </div>
          )}
          {messages.map((m, i) => (
            <div key={i} className={`flex ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}>
              <div className={`max-w-[82%] rounded-2xl px-4 py-3 text-sm whitespace-pre-wrap ${m.role === 'user' ? 'bg-[#1A1A1A] text-white' : m.role === 'system' ? 'bg-blue-50 text-blue-800' : 'bg-[#F5F3EE] text-[#1A1A1A]'}`}>
                {m.content}
              </div>
            </div>
          ))}
          {steps.length > 0 && (
            <div className="flex items-center gap-2 text-xs text-gray-400">
              <Loader2 className="w-3.5 h-3.5 animate-spin" /> 执行中：{steps.join(' → ')}
            </div>
          )}
          {interrupts.length > 0 && (
            <div className="rounded-xl border border-amber-300 bg-amber-50 p-4">
              <div className="text-sm font-semibold text-amber-900 mb-1">需要人工审批（HITL）</div>
              <div className="text-xs text-amber-800 mb-3 whitespace-pre-wrap">
                {JSON.stringify(interrupts.map((x) => x.action_requests?.map((r: any) => r.description || r.action?.name) || x.value), null, 2).slice(0, 1200)}
              </div>
              <div className="flex gap-2">
                <button onClick={() => resumeWithDecision('approve')} className="flex items-center gap-1 px-3 py-1.5 rounded-lg bg-green-600 text-white text-xs"><CheckCircle className="w-3.5 h-3.5" /> 批准并继续</button>
                <button onClick={() => resumeWithDecision('reject')} className="flex items-center gap-1 px-3 py-1.5 rounded-lg bg-gray-600 text-white text-xs"><XCircle className="w-3.5 h-3.5" /> 拒绝</button>
              </div>
            </div>
          )}
          {error && <div className="rounded-xl bg-red-50 border border-red-200 px-4 py-2 text-xs text-red-700">{error}</div>}
          <div ref={bottomRef} />
        </div>

        <div className="p-4 border-t border-gray-100 flex gap-2">
          <textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendMessage(input); } }}
            placeholder="输入写作或社媒任务，例如：写一篇 soil pH meter 博客，再生成 5 条 LinkedIn 帖子…"
            rows={2}
            className="flex-1 resize-none rounded-xl border border-gray-200 px-4 py-2.5 text-sm focus:outline-none focus:border-[#F5C344]"
          />
          {busy ? (
            <button onClick={cancelCurrent} className="px-4 rounded-xl bg-red-100 text-red-700 text-sm flex items-center gap-1"><Square className="w-4 h-4" /> 停止</button>
          ) : (
            <button onClick={() => sendMessage(input)} className="px-5 rounded-xl bg-[#F5C344] text-black text-sm font-medium hover:bg-[#F0B22B] flex items-center gap-1">
              <Send className="w-4 h-4" /> 发送
            </button>
          )}
        </div>
      </div>
    </div>
  );
};

export default AgentChatPage;
