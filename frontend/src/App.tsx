import React from 'react';
import { Routes, Route, useLocation, Navigate } from 'react-router-dom';
import { motion, AnimatePresence } from 'framer-motion';
import DashboardPage from './pages/DashboardPage';
import AgentChatPage from './pages/AgentChatPage';
import ImageStudioPage from './pages/ImageStudioPage';
import SettingsPage from './pages/SettingsPage';
import AuthCallbackPage from './pages/AuthCallbackPage';
import LoginPage from './pages/LoginPage';
import RegisterPage from './pages/RegisterPage';
import SocialAgentPage from './pages/SocialAgentPage';
import SocialCalendarPage from './pages/SocialCalendarPage';
import { AuthProvider, useAuth } from './context/AuthContext';
import { Sidebar } from './components/Sidebar';
import { Header } from './components/Header';

const ProtectedRoute: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { isAuthenticated } = useAuth();
  return isAuthenticated ? <>{children}</> : <Navigate to="/login" />;
};

const AppContent: React.FC = () => {
  const location = useLocation();
  const { isAuthenticated } = useAuth();

  // If on login/register pages, show them full screen without layout
  if (['/login', '/register'].includes(location.pathname)) {
    return (
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/register" element={<RegisterPage />} />
      </Routes>
    );
  }

  // If not authenticated, redirect to login
  if (!isAuthenticated) {
     return <Navigate to="/login" />;
  }

  const isDashboardActive = location.pathname === '/dashboard';
  const isWorkflowActive = location.pathname === '/';
  const isImageStudioActive = location.pathname === '/image-studio';
  const isSettingsActive = location.pathname === '/settings';
  const isSocialAgentActive = location.pathname === '/social-agent';
  const isSocialCalendarActive = location.pathname === '/social-calendar';

  return (
    <div className="min-h-screen bg-[#F5F3EE] flex">
      {/* Sidebar */}
      <Sidebar />

      {/* Main Content Area */}
      <div className="flex-1 ml-72 flex flex-col transition-all duration-300">
        {/* Header */}
        <Header />

        {/* Page Content */}
        <main className="flex-1 pt-28 pb-8 px-8 overflow-auto">
          <AnimatePresence mode="wait">
            <motion.div
              key={location.pathname}
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -20 }}
              transition={{ duration: 0.4, ease: [0.16, 1, 0.3, 1] }}
              className="h-full"
            >
              <div style={{ display: isDashboardActive ? 'block' : 'none', height: '100%' }}>
          <DashboardPage isActive={isDashboardActive} />
        </div>
              <div style={{ display: isWorkflowActive ? 'block' : 'none', height: '100%' }}>
          <AgentChatPage isActive={isWorkflowActive} />
        </div>
              <div style={{ display: isImageStudioActive ? 'block' : 'none', height: '100%' }}>
          <ImageStudioPage isActive={isImageStudioActive} />
        </div>
              <div style={{ display: isSettingsActive ? 'block' : 'none', height: '100%' }}>
          <SettingsPage />
        </div>
              <div style={{ display: isSocialAgentActive ? 'block' : 'none', height: '100%' }}>
          <SocialAgentPage isActive={isSocialAgentActive} />
        </div>
              <div style={{ display: isSocialCalendarActive ? 'block' : 'none', height: '100%' }}>
          <SocialCalendarPage isActive={isSocialCalendarActive} />
        </div>
              
        <Routes>
          <Route path="/dashboard" element={<></>} />
          <Route path="/" element={<></>} />
          <Route path="/image-studio" element={<></>} />
          <Route path="/settings" element={<></>} />
          <Route path="/social-agent" element={<></>} />
          <Route path="/social-calendar" element={<></>} />
          <Route path="/settings/callback/linkedin" element={<ProtectedRoute><AuthCallbackPage platform="linkedin" /></ProtectedRoute>} />
          <Route path="*" element={<Navigate to="/" />} />
        </Routes>
            </motion.div>
          </AnimatePresence>
      </main>
      </div>
    </div>
  );
};

function App() {
  return (
    <AuthProvider>
       <AppContent />
    </AuthProvider>
  );
}

export default App;
