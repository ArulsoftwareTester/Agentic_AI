/**
 * useLayoutResize — owns the left/right pane resize + collapse state for the
 * test case page's two-column layout (RunMonitor | StepEditor).
 *
 * Extracted from testCasePage.tsx (Wave 4 Task 14) to reduce the main file's
 * surface area. The hook encapsulates:
 *   - leftWidth / isDragging / isCollapsed state
 *   - mouse-driven resize (mousedown → mousemove → mouseup)
 *   - responsive clamping (1366 / 1600 breakpoints)
 *   - collapse toggle + matched-height sync via ResizeObserver
 *
 * Returned refs MUST be attached to the container div and the left pane div
 * for the ResizeObserver + mouse handlers to work.
 */
import { useState, useEffect, useRef, useCallback, useLayoutEffect } from 'react';

export interface UseLayoutResizeResult {
  /** Percentage width of the left pane (10-54). */
  leftWidth: number;
  setLeftWidth: React.Dispatch<React.SetStateAction<number>>;
  isDragging: boolean;
  isCollapsed: boolean;
  /** Ref to the outer flex container (the case-layout div). */
  containerRef: React.RefObject<HTMLDivElement | null>;
  /** Ref to the left pane (used for matched-height sync). */
  caseLeftRef: React.RefObject<HTMLDivElement | null>;
  /** Matched height of the left pane, synced via ResizeObserver. Null when collapsed. */
  matchedLeftHeight: number | null;
  /** Effective left width (0 when collapsed, leftWidth otherwise). */
  getDisplayLeftWidth: () => number;
  toggleCollapse: () => void;
  handleResizeMouseDown: (e: React.MouseEvent) => void;
}

export function useLayoutResize(): UseLayoutResizeResult {
  const [leftWidth, setLeftWidth] = useState<number>(
    window.innerWidth <= 1366 ? 45 : window.innerWidth <= 1600 ? 50 : 54,
  );
  const [isDragging, setIsDragging] = useState<boolean>(false);
  const [startX, setStartX] = useState<number>(0);
  const [startWidth, setStartWidth] = useState<number>(54);
  const [isCollapsed, setIsCollapsed] = useState<boolean>(false);
  const containerRef = useRef<HTMLDivElement>(null);
  const caseLeftRef = useRef<HTMLDivElement>(null);
  const [matchedLeftHeight, setMatchedLeftHeight] = useState<number | null>(null);

  const toggleCollapse = useCallback(() => {
    setIsCollapsed((prev) => !prev);
  }, []);

  const getDisplayLeftWidth = useCallback(() => {
    return isCollapsed ? 0 : leftWidth;
  }, [isCollapsed, leftWidth]);

  // Sync left-pane height to right-pane via ResizeObserver so both columns
  // match height (prevents the right pane from overflowing the left).
  useLayoutEffect(() => {
    if (isCollapsed) {
      setMatchedLeftHeight(null);
      return;
    }
    const el = caseLeftRef.current;
    if (!el) {
      setMatchedLeftHeight(null);
      return;
    }
    const update = () => setMatchedLeftHeight(el.offsetHeight);
    update();
    const ro = new ResizeObserver(update);
    ro.observe(el);
    return () => ro.disconnect();
  }, [isCollapsed, leftWidth]);

  // Responsive clamping: shrink leftWidth if the window narrows below the
  // breakpoint the current width was designed for.
  useEffect(() => {
    const handleResize = () => {
      if (window.innerWidth <= 1366 && leftWidth > 50) {
        setLeftWidth(45);
      } else if (window.innerWidth > 1366 && window.innerWidth <= 1600 && leftWidth > 54) {
        setLeftWidth(50);
      }
    };
    window.addEventListener('resize', handleResize);
    return () => window.removeEventListener('resize', handleResize);
  }, [leftWidth]);

  const handleResizeMouseMove = useCallback(
    (e: MouseEvent) => {
      if (!containerRef.current) return;
      const containerWidth = containerRef.current.offsetWidth;
      const deltaX = e.clientX - startX;
      const deltaPercent = (deltaX / containerWidth) * 100;
      setLeftWidth(Math.max(10, Math.min(54, startWidth + deltaPercent)));
    },
    [startX, startWidth],
  );

  const handleResizeMouseUp = useCallback(() => {
    setIsDragging(false);
    document.removeEventListener('mousemove', handleResizeMouseMove);
    document.removeEventListener('mouseup', handleResizeMouseUp);
  }, [handleResizeMouseMove]);

  const handleResizeMouseDown = useCallback(
    (e: React.MouseEvent) => {
      e.preventDefault();
      setIsDragging(true);
      setStartX(e.clientX);
      setStartWidth(leftWidth);
      document.addEventListener('mousemove', handleResizeMouseMove);
      document.addEventListener('mouseup', handleResizeMouseUp);
    },
    [leftWidth, handleResizeMouseMove, handleResizeMouseUp],
  );

  // Cleanup listeners on unmount.
  useEffect(() => {
    return () => {
      document.removeEventListener('mousemove', handleResizeMouseMove);
      document.removeEventListener('mouseup', handleResizeMouseUp);
    };
  }, [handleResizeMouseMove, handleResizeMouseUp]);

  return {
    leftWidth,
    setLeftWidth,
    isDragging,
    isCollapsed,
    containerRef,
    caseLeftRef,
    matchedLeftHeight,
    getDisplayLeftWidth,
    toggleCollapse,
    handleResizeMouseDown,
  };
}
