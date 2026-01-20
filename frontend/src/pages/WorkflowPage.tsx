import React, { useState, useEffect, useRef } from 'react';
import axios from 'axios';
import { Play, Loader2, FileText, CheckCircle, Plus, Trash2, RefreshCw, Wand2, Image as ImageIcon, Download, Edit2, X, Eye, Code } from 'lucide-react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { useAuth } from '../context/AuthContext';

// --- Markdown Editor / Viewer Component ---
const MarkdownEditor: React.FC<{
  value: string;
  onChange?: (v: string) => void;
  placeholder?: string;
  readOnly?: boolean;
  defaultMode?: 'write' | 'preview';
  zhPreview?: string;
  className?: string;
}> = ({ value, onChange, placeholder, readOnly = false, defaultMode = 'write', zhPreview, className = '' }) => {
  const [mode, setMode] = useState<'write' | 'preview' | 'zh_preview'>(defaultMode);
  const hasZhPreview = Boolean((zhPreview || '').trim());

  // Dynamic classes based on mode
  // Write mode: Fixed height (passed via className or default), internal scroll
  // Preview mode: Auto height (grows with content) unless constrained, page scroll
  const containerClasses = `flex flex-col border rounded-lg bg-white shadow-sm ${
    mode === 'write' 
      ? `overflow-hidden ${className || 'h-[600px]'}` 
      : `overflow-auto ${className || 'min-h-[500px]'}`
  }`;

  const MarkdownPreview = ({ text }: { text: string }) => (
    <div className="p-8 prose prose-blue max-w-none prose-headings:font-bold prose-h1:text-3xl prose-h2:text-2xl prose-a:text-blue-600 hover:prose-a:underline break-words">
      <ReactMarkdown 
        remarkPlugins={[remarkGfm]}
        components={{
          img: ({node, ...props}) => <img {...props} className="max-w-full h-auto rounded-lg shadow-sm my-6 mx-auto" />,
          h1: ({node, ...props}) => <h1 {...props} className="text-3xl font-bold mt-8 mb-6 text-gray-900 border-b pb-2" />,
          h2: ({node, ...props}) => <h2 {...props} className="text-2xl font-bold mt-8 mb-4 text-gray-800" />,
          h3: ({node, ...props}) => <h3 {...props} className="text-xl font-bold mt-6 mb-3 text-gray-800" />,
          ul: ({node, ...props}) => <ul {...props} className="list-disc pl-6 my-4 space-y-2" />,
          ol: ({node, ...props}) => <ol {...props} className="list-decimal pl-6 my-4 space-y-2" />,
          li: ({node, ...props}) => <li {...props} className="text-gray-700 leading-relaxed" />,
          p: ({node, ...props}) => <p {...props} className="my-4 text-gray-700 leading-relaxed text-base" />,
          a: ({node, ...props}) => <a {...props} className="text-blue-600 hover:underline font-medium" target="_blank" rel="noopener noreferrer" />,
          table: ({node, ...props}) => <div className="overflow-x-auto my-6 border rounded-lg shadow-sm"><table {...props} className="min-w-full divide-y divide-gray-200" /></div>,
          th: ({node, ...props}) => <th {...props} className="px-4 py-3 bg-gray-50 text-left text-xs font-semibold text-gray-600 uppercase tracking-wider" />,
          td: ({node, ...props}) => <td {...props} className="px-4 py-3 whitespace-nowrap text-sm text-gray-600 border-t" />,
          blockquote: ({node, ...props}) => <blockquote {...props} className="border-l-4 border-blue-500 bg-blue-50 pl-4 py-2 italic text-gray-700 my-6 rounded-r-lg" />,
          code: ({node, ...props}) => {
              // @ts-ignore
              const inline = props.inline || !String(props.children).includes('\n');
              return inline 
                  ? <code {...props} className="bg-gray-100 px-1.5 py-0.5 rounded text-sm font-mono text-pink-500 font-medium" />
                  : <code {...props} className="block bg-gray-900 text-gray-100 p-4 rounded-lg overflow-x-auto font-mono text-sm my-6 shadow-md" />;
          }
        }}
      >
        {text}
      </ReactMarkdown>
    </div>
  );

  return (
    <div className={containerClasses}>
      <div className="bg-gray-50 border-b px-4 py-2 flex items-center gap-2 text-sm text-gray-600 justify-between flex-shrink-0">
        <div className="flex items-center gap-1 bg-gray-200 p-1 rounded-lg">
          <button
            onClick={() => setMode('write')}
            className={`flex items-center gap-2 px-3 py-1.5 rounded-md transition-all ${
              mode === 'write'
                ? 'bg-white text-blue-600 shadow-sm font-medium'
                : 'text-gray-500 hover:text-gray-700'
            }`}
          >
            <Code size={14} />
            {readOnly ? 'Source' : 'Write'}
          </button>
          <button
            onClick={() => setMode('preview')}
            className={`flex items-center gap-2 px-3 py-1.5 rounded-md transition-all ${
              mode === 'preview'
                ? 'bg-white text-blue-600 shadow-sm font-medium'
                : 'text-gray-500 hover:text-gray-700'
            }`}
          >
            <Eye size={14} />
            Preview
          </button>
          {hasZhPreview && (
            <button
              onClick={() => setMode('zh_preview')}
              className={`flex items-center gap-2 px-3 py-1.5 rounded-md transition-all ${
                mode === 'zh_preview'
                  ? 'bg-white text-blue-600 shadow-sm font-medium'
                  : 'text-gray-500 hover:text-gray-700'
              }`}
            >
              <Eye size={14} />
              中文预览
            </button>
          )}
        </div>
        
        {!readOnly && mode === 'write' && (
           <div className="text-xs text-gray-400 hidden sm:block">Markdown Supported</div>
        )}
      </div>

      <div className={`flex-1 bg-white relative ${mode === 'write' ? 'overflow-auto' : ''}`}>
        {mode === 'write' ? (
          <textarea
            value={value}
            onChange={(e) => onChange && onChange(e.target.value)}
            className="w-full h-full p-4 font-mono text-sm resize-none focus:outline-none focus:bg-blue-50/10 transition-colors min-h-[400px]"
            placeholder={placeholder}
            spellCheck={false}
            readOnly={readOnly}
          />
        ) : mode === 'preview' ? (
          <MarkdownPreview text={value} />
        ) : (
          <MarkdownPreview text={zhPreview || ''} />
        )}
      </div>

      {mode === 'write' && (
        <div className="bg-gray-50 border-t px-4 py-1 text-xs text-gray-400 text-right flex-shrink-0">
          {value.length} characters
        </div>
      )}
    </div>
  );
};

