import { useState, useCallback, useEffect, useRef, useMemo } from 'react';
import { message } from 'antd';
import {
  getSuiteDebugInfo,
  getUnreadCount,
  markAsRead,
  clearSuiteDebugInfo,
  getDebugInfoLevel,
  updateDebugInfoLevel,
} from '@/api/debugInfo';
import type { DebugInfoEntry } from '@/types/api';

const CATEGORY_NUMERIC_MAP: Record<string, string> = {
  '1': 'Variable',
  '2': 'Dependency',
  '3': 'Execution',
  '4': 'Validation',
  '5': 'System',
};

function normalizeCategory(category: string): string {
  return CATEGORY_NUMERIC_MAP[String(category)] || String(category);
}

interface UseDebugInfoReturn {
  debugInfoEntries: DebugInfoEntry[];
  filteredEntries: DebugInfoEntry[];
  unreadCount: number;
  debugInfoLevel: number;
  minSeverity: number;
  setMinSeverity: (level: number) => void;
  isLoading: boolean;
  refreshDebugInfo: () => void;
  handleMarkAsRead: (entryIds: number[]) => void;
  handleClearAll: () => void;
  handleUpdateLevel: (level: number) => void;
  debugInfoError: string | null;
  clearError: () => void;
  isDrawerOpen: boolean;
  openDrawer: () => void;
  closeDrawer: () => void;
  addDebugInfo: (entries: DebugInfoEntry[]) => void;
  isFilteredByTestCase: boolean;
  toggleTestCaseFilter: () => void;
}

