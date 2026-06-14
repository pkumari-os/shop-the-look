interface ErrorStateProps {
  message: string;
  retryable: boolean;
  onRetry?: () => void;
}

export function ErrorState({ message, retryable, onRetry }: ErrorStateProps) {
  return (
    <div className="error-state" role="alert">
      <span className="error-icon" aria-hidden="true">⚠</span>
      <p className="error-message">{message}</p>
      {retryable && onRetry && (
        <button className="btn btn-secondary" onClick={onRetry}>
          Try Again
        </button>
      )}
    </div>
  );
}
