interface SkeletonLoaderProps {
  width?: string;
  height?: string;
  borderRadius?: string;
  className?: string;
}

export function SkeletonLoader({
  width = "100%",
  height = "1rem",
  borderRadius = "4px",
  className,
}: SkeletonLoaderProps) {
  return (
    <span
      className={`skeleton${className ? ` ${className}` : ""}`}
      style={{ width, height, borderRadius, display: "block" }}
      aria-hidden="true"
    />
  );
}
