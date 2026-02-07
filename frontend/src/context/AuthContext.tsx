import React, { createContext, useContext, useState, useEffect, useRef } from 'react';
import axios from 'axios';

axios.defaults.withCredentials = true;

interface AuthContextType {
  token: string | null;
  username: string | null;
  login: (token: string, refreshToken: string, username: string) => void;
  logout: () => void;
  isAuthenticated: boolean;
  sessionExpired: boolean;
  clearSessionExpired: () => void;
}

const AuthContext = createContext<AuthContextType>({
  token: null,
  username: null,
  login: () => {},
  logout: () => {},
  isAuthenticated: false,
  sessionExpired: false,
  clearSessionExpired: () => {},
});

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [token, setToken] = useState<string | null>(localStorage.getItem('token'));
  const [refreshToken, setRefreshToken] = useState<string | null>(localStorage.getItem('refresh_token'));
  const [username, setUsername] = useState<string | null>(localStorage.getItem('username'));
  const [sessionExpired, setSessionExpired] = useState(false);
  const isRefreshingRef = useRef(false);
  const refreshQueueRef = useRef<Array<(t: string | null) => void>>([]);
  const clearUserCache = () => {
    const keys = [
      'settings_social_connections',
      'settings_social_connections_ts',
      'settings_social_connections_force_refresh',
      'settings_brand_profiles',
      'settings_brand_profiles_ts',
      'seo_workflow_threads',
      'seo_workflow_threads_ts',
      'seo_workflow_brand_profiles',
      'seo_workflow_brand_profiles_ts',
      'image_studio_gallery'
    ];
    keys.forEach((key) => {
      try {
        localStorage.removeItem(key);
      } catch {}
    });
  };

  useEffect(() => {
    if (token) {
      // Set default header
      axios.defaults.headers.common['Authorization'] = `Bearer ${token}`;
      localStorage.setItem('token', token);
    } else {
      delete axios.defaults.headers.common['Authorization'];
      localStorage.removeItem('token');
    }
  }, [token]);
  
  useEffect(() => {
      if (refreshToken) {
          localStorage.setItem('refresh_token', refreshToken);
      } else {
          localStorage.removeItem('refresh_token');
      }
  }, [refreshToken]);

  // Add Axios Interceptor to handle 401 globally
  useEffect(() => {
    const interceptor = axios.interceptors.response.use(
      (response) => response,
      async (error) => {
        const originalRequest = error.config;
        
        // Prevent infinite loops
        if (error.response?.status === 401 && !originalRequest._retry) {
            originalRequest._retry = true;
            
            const currentRefreshToken = localStorage.getItem('refresh_token');
            if (currentRefreshToken) {
                try {
                    if (isRefreshingRef.current) {
                      const waitForToken = new Promise<string | null>((resolve) => {
                        refreshQueueRef.current.push(resolve);
                      });
                      const nextToken = await waitForToken;
                      if (nextToken) {
                        originalRequest.headers['Authorization'] = `Bearer ${nextToken}`;
                        return axios(originalRequest);
                      }
                      throw new Error("Refresh failed");
                    }
                    isRefreshingRef.current = true;
                    const res = await axios.post('/api/images/auth/refresh', {
                        refresh_token: currentRefreshToken
                    });
                    const { access_token, refresh_token: newRefreshToken } = res.data;
                    setToken(access_token);
                    setRefreshToken(newRefreshToken);
                    const q = refreshQueueRef.current.splice(0, refreshQueueRef.current.length);
                    q.forEach(fn => {
                      try { fn(access_token); } catch {}
                    });
                    originalRequest.headers['Authorization'] = `Bearer ${access_token}`;
                    return axios(originalRequest);
                    
                } catch (refreshErr) {
                    console.error("Refresh token failed", refreshErr);
                    const q = refreshQueueRef.current.splice(0, refreshQueueRef.current.length);
                    q.forEach(fn => {
                      try { fn(null); } catch {}
                    });
                    logout(true); // 标记为会话过期
                } finally {
                    isRefreshingRef.current = false;
                }
            } else {
                logout(true); // 标记为会话过期
            }
        }
        return Promise.reject(error);
      }
    );

    return () => {
      axios.interceptors.response.eject(interceptor);
    };
  }, []);

  useEffect(() => {
    if (username) {
      localStorage.setItem('username', username);
    } else {
      localStorage.removeItem('username');
    }
  }, [username]);

  // Verify token on mount
  useEffect(() => {
      const verifySession = async () => {
          if (token) {
              try {
                  await axios.get('/api/images/users/me');
              } catch (err) {
                  // If check fails (e.g. 401), logout will be triggered by interceptor
                  // But we can also be explicit here just in case
                  console.error("Token validation failed", err);
                  // Don't call logout here - interceptor will handle it
              }
          }
      };
      verifySession();
  }, []);

  const login = (newToken: string, newRefreshToken: string, newUsername: string) => {
    if (!username || username !== newUsername) {
      clearUserCache();
    }
    setToken(newToken);
    setRefreshToken(newRefreshToken);
    setUsername(newUsername);
  };

  const logout = (expired = false) => {
    const currentRefreshToken = localStorage.getItem('refresh_token');
    const payload = currentRefreshToken ? { refresh_token: currentRefreshToken } : undefined;
    axios.post('/api/images/auth/logout', payload).catch(() => {});
    clearUserCache();
    setToken(null);
    setRefreshToken(null);
    setUsername(null);
    if (expired) {
      setSessionExpired(true);
    }
  };

  const clearSessionExpired = () => {
    setSessionExpired(false);
  };

  return (
    <AuthContext.Provider value={{ token, username, login, logout, isAuthenticated: !!token, sessionExpired, clearSessionExpired }}>
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = () => useContext(AuthContext);
