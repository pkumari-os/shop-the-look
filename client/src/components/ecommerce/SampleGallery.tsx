import { useState } from "react";
import { postUpload } from "../../services/apiClient";

interface SampleGalleryProps {
  onSelect: (imageId: string, imageUrl: string) => void;
  disabled?: boolean;
}

const SAMPLES = [
  { file: "01_red_dress.jpg", label: "Red Dress" },
  { file: "02_denim_jacket.jpg", label: "Denim Jacket" },
  { file: "03_white_sneakers.jpg", label: "White Sneakers" },
  { file: "04_chinos.jpg", label: "Chinos" },
  { file: "05_houndstooth_blazer.jpg", label: "Houndstooth Blazer" },
  { file: "06_paisley_scarf.jpg", label: "Paisley Scarf" },
  { file: "07_leather_boots.jpg", label: "Leather Boots" },
  { file: "08_background.jpg", label: "Background" },
  { file: "09_logo_tee.jpg", label: "Logo Tee" },
  { file: "10_corner_click.jpg", label: "Corner Click" },
] as const;

export function SampleGallery({ onSelect, disabled }: SampleGalleryProps) {
  const [uploading, setUploading] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleSelect = async (file: string) => {
    if (disabled || uploading) return;
    setUploading(file);
    setError(null);

    try {
      // Fetch the sample image and upload it to the backend
      const url = `/samples/${file}`;
      const resp = await fetch(url);
      if (!resp.ok) {
        throw new Error(`Failed to load sample: ${resp.status}`);
      }
      const blob = await resp.blob();
      const sampleFile = new File([blob], file, { type: blob.type || "image/jpeg" });
      const result = await postUpload(sampleFile);
      onSelect(result.imageId, result.url);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load sample");
    } finally {
      setUploading(null);
    }
  };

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
          position: relative;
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
        .sample-card--uploading {
          opacity: 0.7;
          pointer-events: none;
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
        .sample-upload-indicator {
          position: absolute;
          inset: 0;
          background: rgba(255,255,255,0.6);
          display: flex;
          align-items: center;
          justify-content: center;
          font-size: 0.75rem;
          color: var(--color-text);
        }
        .sample-error {
          color: var(--color-accent);
          font-size: 0.75rem;
          text-align: center;
        }
      `}</style>

      <p className="sample-gallery-title">Or try a sample image</p>
      {error && <p className="sample-error">{error}</p>}
      <div className="sample-grid">
        {SAMPLES.map((sample) => {
          const url = `/samples/${sample.file}`;
          const isUploading = uploading === sample.file;
          return (
            <div
              key={sample.file}
              className={`sample-card${disabled ? " sample-card--disabled" : ""}${isUploading ? " sample-card--uploading" : ""}`}
              role="button"
              tabIndex={disabled ? -1 : 0}
              aria-label={`Select ${sample.label}`}
              onClick={() => handleSelect(sample.file)}
              onKeyDown={(e) => {
                if (!disabled && (e.key === "Enter" || e.key === " ")) {
                  e.preventDefault();
                  handleSelect(sample.file);
                }
              }}
            >
              <img src={url} alt={sample.label} loading="lazy" />
              <div className="sample-card-label">{sample.label}</div>
              {isUploading && (
                <div className="sample-upload-indicator">Loading...</div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
