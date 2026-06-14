/**
 * Client-side red ring drawn at normalised click coords.
 * Renders immediately on click (before backend response).
 * Pure SVG — no canvas operations needed.
 */
interface RedRingOverlayProps {
  x: number;
  y: number;
  containerWidth: number;
  containerHeight: number;
}

export function RedRingOverlay({
  x,
  y,
  containerWidth,
  containerHeight,
}: RedRingOverlayProps) {
  const cx = x * containerWidth;
  const cy = y * containerHeight;
  const r = Math.max(8, Math.max(containerWidth, containerHeight) * 0.05);

  return (
    <svg
      className="red-ring-overlay"
      viewBox={`0 0 ${containerWidth} ${containerHeight}`}
      aria-hidden="true"
    >
      <circle
        cx={cx}
        cy={cy}
        r={r}
        fill="none"
        stroke="#FF0033"
        strokeWidth={4}
      />
      <circle cx={cx} cy={cy} r={3} fill="#FF0033" />
    </svg>
  );
}
