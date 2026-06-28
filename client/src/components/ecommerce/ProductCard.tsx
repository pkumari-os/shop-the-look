import { useState } from "react";
import type { ProductMatch } from "../../types";

interface ProductCardProps {
  product: ProductMatch;
}

function formatPrice(cents: number, currency: string): string {
  const amount = cents / 100;
  try {
    return new Intl.NumberFormat(undefined, {
      style: "currency",
      currency,
      minimumFractionDigits: 0,
      maximumFractionDigits: 2,
    }).format(amount);
  } catch {
    return `${amount.toFixed(2)} ${currency}`;
  }
}

export function ProductCard({ product }: ProductCardProps) {
  const [imgLoaded, setImgLoaded] = useState(false);

  return (
    <div className="product-card" tabIndex={0}>
      <style>{`
        .product-card {
          background: var(--color-surface);
          border-radius: var(--radius);
          box-shadow: var(--shadow);
          overflow: hidden;
          display: flex;
          flex-direction: column;
          transition: transform 0.15s, box-shadow 0.15s;
        }
        .product-card:hover {
          transform: translateY(-2px);
          box-shadow: 0 4px 16px rgba(0, 0, 0, 0.12);
        }
        .product-card-img {
          position: relative;
          width: 100%;
          aspect-ratio: 1;
          background: var(--color-bg);
          overflow: hidden;
        }
        .product-card-img img {
          width: 100%;
          height: 100%;
          object-fit: cover;
          display: block;
          opacity: 0;
          transition: opacity 0.2s;
        }
        .product-card-img img.loaded { opacity: 1; }
        .product-card-img .skeleton {
          position: absolute;
          inset: 0;
        }
        .product-card-body {
          padding: 0.6rem 0.75rem;
          display: flex;
          flex-direction: column;
          gap: 0.35rem;
          flex: 1;
        }
        .product-card-title {
          font-size: 0.8125rem;
          font-weight: 500;
          color: var(--color-text);
          line-height: 1.3;
          display: -webkit-box;
          -webkit-line-clamp: 2;
          -webkit-box-orient: vertical;
          overflow: hidden;
        }
        .product-card-meta {
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 0.4rem;
          flex-wrap: wrap;
        }
        .product-card-price {
          font-size: 0.875rem;
          font-weight: 700;
          color: var(--color-text);
        }
        .retailer-chip {
          display: inline-block;
          padding: 0.15rem 0.5rem;
          border-radius: 999px;
          font-size: 0.6875rem;
          font-weight: 600;
          background: var(--color-primary);
          color: white;
        }
        .score-badge {
          display: inline-block;
          padding: 0.1rem 0.4rem;
          border-radius: 4px;
          font-size: 0.6875rem;
          font-weight: 600;
          background: #e0e0e0;
          color: var(--color-text);
        }
        .product-card-actions { padding: 0 0.75rem 0.6rem; }
        .product-card-link {
          display: inline-flex;
          align-items: center;
          gap: 0.25rem;
          font-size: 0.8125rem;
          font-weight: 500;
          color: var(--color-accent);
          text-decoration: none;
        }
        .product-card-link:hover { text-decoration: underline; }
      `}</style>

      <div className="product-card-img">
        {!imgLoaded && (
          <span
            className="skeleton"
            style={{ width: "100%", height: "100%", display: "block" }}
            aria-hidden="true"
          />
        )}
        <img
          src={product.image_url}
          alt={product.title}
          loading="lazy"
          className={imgLoaded ? "loaded" : ""}
          onLoad={() => setImgLoaded(true)}
        />
      </div>

      <div className="product-card-body">
        <p className="product-card-title" title={product.title}>
          {product.title}
        </p>
        <div className="product-card-meta">
          <span className="product-card-price">
            {formatPrice(product.price_cents, product.currency)}
          </span>
          <span className="retailer-chip">{product.retailer_display}</span>
        </div>
        {product.score != null && (
          <span className="score-badge">Score: {product.score.toFixed(2)}</span>
        )}
      </div>

      <div className="product-card-actions">
        <a
          className="product-card-link"
          href={product.product_url}
          target="_blank"
          rel="noopener noreferrer"
        >
          View &rarr;
        </a>
      </div>
    </div>
  );
}
