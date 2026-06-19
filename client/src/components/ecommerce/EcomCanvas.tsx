import { useCallback, useRef, useState } from "react";
import { RedRingOverlay } from "../shared/RedRingOverlay";
import { RippleEffect } from "../shared/RippleEffect";

interface EcomCanvasProps {
  imageUrl: string;
  loading: boolean;
  onClick: (x: number, y: number) => void;
  clickPoint?: { x: number; y: number } | null;
}

export function EcomCanvas({ imageUrl, loading, onClick, clickPoint }: EcomCanvasProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [ripple, setRipple] = useState<{ x: number; y: number } | null>(null);
  const [dimensions, setDimensions] = useState<{ w: number; h: number } | null>(null);

  const handleImageLoad = useCallback(() => {
    if (containerRef.current) {
      const rect = containerRef.current.getBoundingClientRect();
      setDimensions({ w: rect.width, h: rect.height });
    }
  }, []);

  const handleClick = useCallback(
    (e: React.MouseEvent<HTMLDivElement>) => {
      if (loading) return;
      const container = containerRef.current;
      if (!container) return;

      const rect = container.getBoundingClientRect();
      const pixelX = e.clientX - rect.left;
      const pixelY = e.clientY - rect.top;
      const normX = pixelX / rect.width;
      const normY = pixelY / rect.height;

      setRipple({ x: pixelX, y: pixelY });
      setDimensions({ w: rect.width, h: rect.height });
      onClick(normX, normY);
    },
    [loading, onClick]
  );

  return (
    <div className="ecom-canvas-wrapper">
      <style>{`
        .ecom-canvas-wrapper { position: relative; display: inline-block; width: 100%; }
        .ecom-canvas {
          position: relative;
          display: inline-block;
          cursor: crosshair;
          border-radius: var(--radius);
          overflow: hidden;
          box-shadow: var(--shadow);
          line-height: 0;
          width: 100%;
        }
        .ecom-canvas.is-loading { cursor: wait; }
        .ecom-canvas img {
          width: 100%;
          height: auto;
          display: block;
        }
      `}</style>

      <div
        ref={containerRef}
        className={`ecom-canvas${loading ? " is-loading" : ""}`}
        onClick={handleClick}
        role="img"
        aria-label="Click on a garment to identify it"
      >
        <img
          src={imageUrl}
          alt="Uploaded fashion image"
          onLoad={handleImageLoad}
          draggable={false}
        />

        {clickPoint && dimensions && (
          <RedRingOverlay
            x={clickPoint.x}
            y={clickPoint.y}
            containerWidth={dimensions.w}
            containerHeight={dimensions.h}
          />
        )}

        {ripple && (
          <RippleEffect
            x={ripple.x}
            y={ripple.y}
            onDone={() => setRipple(null)}
          />
        )}
      </div>
    </div>
  );
}
