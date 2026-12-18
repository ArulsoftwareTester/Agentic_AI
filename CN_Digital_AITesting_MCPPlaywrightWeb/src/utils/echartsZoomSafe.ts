import { useEffect, useRef } from 'react';
import type { RefObject } from 'react';

/**
 * Zoom-safe pointer coordinates for ECharts canvas interactions.
 *
 * global.css applies a page-level `zoom: 0.75`. Under CSS zoom, Chrome
 * reports offsetX/offsetY in visual (zoomed) pixels while ECharts lays
 * out its geometry in unzoomed layout pixels, so zrender's hit-testing
 * shifts every hit region by 1/zoom (clicks and hover tooltips land on
 * the wrong slice). zrender's normalizeEvent honors explicit `zrX`/`zrY`
 * when present on the native event, so this hook rewrites them during
 * the capture phase (before zrender's own bubble listeners run) using
 * clientX/clientY scaled by chartWidth / boundingRectWidth — correct
 * under any zoom level, and a no-op at zoom 1.
 */

/** Minimal structural type so callers can pass the echarts instance. */
type ChartLike = { getWidth: () => number; getHeight: () => number };
type ChartGetter = () => ChartLike | null | undefined;

interface RectLike {
  left: number;
  top: number;
  width: number;
  height: number;
}

export function toChartLogicalPoint(
  chartWidth: number,
  chartHeight: number,
  rect: RectLike,
  clientX: number,
  clientY: number,
): { x: number; y: number } | null {
  if (!rect.width || !rect.height || !chartWidth || !chartHeight) return null;
  return {
    x: (clientX - rect.left) * (chartWidth / rect.width),
    y: (clientY - rect.top) * (chartHeight / rect.height),
  };
}

const ZOOM_SAFE_EVENTS = [
  'click',
  'dblclick',
  'mousedown',
  'mouseup',
  'mousemove',
  'mouseout',
  'contextmenu',
];

/**
 * Returns a ref to wrap a chart container in. While mounted, native mouse
 * events crossing the wrapper get `zrX`/`zrY` set to the chart's logical
 * (unzoomed) coordinates before zrender normalizes them.
 */
export function useZoomSafeEChartsCoords(
  getChart: ChartGetter,
): RefObject<HTMLDivElement | null> {
  const wrapRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const wrap = wrapRef.current;
    if (!wrap) return undefined;

    const rewrite = (ev: Event) => {
      const chart = getChart();
      if (!chart) return;
      const mouse = ev as MouseEvent & { zrX?: number; zrY?: number };
      const point = toChartLogicalPoint(
        chart.getWidth(),
        chart.getHeight(),
        wrap.getBoundingClientRect(),
        mouse.clientX,
        mouse.clientY,
      );
      if (!point) return;
      mouse.zrX = point.x;
      mouse.zrY = point.y;
    };

    ZOOM_SAFE_EVENTS.forEach((name) =>
      wrap.addEventListener(name, rewrite, true),
    );
    return () => {
      ZOOM_SAFE_EVENTS.forEach((name) =>
        wrap.removeEventListener(name, rewrite, true),
      );
    };
  }, [getChart]);

  return wrapRef;
}
