import React, { createContext, useContext, useState, useEffect } from 'react';
import axios from 'axios';

axios.defaults.withCredentials = true;

interface AuthContextType {
  token: string | null;
  username: string | null;
  login: (token: string, refreshToken: string, username: string) => void;
  logout: () => void;
  isAuthenticated: boolean;
}

const AuthContext = createContext<AuthContextType>({
  token: null,
  username: null,
  login: () => {},
  logout: () => {},
  isAuthenticated: false,
});

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [token, setToken] = useState<string | null>(localStorage.getItem('token'));
  const [refreshToken, setRefreshToken] = useState<string | null>(localStorage.getItem('refresh_token'));
  const [username, setUsername] = useState<string | null>(localStorage.getItem('username'));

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
                    console.log("Attempting to refresh token...");
                    const res = await axios.post('/api/images/auth/refresh', {
                        refresh_token: currentRefreshToken
                    });
                    
                    const { access_token, refresh_token: newRefreshToken } = res.data;
                    
                    // Update state and storage
                    setToken(access_token);
                    setRefreshToken(newRefreshToken);
                    
                    // Retry original request with new token
                    originalRequest.headers['Authorization'] = `Bearer ${access_token}`;
                    return axios(originalRequest);
                    
                } catch (refreshErr) {
                    console.error("Refresh token failed", refreshErr);
                    logout();
                }
            } else {
                logout();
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
                  logout();
              }
          }
      };
      verifySession();
  }, []);

  const login = (newToken: string, newRefreshToken: string, newUsername: string) => {
    setToken(newToken);
    setRefreshToken(newRefreshToken);
    setUsername(newUsername);
  };

  const logout = () => {
    axios.post('/api/images/auth/logout').catch(() => {});
    setToken(null);
    setRefreshToken(null);
    setUsername(null);
  };

  return (
    <AuthContext.Provider value={{ token, username, login, logout, isAuthenticated: !!token }}>
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = () => useContext(AuthContext);
