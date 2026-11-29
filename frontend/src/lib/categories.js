// The four sections on the employee screen
export const CATEGORIES = [
  { id: "ethical", label: "Ethical", color: "#3B5B7A", bg: "#E6EDF4" },
  { id: "generic", label: "Generic", color: "#2F6B5E", bg: "#E3F0EC" },
  { id: "ayurvedic", label: "Ayurvedic", color: "#7A5A1E", bg: "#F5EDDC" },
  { id: "veterinary", label: "Veterinary", color: "#6A4A7A", bg: "#EFE7F4" },
];

export const categoryById = (id) => CATEGORIES.find((c) => c.id === id);

export function CategoryBadge({ id, className = "" }) {
  const c = categoryById(id);
  if (!c) return null;
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-wider ${className}`}
      style={{ color: c.color, backgroundColor: c.bg }}
      data-testid={`category-badge-${c.id}`}
    >
      {c.label}
    </span>
  );
}
