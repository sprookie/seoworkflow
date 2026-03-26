import { useState } from 'react';
import { motion } from 'framer-motion';
import { Search, Bell, User, LogOut } from 'lucide-react';
import { useAuth } from '../context/AuthContext';

export function Header() {
  const [searchFocused, setSearchFocused] = useState(false);
  const [notificationCount] = useState(0);
  const { username, logout } = useAuth();

  return (
    <motion.header
      initial={{ y: -100, opacity: 0 }}
      animate={{ y: 0, opacity: 1 }}
      transition={{ duration: 0.6, ease: [0.16, 1, 0.3, 1] }}
      className="fixed top-0 right-0 left-72 h-20 glass-effect border-b border-gray-100 z-40 flex items-center justify-between px-8"
    >
      {/* Search */}
      <div className="relative">
        <motion.div
          animate={{ width: searchFocused ? 320 : 240 }}
          transition={{ duration: 0.3, ease: [0.16, 1, 0.3, 1] }}
          className="relative hidden md:block"
        >
          <Search className="absolute left-4 top-1/2 -translate-y-1/2 w-5 h-5 text-gray-400" />
          <input
            type="text"
            placeholder="搜索功能、数据..."
            onFocus={() => setSearchFocused(true)}
            onBlur={() => setSearchFocused(false)}
            className="w-full h-11 pl-12 pr-4 rounded-xl bg-gray-50 border border-gray-200 focus:border-[#F5C344] focus:ring-4 focus:ring-[#F5C344]/15 transition-all duration-300 outline-none text-sm"
          />
        </motion.div>
      </div>

      {/* Right Actions */}
      <div className="flex items-center gap-4">
        {/* Notifications */}
        <motion.button
          whileHover={{ scale: 1.05 }}
          whileTap={{ scale: 0.95 }}
          className="relative w-11 h-11 rounded-xl bg-gray-50 flex items-center justify-center hover:bg-gray-100 transition-colors duration-300"
        >
          <Bell className="w-5 h-5 text-gray-600" />
          {notificationCount > 0 && (
            <motion.span
              initial={{ scale: 0 }}
              animate={{ scale: 1 }}
              className="absolute -top-1 -right-1 w-5 h-5 bg-[#E85D4E] text-white text-xs font-medium rounded-full flex items-center justify-center"
            >
              {notificationCount}
            </motion.span>
          )}
        </motion.button>

        {/* User */}
        <motion.div
          whileHover={{ scale: 1.02 }}
          className="flex items-center gap-3 px-4 py-2 rounded-xl bg-gray-50 cursor-pointer hover:bg-gray-100 transition-colors duration-300"
        >
          <div className="w-9 h-9 bg-[#1A1A1A] rounded-lg flex items-center justify-center">
            <User className="w-5 h-5 text-white" />
          </div>
          <div className="hidden md:block">
            <p className="text-sm font-medium text-[#1A1A1A]">{username || '用户'}</p>
          </div>
        </motion.div>

        {/* Logout */}
        <motion.button
          whileHover={{ scale: 1.05 }}
          whileTap={{ scale: 0.95 }}
          onClick={logout}
          className="w-11 h-11 rounded-xl bg-gray-50 flex items-center justify-center hover:bg-[#E85D4E]/10 hover:text-[#E85D4E] transition-colors duration-300"
        >
          <LogOut className="w-5 h-5 text-gray-600" />
        </motion.button>
      </div>
    </motion.header>
  );
}