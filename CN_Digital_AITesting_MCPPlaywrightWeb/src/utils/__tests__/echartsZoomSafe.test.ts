import { describe, it, expect } from 'vitest';
import { toChartLogicalPoint } from '../echartsZoomSafe';

describe('toChartLogicalPoint', () => {
  // Real-world fixture: chart laid out at 253x200 layout px, displayed at
  // 189.75x150 because global.css applies zoom: 0.75.
  const ZOOMED_RECT = {
    left: 402.5,
    top: 476.6,
    width: 189.75,
    height: 150,
  };

  it('maps visual (zoomed) points to unzoomed layout coordinates', () => {
    // Displayed center -> chart layout center (126.5, 100).
    const point = toChartLogicalPoint(
      253,
      200,
      ZOOMED_RECT,
      ZOOMED_RECT.left + ZOOMED_RECT.width / 2,
      ZOOMED_RECT.top + ZOOMED_RECT.height / 2,
    );
    expect(point).not.toBeNull();
    expect(point!.x).toBeCloseTo(126.5, 6);
    expect(point!.y).toBeCloseTo(100, 6);
  });

  it('maps a zoomed gray-slice point into the correct layout region', () => {
    // Visual point at 337.5deg cw / r=52.5 from the displayed center —
    // visually on the stamped slice, previously unclickable because the
    // hit test compared raw visual px against layout geometry.
    const dx = 52.5 * Math.sin((337.5 * Math.PI) / 180);
    const dy = -52.5 * Math.cos((337.5 * Math.PI) / 180);
    const point = toChartLogicalPoint(
      253,
      200,
      ZOOMED_RECT,
      ZOOMED_RECT.left + ZOOMED_RECT.width / 2 + dx,
      ZOOMED_RECT.top + ZOOMED_RECT.height / 2 + dy,
    );
    const vx = point!.x - 126.5;
    const vy = point!.y - 100;
    const radius = Math.hypot(vx, vy);
    const degCw = (Math.atan2(vx, -vy) * 180) / Math.PI;
    expect(radius).toBeCloseTo(70, 5); // inside the 58%-82% donut ring
    expect(degCw).toBeCloseTo(-22.5, 5); // 337.5deg cw from top
  });

  it('is an identity mapping when zoom is 1 (rect equals layout size)', () => {
    const point = toChartLogicalPoint(200, 150, { left: 10, top: 20, width: 200, height: 150 }, 60, 95);
    expect(point).toEqual({ x: 50, y: 75 });
  });

  it('returns null for degenerate rect or chart sizes', () => {
    expect(toChartLogicalPoint(253, 200, { ...ZOOMED_RECT, width: 0 }, 1, 1)).toBeNull();
    expect(toChartLogicalPoint(253, 200, { ...ZOOMED_RECT, height: 0 }, 1, 1)).toBeNull();
    expect(toChartLogicalPoint(0, 200, ZOOMED_RECT, 1, 1)).toBeNull();
    expect(toChartLogicalPoint(253, 0, ZOOMED_RECT, 1, 1)).toBeNull();
  });
});
