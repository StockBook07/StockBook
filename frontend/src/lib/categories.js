import React from "react";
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

/** Admin: the section badge of an item; tap it to move the item to another section. */
export function SectionSwitch({ id, onChange, testid = "" }) {
  const [open, setOpen] = React.useState(false);
  const choose = (e, cat) => { e.stopPropagation(); setOpen(false); if (cat !== id) onChange(cat); };
  return (
    <span className="inline-flex flex-wrap items-center gap-1" data-testid={`section-switch${testid}`}>
      <button type="button" title="Change section" onClick={(e) => { e.stopPropagation(); setOpen((v) => !v); }}
        onMouseDown={(e) => e.stopPropagation()}
        className="inline-flex items-center rounded-full focus:outline-none focus:ring-2 focus:ring-[#4A5D4E]/30">
        {categoryById(id) ? <CategoryBadge id={id} className="cursor-pointer" />
          : <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-wider text-[#6B726C] bg-[#F2EFEB] cursor-pointer">No section</span>}
      </button>
      {open && CATEGORIES.filter((c) => c.id !== id).map((c) => (
        <button key={c.id} type="button" onClick={(e) => choose(e, c.id)} onMouseDown={(e) => e.stopPropagation()}
          data-testid={`move-to-${c.id}${testid}`}
          className="inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-wider border border-dashed"
          style={{ color: c.color, borderColor: c.color, backgroundColor: "white" }}>
          → {c.label}
        </button>
      ))}
    </span>
  );
}
