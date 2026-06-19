interface SampleGalleryProps {
  onSelect: (imageId: string, imageUrl: string) => void;
  disabled?: boolean;
}

const SAMPLES = [
  { id: "sample-01", file: "01_red_dress.jpg", label: "Red Dress" },
  { id: "sample-02", file: "02_denim_jacket.jpg", label: "Denim Jacket" },
  { id: "sample-03", file: "03_white_sneakers.jpg", label: "White Sneakers" },
  { id: "sample-04", file: "04_chinos.jpg", label: "Chinos" },
  { id: "sample-05", file: "05_houndstooth_blazer.jpg", label: "Houndstooth Blazer" },
  { id: "sample-06", file: "06_paisley_scarf.jpg", label: "Paisley Scarf" },
  { id: "sample-07", file: "07_leather_boots.jpg", label: "Leather Boots" },
  { id: "sample-08", file: "08_background.jpg", label: "Background" },
  { id: "sample-09", file: "09_logo_tee.jpg", label: "Logo Tee" },
  { id: "sample-10", file: "10_corner_click.jpg", label: "Corner Click" },
] as const;

export function SampleGallery({ onSelect, disabled }: SampleGalleryProps) {
  return (
    <div className="sample-gallery">
      <style>{`
        .sample-gallery { display: flex; flex-direction: column; gap: 0.75rem; }
        .sample-gallery-title {
          font-size: 0.875rem;
          font-weight: 600;
          color: var(--color-text);
        }
        .sample-grid {
          display: grid;
          grid-template-columns: repeat(auto-fill, minmax(120px, 1fr));
          gap: 0.75rem;
        }
        @media (min-width: 640px) {
          .sample-grid { grid-template-columns: repeat(5, 1fr); }
        }
        .sample-card {
          background: var(--color-surface);
          border-radius: var(--radius);
          box-shadow: var(--shadow);
          overflow: hidden;
          cursor: pointer;
          transition: transform 0.15s, box-shadow 0.15s;
          border: 2px solid transparent;
        }
        .sample-card:hover:not(.sample-card--disabled) {
          transform: translateY(-2px);
          box-shadow: 0 4px 16px rgba(0, 0, 0, 0.12);
          border-color: var(--color-accent);
        }
        .sample-card:focus-visible {
          outline: 2px solid var(--color-accent);
          outline-offset: 2px;
        }
        .sample-card--disabled {
          opacity: 0.5;
          cursor: not-allowed;
        }
        .sample-card img {
          width: 100%;
          aspect-ratio: 1;
          object-fit: cover;
          display: block;
        }
        .sample-card-label {
          padding: 0.35rem 0.5rem;
          font-size: 0.75rem;
          color: var(--color-muted);
          text-align: center;
          white-space: nowrap;
          overflow: hidden;
          text-overflow: ellipsis;
        }
      `}</style>

      <p className="sample-gallery-title">Or try a sample image</p>
      <div className="sample-grid">
        {SAMPLES.map((sample) => {
          const url = `/samples/${sample.file}`;
          return (
            <div
              key={sample.id}
              className={`sample-card${disabled ? " sample-card--disabled" : ""}`}
              role="button"
              tabIndex={disabled ? -1 : 0}
              aria-label={`Select ${sample.label}`}
              onClick={() => !disabled && onSelect(sample.id, url)}
              onKeyDown={(e) => {
                if (!disabled && (e.key === "Enter" || e.key === " ")) {
                  e.preventDefault();
                  onSelect(sample.id, url);
                }
              }}
            >
              <img src={url} alt={sample.label} loading="lazy" />
              <div className="sample-card-label">{sample.label}</div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
