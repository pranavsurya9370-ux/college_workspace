export function StatusBadge({ status, variant = "email" }) {
  const label = status || (variant === "certificate" ? "Not generated" : "Pending");
  const normalized = String(label).toLowerCase().replace(/\s+/g, "-");
  return (
    <span className={`badge badge-${variant}-${normalized}`}>
      {label}
    </span>
  );
}
