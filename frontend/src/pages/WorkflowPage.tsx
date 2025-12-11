import React, { useState, useEffect, useRef } from 'react';
import axios from 'axios';
import { Play, Loader2, FileText, CheckCircle, Plus, Trash2, RefreshCw } from 'lucide-react';
import { useAuth } from '../context/AuthContext';

interface WorkflowInput {
  product_name: string;
  main_keyword: string;
  country: string;
  language: string;
}

interface Thread {
  id: number;
  thread_id: string;
  product_name: string;
  status: string;
  created_at: string;
}

const WorkflowPage: React.FC = () => {
  const { token } = useAuth();
  const [threads, setThreads] = useState<Thread[]>([]);
  const [activeThreadId, setActiveThreadId] = useState<string | null>(null);
  const [input, setInput] = useState<WorkflowInput>({
    product_name: 'Yieryi',
    main_keyword: 'Smart Soil Tester',
    country: 'US',
    language: 'en',
  });
  
  const [loading, setLoading] = useState(false);
  const [logs, setLogs] = useState<string[]>([]);
  const [result, setResult] = useState<any>(null);
  const [pollIntervalId, setPollIntervalId] = useState<any>(null);

  // Fetch threads on mount
  useEffect(() => {
    fetchThreads();
  }, []);

  // Poll active thread state
  useEffect(() => {
    if (activeThreadId) {
      // Clear previous logs/result
      setLogs([]);
      setResult(null);
      
      // Start polling
      const id = setInterval(() => fetchThreadState(activeThreadId), 3000);
      setPollIntervalId(id);
      
      // Initial fetch
      fetchThreadState(activeThreadId);
      
      return () => clearInterval(id);
    }
  }, [activeThreadId]);

  const fetchThreads = async () => {
    try {
      const res = await axios.get('/api/images/api/threads');
      setThreads(res.data);
      if (res.data.length > 0 && !activeThreadId) {
        setActiveThreadId(res.data[0].thread_id);
      }
    } catch (err) {
      console.error("Failed to fetch threads", err);
    }
  };

  const fetchThreadState = async (threadId: string) => {
    try {
      const res = await axios.get(`/api/langgraph/threads/${threadId}/state`);
      const values = res.data.values;
      
      if (values) {
        // Update logs
        if (values.logs) {
          setLogs(values.logs);
        }
        
        // Check for final result
        if (values.final_article) {
          setResult(values);
          // Stop polling if done (optional, but good for perf)
          // But user might want to see if more logs come, so maybe keep polling or reduce freq
        }
      }
    } catch (err) {
      console.error("Failed to fetch thread state", err);
    }
  };

  const handleCreateThread = async () => {
    if (threads.filter(t => t.status === 'active').length >= 3) {
      alert("Maximum 3 active threads allowed.");
      return;
    }
    
    setLoading(true);
    try {
      // 1. Create LangGraph Thread
      const lgRes = await axios.post('/api/langgraph/threads', {
        metadata: { product: input.product_name }
      });
      const threadId = lgRes.data.thread_id;

      // 2. Register in Backend
      await axios.post('/api/images/api/threads', {
        thread_id: threadId,
        product_name: input.product_name
      });
      
      // 3. Start Run
      // Get Assistant ID first
      const assistantsRes = await axios.post('/api/langgraph/assistants/search', {});
      const assistantId = assistantsRes.data[0].assistant_id;

      await axios.post(`/api/langgraph/threads/${threadId}/runs`, {
        assistant_id: assistantId,
        input: {
          product_name: input.product_name,
          main_keyword: input.main_keyword,
          country: input.country,
          language: input.language
        }
      });

      await fetchThreads();
      setActiveThreadId(threadId);
      
    } catch (err: any) {
      console.error(err);
      alert(err.response?.data?.detail || "Failed to create task");
    } finally {
      setLoading(false);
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

  return (
    <div className="max-w-7xl mx-auto h-[calc(100vh-6rem)] flex flex-col">
      <div className="mb-6 flex justify-between items-center">
        <div>
          <h2 className="text-2xl font-bold text-gray-800">SEO Blog Generation Workflow</h2>
          <p className="text-gray-500">Manage concurrent content generation tasks</p>
        </div>
        <button 
          onClick={() => setActiveThreadId('new')}
          className="bg-blue-600 text-white px-4 py-2 rounded-lg flex items-center gap-2 hover:bg-blue-700"
        >
          <Plus size={18} /> New Task
        </button>
      </div>

      <div className="flex-1 grid grid-cols-12 gap-6 min-h-0">
        {/* Sidebar: Threads List */}
        <div className="col-span-3 bg-white rounded-xl shadow-sm border border-gray-100 flex flex-col overflow-hidden">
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
                  <span>{t.status}</span>
                  <span>{new Date(t.created_at).toLocaleDateString()}</span>
                </div>
                <div className="text-xs text-gray-400 font-mono mt-1 truncate">
                  ID: {t.thread_id.slice(0, 8)}...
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
        <div className="col-span-9 flex flex-col gap-6 overflow-hidden">
          
          {activeThreadId === 'new' ? (
            /* New Task Configuration */
            <div className="bg-white p-8 rounded-xl shadow-sm border border-gray-100 max-w-2xl mx-auto w-full">
              <h3 className="text-xl font-bold text-gray-800 mb-6">Configure New Generation Task</h3>
              <div className="space-y-4">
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
                      <option value="en">English</option>
                      <option value="zh">Chinese</option>
                    </select>
                  </div>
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
            <div className="flex-1 grid grid-cols-2 gap-6 min-h-0">
               {/* Logs Panel */}
               <div className="bg-white rounded-xl shadow-sm border border-gray-100 flex flex-col overflow-hidden">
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
               <div className="bg-white rounded-xl shadow-sm border border-gray-100 flex flex-col overflow-hidden">
                 <div className="p-4 border-b bg-gray-50 font-medium text-gray-700 flex justify-between items-center">
                   <span>Final Result</span>
                   {result && <CheckCircle className="text-green-500 w-5 h-5" />}
                 </div>
                 <div className="flex-1 p-6 overflow-y-auto">
                    {result ? (
                      <div className="space-y-6">
                        {result.final_topic && (
                          <div className="p-4 bg-blue-50 rounded-lg border border-blue-100">
                            <span className="text-xs font-bold text-blue-600 uppercase">Topic</span>
                            <h3 className="font-bold text-gray-900 mt-1 text-lg">{result.final_topic.title}</h3>
                          </div>
                        )}
                        
                        {result.final_article && (
                          <div className="prose max-w-none">
                            <div className="p-4 border rounded-lg bg-gray-50 text-sm whitespace-pre-wrap font-sans leading-relaxed">
                              {typeof result.final_article === 'string' 
                                ? result.final_article 
                                : JSON.stringify(result.final_article, null, 2)}
                            </div>
                          </div>
                        )}

                        {/* Generated Images Display inside Workflow */}
                         {result.generated_images && result.generated_images.length > 0 && (
                            <div>
                               <h4 className="font-bold text-gray-700 mb-2">Generated Assets</h4>
                               <div className="grid grid-cols-2 gap-4">
                                  {result.generated_images.map((img: string, idx: number) => (
                                     <img key={idx} src={`/api/images/image/${img.split(/[\\/]/).pop()}`} className="rounded-lg border shadow-sm" />
                                  ))}
                               </div>
                            </div>
                         )}
                      </div>
                    ) : (
                      <div className="h-full flex flex-col items-center justify-center text-gray-400">
                        <FileText size={48} className="mb-4 opacity-20" />
                        <p>Result will appear here when complete</p>
                      </div>
                    )}
                 </div>
               </div>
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
  );
};

export default WorkflowPage;