interface WorkflowInput {
  product_name: string;
  main_keyword: string;
  target_url: string;
  country: string;
  language: string;
  app_type: 'seo_blog' | 'linkedin';
  model_provider: 'google' | 'openai' | 'deepseek' | 'deepseek_chat' | 'google_flash' | 'openai_gpt5mini' | 'grok';
  // LinkedIn Specific
  linkedin_competitors?: string; // Comma separated
  target_audience_persona?: string;
  // Image Generation
  auto_generate_images: boolean;
  image_model_name?: 'google/gemini-3-pro-image-preview' | 'google/gemini-2.5-flash-image';
  reduce_ai_rate: boolean;
  // Brand Tone
  brand_mode: 'default' | 'auto' | 'saved' | 'custom';
  brand_profile_id?: number | null;
  brand_profile_name?: string;
  brand_profile_json?: string;
}

interface Thread {
  id: number;
  thread_id: string;
  product_name: string;
  app_type?: string;
  status: string;
  created_at: string;
}

type WorkflowPageProps = {
  isActive: boolean;
};

type BrandProfileItem = {
  id: number;
  name: string;
  profile: any;
  created_at: string;
  updated_at: string;
};

const WorkflowPage: React.FC<WorkflowPageProps> = ({ isActive }) => {
  const { token } = useAuth();
  const languageOptions = [
    { value: 'en', label: 'English' },
    { value: 'zh', label: '中文' },
    { value: 'ja', label: '日本語' },
    { value: 'ko', label: '한국어' },
    { value: 'es', label: 'Español' },
    { value: 'fr', label: 'Français' },
    { value: 'de', label: 'Deutsch' },
    { value: 'it', label: 'Italiano' },
    { value: 'pt', label: 'Português' }
  ] as const;
  const [threads, setThreads] = useState<Thread[]>([]);
  const [activeThreadId, setActiveThreadId] = useState<string | null>(null);
  const [input, setInput] = useState<WorkflowInput>({
    product_name: 'Yieryi',
    main_keyword: 'Smart Soil Tester',
    target_url: '',
    country: 'US',
    language: 'en',
    app_type: 'seo_blog',
    model_provider: 'deepseek',
    linkedin_competitors: '',
    target_audience_persona: 'Professional Gardeners, Agriculture Tech Enthusiasts',
    auto_generate_images: false,
    image_model_name: 'google/gemini-3-pro-image-preview',
    reduce_ai_rate: true,
    brand_mode: 'auto',
    brand_profile_id: null,
    brand_profile_name: '',
    brand_profile_json: ''
  });
  
  const [loading, setLoading] = useState(false);
  const [logs, setLogs] = useState<string[]>([]);
  const [result, setResult] = useState<any>(null);
  const [interrupt, setInterrupt] = useState<any>(null);
  const [userRevisionPrompt, setUserRevisionPrompt] = useState<string>('');
  const [editedArticle, setEditedArticle] = useState<string>("");
  const hasLoadedDraftRef = useRef(false);
  const eventSourceRef = useRef<EventSource | null>(null);
  const reconnectTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const reconnectAttemptRef = useRef(0);

  // Image Studio State
  const [imagePrompt, setImagePrompt] = useState('');
  const [selectedImageForEdit, setSelectedImageForEdit] = useState<string | null>(null);
  const [imageModelName, setImageModelName] = useState<'google/gemini-3-pro-image-preview' | 'google/gemini-2.5-flash-image'>('google/gemini-3-pro-image-preview');
  const [isGeneratingImage, setIsGeneratingImage] = useState(false);
  const [localImages, setLocalImages] = useState<string[]>([]);
  const [imageVersions, setImageVersions] = useState<Record<string, number>>({});
  const hasFetchedThreadsRef = useRef(false);
  const [isDocVisible, setIsDocVisible] = useState(() => {
    if (typeof document === 'undefined') return true;
    return document.visibilityState === 'visible';
  });
  const [brandProfiles, setBrandProfiles] = useState<BrandProfileItem[]>([]);
  const [brandProfilesLoading, setBrandProfilesLoading] = useState(false);
  const [brandProfileSaving, setBrandProfileSaving] = useState(false);
  const cacheTtlMs = 10 * 60 * 1000;

  // Load cache on mount
  useEffect(() => {
    try {
      const cachedThreads = localStorage.getItem('seo_workflow_threads');
      if (cachedThreads) {
        const parsed = JSON.parse(cachedThreads);
        if (Array.isArray(parsed)) {
          setThreads(parsed);
          if (!activeThreadId && parsed.length > 0 && parsed[0]?.thread_id) {
            setActiveThreadId(parsed[0].thread_id);
          }
        }
      }
      const cachedProfiles = localStorage.getItem('seo_workflow_brand_profiles');
      if (cachedProfiles) {
        setBrandProfiles(JSON.parse(cachedProfiles));
      }
    } catch (e) {
      console.error("Failed to load cache", e);
    }
  }, []);

  // Helper to get image URL with token
  const getImageFilename = (path: string) => {
    const tail = (path || '').split(/[\\/]/).pop() || '';
    return tail.split('?')[0].split('#')[0];
  };

  const getImageUrl = (path: string) => {
    const filename = getImageFilename(path);
    if (!filename) return '';
    const qs = new URLSearchParams();
    const version = imageVersions[path];
    if (typeof version === 'number') qs.set('v', String(version));
    const query = qs.toString();
    return `/api/images/image/${filename}${query ? `?${query}` : ''}`;
  };

  const getUniqueImagesByFilename = (images: string[]) => {
    const byName = new Map<string, string>();
    for (const img of images) {
      const key = getImageFilename(img).toLowerCase();
      if (!key) continue;
      if (!byName.has(key)) byName.set(key, img);
    }
    return Array.from(byName.values());
  };

  const galleryImages = getUniqueImagesByFilename([...(localImages || []), ...((result?.generated_images || []) as string[])]);

  const handleImageGenerate = async () => {
    if (!imagePrompt) return;
    setIsGeneratingImage(true);
    try {
        const inputs = [];
        if (selectedImageForEdit) {
            inputs.push(selectedImageForEdit);
        }
        
        const res = await axios.post('/api/images/generate', {
            prompt: imagePrompt,
            input_images: inputs,
            model_name: imageModelName
        });
        
        const newImages = res.data.images;
        const now = Date.now();
        setImageVersions(prev => {
            const next = { ...prev };
            for (const p of newImages) {
                next[p] = now;
            }
            return next;
        });
        setLocalImages(prev => {
            const merged = [...newImages, ...prev];
            return Array.from(new Set(merged));
        });
    } catch (err: any) {
        console.error("Image generation failed", err);
        alert(`Generation failed: ${err.response?.data?.detail || err.message}`);
    } finally {
        setIsGeneratingImage(false);
    }
  };
  


  useEffect(() => {
    if (typeof document === 'undefined') return;
    const handler = () => setIsDocVisible(document.visibilityState === 'visible');
    document.addEventListener('visibilitychange', handler);
    return () => document.removeEventListener('visibilitychange', handler);
  }, []);

  useEffect(() => {
    if (!isActive || !isDocVisible || hasFetchedThreadsRef.current) return;
    try {
      const ts = Number(localStorage.getItem('seo_workflow_threads_ts') || 0);
      const fresh = Boolean(ts) && Date.now() - ts < cacheTtlMs;
      const cached = localStorage.getItem('seo_workflow_threads');
      if (fresh && cached) {
        hasFetchedThreadsRef.current = true;
        return;
      }
    } catch {
    }
    hasFetchedThreadsRef.current = true;
    fetchThreads();
  }, [isActive, isDocVisible, token]);

  useEffect(() => {
    if (activeThreadId && activeThreadId !== 'new') {
      setLogs([]);
      setResult(null);
      setInterrupt(null);
      setEditedArticle("");
      hasLoadedDraftRef.current = false;
    }
  }, [activeThreadId]);

  useEffect(() => {
    if (activeThreadId !== 'new') return;
    try {
      const ts = Number(localStorage.getItem('seo_workflow_brand_profiles_ts') || 0);
      const fresh = Boolean(ts) && Date.now() - ts < cacheTtlMs;
      const cached = localStorage.getItem('seo_workflow_brand_profiles');
      if (fresh && cached) return;
    } catch {
    }
    fetchBrandProfiles();
  }, [activeThreadId, token]);

  const fetchBrandProfiles = async () => {
    if (!token) return;
    setBrandProfilesLoading(true);
    try {
      const res = await axios.get('/api/images/api/brand-profiles');
      const data = Array.isArray(res.data) ? res.data : [];
      setBrandProfiles(data);
      localStorage.setItem('seo_workflow_brand_profiles', JSON.stringify(data));
      localStorage.setItem('seo_workflow_brand_profiles_ts', String(Date.now()));
    } catch (err) {
      console.error("Failed to fetch brand profiles", err);
    } finally {
      setBrandProfilesLoading(false);
    }
  };

  const parseBrandProfileJson = (raw: string) => {
    const trimmed = (raw || '').trim();
    if (!trimmed) return null;
    return JSON.parse(trimmed);
  };

  const isUserRevisionInterrupt = (it: any) => {
    if (!it || typeof it !== 'object') return false;
    if (it.type === 'user_revision') return true;
    const msg = typeof it.msg === 'string' ? it.msg : '';
    return msg.includes('修改要求') || msg.includes('留空则直接进入下一步') || msg.includes('输入修改要求');
  };

  const handleSaveBrandProfile = async () => {
    const name = (input.brand_profile_name || '').trim();
    if (!name) {
      alert("Please enter a brand profile name.");
      return;
    }
    let profile: any;
    try {
      profile = parseBrandProfileJson(input.brand_profile_json || '');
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
      const res = await axios.post('/api/images/api/brand-profiles', { name, profile });
      const created = res.data as BrandProfileItem;
      await fetchBrandProfiles();
      setInput(prev => ({
        ...prev,
        brand_mode: 'saved',
        brand_profile_id: created?.id ?? prev.brand_profile_id
      }));
    } catch (err: any) {
      console.error("Failed to save brand profile", err);
      alert(err.response?.data?.detail || err.message || "Failed to save brand profile");
    } finally {
      setBrandProfileSaving(false);
    }
  };

  const applyThreadSnapshot = (threadId: string, snapshot: any) => {
    const { values, interrupt: interruptData, status } = snapshot || {};

    if (status) {
      setThreads(prev => prev.map(t => (t.thread_id === threadId ? { ...t, status } : t)));
    }

    if (values) {
      if (Array.isArray(values.logs) && values.logs.length > 0) {
        setLogs(prev => (values.logs.length >= prev.length ? (values.logs as string[]) : prev));
      }
      if (values.final_article && !interruptData) {
        setResult(values);
      }
    }

    if (interruptData) {
      setInterrupt(interruptData);
      if (isUserRevisionInterrupt(interruptData)) {
        setUserRevisionPrompt('');
      } else if (!hasLoadedDraftRef.current) {
        setEditedArticle(interruptData.current_draft || "");
        hasLoadedDraftRef.current = true;
      }
    } else {
      setInterrupt(null);
    }
  };

  const stopStateStream = () => {
    if (reconnectTimeoutRef.current) {
      clearTimeout(reconnectTimeoutRef.current);
      reconnectTimeoutRef.current = null;
    }
    reconnectAttemptRef.current = 0;
    if (eventSourceRef.current) {
      eventSourceRef.current.close();
      eventSourceRef.current = null;
    }
  };

  const startStateStream = (threadId: string) => {
    stopStateStream();
    const url = `/api/images/workflow/stream/${encodeURIComponent(threadId)}`;
    const es = new EventSource(url, { withCredentials: true });
    eventSourceRef.current = es;

    es.addEventListener('state', (evt: MessageEvent) => {
      try {
        const payload = JSON.parse(evt.data);
        const snapshot = payload?.data;
        applyThreadSnapshot(threadId, snapshot);
        const statusVal = snapshot?.status;
        if (statusVal === "completed" || statusVal === "error" || statusVal === "stopped" || statusVal === "not_found") {
          stopStateStream();
        }
      } catch {
      }
    });

    es.addEventListener('ping', () => {
      reconnectAttemptRef.current = 0;
    });

    es.onerror = () => {
      if (!isActive || !isDocVisible) return;
      if (eventSourceRef.current !== es) return;
      es.close();
      eventSourceRef.current = null;

      const attempt = reconnectAttemptRef.current + 1;
      reconnectAttemptRef.current = attempt;
      const delayMs = Math.min(15000, 1000 * Math.pow(2, Math.min(6, attempt)));

      if (reconnectTimeoutRef.current) clearTimeout(reconnectTimeoutRef.current);
      reconnectTimeoutRef.current = setTimeout(() => {
        if (!isActive || !isDocVisible) return;
        if (activeThreadId === threadId) startStateStream(threadId);
      }, delayMs);
    };
  };

  useEffect(() => {
    if (!activeThreadId || activeThreadId === 'new' || !isActive || !isDocVisible) {
      stopStateStream();
      return;
    }
    fetchThreadState(activeThreadId);
    startStateStream(activeThreadId);

    return () => stopStateStream();
  }, [activeThreadId, isActive, isDocVisible, token]);

  const fetchThreads = async () => {
    try {
      const res = await axios.get('/api/images/api/threads');
      const data = Array.isArray(res.data) ? res.data : [];
      setThreads(data);
      localStorage.setItem('seo_workflow_threads', JSON.stringify(data));
      localStorage.setItem('seo_workflow_threads_ts', String(Date.now()));
      if (data.length > 0 && !activeThreadId) {
        setActiveThreadId(data[0].thread_id);
      }
    } catch (err) {
      console.error("Failed to fetch threads", err);
    }
  };

  const fetchThreadState = async (threadId: string) => {
    try {
      const res = await axios.get(`/api/images/workflow/state/${threadId}`);
      applyThreadSnapshot(threadId, res.data);

    } catch (err) {
      console.error("Failed to fetch thread state", err);
    }
  };

  const handleCreateThread = async () => {
    if (threads.filter(t => t.status === 'active').length >= 3) {
      alert("Maximum 3 active threads allowed.");
      return;
    }

    let resolvedBrandProfile: any | undefined;
    let resolvedBrandProfileId: number | undefined;
    let autoBrandProfile = false;

    if (input.brand_mode === 'auto') {
      autoBrandProfile = true;
    } else if (input.brand_mode === 'saved') {
      if (!input.brand_profile_id) {
        alert("Please select a saved brand profile.");
        return;
      }
      resolvedBrandProfileId = input.brand_profile_id;
    } else if (input.brand_mode === 'custom') {
      try {
        const parsed = parseBrandProfileJson(input.brand_profile_json || '');
        if (!parsed || typeof parsed !== 'object') {
          alert("Brand profile JSON must be an object.");
          return;
        }
        resolvedBrandProfile = parsed;
      } catch (e: any) {
        alert(e?.message || "Invalid JSON");
        return;
      }
    }
    
    setLoading(true);
    try {
      const fallbackUuidV4 = () =>
        'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
          const r = Math.floor(Math.random() * 16);
          const v = c === 'x' ? r : (r & 0x3) | 0x8;
          return v.toString(16);
        });

      const threadId = globalThis.crypto?.randomUUID?.() ?? fallbackUuidV4();

      // 1. Create Thread in DB (User's preferred method)
      await axios.post('/api/images/api/threads', {
        thread_id: threadId,
        product_name: input.product_name,
        app_type: input.app_type,
        model_provider: input.model_provider
      });

      // 2. Start Workflow via Backend (Async, don't await result to avoid blocking UI)
      const payload: any = {
        thread_id: threadId,
        product_name: input.product_name,
        main_keyword: input.main_keyword,
        country: input.country,
        language: input.language,
        model_provider: input.model_provider,
        app_type: input.app_type,
        auto_generate_images: input.auto_generate_images,
        image_model_name: input.image_model_name,
        reduce_ai_rate: input.reduce_ai_rate,
        auto_brand_profile: autoBrandProfile
      };

      const targetUrl = (input.target_url || '').trim();
      if (targetUrl) payload.target_url = targetUrl;

      if (resolvedBrandProfileId) {
        payload.brand_profile_id = resolvedBrandProfileId;
      }
      if (resolvedBrandProfile) {
        payload.brand_profile = resolvedBrandProfile;
      }

      if (input.app_type === 'linkedin') {
          payload.linkedin_competitors = input.linkedin_competitors ? input.linkedin_competitors.split(',').map(s => s.trim()) : [];
          payload.target_audience_persona = input.target_audience_persona;
      }

      axios.post('/api/images/workflow/start', payload).catch(err => console.error("Workflow start background error:", err));

      // Immediate UI update
      await fetchThreads();
      setActiveThreadId(threadId);
      
    } catch (err: any) {
      console.error(err);
      alert(err.response?.data?.detail || err.message || "Failed to create task");
    } finally {
      setLoading(false);
    }
  };

  const handleResume = async () => {
      if (!activeThreadId) return;
      try {
          await axios.post(`/api/images/workflow/resume`, {
              thread_id: activeThreadId,
              final_article: editedArticle
          });
          setInterrupt(null); 

          if (isActive && isDocVisible) {
            fetchThreadState(activeThreadId);
            startStateStream(activeThreadId);
          }
      } catch (err) {
          console.error("Failed to resume", err);
          alert("Failed to resume workflow");
      }
  };

  const handleUserRevisionResume = async (promptOverride?: string) => {
    if (!activeThreadId) return;
    try {
      const promptValue = (promptOverride !== undefined ? promptOverride : userRevisionPrompt) || "";
      await axios.post(`/api/images/workflow/resume`, {
        thread_id: activeThreadId,
        user_revision_prompt: promptValue
      });
      setInterrupt(null);
      setUserRevisionPrompt('');

      if (isActive && isDocVisible) {
        fetchThreadState(activeThreadId);
        startStateStream(activeThreadId);
      }
    } catch (err) {
      console.error("Failed to resume user revision", err);
      alert("Failed to resume workflow");
    }
  };

  const handleStop = async () => {
    if (!activeThreadId) return;
    if (!confirm("Are you sure you want to stop this task?")) return;
    
    try {
      await axios.post(`/api/images/workflow/stop`, {
        thread_id: activeThreadId
      });
      fetchThreads();
      fetchThreadState(activeThreadId);
    } catch (err) {
      console.error("Failed to stop", err);
      alert("Failed to stop workflow");
    }
  };

  const handleDeleteThread = async (e: React.MouseEvent, tId: string) => {
    e.stopPropagation();
    if (confirm("Are you sure?")) {
      await axios.delete(`/api/images/api/threads/${tId}`);
      if (activeThreadId === tId) setActiveThreadId(null);
      fetchThreads();
    }
  };

  const isUserRevision = isUserRevisionInterrupt(interrupt);

  return isActive ? (
    <div className="max-w-7xl mx-auto min-h-screen flex flex-col pb-20">
      <div className="mb-6 flex justify-between items-center pt-6 sticky top-0 bg-white/90 backdrop-blur-sm z-10 px-4 py-4 border-b border-transparent">
        <div>
          <h2 className="text-2xl font-bold text-gray-800">SEO Blog Generation Workflow</h2>
          <p className="text-gray-500">Manage concurrent content generation tasks</p>
        </div>
        <button 
          onClick={() => setActiveThreadId('new')}
          className="bg-blue-600 text-white px-4 py-2 rounded-lg flex items-center gap-2 hover:bg-blue-700 shadow-sm"
        >
          <Plus size={18} /> New Task
        </button>
      </div>

      <div className="flex-1 grid grid-cols-12 gap-8 relative px-4">
        {/* Sidebar: Threads List (Sticky) */}
        <div className="col-span-3 sticky top-24 self-start max-h-[calc(100vh-8rem)] bg-white rounded-xl shadow-sm border border-gray-100 flex flex-col overflow-hidden">
          <div className="p-4 border-b bg-gray-50 font-medium text-gray-700 flex justify-between items-center">
            <span>Tasks ({threads.length})</span>
            <button onClick={fetchThreads} className="text-gray-500 hover:text-blue-600">
              <RefreshCw size={16} />
            </button>
          </div>
          <div className="overflow-y-auto flex-1 p-2 space-y-2">
            {threads.map(t => (
              <div 
                key={t.id}
                onClick={() => setActiveThreadId(t.thread_id)}
                className={`p-3 rounded-lg cursor-pointer border transition-all ${
                  activeThreadId === t.thread_id 
                    ? 'bg-blue-50 border-blue-200 shadow-sm' 
                    : 'hover:bg-gray-50 border-transparent'
                }`}
              >
                <div className="flex justify-between items-start">
                  <h4 className="font-semibold text-gray-800 truncate">{t.product_name}</h4>
                  <button 
                    onClick={(e) => handleDeleteThread(e, t.thread_id)}
                    className="text-gray-400 hover:text-red-500"
                  >
                    <Trash2 size={14} />
                  </button>
                </div>
                <div className="text-xs text-gray-500 mt-1 flex justify-between">
                  <span>{t.app_type === 'linkedin' ? 'LinkedIn' : 'SEO Blog'}</span>
                  <span>{t.status}</span>
                </div>
                <div className="text-xs text-gray-400 font-mono mt-1 truncate flex justify-between">
                  <span>ID: {t.thread_id.slice(0, 8)}...</span>
                  <span>{new Date(t.created_at).toLocaleDateString()}</span>
                </div>
              </div>
            ))}
            
            {activeThreadId === 'new' && (
               <div className="p-3 rounded-lg bg-green-50 border border-green-200">
                 <span className="text-sm font-medium text-green-700">Configuring New Task...</span>
               </div>
            )}
          </div>
        </div>

        {/* Main Content */}
        <div className="col-span-9 flex flex-col gap-8">
          
          {activeThreadId === 'new' ? (
            /* New Task Configuration */
            <div className="bg-white p-8 rounded-xl shadow-sm border border-gray-100 max-w-2xl mx-auto w-full">
                  <h3 className="text-xl font-bold text-gray-800 mb-6">Configure New Generation Task</h3>
                  <div className="space-y-4">
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">Application Scenario</label>
                  <div className="grid grid-cols-2 gap-3">
                    <button
                      className={`flex items-center justify-center p-3 border rounded-lg transition-all ${
                        input.app_type === 'seo_blog' 
                          ? 'border-blue-500 bg-blue-50 text-blue-700 ring-1 ring-blue-500' 
                          : 'border-gray-200 hover:border-gray-300 text-gray-600'
                      }`}
                      onClick={() => setInput({...input, app_type: 'seo_blog'})}
                    >
                      <span className="font-medium">SEO Blog Post</span>
                    </button>
                    <button
                      className={`flex items-center justify-center p-3 border rounded-lg transition-all ${
                        input.app_type === 'linkedin' 
                          ? 'border-blue-500 bg-blue-50 text-blue-700 ring-1 ring-blue-500' 
                          : 'border-gray-200 hover:border-gray-300 text-gray-600'
                      }`}
                      onClick={() => setInput({...input, app_type: 'linkedin'})}
                    >
                      <span className="font-medium">LinkedIn Smart Content</span>
                    </button>
                  </div>
                </div>

                {input.app_type === 'linkedin' && (
                  <div className="p-4 bg-indigo-50 rounded-lg border border-indigo-100 space-y-4">
                     <h4 className="text-sm font-semibold text-indigo-800">LinkedIn Strategy Inputs</h4>
                     <div>
                        <label className="block text-xs font-medium text-indigo-700 mb-1">Competitor URLs (Comma separated)</label>
                        <input 
                          type="text" 
                          value={input.linkedin_competitors || ''}
                          onChange={(e) => setInput({...input, linkedin_competitors: e.target.value})}
                          placeholder="https://linkedin.com/company/comp1, ..."
                          className="w-full px-3 py-2 border border-indigo-200 rounded-md focus:ring-2 focus:ring-indigo-500 outline-none text-sm"
                        />
                     </div>
                     <div>
                        <label className="block text-xs font-medium text-indigo-700 mb-1">Target Audience Persona</label>
                        <textarea 
                          value={input.target_audience_persona || ''}
                          onChange={(e) => setInput({...input, target_audience_persona: e.target.value})}
                          placeholder="e.g. CTOs in Manufacturing, looking for cost reduction..."
                          rows={2}
                          className="w-full px-3 py-2 border border-indigo-200 rounded-md focus:ring-2 focus:ring-indigo-500 outline-none text-sm resize-none"
                        />
                     </div>
                  </div>
                )}

                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">Product Name</label>
                  <input 
                    type="text" 
                    value={input.product_name}
                    onChange={(e) => setInput({...input, product_name: e.target.value})}
                    className="w-full px-3 py-2 border rounded-lg focus:ring-2 focus:ring-blue-500 outline-none"
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">Main Keyword</label>
                  <input 
                    type="text" 
                    value={input.main_keyword}
                    onChange={(e) => setInput({...input, main_keyword: e.target.value})}
                    className="w-full px-3 py-2 border rounded-lg focus:ring-2 focus:ring-blue-500 outline-none"
                  />
                </div>

                {input.app_type === 'seo_blog' && (
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-1">Target URL (Optional)</label>
                    <input
                      type="url"
                      value={input.target_url}
                      onChange={(e) => setInput({ ...input, target_url: e.target.value })}
                      placeholder="https://example.com/product-page"
                      className="w-full px-3 py-2 border rounded-lg focus:ring-2 focus:ring-blue-500 outline-none"
                    />
                  </div>
                )}
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-1">Country</label>
                    <input 
                      type="text" 
                      value={input.country}
                      onChange={(e) => setInput({...input, country: e.target.value})}
                      className="w-full px-3 py-2 border rounded-lg focus:ring-2 focus:ring-blue-500 outline-none"
                    />
                  </div>
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-1">Language</label>
                    <select 
                      value={input.language}
                      onChange={(e) => setInput({...input, language: e.target.value})}
                      className="w-full px-3 py-2 border rounded-lg focus:ring-2 focus:ring-blue-500 outline-none"
                    >
                      {languageOptions.map(opt => (
                        <option key={opt.value} value={opt.value}>
                          {opt.label}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">Model Provider</label>
                  <select 
                    value={input.model_provider}
                    onChange={(e) => setInput({...input, model_provider: e.target.value as any})}
                    className="w-full px-3 py-2 border rounded-lg focus:ring-2 focus:ring-blue-500 outline-none"
                  >
                    <optgroup label="high cost">
                      <option value="google">Gemini 3 Pro</option>
                      <option value="openai">GPT 5.2</option>
                    </optgroup>
                    <optgroup label="low cost">
                      <option value="grok">Grok 4.1 Fast(recommended)</option>
                      <option value="deepseek">DeepSeek 3.2-thinking</option>
                      <option value="deepseek_chat">DeepSeek 3.2</option>
                      <option value="google_flash">Gemini 3 Flash</option>
                      <option value="openai_gpt5mini">GPT 5 Mini</option>
                      
                    </optgroup>
                    
                  </select>
                </div>

                <div className="p-4 bg-gray-50 rounded-lg border border-gray-200 space-y-3">
                  <div className="flex items-center justify-between">
                    <label className="block text-sm font-medium text-gray-700">Brand Tone</label>
                    <button
                      type="button"
                      onClick={fetchBrandProfiles}
                      disabled={brandProfilesLoading}
                      className="text-xs px-2 py-1 rounded border bg-white hover:bg-gray-50 disabled:opacity-60"
                    >
                      {brandProfilesLoading ? 'Refreshing...' : 'Refresh'}
                    </button>
                  </div>

                  <select
                    value={input.brand_mode}
                    onChange={(e) => {
                      const mode = e.target.value as WorkflowInput['brand_mode'];
                      setInput(prev => ({
                        ...prev,
                        brand_mode: mode,
                        brand_profile_id: mode === 'saved' ? prev.brand_profile_id : null
                      }));
                    }}
                    className="w-full px-3 py-2 border rounded-lg focus:ring-2 focus:ring-blue-500 outline-none"
                  >
                    <option value="default">Use Default Brand Tone</option>
                    <option value="auto">Auto Analyze Brand Tone (AI)</option>
                    <option value="saved">Use Saved Brand Profile</option>
                    <option value="custom">Import Brand Profile JSON</option>
                  </select>

                  {input.brand_mode === 'auto' && (
                    <div className="text-xs text-gray-600">
                      Brand tone will be analyzed from product name and keyword.
                    </div>
                  )}

                  {input.brand_mode === 'saved' && (
                    <div className="space-y-2">
                      <label className="block text-xs font-medium text-gray-600">Saved Profiles</label>
                      <select
                        value={input.brand_profile_id ?? ''}
                        onChange={(e) => {
                          const v = e.target.value ? Number(e.target.value) : null;
                          setInput(prev => ({ ...prev, brand_profile_id: v }));
                        }}
                        className="w-full px-3 py-2 border rounded-lg focus:ring-2 focus:ring-blue-500 outline-none"
                      >
                        <option value="">Select a brand profile...</option>
                        {brandProfiles.map(p => (
                          <option key={p.id} value={p.id}>{p.name}</option>
                        ))}
                      </select>
                    </div>
                  )}

                  {input.brand_mode === 'custom' && (
                    <div className="space-y-3">
                      <div>
                        <label className="block text-xs font-medium text-gray-600 mb-1">Brand Profile Name</label>
                        <input
                          type="text"
                          value={input.brand_profile_name || ''}
                          onChange={(e) => setInput(prev => ({ ...prev, brand_profile_name: e.target.value }))}
                          className="w-full px-3 py-2 border rounded-lg focus:ring-2 focus:ring-blue-500 outline-none text-sm"
                          placeholder="e.g. Brand Tone v1"
                        />
                      </div>
                      <div>
                        <label className="block text-xs font-medium text-gray-600 mb-1">Brand Profile JSON</label>
                        <textarea
                          value={input.brand_profile_json || ''}
                          onChange={(e) => setInput(prev => ({ ...prev, brand_profile_json: e.target.value }))}
                          rows={6}
                          spellCheck={false}
                          placeholder='{"brand_name":"...","positioning":"..."}'
                          className="w-full px-3 py-2 border rounded-lg focus:ring-2 focus:ring-blue-500 outline-none text-sm font-mono"
                        />
                      </div>
                      <div className="flex items-center justify-end">
                        <button
                          type="button"
                          onClick={handleSaveBrandProfile}
                          disabled={brandProfileSaving}
                          className="px-3 py-2 rounded-lg text-white bg-gray-900 hover:bg-gray-800 disabled:opacity-60 text-sm font-medium"
                        >
                          {brandProfileSaving ? 'Saving...' : 'Save to Brand Library'}
                        </button>
                      </div>
                    </div>
                  )}
                </div>

                <div>
                  <label className="flex items-center gap-2 cursor-pointer p-3 border rounded-lg hover:bg-gray-50 transition-colors">
                    <input 
                      type="checkbox"
                      checked={input.auto_generate_images}
                      onChange={(e) => setInput({...input, auto_generate_images: e.target.checked})}
                      className="w-4 h-4 text-blue-600 rounded focus:ring-blue-500"
                    />
                    <div>
                        <span className="block text-sm font-medium text-gray-800">Generate Images Automatically</span>
                        <span className="block text-xs text-gray-500">AI will analyze content and generate matching illustrations</span>
                    </div>
                  </label>
                </div>

                {input.auto_generate_images && (
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-1">Image Model</label>
                    <select
                      value={input.image_model_name || 'google/gemini-3-pro-image-preview'}
                      onChange={(e) => setInput(prev => ({ ...prev, image_model_name: e.target.value as any }))}
                      className="w-full px-3 py-2 border rounded-lg focus:ring-2 focus:ring-blue-500 outline-none"
                    >
                      <optgroup label="high cost">
                        <option value="google/gemini-3-pro-image-preview">google/gemini-3-pro-image-preview</option>
                      </optgroup>
                      <optgroup label="low cost">
                        <option value="google/gemini-2.5-flash-image">google/gemini-2.5-flash-image</option>
                      </optgroup>
                    </select>
                  </div>
                )}

                <div>
                  <label className="flex items-center gap-2 cursor-pointer p-3 border rounded-lg hover:bg-gray-50 transition-colors">
                    <input
                      type="checkbox"
                      checked={input.reduce_ai_rate}
                      onChange={(e) => setInput({ ...input, reduce_ai_rate: e.target.checked })}
                      className="w-4 h-4 text-blue-600 rounded focus:ring-blue-500"
                    />
                    <div>
                      <span className="block text-sm font-medium text-gray-800">Reduce AI Rate</span>
                      <span className="block text-xs text-gray-500">Deep rewrite the final draft to lower AI detection</span>
                    </div>
                  </label>
                </div>

                <button
                  onClick={handleCreateThread}
                  disabled={loading}
                  className={`w-full flex items-center justify-center gap-2 py-3 rounded-lg text-white font-medium transition-all mt-4 ${
                    loading ? 'bg-blue-400 cursor-not-allowed' : 'bg-blue-600 hover:bg-blue-700 shadow-lg'
                  }`}
                >
                  {loading ? <Loader2 className="animate-spin" /> : <Play size={18} />}
                  {loading ? 'Starting...' : 'Start Workflow'}
                </button>
              </div>
            </div>
          ) : activeThreadId ? (
            /* Active Thread View */
            <div className="space-y-8">
               <div className="flex justify-between items-center bg-white p-4 rounded-xl shadow-sm border border-gray-100">
                  <div className="flex items-center gap-4">
                      <div className="p-2 bg-blue-100 text-blue-700 rounded-lg">
                          <FileText size={20} />
                      </div>
                      <div>
                          <h3 className="font-bold text-gray-800">
                              {threads.find(t => t.thread_id === activeThreadId)?.product_name || 'Active Task'}
                          </h3>
                          <div className="flex items-center gap-2 text-xs text-gray-500">
                              <span className="font-mono">ID: {activeThreadId}</span>
                              <span className="px-2 py-0.5 rounded-full bg-blue-50 text-blue-600 font-medium">
                                  {threads.find(t => t.thread_id === activeThreadId)?.status || 'Active'}
                              </span>
                          </div>
                      </div>
                  </div>
                  <div className="flex gap-3">
                      <button 
                        onClick={handleStop}
                        className="flex items-center gap-2 px-4 py-2 border border-red-200 text-red-600 hover:bg-red-50 rounded-lg transition-colors text-sm font-medium"
                      >
                        <X size={16} /> Stop Task
                      </button>
                      <button 
                        onClick={() => fetchThreadState(activeThreadId)}
                        className="flex items-center gap-2 px-4 py-2 border border-gray-200 text-gray-600 hover:bg-gray-50 rounded-lg transition-colors text-sm font-medium"
                      >
                        <RefreshCw size={16} /> Refresh State
                      </button>
                  </div>
               </div>
               
               <div className="flex flex-col gap-8">
                   {/* Logs Panel */}
                   <div className="bg-white rounded-xl shadow-sm border border-gray-100 flex flex-col h-[400px]">
                     <div className="p-4 border-b bg-gray-50 font-medium text-gray-700">Execution Logs</div>
                     <div className="flex-1 bg-gray-900 p-4 overflow-y-auto font-mono text-sm text-green-400">
                       {logs.length > 0 ? (
                         logs.map((log, i) => (
                           <div key={i} className="mb-1 border-l-2 border-green-700 pl-2">
                             <span className="text-gray-500 text-xs mr-2">[{i+1}]</span>
                             {log}
                           </div>
                         ))
                       ) : (
                         <div className="text-gray-500 italic">Waiting for logs... (Task might be queuing or starting)</div>
                       )}
                       {/* Auto-scroll anchor */}
                       <div />
                     </div>
                   </div>

                   {/* Result Panel */}
                   <div className="bg-white rounded-xl shadow-sm border border-gray-100 flex flex-col min-h-[600px]">
                     <div className="p-4 border-b bg-gray-50 font-medium text-gray-700 flex justify-between items-center">
                       <span>Final Result</span>
                       {result && <CheckCircle className="text-green-500 w-5 h-5" />}
                     </div>
                     <div className="flex-1 p-6 flex flex-col">
                       {interrupt ? (
                           <div className="flex flex-col gap-4">
                               <div className="bg-yellow-50 border border-yellow-200 p-4 rounded-lg text-yellow-800 text-sm flex items-start gap-2">
                                   <div className="mt-0.5">⚠️</div>
                                   <div>
                                       <div className="font-bold">{isUserRevision ? 'Review & Revision' : 'Human Review Required'}</div>
                                       <div>{interrupt.msg || (isUserRevision ? "Review the draft. If you want changes, enter a prompt and continue." : "Please review and edit the draft below before proceeding.")}</div>
                                   </div>
                               </div>
                               
                              {isUserRevision ? (
                                <div className="flex flex-col gap-4">
                                  <div className="flex flex-col">
                                    <label className="block text-sm font-medium text-gray-700 mb-2">修改要求（可选）</label>
                                    <textarea
                                      value={userRevisionPrompt}
                                      onChange={(e) => setUserRevisionPrompt(e.target.value)}
                                      placeholder="例如：语气更专业、加一段对比表、补充使用步骤、删掉某段夸张表达…"
                                      className="w-full h-28 px-4 py-3 border rounded-lg focus:ring-2 focus:ring-blue-500 outline-none resize-none text-sm"
                                    />
                                  </div>
                                  <MarkdownEditor
                                    value={interrupt?.current_draft || ''}
                                    onChange={() => {}}
                                    placeholder="Draft"
                                    readOnly={true}
                                    defaultMode="preview"
                                    className="h-[520px]"
                                    zhPreview={interrupt?.current_draft_zh}
                                  />
                                </div>
                              ) : (
                                <div className="flex-col">
                                    <MarkdownEditor
                                        value={editedArticle}
                                        onChange={setEditedArticle}
                                        placeholder="Edit article here..."
                                        className="h-[600px]"
                                        zhPreview={interrupt?.current_draft_zh}
                                    />
                                </div>
                              )}

                               <div className="flex justify-end gap-3">
                                  {isUserRevision ? (
                                    <>
                                      <button
                                        onClick={() => handleUserRevisionResume('')}
                                        className="bg-gray-200 text-gray-800 px-6 py-2 rounded-lg hover:bg-gray-300 transition-colors font-medium flex items-center gap-2 shadow-sm"
                                      >
                                        直接继续
                                      </button>
                                      <button
                                        onClick={() => handleUserRevisionResume()}
                                        disabled={!userRevisionPrompt.trim()}
                                        className={`px-6 py-2 rounded-lg transition-colors font-medium flex items-center gap-2 shadow-sm ${
                                          userRevisionPrompt.trim()
                                            ? 'bg-green-600 text-white hover:bg-green-700'
                                            : 'bg-green-300 text-white cursor-not-allowed'
                                        }`}
                                      >
                                        <CheckCircle size={18} />
                                        提交修改
                                      </button>
                                    </>
                                  ) : (
                                    <button
                                      onClick={handleResume}
                                      className="bg-green-600 text-white px-6 py-2 rounded-lg hover:bg-green-700 transition-colors font-medium flex items-center gap-2 shadow-sm"
                                    >
                                      <CheckCircle size={18} />
                                      Confirm & Publish
                                    </button>
                                  )}
                               </div>
                           </div>
                        ) : result ? (
                          <div className="space-y-6">
                            {/* Title Display Logic: Prefer H1 from Markdown, fallback to Topic Title */}
                            {(result.final_article && result.final_article.includes('# ')) || result.final_topic ? (
                              <div className="p-4 bg-blue-50 rounded-lg border border-blue-100">
                                <span className="text-xs font-bold text-blue-600 uppercase">Topic</span>
                                <h3 className="font-bold text-gray-900 mt-1 text-lg">
                                  {(() => {
                                    // 1. Try to extract H1 from markdown content
                                    if (typeof result.final_article === 'string') {
                                      const h1Match = result.final_article.match(/^#\s+(.+)$/m);
                                      if (h1Match) return h1Match[1].trim();
                                    }
                                    // 2. Fallback to Topic Object
                                    if (result.final_topic?.title) return result.final_topic.title;
                                    
                                    // 3. Fallback
                                    return "Generated Article";
                                  })()}
                                </h3>
                              </div>
                            ) : null}
                            
                            {result.final_article && (
                              <div className="flex flex-col">
                                  <h4 className="font-bold text-gray-700 mb-2">Final Article</h4>
                                  <div className="flex-1">
                                       <MarkdownEditor
                                           value={typeof result.final_article === 'string' ? result.final_article : JSON.stringify(result.final_article, null, 2)}
                                           onChange={() => {}} 
                                           placeholder="Final result"
                                           readOnly={true}
                                           defaultMode="preview"
                                           zhPreview={result?.final_article_zh}
                                       />
                                  </div>
                              </div>
                            )}
                          </div>
                        ) : (
                          <div className="h-full flex flex-col items-center justify-center text-gray-400 py-12">
                            <FileText size={48} className="mb-4 opacity-20" />
                            <p>Result will appear here when complete</p>
                          </div>
                        )}
                     </div>
                   </div>
               </div>
               
               {/* Image Preview & Editing Section */}
               {(result?.generated_images?.length > 0 || localImages.length > 0 || result) && (
                   <div className="bg-white rounded-xl shadow-sm border border-gray-100 flex flex-col overflow-hidden">
                       <div className="p-6 border-b bg-gray-50 flex justify-between items-center">
                           <div>
                               <h3 className="text-lg font-bold text-gray-800 flex items-center gap-2">
                                   <Wand2 className="text-purple-600" size={20} /> 
                                   Image Preview & Studio
                               </h3>
                               <p className="text-sm text-gray-500">Fine-tune generated images or create new ones</p>
                           </div>
                           <span className="text-xs font-mono bg-purple-100 text-purple-700 px-2 py-1 rounded">
                               {galleryImages.length} images
                           </span>
                       </div>
                       
                       <div className="p-6 grid grid-cols-1 lg:grid-cols-3 gap-8">
                           {/* Editor Controls */}
                           <div className="lg:col-span-1 space-y-4">
                               {selectedImageForEdit && (
                                   <div className="p-3 bg-purple-50 rounded-lg border border-purple-100 relative group">
                                       <div className="flex items-center justify-between mb-2">
                                           <span className="text-xs font-bold text-purple-700 uppercase">Refining Image</span>
                                           <button 
                                               onClick={() => setSelectedImageForEdit(null)}
                                               className="p-1 hover:bg-purple-200 rounded-full transition-colors"
                                           >
                                               <X size={14} className="text-purple-700" />
                                           </button>
                                       </div>
                                       <img 
                                           src={getImageUrl(selectedImageForEdit)} 
                                           alt="Refining" 
                                           className="w-full h-32 object-cover rounded-md border border-purple-200"
                                       />
                                   </div>
                               )}
                               
                               <div>
                                   <label className="block text-sm font-medium text-gray-700 mb-2">Image Prompt</label>
                                   <textarea
                                       value={imagePrompt}
                                       onChange={(e) => setImagePrompt(e.target.value)}
                                       placeholder="Describe the image you want to generate..."
                                       className="w-full h-32 px-4 py-3 border rounded-lg focus:ring-2 focus:ring-purple-500 outline-none resize-none text-sm"
                                   />
                               </div>

                               <div>
                                   <label className="block text-sm font-medium text-gray-700 mb-2">Image Model</label>
                                   <select
                                       value={imageModelName}
                                       onChange={(e) => setImageModelName(e.target.value as any)}
                                       className="w-full px-4 py-3 border rounded-lg focus:ring-2 focus:ring-purple-500 outline-none bg-white text-sm"
                                   >
                                       <optgroup label="high cost">
                                           <option value="google/gemini-3-pro-image-preview">google/gemini-3-pro-image-preview</option>
                                       </optgroup>
                                       <optgroup label="low cost">
                                           <option value="google/gemini-2.5-flash-image">google/gemini-2.5-flash-image</option>
                                       </optgroup>
                                   </select>
                               </div>
                               
                               <button
                                   onClick={handleImageGenerate}
                                   disabled={isGeneratingImage || !imagePrompt}
                                   className={`w-full flex items-center justify-center gap-2 py-3 rounded-lg text-white font-bold shadow-md transition-all ${
                                       isGeneratingImage 
                                         ? 'bg-purple-400 cursor-not-allowed' 
                                         : 'bg-gradient-to-r from-purple-600 to-blue-600 hover:from-purple-700 hover:to-blue-700'
                                   }`}
                               >
                                   {isGeneratingImage ? <Loader2 className="animate-spin" size={18} /> : <Wand2 size={18} />}
                                   {isGeneratingImage ? 'Generating...' : 'Generate / Refine'}
                               </button>
                           </div>

                           {/* Gallery */}
                           <div className="lg:col-span-2">
                               <div className="grid grid-cols-2 md:grid-cols-3 gap-4">
                                   {/* Combine Workflow Images and Local Images */}
                                   {galleryImages.map((img) => (
                                       <div key={getImageFilename(img) || img} className="group relative rounded-lg overflow-hidden border bg-gray-50 aspect-square shadow-sm hover:shadow-md transition-shadow">
                                           <img 
                                               src={getImageUrl(img)} 
                                               alt={getImageFilename(img) || 'Generated'} 
                                               className="w-full h-full object-cover"
                                           />
                                           
                                           <div className="absolute inset-0 bg-black/60 opacity-0 group-hover:opacity-100 transition-opacity flex items-center justify-center gap-3 backdrop-blur-sm">
                                               <button 
                                                   onClick={() => window.open(getImageUrl(img), '_blank')}
                                                   className="p-2 bg-white/10 hover:bg-white/20 text-white rounded-full backdrop-blur-md"
                                                   title="View Full Size"
                                               >
                                                   <Download size={18} />
                                               </button>
                                               <button 
                                                   onClick={() => {
                                                       setSelectedImageForEdit(img);
                                                       setImagePrompt(`Make a variation of this image...`);
                                                   }}
                                                   className="p-2 bg-white/10 hover:bg-white/20 text-white rounded-full backdrop-blur-md"
                                                   title="Use as Reference"
                                               >
                                                   <Edit2 size={18} />
                                               </button>
                                           </div>
                                       </div>
                                   ))}
                                   
                                   {galleryImages.length === 0 && (
                                       <div className="col-span-full py-12 flex flex-col items-center justify-center text-gray-400 border-2 border-dashed rounded-lg">
                                           <ImageIcon size={48} className="mb-4 opacity-20" />
                                           <p>Generated images will appear here</p>
                                       </div>
                                   )}
                               </div>
                           </div>
                       </div>
                   </div>
               )}
            </div>
          ) : (
            /* Empty State */
            <div className="flex-1 flex flex-col items-center justify-center text-gray-400">
              <p>Select a task or create a new one</p>
            </div>
          )}
        </div>
      </div>
    </div>
  ) : null;
};

export default WorkflowPage;