export function useDebugInfo(
  suiteId: string | number | null,
  testCaseId?: string | number | null,
): UseDebugInfoReturn {
  const [debugInfoEntries, setDebugInfoEntries] = useState<DebugInfoEntry[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [debugInfoLevel, setDebugInfoLevel] = useState(5);
  const [isLoading, setIsLoading] = useState(false);
  const [debugInfoError, setDebugInfoError] = useState<string | null>(null);
  const [isDrawerOpen, setIsDrawerOpen] = useState(false);
  const [isFilteredByTestCase, setIsFilteredByTestCase] = useState(true); // Default: filter by current case (user feedback: case detail page should show current case info by default, affects self-heal radar tab)
  const [minSeverity, setMinSeverity] = useState(2); // Default: show only Error
  const realtimeEntriesRef = useRef<DebugInfoEntry[]>([]);

  const filteredEntries = useMemo(() => {
    if (!isFilteredByTestCase || !testCaseId) return debugInfoEntries;
    const tcId = String(testCaseId);
    return debugInfoEntries.filter(e => String(e.TestCaseId) === tcId);
  }, [debugInfoEntries, isFilteredByTestCase, testCaseId]);

  const toggleTestCaseFilter = useCallback(() => {
    setIsFilteredByTestCase(prev => !prev);
  }, []);

  const fetchUnreadCount = useCallback(async () => {
    if (!suiteId) return;
    try {
      const res = await getUnreadCount(suiteId);
      if (res?.Tag === 1) {
        setUnreadCount(res.Data);
      }
    } catch {
      // silent
    }
  }, [suiteId]);

  const fetchDebugInfoLevel = useCallback(async () => {
    if (!suiteId) return;
    try {
      const res = await getDebugInfoLevel(suiteId);
      if (res?.Tag === 1) {
        setDebugInfoLevel(res.Data);
      }
    } catch {
      // silent
    }
  }, [suiteId]);

  const fetchDebugInfo = useCallback(async () => {
    if (!suiteId) {
      setDebugInfoError('No suite selected. Please associate a suite first.');
      return;
    }
    setIsLoading(true);
    setDebugInfoError(null);
    try {
      const res = await getSuiteDebugInfo(suiteId, minSeverity);
      if (res?.Tag === 1) {
        const dbEntries: DebugInfoEntry[] = (res.Data || []).map((e: any) => ({
          ...e,
          Category: normalizeCategory(e.Category),
        }));
        const merged = mergeEntries(dbEntries, realtimeEntriesRef.current);
        setDebugInfoEntries(merged);
      }
    } catch (err) {
      const errMsg = err instanceof Error ? err.message : 'Failed to load debug info';
      // Detect backend unavailable (network error / 5xx)
      const isBackendDown = errMsg.toLowerCase().includes('network') ||
        errMsg.toLowerCase().includes('timeout') ||
        errMsg.toLowerCase().includes('econnrefused') ||
        errMsg.toLowerCase().includes('status code 5');
      setDebugInfoError(isBackendDown
        ? `Backend service unavailable: ${errMsg}. DebugInfo cannot be loaded until backend is restored.`
        : errMsg);
    } finally {
      setIsLoading(false);
    }
  }, [suiteId, minSeverity]);

  const refreshDebugInfo = useCallback(() => {
    fetchDebugInfo();
    fetchUnreadCount();
  }, [fetchDebugInfo, fetchUnreadCount]);

  useEffect(() => {
    fetchDebugInfoLevel();
    fetchUnreadCount();
  }, [fetchDebugInfoLevel, fetchUnreadCount]);

  const openDrawer = useCallback(() => {
    setIsDrawerOpen(true);
    fetchDebugInfo();
  }, [fetchDebugInfo]);

  const closeDrawer = useCallback(() => {
    setIsDrawerOpen(false);
  }, []);

  const clearError = useCallback(() => {
    setDebugInfoError(null);
  }, []);

  const addDebugInfo = useCallback((entries: DebugInfoEntry[]) => {
    realtimeEntriesRef.current = [...realtimeEntriesRef.current, ...entries];
    setDebugInfoEntries(prev => mergeEntries(prev, entries));
    setUnreadCount(prev => prev + entries.length);
  }, []);

  const handleMarkAsRead = useCallback(async (entryIds: number[]) => {
    try {
      await markAsRead(entryIds);
      setDebugInfoEntries(prev =>
        prev.map(e => ({
          ...e,
          _isRead: true,
        } as any)),
      );
      fetchUnreadCount();
    } catch {
      message.error('Failed to mark as read');
    }
  }, [fetchUnreadCount]);

  const handleClearAll = useCallback(async () => {
    if (!suiteId) return;
    try {
      await clearSuiteDebugInfo(suiteId);
      setDebugInfoEntries([]);
      setUnreadCount(0);
      realtimeEntriesRef.current = [];
    } catch {
      message.error('Failed to clear debug info');
    }
  }, [suiteId]);

  const handleUpdateLevel = useCallback(async (level: number) => {
    if (!suiteId) return;
    try {
      await updateDebugInfoLevel(suiteId, level);
      setDebugInfoLevel(level);
      fetchDebugInfo();
    } catch {
      message.error('Failed to update level');
    }
  }, [suiteId, fetchDebugInfo]);

  return {
    debugInfoEntries,
    filteredEntries,
    unreadCount,
    debugInfoLevel,
    minSeverity,
    setMinSeverity,
    isLoading,
    refreshDebugInfo,
    handleMarkAsRead,
    handleClearAll,
    handleUpdateLevel,
    debugInfoError,
    clearError,
    isDrawerOpen,
    openDrawer,
    closeDrawer,
    addDebugInfo,
    isFilteredByTestCase,
    toggleTestCaseFilter,
  };
}

function mergeEntries(
  existing: DebugInfoEntry[],
  incoming: DebugInfoEntry[],
): DebugInfoEntry[] {
  const seen = new Set<string>();
  const result: DebugInfoEntry[] = [];
  for (const entry of [...existing, ...incoming]) {
    const key = `${entry.Timestamp}|${entry.Message}`;
    if (!seen.has(key)) {
      seen.add(key);
      result.push(entry);
    }
  }
  return result.sort((a, b) =>
    b.Timestamp.localeCompare(a.Timestamp),
  );
}
