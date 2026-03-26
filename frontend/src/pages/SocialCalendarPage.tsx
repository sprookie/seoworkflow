import { useState, useEffect } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { Calendar as CalendarIcon, Clock, Edit3, Save, X, RefreshCw, ChevronLeft, ChevronRight, Loader2, Trash2 } from 'lucide-react';
import axios from 'axios';
import { useAuth } from '../context/AuthContext';

interface Post {
  id: number;
  campaign_id: number;
  campaign_name: string;
  title?: string;
  post_type?: string;
  platform: string;
  content: string;
  status: string;
  scheduled_at: string;
}

interface SocialCalendarPageProps {
  isActive?: boolean;
}

export default function SocialCalendarPage({ isActive }: SocialCalendarPageProps) {
  const { token } = useAuth();
  const POST_TYPE_OPTIONS = ['产品', '案例', '公司文化', '公司介绍', '展会', '其他'];
  const [posts, setPosts] = useState<Post[]>([]);
  const [loading, setLoading] = useState(true);
  
  // Calendar State
  const [currentDate, setCurrentDate] = useState(new Date());
  const [selectedDate, setSelectedDate] = useState<Date | null>(null);
  
  // Editing State
  const [editingPost, setEditingPost] = useState<Post | null>(null);
  const [editTitle, setEditTitle] = useState('');
  const [editPostType, setEditPostType] = useState('其他');
  const [editContent, setEditContent] = useState('');
  const [editDate, setEditDate] = useState('');
  const [saving, setSaving] = useState(false);

  const fetchPosts = async () => {
    try {
      setLoading(true);
      const res = await axios.get('/api/social/posts', {
        headers: { Authorization: `Bearer ${token}` }
      });
      setPosts(res.data.posts || []);
    } catch (err) {
      console.error("Failed to fetch posts:", err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (isActive) {
      fetchPosts();
    }
  }, [isActive, token]);

  const handleEditClick = (post: Post) => {
    setEditingPost(post);
    setEditTitle(post.title || '');
    setEditPostType(post.post_type || '其他');
    setEditContent(post.content);
    if (post.scheduled_at) {
      const d = new Date(post.scheduled_at);
      const localString = new Date(d.getTime() - (d.getTimezoneOffset() * 60000)).toISOString().slice(0, 16);
      setEditDate(localString);
    } else {
      setEditDate('');
    }
  };

  const handleSave = async () => {
    if (!editingPost) return;
    try {
      setSaving(true);
      let isoDate = '';
      if (editDate) {
        isoDate = new Date(editDate).toISOString();
      }

      await axios.put(`/api/social/posts/${editingPost.id}`, {
        title: editTitle,
        post_type: editPostType,
        content: editContent,
        scheduled_at: isoDate || editingPost.scheduled_at
      }, {
        headers: { Authorization: `Bearer ${token}` }
      });
      
      setEditingPost(null);
      fetchPosts(); 
    } catch (err) {
      alert("Failed to update post.");
      console.error(err);
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async () => {
    if (!editingPost) return;
    const confirmed = window.confirm(`确认删除帖子「${editingPost.title || editingPost.platform}」吗？此操作不可撤销。`);
    if (!confirmed) return;

    try {
      setSaving(true);
      await axios.delete(`/api/social/posts/${editingPost.id}`, {
        headers: { Authorization: `Bearer ${token}` }
      });
      setEditingPost(null);
      fetchPosts();
    } catch (err) {
      alert("Failed to delete post.");
      console.error(err);
    } finally {
      setSaving(false);
    }
  };

  // Calendar Helpers
  const daysInMonth = new Date(currentDate.getFullYear(), currentDate.getMonth() + 1, 0).getDate();
  const firstDayOfMonth = new Date(currentDate.getFullYear(), currentDate.getMonth(), 1).getDay();
  
  const prevMonth = () => setCurrentDate(new Date(currentDate.getFullYear(), currentDate.getMonth() - 1, 1));
  const nextMonth = () => setCurrentDate(new Date(currentDate.getFullYear(), currentDate.getMonth() + 1, 1));

  // Group posts by YYYY-MM-DD
  const postsByDate: Record<string, Post[]> = {};
  posts.forEach(post => {
    if (post.scheduled_at) {
      const d = new Date(post.scheduled_at);
      // Ensure we format as local YYYY-MM-DD
      const dateKey = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
      if (!postsByDate[dateKey]) postsByDate[dateKey] = [];
      postsByDate[dateKey].push(post);
    }
  });

  const getPlatformColor = (platform: string) => {
    if (platform === 'linkedin') return 'bg-blue-500';
    if (platform === 'twitter' || platform === 'x') return 'bg-sky-500';
    if (platform === 'facebook') return 'bg-indigo-600';
    return 'bg-gray-500';
  };

  if (!isActive) return null;

  return (
    <div className="h-full flex flex-col gap-6 max-w-6xl mx-auto">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-gray-900 flex items-center gap-2">
            <CalendarIcon className="w-6 h-6 text-[#F5C344]" />
            发布排期日历
          </h1>
          <p className="text-gray-500 mt-1">日历视图查看和管理所有 Campaign 生成的社媒帖子</p>
        </div>
        <button 
          onClick={fetchPosts}
          className="flex items-center gap-2 px-4 py-2 bg-white border border-gray-200 rounded-xl text-gray-600 hover:bg-gray-50 transition-colors"
        >
          <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
          刷新
        </button>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 flex-1 min-h-0">
        
        {/* Left: Calendar View */}
        <div className="lg:col-span-2 bg-white rounded-2xl border border-gray-100 shadow-sm flex flex-col overflow-hidden">
          <div className="p-4 border-b border-gray-100 flex items-center justify-between bg-gray-50">
            <h2 className="text-lg font-bold text-gray-800">
              {currentDate.getFullYear()}年 {currentDate.getMonth() + 1}月
            </h2>
            <div className="flex gap-2">
              <button onClick={prevMonth} className="p-1.5 hover:bg-gray-200 rounded-lg text-gray-600 transition-colors"><ChevronLeft className="w-5 h-5"/></button>
              <button onClick={() => setCurrentDate(new Date())} className="px-3 py-1.5 hover:bg-gray-200 rounded-lg text-sm font-medium text-gray-700 transition-colors">今天</button>
              <button onClick={nextMonth} className="p-1.5 hover:bg-gray-200 rounded-lg text-gray-600 transition-colors"><ChevronRight className="w-5 h-5"/></button>
            </div>
          </div>
          
          <div className="grid grid-cols-7 border-b border-gray-100">
            {['日', '一', '二', '三', '四', '五', '六'].map(day => (
              <div key={day} className="py-2 text-center text-xs font-bold text-gray-500 uppercase">{day}</div>
            ))}
          </div>
          
          <div className="grid grid-cols-7 flex-1 auto-rows-fr">
            {Array.from({ length: firstDayOfMonth }).map((_, i) => (
              <div key={`empty-${i}`} className="border-b border-r border-gray-100 bg-gray-50/50 p-2"></div>
            ))}
            
            {Array.from({ length: daysInMonth }).map((_, i) => {
              const day = i + 1;
              const dateKey = `${currentDate.getFullYear()}-${String(currentDate.getMonth() + 1).padStart(2, '0')}-${String(day).padStart(2, '0')}`;
              const dayPosts = postsByDate[dateKey] || [];
              const isToday = dateKey === `${new Date().getFullYear()}-${String(new Date().getMonth() + 1).padStart(2, '0')}-${String(new Date().getDate()).padStart(2, '0')}`;
              const isSelected = selectedDate && `${selectedDate.getFullYear()}-${String(selectedDate.getMonth() + 1).padStart(2, '0')}-${String(selectedDate.getDate()).padStart(2, '0')}` === dateKey;

              return (
                <div 
                  key={day} 
                  onClick={() => setSelectedDate(new Date(currentDate.getFullYear(), currentDate.getMonth(), day))}
                  className={`border-b border-r border-gray-100 p-2 cursor-pointer transition-colors relative overflow-hidden flex flex-col gap-1
                    ${isSelected ? 'bg-[#F5C344]/10 ring-1 ring-inset ring-[#F5C344]' : 'hover:bg-gray-50'}
                  `}
                >
                  <span className={`text-sm font-medium w-7 h-7 flex items-center justify-center rounded-full ${isToday ? 'bg-black text-white' : 'text-gray-700'}`}>
                    {day}
                  </span>
                  
                  <div className="flex-1 flex flex-col gap-1 overflow-y-auto no-scrollbar">
                    {dayPosts.map(p => (
                      <div key={p.id} className={`text-[10px] text-white px-1.5 py-0.5 rounded truncate ${getPlatformColor(p.platform)}`}>
                        {new Date(p.scheduled_at).toLocaleTimeString([], {hour: '2-digit', minute:'2-digit'})} {p.title || p.platform}
                      </div>
                    ))}
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* Right: Day Detail Panel */}
        <div className="lg:col-span-1 bg-white rounded-2xl border border-gray-100 shadow-sm flex flex-col overflow-hidden">
          {selectedDate ? (
            <>
              <div className="p-4 border-b border-gray-100 bg-gray-50 flex items-center justify-between">
                <h3 className="font-bold text-gray-900">
                  {selectedDate.getMonth() + 1}月{selectedDate.getDate()}日 帖子安排
                </h3>
                <span className="text-xs bg-gray-200 text-gray-600 px-2 py-1 rounded-full">
                  {postsByDate[`${selectedDate.getFullYear()}-${String(selectedDate.getMonth() + 1).padStart(2, '0')}-${String(selectedDate.getDate()).padStart(2, '0')}`]?.length || 0} 篇
                </span>
              </div>
              <div className="flex-1 overflow-y-auto p-4 space-y-4">
                {(() => {
                  const dateKey = `${selectedDate.getFullYear()}-${String(selectedDate.getMonth() + 1).padStart(2, '0')}-${String(selectedDate.getDate()).padStart(2, '0')}`;
                  const dayPosts = postsByDate[dateKey] || [];
                  
                  if (dayPosts.length === 0) {
                    return (
                      <div className="text-center text-gray-400 py-10">
                        <CalendarIcon className="w-10 h-10 mx-auto mb-2 opacity-20" />
                        <p>该日期没有排期帖子</p>
                      </div>
                    );
                  }

                  return dayPosts.sort((a,b) => new Date(a.scheduled_at).getTime() - new Date(b.scheduled_at).getTime()).map(post => (
                    <motion.div 
                      key={post.id}
                      initial={{ opacity: 0, y: 10 }}
                      animate={{ opacity: 1, y: 0 }}
                      className="bg-gray-50 rounded-xl p-4 border border-gray-100 group relative"
                    >
                      <div className="flex justify-between items-start mb-2">
                        <div className="flex items-center gap-2">
                          <span className={`w-2 h-2 rounded-full ${getPlatformColor(post.platform)}`}></span>
                          <span className="text-xs font-bold uppercase text-gray-700">{post.platform}</span>
                          {post.post_type && (
                            <span className="text-[10px] px-2 py-0.5 rounded-full bg-gray-200 text-gray-700">
                              {post.post_type}
                            </span>
                          )}
                        </div>
                        <button 
                          onClick={() => handleEditClick(post)}
                          className="text-gray-400 hover:text-black p-1 bg-white border border-gray-200 rounded shadow-sm opacity-0 group-hover:opacity-100 transition-opacity"
                        >
                          <Edit3 className="w-3 h-3" />
                        </button>
                      </div>
                      
                      {post.title && (
                        <h4 className="text-sm font-semibold text-gray-900 mb-2">{post.title}</h4>
                      )}

                      <p className="text-sm text-gray-800 whitespace-pre-wrap mb-3 line-clamp-4">{post.content}</p>
                      
                      <div className="flex items-center gap-2 text-xs text-gray-500">
                        <Clock className="w-3.5 h-3.5" />
                        {new Date(post.scheduled_at).toLocaleTimeString([], {hour: '2-digit', minute:'2-digit'})}
                        <span className="text-gray-300">|</span>
                        <span className="truncate">{post.campaign_name}</span>
                      </div>
                    </motion.div>
                  ));
                })()}
              </div>
            </>
          ) : (
            <div className="flex-1 flex flex-col items-center justify-center text-gray-400 p-6 text-center">
              <CalendarIcon className="w-12 h-12 mb-3 opacity-20" />
              <p>在左侧日历中点击任意日期查看或修改排期详情</p>
            </div>
          )}
        </div>

      </div>

      {/* Edit Modal (Same as before) */}
      <AnimatePresence>
        {editingPost && (
          <motion.div 
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4 backdrop-blur-sm"
          >
            <motion.div 
              initial={{ scale: 0.95, y: 20 }}
              animate={{ scale: 1, y: 0 }}
              exit={{ scale: 0.95, y: 20 }}
              className="bg-white w-full max-w-2xl rounded-2xl shadow-2xl overflow-hidden flex flex-col max-h-[90vh]"
            >
              <div className="flex items-center justify-between p-4 border-b border-gray-100 bg-gray-50/50">
                <h3 className="text-lg font-bold text-gray-900">编辑排期帖子</h3>
                <button 
                  onClick={() => setEditingPost(null)}
                  className="p-1 text-gray-400 hover:text-gray-600 rounded-lg hover:bg-gray-100"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>
              
              <div className="p-6 overflow-y-auto flex-1 flex flex-col gap-4">
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-2">帖子标题</label>
                  <input
                    type="text"
                    value={editTitle}
                    onChange={e => setEditTitle(e.target.value)}
                    placeholder="输入帖子标题"
                    className="w-full px-4 py-2 border border-gray-200 rounded-xl focus:ring-2 focus:ring-[#F5C344] focus:border-transparent outline-none"
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-2">帖子类型</label>
                  <select
                    value={editPostType}
                    onChange={e => setEditPostType(e.target.value)}
                    className="w-full px-4 py-2 border border-gray-200 rounded-xl focus:ring-2 focus:ring-[#F5C344] focus:border-transparent outline-none bg-white"
                  >
                    {POST_TYPE_OPTIONS.map(option => (
                      <option key={option} value={option}>{option}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-2">帖子内容 ({editingPost.platform})</label>
                  <textarea 
                    value={editContent}
                    onChange={e => setEditContent(e.target.value)}
                    className="w-full h-48 p-4 border border-gray-200 rounded-xl focus:ring-2 focus:ring-[#F5C344] focus:border-transparent outline-none resize-none"
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-2">发布时间</label>
                  <input 
                    type="datetime-local" 
                    value={editDate}
                    onChange={e => setEditDate(e.target.value)}
                    className="w-full px-4 py-2 border border-gray-200 rounded-xl focus:ring-2 focus:ring-[#F5C344] focus:border-transparent outline-none"
                  />
                </div>
              </div>
              
              <div className="p-4 border-t border-gray-100 bg-gray-50 flex justify-end gap-3">
                <button
                  onClick={handleDelete}
                  disabled={saving}
                  className="flex items-center gap-2 px-4 py-2 text-red-600 hover:bg-red-50 rounded-xl transition-colors font-medium text-sm disabled:opacity-50"
                >
                  <Trash2 className="w-4 h-4" />
                  删除帖子
                </button>
                <button 
                  onClick={() => setEditingPost(null)}
                  className="px-4 py-2 text-gray-600 hover:bg-gray-200 rounded-xl transition-colors font-medium text-sm"
                >
                  取消
                </button>
                <button 
                  onClick={handleSave}
                  disabled={saving}
                  className="flex items-center gap-2 px-6 py-2 bg-[#F5C344] text-black hover:bg-[#E5B53C] rounded-xl transition-colors font-semibold text-sm disabled:opacity-50"
                >
                  {saving ? <Loader2 className="w-4 h-4 animate-spin" /> : <Save className="w-4 h-4" />}
                  {saving ? '保存中...' : '保存更改'}
                </button>
              </div>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
