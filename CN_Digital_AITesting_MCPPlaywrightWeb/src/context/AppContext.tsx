import { createContext, useContext, useState, type ReactNode } from 'react';
import type { User } from '@/types/user';

type NavKey =
  | 'home' | 'suite' | 'library' | 'prd' | 'account' | 'terminology'
  | 'documentation' | 'mcp-guide' | 'context-capture' | 'cli'
  | 'new-project-online' | 'helper-manifest' | 'evolve-guide'
  | 'troubleshoot-sop' | 'how-it-works' | 'coach-once'
  | 'capability-insights' | 'tech-share' | 'tips' | 'todo'
  | 'project-overview' | 'device-config';

type AppContextType = {
  user: User | null; // User information
  setUser: (user: User | null) => void; // Function to update user information
  activeNavKey: NavKey; // Active navigation key
  setActiveNavKey: (key: NavKey) => void; // Function to update active navigation key
};

const AppContext = createContext<AppContextType | undefined>(undefined);

export const AppContextProvider = ({ children }: { children: ReactNode }) => {
  const [user, setUser] = useState<User | null>(null);
  const [activeNavKey, setActiveNavKey] = useState<NavKey>('home');
  return (
    <AppContext.Provider
      value={{ user, setUser, activeNavKey, setActiveNavKey }}
    >
      {children}
    </AppContext.Provider>
  );
};

export const useAppContext = () => {
  const context = useContext(AppContext);
  if (!context)
    throw new Error('useAppContext must be used within AppContextProvider');
  return context;
};