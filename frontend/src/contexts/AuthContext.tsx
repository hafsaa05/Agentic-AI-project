import { createContext, useContext, useState } from 'react';
import type { ReactNode } from 'react';

interface AuthUser {
  name: string;
  email: string;
  token: string;
}

interface AuthCtx {
  user: AuthUser | null;
  login: (u: AuthUser) => void;
  logout: () => void;
}

const Ctx = createContext<AuthCtx>({} as AuthCtx);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(() => {
    try {
      return JSON.parse(localStorage.getItem('cb_auth') || 'null');
    } catch {
      return null;
    }
  });

  const login = (u: AuthUser) => {
    localStorage.setItem('cb_auth', JSON.stringify(u));
    setUser(u);
  };

  const logout = () => {
    localStorage.removeItem('cb_auth');
    setUser(null);
  };

  return <Ctx.Provider value={{ user, login, logout }}>{children}</Ctx.Provider>;
}

export const useAuth = () => useContext(Ctx);
