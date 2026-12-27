// Item Return List: what is filled in when a medicine is chosen from the suggestions.

/** Company, MRP and packing of the chosen medicine, only where nothing is typed yet. */
export function fillPicked(form, m) {
  return {
    ...form, medicine_id: m.id, medicine_name: m.name,
    company: form.company || m.company || "", mrp: form.mrp || m.last_mrp || "", pack: form.pack || m.pack || "",
  };
}

/**
 * The Medicine Database's MRP and packing arrive a moment after the choice (the instant suggestions
 * only know the name and company). Something typed meanwhile, or another item, is left alone.
 * picked: what the suggestion itself had filled in; that may be a little old and is replaced.
 */
export function fillDetails(form, name, details, picked = {}) {
  if (form.medicine_name !== name) return form;
  const take = (now, had, fresh) => ((now || "") === (had || "") ? fresh || now || "" : now);
  return { ...form, mrp: take(form.mrp, picked.last_mrp, details.last_mrp), pack: take(form.pack, picked.pack, details.pack) };
}
