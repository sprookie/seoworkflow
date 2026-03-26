import { useState, useEffect } from 'react';
import { motion } from 'framer-motion';
import { ChevronLeft, ChevronRight, Share2 } from 'lucide-react';
import { Link } from 'react-router-dom';
import axios from 'axios';
import { useAuth } from '../context/AuthContext';

export default function DashboardPage({ isActive }: { isActive?: boolean }) {
  const { token } = useAuth();
  const [loading, setLoading] = useState(true);
  const [data, setData] = useState<any>(null);

  useEffect(() => {
    if (isActive && token) {
      const fetchDashboard = async () => {
        try {
          const res = await axios.get('/api/social/dashboard', {
            headers: { Authorization: `Bearer ${token}` }
          });
          setData(res.data);
        } catch (err) {
          console.error("Failed to fetch dashboard data", err);
        } finally {
          setLoading(false);
        }
      };
      fetchDashboard();
    }
  }, [isActive, token]);

  if (!isActive) return null;

  if (loading) {
    return (
      <div className="h-full flex items-center justify-center">
        <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-[#F5C344]"></div>
      </div>
    );
  }

  // Handle unconnected state
  if (data && !data.has_connection) {
    return (
      <div className="h-full flex flex-col items-center justify-center max-w-lg mx-auto text-center px-4">
        <div className="w-24 h-24 bg-[#F5C344]/10 rounded-full flex items-center justify-center mb-6">
          <Share2 className="w-12 h-12 text-[#F5C344]" />
        </div>
        <h2 className="text-2xl font-bold text-gray-900 mb-2">连接你的社交媒体账号</h2>
        <p className="text-gray-500 mb-8 leading-relaxed">
          绑定 LinkedIn 或其他社交账号后，即可查看您的曝光度、互动率、粉丝增长等核心数据，并自动生成内容分析报告。
        </p>
        <Link 
          to="/settings"
          className="flex items-center gap-2 px-8 py-3 bg-[#F5C344] text-black hover:bg-[#E5B53C] rounded-xl font-bold transition-all shadow-sm"
        >
          前往设置绑定账号
          <ChevronRight className="w-4 h-4" />
        </Link>
      </div>
    );
  }

  // Fallback if no data somehow
  if (!data) return null;

  const {
    stats,
    pending_content: pendingContent,
    username,
    goal,
    calendar_items: calendarItems,
    analytics,
  } = data;

  // SVG Donut Chart logic
  const radius = 60;
  const strokeWidth = 12;
  const circumference = 2 * Math.PI * radius;
  const target = goal?.target || 1;
  const current = goal?.current || 0;
  const percent = current / target;
  const offset = circumference - percent * circumference;
  const goalSegments = Array.isArray(goal?.segments) ? goal.segments : [];
  const firstSegments = goalSegments.slice(0, 4);
  const visibleSegmentTotal = firstSegments.reduce((sum: number, segment: any) => sum + (segment.done || 0), 0) || 1;
  let accumulated = 0;
  const donutSegments = firstSegments.map((segment: any) => {
    const value = Number(segment.done || 0);
    const segmentLength = (value / visibleSegmentTotal) * circumference;
    const segmentOffset = circumference - accumulated;
    accumulated += segmentLength;
    return {
      ...segment,
      segmentLength,
      segmentOffset,
    };
  });
  const calendarDays = Array.from({ length: 31 }, (_, index) => index + 1);

  return (
    <div className="h-full flex flex-col gap-6 max-w-[1400px] mx-auto overflow-y-auto pr-2 pb-10">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-3xl font-extrabold text-gray-900">Hi, {username || 'Annie'}!</h1>
          <p className="text-gray-500 mt-1">Here's what's happening today</p>
        </div>
        <div className="flex items-center gap-4">
          <button className="flex items-center gap-2 bg-[#F5C344] hover:bg-[#E5B53C] text-black font-semibold px-4 py-2 rounded-full transition-colors">
            <span>创作</span>
            <div className="bg-white rounded-full p-1"><ChevronRight className="w-4 h-4" /></div>
          </button>
          <select className="bg-[#1A1A1A] text-white px-4 py-2.5 rounded-full border-none outline-none font-medium text-sm appearance-none cursor-pointer">
            <option>Facebook</option>
            <option>LinkedIn</option>
            <option>Twitter</option>
          </select>
        </div>
      </div>

      {!analytics?.is_live && (
        <div className="rounded-2xl border border-amber-200 bg-amber-50 px-5 py-4 text-sm text-amber-900">
          {analytics?.message || '分析能力暂未接入。当前看板中的排期与目标数据来自本地系统，分析卡片预留给第三方平台。'}
          <span className="ml-2 text-amber-700">当前 Provider: {analytics?.provider || 'pending'}</span>
          <Link to="/settings" className="ml-3 inline-flex font-semibold underline underline-offset-4">前往设置</Link>
        </div>
      )}

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6">
        {/* Left Column (Stats + Goals) */}
        <div className="xl:col-span-5 flex flex-col gap-6">
          {/* Stats Grid */}
          <div className="grid grid-cols-2 gap-4">
            {stats.map((stat: any, i: number) => (
              <motion.div key={i} initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.1 }} className="bg-white p-5 rounded-2xl border border-gray-100 shadow-sm flex flex-col justify-between h-32">
                <div className="text-sm font-medium text-gray-600">{stat.title}</div>
                <div className="flex items-baseline gap-2">
                  <span className="text-3xl font-bold text-gray-900">{stat.value}</span>
                  <span className={`text-xs font-semibold ${stat.trend === 'up' ? 'text-red-500' : 'text-green-500'}`}>{stat.change}</span>
                </div>
                <div className="text-xs text-gray-400">{stat.subtitle}</div>
                <div className="text-[10px] uppercase tracking-wide text-gray-300">{stat.source}</div>
              </motion.div>
            ))}
          </div>

          {/* Goals Donut Chart */}
          <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.4 }} className="bg-[#FAF9F6] p-6 rounded-3xl border border-gray-100 flex-1 flex flex-col relative min-h-[300px]">
            <div className="flex justify-between items-start z-10">
              <div>
                <h2 className="text-lg font-bold text-gray-900">发布目标 <span className="text-blue-500 text-xs font-normal cursor-pointer ml-1">变更目标</span></h2>
                <p className="text-xs text-gray-500 mt-1">Content already posted on social media.</p>
              </div>
              <div className="text-sm font-medium text-gray-500 flex items-center gap-1 cursor-pointer">
                March <ChevronRight className="w-4 h-4 rotate-90" />
              </div>
            </div>

            <div className="flex-1 flex items-center justify-center relative mt-4 z-10">
              {/* SVG Donut */}
              <div className="relative w-48 h-48 flex items-center justify-center">
                <svg className="transform -rotate-90 w-full h-full">
                  <circle cx="96" cy="96" r={radius} stroke="#F3F4F6" strokeWidth={strokeWidth} fill="transparent" />
                  {donutSegments.length > 0 ? donutSegments.map((segment: any) => (
                    <circle
                      key={segment.title}
                      cx="96"
                      cy="96"
                      r={radius}
                      stroke={segment.color}
                      strokeWidth={strokeWidth}
                      fill="transparent"
                      strokeDasharray={`${segment.segmentLength} ${circumference}`}
                      strokeDashoffset={segment.segmentOffset}
                      strokeLinecap="round"
                      className="transition-all duration-1000 ease-out"
                    />
                  )) : (
                    <circle
                      cx="96"
                      cy="96"
                      r={radius}
                      stroke="#F5C344"
                      strokeWidth={strokeWidth}
                      fill="transparent"
                      strokeDasharray={circumference}
                      strokeDashoffset={offset}
                      strokeLinecap="round"
                      className="transition-all duration-1000 ease-out"
                    />
                  )}
                </svg>
                <div className="absolute inset-0 flex flex-col items-center justify-center">
                  <span className="text-sm text-gray-500 font-medium">目标</span>
                  <span className="text-3xl font-bold text-gray-900">{current}/{target}</span>
                </div>
              </div>
            </div>

            {/* Legend inside the box bottom left */}
            <div className="absolute bottom-6 left-6 flex flex-col gap-1 z-10">
              {goalSegments.map((segment: any) => (
                <div key={segment.title} className="flex items-center gap-2">
                  <span className="w-2 h-2 rounded-full" style={{ backgroundColor: segment.color }}></span>
                  <span className="text-xs text-gray-500">{segment.title} {segment.done}/{segment.total}</span>
                </div>
              ))}
            </div>
          </motion.div>
        </div>

        {/* Right Column (Calendar + Pending Content) */}
        <div className="xl:col-span-7 flex flex-col gap-6">
          {/* Calendar */}
          <motion.div initial={{ opacity: 0, x: 20 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.2 }} className="bg-white p-6 rounded-3xl border border-gray-100 shadow-sm flex flex-col min-h-[320px] overflow-hidden">
            <div className="flex justify-between items-start mb-6">
              <div>
                <h2 className="text-lg font-bold text-gray-900">内容发布</h2>
                <div className="flex items-center gap-4 mt-2">
                  <div className="flex items-center gap-1.5"><span className="w-2 h-2 rounded-full bg-orange-500"></span><span className="text-xs text-gray-500">已发布</span></div>
                  <div className="flex items-center gap-1.5"><span className="w-2 h-2 rounded-full bg-white border border-gray-300"></span><span className="text-xs text-gray-500">待发布</span></div>
                  <div className="flex items-center gap-1.5"><span className="w-2 h-2 rounded-full bg-orange-200"></span><span className="text-xs text-gray-500">推荐发布日期</span></div>
                </div>
              </div>
              <div className="flex items-center gap-3">
                <span className="text-[#F5C344] font-bold text-sm">2026年3月</span>
                <div className="flex gap-1">
                  <button className="p-1 border border-gray-200 rounded-full hover:bg-gray-50"><ChevronLeft className="w-4 h-4 text-gray-400" /></button>
                  <button className="p-1 border border-gray-200 rounded-full hover:bg-gray-50"><ChevronRight className="w-4 h-4 text-gray-400" /></button>
                </div>
              </div>
            </div>
            
            <div className="flex-1 overflow-hidden">
              <div className="grid grid-cols-7 text-center mb-4">
                {['日','一','二','三','四','五','六'].map(d => <div key={d} className="text-sm font-medium text-gray-400">{d}</div>)}
              </div>
              <div className="grid grid-cols-7 grid-rows-5 gap-y-3 text-center">
                {calendarDays.map((day) => {
                  const hasItem = Array.isArray(calendarItems) && calendarItems.some((item: any) => {
                    if (!item?.scheduled_at) return false;
                    return new Date(item.scheduled_at).getDate() === day;
                  });
                  const isPublished = day === 1;
                  const isRecommended = day === 3;
                  return (
                    <div key={day} className="flex justify-center">
                      <div className={`w-8 h-8 flex items-center justify-center text-sm font-medium relative rounded-lg ${isPublished ? 'bg-orange-500 text-white font-bold' : isRecommended ? 'border-2 border-orange-200' : ''}`}>
                        {day}
                        {hasItem && <div className="absolute -bottom-1 w-1 h-1 bg-red-400 rounded-full"></div>}
                        {isRecommended && <div className="absolute -bottom-1.5 w-1 h-1 bg-orange-200 rounded-full"></div>}
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          </motion.div>

          {/* Pending Content */}
          <div className="flex flex-col gap-3">
            <h3 className="font-bold text-gray-900">待发布内容</h3>
            <div className="grid grid-cols-2 gap-4">
              {pendingContent.map((cat: any, i: number) => (
                <motion.div key={i} initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.5 + i * 0.1 }} className="bg-white rounded-xl shadow-sm border border-gray-100 overflow-hidden">
                  <div className={`h-8 ${i === 0 ? 'bg-orange-500' : i === 1 ? 'bg-[#F5C344]' : i === 2 ? 'bg-[#F5C344]' : 'bg-[#F5C344]'} flex items-center px-4`}>
                    <span className="text-white font-bold text-sm tracking-wide">{cat.title}</span>
                  </div>
                  <div className="p-4 bg-gray-50/50 space-y-2">
                    <div className="flex items-center gap-2">
                      <span className="w-1.5 h-1.5 rounded-full bg-orange-400"></span>
                      <span className="text-xs text-gray-500">已完成{cat.done}篇{cat.title}文章</span>
                    </div>
                    <div className="flex items-center gap-2">
                      <span className="w-1.5 h-1.5 rounded-full bg-gray-300"></span>
                      <span className="text-xs text-gray-500">本月还需要撰写{cat.total - cat.done}篇文章</span>
                    </div>
                    {cat.title === '案例展示/展会动态' && (
                       <div className="flex items-center gap-2">
                         <span className="w-1.5 h-1.5 rounded-full bg-gray-300"></span>
                         <span className="text-xs text-gray-500">本月还需要撰写1篇展会动态文章</span>
                       </div>
                    )}
                  </div>
                </motion.div>
              ))}
            </div>
          </div>
        </div>
      </div>

    </div>
  );
}
