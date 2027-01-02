import React, { useLayoutEffect, useRef, useState } from "react";
import { Camera, Check, ChevronDown, ChevronRight, Copy, CopyPlus, Forward, Link2, MessageCircle, MoreVertical, Pencil, Pin, PinOff, Plus, Send, Trash2 } from "lucide-react";
import Sheet from "./Sheet";
import QtyInput from "./QtyInput";
import LateNote from "./LateNote";
import { SectionSwitch } from "../lib/categories";
import { medText } from "../lib/medIndex";

export const UNASSIGNED = "unassigned";
const round = "w-11 h-11 inline-flex items-center justify-center rounded-full text-[#5B6F6B] active:bg-[#D9E6E3] disabled:opacity-30";
const pill = (on) => `inline-flex items-center gap-1.5 whitespace-nowrap min-h-[2.5rem] px-3.5 rounded-full border text-sm font-medium ${on ? "bg-[#0F766E] border-[#0F766E] text-white" : "bg-white border-[#C5D9D5] text-[#0F766E]"}`;

/** One line of a menu (the top "⋮" and a supplier's "⋮"). */
export function MenuLine({ icon: Icon, children, danger = false, ...rest }) {
  return (
    <button type="button" {...rest}
      className={`w-full flex items-center gap-3 min-h-[2.75rem] px-3 rounded-xl text-[0.9375rem] text-left disabled:opacity-40 ${danger ? "text-[#B04A3A] active:bg-[#F7E9E4]" : "text-[#1A2E2C] active:bg-[#EAF3F1]"}`}>
      <Icon size={18} className="shrink-0" /> {children}
    </button>
  );
}

function RequiredBox({ log, onSave, testid, className = "" }) {
  const [typed, setTyped] = useState(null); // null = not being changed: show what is saved
  return (
    <QtyInput name="order_qty" kind="order" testid={testid} aria-label={`Required, ${medText(log.medicine_name, log.medicine_id)}`}
      value={typed ?? (log.order_qty || "")} onChange={setTyped} placeholder="qty"
      onBlur={() => { if (typed !== null) onSave(log, typed.trim()); setTyped(null); }}
      onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }}
      wrapClassName="shrink-0 [&>ul]:left-auto [&>ul]:right-0"
      className={`h-9 px-1 rounded-lg border border-[#D9E6E3] bg-[#F5FAF9] text-center text-[0.9375rem] font-bold text-[#1A2E2C] placeholder:font-normal placeholder:text-[#7E928E] focus:outline-none focus:ring-2 focus:ring-[#0F766E]/30 focus:bg-white ${className}`} />
  );
}

/**
 * The Board on phones: suppliers as closed lines with their counts; tap one to open its items, one line each;
 * only one supplier is open at a time, in its own coloured box; tap an item for everything else (send, copy, edit, delete, rates, photo). Computers keep the columns.
 * `a` holds the board's actions, `extras` draws the parts an item shares with the computer's card.
 */
