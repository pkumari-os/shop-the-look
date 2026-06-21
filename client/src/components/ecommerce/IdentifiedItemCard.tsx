import type { IdentifiedItem } from "../../types";

interface IdentifiedItemCardProps {
  item: IdentifiedItem;
}

function confidenceLevel(c: number): "high" | "medium" | "low" {
  if (c >= 0.75) return "high";
  if (c >= 0.4) return "medium";
  return "low";
}

function formatPercent(c: number): string {
  return `${Math.round(c * 100)}%`;
}

export function IdentifiedItemCard({ item }: IdentifiedItemCardProps) {
  const level = confidenceLevel(item.confidence);

  const attributes: { label: string; value: string }[] = [];
  if (item.category) attributes.push({ label: "Category", value: item.category });
  if (item.gender) attributes.push({ label: "Gender", value: item.gender });
  if (item.color) attributes.push({ label: "Color", value: item.color });
  if (item.pattern) attributes.push({ label: "Pattern", value: item.pattern });
  if (item.fabric) attributes.push({ label: "Fabric", value: item.fabric });
  if (item.style) attributes.push({ label: "Style", value: item.style });
  if (item.brand_cues) attributes.push({ label: "Brand cues", value: item.brand_cues });

  return (
    <div className="identified-item-card">
      <style>{`
        .identified-item-card {
          background: var(--color-surface);
          border-radius: var(--radius);
          box-shadow: var(--shadow);
          padding: 1rem;
          display: flex;
          flex-direction: column;
          gap: 0.75rem;
        }
        .identified-item-header {
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 0.5rem;
        }
        .identified-item-title {
          font-size: 0.875rem;
          font-weight: 600;
          color: var(--color-text);
        }
        .confidence-badge {
          display: inline-flex;
          align-items: center;
          gap: 0.25rem;
          padding: 0.2rem 0.5rem;
          border-radius: 999px;
          font-size: 0.75rem;
          font-weight: 600;
        }
        .confidence-badge--high { background: #d4edda; color: #155724; }
        .confidence-badge--medium { background: #fff3cd; color: #856404; }
        .confidence-badge--low { background: #f8d7da; color: #721c24; }
        .identified-item-chips {
          display: flex;
          flex-wrap: wrap;
          gap: 0.4rem;
        }
        .attr-chip {
          display: inline-flex;
          align-items: center;
          gap: 0.25rem;
          padding: 0.2rem 0.6rem;
          border-radius: 999px;
          font-size: 0.75rem;
          background: var(--color-bg);
          color: var(--color-text);
          border: 1px solid #e0e0e0;
        }
        .attr-chip-label {
          font-weight: 600;
          color: var(--color-muted);
        }
      `}</style>

      <div className="identified-item-header">
        <span className="identified-item-title">Identified Item</span>
        <span className={`confidence-badge confidence-badge--${level}`}>
          {formatPercent(item.confidence)} confidence
        </span>
      </div>

      {attributes.length > 0 && (
        <div className="identified-item-chips">
          {attributes.map((attr) => (
            <span key={attr.label} className="attr-chip">
              <span className="attr-chip-label">{attr.label}:</span>
              {attr.value}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
