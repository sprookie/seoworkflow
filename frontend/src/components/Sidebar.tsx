import React, { useState } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { Link, useLocation } from 'react-router-dom';
import {
  FileText,
  Settings,
  ChevronLeft,
  ChevronRight,
  Sparkles,
  Image,
  Share2,
  Calendar,
  Activity,
  Home
} from 'lucide-react';
import clsx from 'clsx';
import { twMerge } from 'tailwind-merge';

// utility function if cn is needed
function cn(...inputs: (string | undefined | null | false)[]) {
  return twMerge(clsx(inputs));
}

interface NavItem {
  id: string;
  label: string;
  icon: React.ReactNode;
  path?: string;
  subItems?: { id: string; label: string; icon: React.ReactNode; path: string }[];
}

const navItems: NavItem[] = [
  {
    id: 'dashboard',
    label: '首页看板',
    icon: <Home className="w-5 h-5" />,
    path: '/dashboard',
  },
  {
    id: 'seo-blog',
    label: '内容 Agent',
    icon: <FileText className="w-5 h-5" />,
    path: '/',
  },
  {
    id: 'image-studio',
    label: '配图生成',
    icon: <Image className="w-5 h-5" />,
    path: '/image-studio',
  },
  {
    id: 'social',
    label: '社媒营销',
    icon: <Share2 className="w-5 h-5" />,
    subItems: [
      { id: 'social-agent', label: '社媒 Agent', icon: <Activity className="w-4 h-4" />, path: '/social-agent' },
      { id: 'social-calendar', label: '发布排期表', icon: <Calendar className="w-4 h-4" />, path: '/social-calendar' },
    ],
  },
  {
    id: 'settings',
    label: '设置',
    icon: <Settings className="w-5 h-5" />,
    path: '/settings',
  },
];

export function Sidebar() {
  const [collapsed, setCollapsed] = useState(false);
  const [expandedMenus, setExpandedMenus] = useState<string[]>(['social']);
  const location = useLocation();
  const currentPath = location.pathname;

  const toggleMenu = (menuId: string) => {
    setExpandedMenus((prev) =>
      prev.includes(menuId) ? prev.filter((id) => id !== menuId) : [...prev, menuId]
    );
  };

  return (
    <motion.aside
      initial={{ x: -100, opacity: 0 }}
      animate={{ x: 0, opacity: 1 }}
      transition={{ duration: 0.8, ease: [0.16, 1, 0.3, 1] }}
      className={cn(
        'fixed left-0 top-0 h-screen bg-white border-r border-gray-100 z-50 flex flex-col',
        collapsed ? 'w-20' : 'w-72'
      )}
    >
      {/* Logo */}
      <div className="h-20 flex items-center px-6 border-b border-gray-100">
        <motion.div
          className="flex items-center gap-3 cursor-pointer"
          whileHover={{ scale: 1.02 }}
        >
          <div className="w-10 h-10 bg-[#F5C344] rounded-xl flex items-center justify-center flex-shrink-0">
            <Sparkles className="w-5 h-5 text-black" />
          </div>
          {!collapsed && (
            <motion.span
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              className="font-bold text-lg text-[#1A1A1A] whitespace-nowrap"
            >
              SEO营销后台
            </motion.span>
          )}
        </motion.div>
      </div>

      {/* Navigation */}
      <nav className="flex-1 py-6 px-3 overflow-y-auto">
        <ul className="space-y-2">
          {navItems.map((item, index) => {
            const isActive = item.path === currentPath || item.subItems?.some(s => s.path === currentPath);
            
            return (
            <motion.li
              key={item.id}
              initial={{ x: -20, opacity: 0 }}
              animate={{ x: 0, opacity: 1 }}
              transition={{ delay: 0.2 + index * 0.08, duration: 0.4, ease: [0.16, 1, 0.3, 1] }}
            >
              {item.path ? (
                <Link
                  to={item.path}
                  className={cn(
                    'w-full flex items-center gap-3 px-4 py-3 rounded-xl transition-all duration-300 relative overflow-hidden group',
                    currentPath === item.path
                      ? 'bg-[#F5C344] text-black'
                      : 'text-gray-600 hover:bg-[#F5C344]/10 hover:text-[#1A1A1A]'
                  )}
                >
                  <span className="transition-transform duration-300 group-hover:rotate-[15deg] group-hover:scale-110">
                    {item.icon}
                  </span>
                  {!collapsed && (
                    <span className="font-medium flex-1 text-left">{item.label}</span>
                  )}
                </Link>
              ) : (
                <button
                  onClick={() => toggleMenu(item.id)}
                  className={cn(
                    'w-full flex items-center gap-3 px-4 py-3 rounded-xl transition-all duration-300 relative overflow-hidden group',
                    isActive && !expandedMenus.includes(item.id)
                      ? 'text-black font-semibold'
                      : 'text-gray-600 hover:bg-[#F5C344]/10 hover:text-[#1A1A1A]'
                  )}
                >
                  <span className="transition-transform duration-300 group-hover:rotate-[15deg] group-hover:scale-110">
                    {item.icon}
                  </span>
                  {!collapsed && (
                    <>
                      <span className="font-medium flex-1 text-left">{item.label}</span>
                      {item.subItems && (
                        <motion.span
                          animate={{ rotate: expandedMenus.includes(item.id) ? 90 : 0 }}
                          transition={{ duration: 0.2 }}
                        >
                          <ChevronRight className="w-4 h-4" />
                        </motion.span>
                      )}
                    </>
                  )}
                </button>
              )}

              {/* Sub Items */}
              {!collapsed && item.subItems && expandedMenus.includes(item.id) && (
                <AnimatePresence>
                  <motion.ul
                    initial={{ height: 0, opacity: 0 }}
                    animate={{ height: 'auto', opacity: 1 }}
                    exit={{ height: 0, opacity: 0 }}
                    transition={{ duration: 0.3, ease: [0.16, 1, 0.3, 1] }}
                    className="ml-4 mt-2 space-y-1 overflow-hidden"
                  >
                    {item.subItems.map((subItem, subIndex) => (
                      <motion.li
                        key={subItem.id}
                        initial={{ x: -10, opacity: 0 }}
                        animate={{ x: 0, opacity: 1 }}
                        transition={{ delay: subIndex * 0.05, duration: 0.3 }}
                      >
                        <Link
                          to={subItem.path}
                          className={cn(
                            'w-full flex items-center gap-3 px-4 py-2.5 rounded-lg transition-all duration-300 text-sm',
                            currentPath === subItem.path
                              ? 'bg-[#F5C344]/20 text-[#1A1A1A] font-medium'
                              : 'text-gray-500 hover:bg-gray-50 hover:text-[#1A1A1A]'
                          )}
                        >
                          {subItem.icon}
                          <span>{subItem.label}</span>
                        </Link>
                      </motion.li>
                    ))}
                  </motion.ul>
                </AnimatePresence>
              )}
            </motion.li>
            );
          })}
        </ul>
      </nav>

      {/* Collapse Button */}
      <div className="p-4 border-t border-gray-100">
        <button
          onClick={() => setCollapsed(!collapsed)}
          className="w-full flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl text-gray-500 hover:bg-gray-100 transition-all duration-300"
        >
          <motion.span
            animate={{ rotate: collapsed ? 180 : 0 }}
            transition={{ duration: 0.3 }}
          >
            <ChevronLeft className="w-5 h-5" />
          </motion.span>
          {!collapsed && <span className="text-sm">收起侧边栏</span>}
        </button>
      </div>
    </motion.aside>
  );
}