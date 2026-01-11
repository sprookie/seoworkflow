import React from 'react';
import { Routes, Route, Link, useLocation, Navigate } from 'react-router-dom';
import { LayoutDashboard, Image as ImageIcon, Settings, LogOut } from 'lucide-react';
import WorkflowPage from './pages/WorkflowPage';
import ImageStudioPage from './pages/ImageStudioPage';
import SettingsPage from './pages/SettingsPage';
import AuthCallbackPage from './pages/AuthCallbackPage';
import LoginPage from './pages/LoginPage';
import RegisterPage from './pages/RegisterPage';
import { AuthProvider, useAuth } from './context/AuthContext';

const ProtectedRoute: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { isAuthenticated } = useAuth();
  return isAuthenticated ? <>{children}</> : <Navigate to="/login" />;
};

const AppContent: React.FC = () => {
  const location = useLocation();
  const { isAuthenticated, logout, username } = useAuth();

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

  const navItems = [
    { path: '/', icon: LayoutDashboard, label: 'SEO Workflow' },
    { path: '/image-studio', icon: ImageIcon, label: 'Image Studio' },
  ];

  const isWorkflowActive = location.pathname === '/';
  const isImageStudioActive = location.pathname === '/image-studio';
  const isSettingsActive = location.pathname === '/settings';

  return (
    <div className="flex h-screen bg-gray-100">
      {/* Sidebar */}
      <aside className="w-64 bg-white shadow-md flex flex-col">
        <div className="p-6 border-b">
          <h1 className="text-xl font-bold text-gray-800 flex items-center gap-2">
            <span className="text-blue-600">AI</span> Workflow
          </h1>
          <div className="text-xs text-gray-500 mt-1">User: {username}</div>
        </div>
        <nav className="flex-1 p-4 space-y-2">
          {navItems.map((item) => {
            const Icon = item.icon;
            const isActive = location.pathname === item.path;
            return (
              <Link
                key={item.path}
                to={item.path}
                className={`flex items-center gap-3 px-4 py-3 rounded-lg transition-colors ${
                  isActive
                    ? 'bg-blue-50 text-blue-600'
                    : 'text-gray-600 hover:bg-gray-50'
                }`}
              >
                <Icon size={20} />
                <span className="font-medium">{item.label}</span>
              </Link>
            );
          })}
        </nav>
        <div className="p-4 border-t space-y-2">
          <Link to="/settings" className="flex items-center gap-3 px-4 py-3 text-gray-500 cursor-pointer hover:bg-gray-50 rounded-lg">
            <Settings size={20} />
            <span className="font-medium">Settings</span>
          </Link>
          <button 
            onClick={logout}
            className="w-full flex items-center gap-3 px-4 py-3 text-red-500 hover:bg-red-50 rounded-lg"
          >
            <LogOut size={20} />
            <span className="font-medium">Logout</span>
          </button>
        </div>
      </aside>

      {/* Main Content */}
      <main className="flex-1 overflow-auto p-8">
        <div style={{ display: isWorkflowActive ? 'block' : 'none' }}>
          <WorkflowPage isActive={isWorkflowActive} />
        </div>
        <div style={{ display: isImageStudioActive ? 'block' : 'none' }}>
          <ImageStudioPage isActive={isImageStudioActive} />
        </div>
        <div style={{ display: isSettingsActive ? 'block' : 'none' }}>
          <SettingsPage />
        </div>
        <Routes>
          <Route path="/" element={<></>} />
          <Route path="/image-studio" element={<></>} />
          <Route path="/settings" element={<></>} />
          <Route path="/settings/callback/linkedin" element={<ProtectedRoute><AuthCallbackPage platform="linkedin" /></ProtectedRoute>} />
          <Route path="/settings/callback/instagram" element={<ProtectedRoute><AuthCallbackPage platform="instagram" /></ProtectedRoute>} />
          <Route path="*" element={<Navigate to="/" />} />
        </Routes>
      </main>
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