export default function PhoneBoard({ columns, suppliers, pins, urgentOn, hideOrderedItems, canAdd, open, setOpen, sendingFor, addingFor, a, extras }) {
  const [item, setItem] = useState(null); // the one item whose buttons show
  const [menuId, setMenuId] = useState(null);
  const closeMenu = React.useCallback(() => setMenuId(null), []);
  const toggle = (id) => setOpen((v) => ({ ...v, [id]: !v[id] }));
  // Opening one supplier closes the others. The line that was tapped stays under the finger, though the list above it got shorter.
  const tapped = useRef(null);
  const openOnly = (id, el) => {
    document.activeElement?.blur?.(); // a quantity still being typed is saved first
    tapped.current = { el, top: el.getBoundingClientRect().top };
    a.closePickers();
    setItem(null);
    setOpen((v) => (v[id] ? {} : { [id]: true }));
  };
  useLayoutEffect(() => {
    const t = tapped.current;
    tapped.current = null;
    if (t) { const moved = t.el.getBoundingClientRect().top - t.top; if (moved) window.scrollBy(0, moved); }
  }, [open]);
  const menuCol = columns.find((c) => c.id === menuId);
  const counts = (col) => {
    const mine = col.items.filter((it) => !it.log.ordered_supplier_id || it.log.ordered_supplier_id === col.id);
    const ticked = mine.filter((it) => it.log.ordered_supplier_id === col.id).length;
    return { mine, ticked, allTicked: mine.length > 0 && ticked === mine.length };
  };
  const run = (fn) => () => { closeMenu(); fn(); };

  const row = ({ log, sid }) => {
    const key = `${log.id}__${sid || UNASSIGNED}`;
    const here = !!sid && log.ordered_supplier_id === sid;
    const done = !!log.ordered_supplier_id;
    const picking = sendingFor === key || addingFor === key;
    const on = item === key || picking;
    const others = (log.suppliers || []).filter((s) => s.id !== sid);
    const tap = () => { a.closePickers(); setItem(on ? null : key); };
    return (
      <div key={key} data-testid={`log-card-${key}`} className={`border-t border-[#EAF3F1] ${on ? "bg-[#E3F4F0]" : ""}`}>
        <div className="flex items-center min-h-[3rem] pr-4">
          {sid ? (
            <label className="shrink-0 self-stretch flex items-center pl-4 pr-3 cursor-pointer">
              <input type="checkbox" checked={here} onChange={() => a.toggleOrdered(log, sid)} data-testid={`order-check-${key}`}
                aria-label={`Ordered, ${medText(log.medicine_name, log.medicine_id)}`} className="w-5 h-5 accent-[#0F766E]" />
            </label>
          ) : <span className="w-4 shrink-0" />}
          <button type="button" onClick={tap} aria-expanded={on} data-testid={`item-${key}`}
            className="flex-1 min-w-0 self-stretch flex items-center gap-2 py-2 pr-3 text-left">
            <span className="flex-1 min-w-0">
              <span data-testid={`item-name-${key}`} className={`text-[0.9375rem] font-medium leading-snug [overflow-wrap:anywhere] ${done ? "line-through text-[#5B6F6B]" : "text-[#1A2E2C]"}`}>{log.medicine_name}</span>
              {!done && log.urgent && urgentOn ? <span data-testid={`urgent-${key}`} className="ml-2 inline-block px-1.5 py-0.5 rounded-md bg-[#F7E9E4] text-[#B04A3A] text-xs font-semibold">Urgent</span> : null}
              {done && !here && <span className="block text-xs text-[#5B6F6B]">Ordered to {log.ordered_supplier_name || a.supplierName(log.ordered_supplier_id)}</span>}
            </span>
            {!done && log.photo && <Camera size={14} className="shrink-0 text-[#5B6F6B]" aria-label="Has a photo" />}
            {!done && <span className="shrink-0 max-w-[5.5rem] text-right text-[0.8125rem] text-[#5B6F6B] [overflow-wrap:anywhere]">Left {log.quantity || "—"}</span>}
          </button>
          {done ? <span className="shrink-0 max-w-[6rem] text-right text-sm text-[#5B6F6B] [overflow-wrap:anywhere]">{log.order_qty}</span>
            : sid ? <RequiredBox log={log} onSave={a.saveOrderQty} testid={`order-qty-${key}`} className="w-[3.75rem]" />
              : <button type="button" data-testid={`choose-supplier-${key}`} onClick={() => { setItem(key); a.toggleSend(key); }} className={`${pill(sendingFor === key)} !min-h-[2.25rem] !px-3 !text-[0.8125rem]`}>Choose supplier</button>}
        </div>
        {on && (
          <div className={`pr-4 pb-3 ${sid ? "pl-12" : "pl-4"}`} data-testid={`item-open-${key}`}>
            <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[0.8125rem] text-[#5B6F6B]">
              <SectionSwitch id={log.category} onChange={(cat) => a.changeSection(log, cat)} testid={`-${key}`} />
              {log.company && <span>{log.company}</span>}
              {log.added_by_name && <span>by {log.added_by_name}</span>}
              {here && log.ordered_by_name && <span>· ordered by {log.ordered_by_name}</span>}
            </div>
            {others.length > 0 && <div className="mt-1 text-[0.8125rem] text-[#5B6F6B]">Also in: {others.map((s) => s.name).join(", ")}</div>}
            <LateNote log={log} />
            {!sid && !done && (
              <div className="mt-2 flex items-center gap-2 text-sm text-[#5B6F6B]">Required <RequiredBox log={log} onSave={a.saveOrderQty} testid={`order-qty-${key}`} className="w-24" /></div>
            )}
            {!done && extras(log, sid, key)}
            <div className="mt-2 flex items-center gap-2">
              {!done && sid && <button type="button" data-testid={`send-to-${key}`} onClick={() => { setItem(key); a.toggleSend(key); }} className={pill(sendingFor === key)}><Forward size={16} /> Send to</button>}
              {!done && <button type="button" data-testid={`add-supplier-${key}`} onClick={() => { setItem(key); a.toggleAdd(key); }} className={pill(addingFor === key)}><CopyPlus size={16} /> Copy to</button>}
              <span className="flex-1" />
              {log.photo && <button type="button" data-testid={`view-photo-${key}`} onClick={() => a.viewPhoto(log)} aria-label="See photo" className={`${round} -mx-1`}><Camera size={18} /></button>}
              <button type="button" data-testid={`edit-log-${key}`} onClick={() => a.openEdit(log)} aria-label="Edit" className={`${round} -mx-1`}><Pencil size={18} /></button>
              {!done && <button type="button" data-testid={`delete-log-${key}`} onClick={() => a.removeFromList(log, sid)} aria-label={sid && others.length ? "Remove from this supplier's list" : "Delete"} className={`${round} -ml-1 -mr-2 !text-[#B04A3A]`}><Trash2 size={18} /></button>}
            </div>
          </div>
        )}
      </div>
    );
  };

  return (
    <div className="-mx-3 sm:-mx-4" data-testid="phone-board">
      {columns.map((col) => {
        const isSup = col.id !== UNASSIGNED;
        const todo = isSup ? col.items.filter((it) => !it.log.ordered_supplier_id) : col.items;
        const done = isSup ? col.items.filter((it) => it.log.ordered_supplier_id) : [];
        const urgent = urgentOn ? todo.filter((it) => it.log.urgent).length : 0;
        const isOpen = !!open[col.id];
        const { mine, ticked, allTicked } = counts(col);
        const phone = suppliers.find((s) => s.id === col.id)?.phone;
        const showDone = !!open[`done:${col.id}`];
        return (
          <section key={col.id} className={`bg-white ${!isOpen ? "-mt-px border-y border-[#D9E6E3]"
            : `mx-2 my-4 rounded-2xl border-2 shadow-md ${isSup ? "border-[#0F766E]" : "border-[#C9A24A]"}`}`} data-testid={`column-${col.id}`}>
            <button type="button" onClick={(e) => openOnly(col.id, e.currentTarget)} aria-expanded={isOpen} data-testid={`open-column-${col.id}`}
              className={`w-full min-h-[3.375rem] flex items-center gap-2 pl-3 pr-4 py-2 text-left ${isOpen ? "rounded-t-[0.85rem]" : ""} ${!isSup ? "bg-[#F5EDDC] text-[#6B4E17]" : isOpen ? "bg-[#0F766E] text-white" : "text-[#1A2E2C]"}`}>
              {isOpen ? <ChevronDown size={18} className="shrink-0 opacity-70" /> : <ChevronRight size={18} className="shrink-0 opacity-70" />}
              <span className="flex-1 min-w-0 font-semibold leading-snug [overflow-wrap:anywhere]">{col.name}</span>
              {pins.includes(col.id) && <Pin size={14} className={`shrink-0 ${isOpen ? "text-white" : "text-[#0F766E]"}`} aria-label="Pinned" />}
              {urgent > 0 && <span className="shrink-0 px-2 py-0.5 rounded-md bg-[#F7E9E4] text-[#B04A3A] text-xs font-semibold">{urgent} urgent</span>}
              <span data-testid={`column-count-${col.id}`} className={`shrink-0 min-w-[1.9rem] h-7 px-2 inline-flex items-center justify-center rounded-full text-[0.9375rem] font-bold ${!isSup ? "bg-white text-[#7A5A1E]" : isOpen ? "bg-white text-[#0F766E]" : "bg-[#E3F4F0] text-[#0F766E]"}`}>
                {!todo.length && done.length ? <Check size={16} aria-label="All ordered" /> : todo.length}
              </span>
            </button>
            {isOpen && (
              <div>
                {isSup && (
                  <div className="flex items-center bg-[#EAF3F1] pr-2 py-1.5">
                    <label className="shrink-0 self-stretch min-w-[2.75rem] flex items-center pl-4 pr-3 cursor-pointer">
                      <input type="checkbox" data-testid={`select-all-${col.id}`} disabled={!mine.length} checked={allTicked}
                        ref={(el) => { if (el) el.indeterminate = ticked > 0 && !allTicked; }} onChange={() => a.toggleColumnOrdered(col)}
                        aria-label={`Tick all as ordered, ${col.name}`} className="w-5 h-5 accent-[#0F766E] disabled:opacity-30" />
                    </label>
                    {canAdd && <button type="button" data-testid={`add-item-${col.id}`} onClick={() => a.addItem(col)} className={`${pill(false)} !border-dashed !border-[#8DBDB5]`}><Plus size={16} /> Add item</button>}
                    <span className="flex-1" />
                    <button type="button" data-testid={`whatsapp-column-${col.id}`} onClick={() => a.sendWhatsApp(col)} disabled={!todo.length} aria-label="Send on WhatsApp" className={`${round} ${phone ? "!text-[#1F8F4E]" : ""}`}><MessageCircle size={19} /></button>
                    <button type="button" data-testid={`copy-column-${col.id}`} onClick={() => a.copyText(col.id)} disabled={!todo.length} aria-label="Copy the list" className={round}><Copy size={18} /></button>
                    <button type="button" data-testid={`menu-column-${col.id}`} onClick={() => setMenuId(col.id)} aria-label={`More for ${col.name}`} className={round}><MoreVertical size={19} /></button>
                  </div>
                )}
                {isSup && todo.length > 0 && <div className="flex justify-between px-4 pt-2 pb-1 text-xs text-[#5B6F6B]" aria-hidden="true"><span>Item</span><span>Required</span></div>}
                {col.items.length === 0 && <p className="px-4 py-4 text-sm text-[#5B6F6B]">No items</p>}
                {isSup && col.items.length > 0 && !todo.length && <p className="px-4 py-3 text-sm text-[#5B6F6B]">Everything here is ordered ✓</p>}
                {todo.map(row)}
                {!isSup && todo.length > 0 && (
                  <div className="flex justify-end border-t border-[#EAF3F1] px-2">
                    <button type="button" data-testid={`copy-column-${col.id}`} onClick={() => a.copyText(col.id)} aria-label="Copy the list" className={round}><Copy size={18} /></button>
                    <button type="button" data-testid={`clear-column-${col.id}`} onClick={() => a.bulkDelete(col.id)} aria-label="Clear this list" className={round}><Trash2 size={18} /></button>
                  </div>
                )}
                {done.length > 0 && !hideOrderedItems && (
                  <button type="button" onClick={() => toggle(`done:${col.id}`)} aria-expanded={showDone} data-testid={`ordered-head-${col.id}`}
                    className="w-full min-h-[2.75rem] flex items-center gap-1.5 px-4 border-t border-[#EAF3F1] text-[0.8125rem] text-[#5B6F6B]">
                    Ordered ({done.length}) {showDone ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                  </button>
                )}
                {showDone && !hideOrderedItems && done.map(row)}
              </div>
            )}
          </section>
        );
      })}

      <Sheet open={!!menuCol} onClose={closeMenu} title={menuCol?.name} testid="column-menu">
        {menuCol && (() => {
          const pinned = pins.includes(menuCol.id);
          return (
            <div className="-mx-2">
              <MenuLine icon={Link2} data-testid={`link-column-${menuCol.id}`} onClick={run(() => a.openLink(menuCol))}>Supplier link</MenuLine>
              <MenuLine icon={Send} disabled={menuCol.active === 0} data-testid={`tally-column-${menuCol.id}`} onClick={run(() => a.sendToTally(menuCol))}>Send to Tally</MenuLine>
              <MenuLine icon={pinned ? PinOff : Pin} data-testid={`pin-column-${menuCol.id}`} onClick={run(() => a.togglePin(menuCol.id))}>{pinned ? "Unpin" : "Pin to the top"}</MenuLine>
              <MenuLine icon={Trash2} danger disabled={!menuCol.items.length} data-testid={`clear-column-${menuCol.id}`} onClick={run(() => a.bulkDelete(menuCol.id))}>Clear this list</MenuLine>
            </div>
          );
        })()}
      </Sheet>
    </div>
  );
}
