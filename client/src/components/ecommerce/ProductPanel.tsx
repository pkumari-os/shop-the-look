import type { EcomStage } from "../../stores/explorationReducer";
import type { IdentifiedItem, ProductMatch } from "../../types";
import { ErrorState } from "../shared/ErrorState";
import { SkeletonLoader } from "../shared/SkeletonLoader";
import { IdentifiedItemCard } from "./IdentifiedItemCard";
import { ProductCard } from "./ProductCard";

interface ProductPanelProps {
  stage: EcomStage;
  item: IdentifiedItem | null;
  products: ProductMatch[];
  totalCount: number;
  error: string | null;
  retryable: boolean;
  onRetry: () => void;
  onReset: () => void;
}

function StageMessage({ text }: { text: string }) {
  return (
    <div className="panel-stage-message">
      <span className="panel-spinner" aria-hidden="true" />
      <span>{text}</span>
    </div>
  );
}

function SkeletonGrid() {
  return (
    <div className="product-grid">
      {Array.from({ length: 4 }).map((_, i) => (
        <div key={i} className="product-card-skeleton">
          <SkeletonLoader width="100%" height="0" className="product-skeleton-img" />
          <div style={{ padding: "0.6rem 0.75rem", display: "flex", flexDirection: "column", gap: "0.35rem" }}>
            <SkeletonLoader width="80%" height="0.75rem" />
            <SkeletonLoader width="50%" height="0.75rem" />
          </div>
        </div>
      ))}
    </div>
  );
}

export function ProductPanel({
  stage,
  item,
  products,
  totalCount,
  error,
  retryable,
  onRetry,
  onReset,
}: ProductPanelProps) {
  return (
    <div className="product-panel">
      <style>{`
        .product-panel {
          display: flex;
          flex-direction: column;
          gap: 1rem;
        }
        .panel-stage-message {
          display: flex;
          align-items: center;
          gap: 0.5rem;
          padding: 1rem;
          font-size: 0.875rem;
          color: var(--color-muted);
        }
        .panel-spinner {
          width: 16px;
          height: 16px;
          border: 2px solid var(--color-muted);
          border-top-color: var(--color-accent);
          border-radius: 50%;
          animation: panel-spin 0.7s linear infinite;
        }
        @keyframes panel-spin {
          to { transform: rotate(360deg); }
        }
        .product-grid {
          display: grid;
          grid-template-columns: repeat(auto-fill, minmax(160px, 1fr));
          gap: 0.75rem;
        }
        @media (min-width: 640px) {
          .product-grid { grid-template-columns: repeat(3, 1fr); }
        }
        @media (min-width: 900px) {
          .product-grid { grid-template-columns: repeat(4, 1fr); }
        }
        .product-card-skeleton {
          background: var(--color-surface);
          border-radius: var(--radius);
          box-shadow: var(--shadow);
          overflow: hidden;
        }
        .product-skeleton-img {
          aspect-ratio: 1;
          padding-top: 100%;
        }
        .panel-idle {
          text-align: center;
          padding: 2rem 1rem;
          color: var(--color-muted);
          font-size: 0.875rem;
        }
        .panel-no-item {
          display: flex;
          flex-direction: column;
          align-items: center;
          gap: 0.75rem;
          padding: 2rem;
          text-align: center;
          color: var(--color-muted);
        }
        .panel-no-matches {
          text-align: center;
          padding: 2rem 1rem;
          color: var(--color-muted);
          font-size: 0.875rem;
        }
        .product-count {
          font-size: 0.8125rem;
          color: var(--color-muted);
        }
      `}</style>

      {stage === "idle" && (
        <div className="panel-idle">
          Click on a garment in the image to find matching products.
        </div>
      )}

      {stage === "classifying" && (
        <StageMessage text="Classifying image\u2026" />
      )}

      {stage === "identifying" && (
        <StageMessage text="Identifying garment\u2026" />
      )}

      {stage === "identified" && item && (
        <>
          <IdentifiedItemCard item={item} />
          <StageMessage text="Searching for products\u2026" />
        </>
      )}

      {stage === "searching" && (
        <>
          {item && <IdentifiedItemCard item={item} />}
          <SkeletonGrid />
        </>
      )}

      {stage === "streaming" && (
        <>
          {item && <IdentifiedItemCard item={item} />}
          <div className="product-grid">
            {products.map((p) => (
              <ProductCard key={p.id} product={p} />
            ))}
          </div>
        </>
      )}

      {stage === "done" && (
        <>
          {item && <IdentifiedItemCard item={item} />}
          {totalCount === 0 ? (
            <div className="panel-no-matches">
              <p>No matches found. Try clicking a different garment.</p>
              <button className="btn btn-secondary" onClick={onReset} style={{ marginTop: "0.5rem" }}>
                Start Over
              </button>
            </div>
          ) : (
            <>
              <span className="product-count">
                {totalCount} {totalCount === 1 ? "product" : "products"} found
              </span>
              <div className="product-grid">
                {products.map((p) => (
                  <ProductCard key={p.id} product={p} />
                ))}
              </div>
            </>
          )}
        </>
      )}

      {stage === "no_item" && (
        <div className="panel-no-item">
          <span style={{ fontSize: "2rem" }} aria-hidden="true">
            &#128683;
          </span>
          <p>No garment detected at that location.</p>
          <button className="btn btn-secondary" onClick={onRetry}>
            Try Again
          </button>
        </div>
      )}

      {stage === "error" && error && (
        <ErrorState
          message={error}
          retryable={retryable}
          onRetry={onRetry}
        />
      )}
    </div>
  );
}
