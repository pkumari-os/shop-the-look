import { useEffect, useRef } from "react";

interface RippleEffectProps {
  x: number;
  y: number;
  onDone?: () => void;
}

export function RippleEffect({ x, y, onDone }: RippleEffectProps) {
  const ref = useRef<HTMLSpanElement>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const timer = setTimeout(() => onDone?.(), 600);
    return () => clearTimeout(timer);
  }, [onDone]);

  return (
    <span
      ref={ref}
      className="ripple-effect"
      style={{ left: x, top: y }}
      aria-hidden="true"
    />
  );
}
