import { useCallback, useRef, useState } from "react";
import { postUpload } from "../../services/apiClient";

interface ImageUploaderProps {
  onUpload: (imageId: string, imageUrl: string) => void;
  disabled?: boolean;
}

const ACCEPTED_TYPES = new Set(["image/jpeg", "image/png"]);

export function ImageUploader({ onUpload, disabled }: ImageUploaderProps) {
  const [preview, setPreview] = useState<string | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [dragOver, setDragOver] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const validateAndStage = useCallback((f: File) => {
    setError(null);
    if (!ACCEPTED_TYPES.has(f.type)) {
      setError("Unsupported file type. Only JPEG and PNG are accepted.");
      setFile(null);
      setPreview(null);
      return;
    }
    setFile(f);
    const url = URL.createObjectURL(f);
    setPreview(url);
  }, []);

  const handleDrop = useCallback(
    (e: React.DragEvent) => {
      e.preventDefault();
      setDragOver(false);
      const f = e.dataTransfer.files[0];
      if (f) validateAndStage(f);
    },
    [validateAndStage]
  );

  const handleFileChange = useCallback(
    (e: React.ChangeEvent<HTMLInputElement>) => {
      const f = e.target.files?.[0];
      if (f) validateAndStage(f);
    },
    [validateAndStage]
  );

  const handleUpload = useCallback(async () => {
    if (!file || uploading || disabled) return;
    setError(null);
    setUploading(true);
    try {
      const res = await postUpload(file);
      onUpload(res.imageId, res.url);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed.");
    } finally {
      setUploading(false);
    }
  }, [file, uploading, disabled, onUpload]);

  const handleClear = useCallback(() => {
    setFile(null);
    setPreview(null);
    setError(null);
    if (inputRef.current) inputRef.current.value = "";
  }, []);

  const isDisabled = disabled || uploading;

  return (
    <div className="image-uploader">
      <style>{`
        .image-uploader { display: flex; flex-direction: column; gap: 0.75rem; }
        .upload-dropzone {
          border: 2px dashed var(--color-muted);
          border-radius: var(--radius);
          padding: 2rem;
          text-align: center;
          cursor: pointer;
          transition: border-color 0.15s, background 0.15s;
          background: var(--color-surface);
        }
        .upload-dropzone.drag-over {
          border-color: var(--color-accent);
          background: rgba(233, 69, 96, 0.04);
        }
        .upload-dropzone.disabled {
          opacity: 0.5;
          cursor: not-allowed;
        }
        .upload-dropzone-text { color: var(--color-muted); font-size: 0.875rem; }
        .upload-dropzone-text strong { color: var(--color-accent); }
        .upload-preview { position: relative; text-align: center; }
        .upload-preview img {
          max-width: 100%;
          max-height: 240px;
          border-radius: var(--radius);
          box-shadow: var(--shadow);
        }
        .upload-actions { display: flex; gap: 0.5rem; justify-content: center; }
        .upload-error {
          color: var(--color-accent);
          font-size: 0.8125rem;
          text-align: center;
        }
        .btn-primary {
          background: var(--color-accent);
          color: white;
        }
        .btn-ghost {
          background: transparent;
          color: var(--color-muted);
          border: 1px solid var(--color-muted);
        }
        .btn:disabled { opacity: 0.5; cursor: not-allowed; }
      `}</style>

      {!preview ? (
        <div
          className={`upload-dropzone${dragOver ? " drag-over" : ""}${isDisabled ? " disabled" : ""}`}
          onDragOver={(e) => {
            e.preventDefault();
            if (!isDisabled) setDragOver(true);
          }}
          onDragLeave={() => setDragOver(false)}
          onDrop={isDisabled ? undefined : handleDrop}
          onClick={() => !isDisabled && inputRef.current?.click()}
          role="button"
          tabIndex={0}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === " ") {
              e.preventDefault();
              if (!isDisabled) inputRef.current?.click();
            }
          }}
          aria-label="Upload image"
        >
          <p className="upload-dropzone-text">
            Drag &amp; drop an image here, or <strong>browse</strong>
          </p>
          <p className="upload-dropzone-text" style={{ marginTop: "0.25rem", fontSize: "0.75rem" }}>
            JPEG or PNG only
          </p>
        </div>
      ) : (
        <div className="upload-preview">
          <img src={preview} alt="Preview of selected file" />
        </div>
      )}

      <input
        ref={inputRef}
        type="file"
        accept="image/jpeg,image/png"
        onChange={handleFileChange}
        style={{ display: "none" }}
        aria-hidden="true"
      />

      {error && (
        <p className="upload-error" role="alert">
          {error}
        </p>
      )}

      {preview && (
        <div className="upload-actions">
          <button
            className="btn btn-primary"
            onClick={handleUpload}
            disabled={isDisabled}
          >
            {uploading ? "Uploading\u2026" : "Upload"}
          </button>
          <button
            className="btn btn-ghost"
            onClick={handleClear}
            disabled={uploading}
          >
            Clear
          </button>
        </div>
      )}
    </div>
  );
}
