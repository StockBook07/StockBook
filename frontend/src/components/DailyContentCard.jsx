import React, { useEffect, useState } from "react";
import { Flower2, Plus, Trash2, ImageDown, RotateCcw, Pencil, Check, X } from "lucide-react";
import { toast } from "sonner";
import SettingsSection from "./SettingsSection";
import { api, formatApiError } from "../lib/api";
import { useDaily, setDaily, festivalsOf, quoteStyleOf } from "../lib/daily";
import { THEME_NAMES, themeOf } from "../lib/festivalThemes";
import { quoteLine, QUOTE_STYLES } from "../lib/shlokas";
import { shareFestivalPicture } from "./FestivalBanner";
import { askConfirm } from "./ConfirmDialog";
import { scheduleMorning } from "../lib/morning";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
export const showDate = (d) => {
  const [y, m, day] = d.length === 5 ? [null, ...d.split("-")] : d.split("-");
  return `${Number(day)} ${MONTHS[Number(m) - 1] || "?"}${y ? ` ${y}` : " (every year)"}`;
};
const blank = { date: "", name: "", greeting: "", theme: "festive", yearly: false };

/** Admin: shop name (on pictures), shloka line under messages & PDFs, and the festival list. */
export default function DailyContentCard() {
  const daily = useDaily();
  const [shop, setShop] = useState(daily.shop_name || "");
  const [edit, setEdit] = useState(null); // { index (-1 = new), ...festival }
  const [busy, setBusy] = useState(false);
  useEffect(() => { setShop(daily.shop_name || ""); }, [daily.shop_name]);
  const list = festivalsOf(daily);
  const custom = Array.isArray(daily.festivals);
  const style = quoteStyleOf(daily);

  const save = async (body, ok) => {
    setBusy(true);
    try {
      const r = await api.put("/daily", body);
      setDaily(r.data); scheduleMorning(true);
      if (ok) toast.success(ok);
      return true;
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail)); return false; }
    finally { setBusy(false); }
  };
  const saveFest = async () => {
    const f = edit;
    if (!f.name.trim() || !f.date) { toast.error("Add the festival name and date"); return; }
    const date = f.yearly ? f.date.slice(5) : f.date;
    const item = { date, name: f.name.trim(), greeting: f.greeting.trim(), theme: f.theme };
    const next = f.index === -1 ? [...list, item] : list.map((x, i) => (i === f.index ? item : x));
    if (await save({ festivals: next }, f.index === -1 ? "Festival added" : "Festival saved")) setEdit(null);
  };
  const remove = async (i) => {
    if (!(await askConfirm("It won't show a greeting on that day.", { title: `Delete ${list[i].name}?`, yes: "Delete", no: "Cancel" }))) return;
    save({ festivals: list.filter((_, k) => k !== i) }, "Festival deleted");
  };
  const reset = async () => {
    if (!(await askConfirm("Your own changes to the list will be removed.", { title: "Go back to the built-in festival list?", yes: "Reset", no: "Cancel" }))) return;
    save({ reset_festivals: true }, "Built-in festival list is back");
  };
  const year = new Date().getFullYear();
  const startEdit = (f, index) => setEdit({ ...f, index, yearly: f.date.length === 5, date: f.date.length === 5 ? `${year}-${f.date}` : f.date });

  return (
    <SettingsSection id="daily-settings" keywords="shloka gita quote tip health festival diwali holi greeting picture status whatsapp morning notification shop name"
      title="Daily quote, tips & festivals" icon={Flower2}
      desc="Quote of the day (Gita shloka, a thought for everyone, or none), health tip and festival greetings.">
      <div className="mt-4 grid gap-4">
        <div data-testid="daily-quote-style">
          <span className="text-sm font-medium text-[#1A2E2C]">Daily quote</span>
          <span className="block text-xs text-[#5B6F6B]">Shown on the board, the login page, the morning note and under messages. Pick “Thought of the day” for simple good thoughts that suit people of every faith.</span>
          <div className="mt-2 flex flex-wrap gap-2" role="radiogroup" aria-label="Daily quote">
            {QUOTE_STYLES.map((q) => (
              <button key={q.id} type="button" role="radio" aria-checked={style === q.id} disabled={busy} data-testid={`daily-quote-${q.id}`}
                onClick={() => style !== q.id && save({ quote_style: q.id }, q.id === "off" ? "Daily quote off" : `Daily quote: ${q.label}`)}
                className={`pill-btn px-4 py-2 text-sm border ${style === q.id ? "bg-[#0F766E] text-white border-[#0F766E]" : "bg-white text-[#1A2E2C] border-[#D9E6E3] hover:bg-[#EAF3F1]"}`}>
                {q.label}
              </button>
            ))}
          </div>
        </div>
        <label className="block">
          <span className="text-sm font-medium text-[#1A2E2C]">Shop name on pictures</span>
          <span className="block text-xs text-[#5B6F6B]">Printed on the quote and festival pictures you share on WhatsApp status.</span>
          <div className="mt-2 flex gap-2 max-w-md">
            <input value={shop} onChange={(e) => setShop(e.target.value)} maxLength={80} placeholder="e.g. Shree Medical Store" data-testid="daily-shop-name"
              className="flex-1 min-w-0 px-4 py-2.5 rounded-full border border-[#D9E6E3] bg-white text-sm focus:outline-none focus:ring-2 focus:ring-[#0F766E]/30" />
            <button type="button" disabled={busy || shop.trim() === (daily.shop_name || "")} onClick={() => save({ shop_name: shop }, "Shop name saved")} data-testid="daily-shop-save"
              className="pill-btn px-4 py-2 bg-[#0F766E] text-white text-sm hover:bg-[#115E59] disabled:opacity-40">Save</button>
          </div>
        </label>

        {style !== "off" && <label className="flex items-start gap-3 cursor-pointer">
          <input type="checkbox" checked={daily.shloka_in_messages !== false} disabled={busy} data-testid="daily-shloka-line"
            onChange={(e) => save({ shloka_in_messages: e.target.checked }, e.target.checked ? "Quote line on" : "Quote line off")} className="mt-1 h-4 w-4 accent-[#0F766E]" />
          <span className="text-sm text-[#1A2E2C]">
            Add a short quote line under WhatsApp messages and PDFs
            <span className="block text-xs text-[#5B6F6B] mt-0.5">Order lists, return lists and customer messages end with today's line, like:</span>
            <span className="block text-xs text-[#5B6F6B] italic mt-0.5">{quoteLine(style)}</span>
          </span>
        </label>}

        {style !== "off" && <div className="rounded-2xl bg-[#F5FAF9] border border-[#D9E6E3] px-4 py-3 text-sm text-[#3E4F4C]">
          <b>Morning note:</b> in the Android app, tap the bell on the quote card. Every morning at 8 AM the phone shows that day's quote and health tip (and the greeting on festival days).
        </div>}

        <div>
          <div className="flex flex-wrap items-center gap-2">
            <div className="flex-1 min-w-0">
              <div className="text-sm font-medium text-[#1A2E2C]">Festival greetings</div>
              <div className="text-xs text-[#5B6F6B]">On these days everyone sees a coloured greeting and can share a greeting picture.{custom ? " (Your own list.)" : ""}</div>
            </div>
            {custom && <button type="button" onClick={reset} disabled={busy} data-testid="daily-fest-reset"
              className="pill-btn inline-flex items-center gap-1.5 px-3 py-1.5 border border-[#D9E6E3] text-xs hover:bg-[#EAF3F1]"><RotateCcw size={13} /> Built-in list</button>}
            <button type="button" onClick={() => setEdit({ ...blank, index: -1 })} disabled={busy} data-testid="daily-fest-add"
              className="pill-btn inline-flex items-center gap-1.5 px-3 py-1.5 bg-[#0F766E] text-white text-xs hover:bg-[#115E59]"><Plus size={13} /> Add festival</button>
          </div>

          {edit && (
            <div className="mt-3 rounded-2xl border border-[#0F766E]/30 bg-white p-3 sm:p-4 grid gap-2" data-testid="daily-fest-form">
              <div className="grid gap-2 sm:grid-cols-2">
                <input value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} placeholder="Festival name (e.g. Diwali)" maxLength={60} data-testid="daily-fest-name"
                  className="px-3 py-2 rounded-xl border border-[#D9E6E3] text-sm" />
                <input type="date" value={edit.date} onChange={(e) => setEdit({ ...edit, date: e.target.value })} data-testid="daily-fest-date"
                  className="px-3 py-2 rounded-xl border border-[#D9E6E3] text-sm" />
              </div>
              <input value={edit.greeting} onChange={(e) => setEdit({ ...edit, greeting: e.target.value })} placeholder="Greeting (one line)" maxLength={200} data-testid="daily-fest-greeting"
                className="px-3 py-2 rounded-xl border border-[#D9E6E3] text-sm" />
              <div className="flex flex-wrap items-center gap-3">
                <label className="inline-flex items-center gap-2 text-sm"><input type="checkbox" checked={edit.yearly} onChange={(e) => setEdit({ ...edit, yearly: e.target.checked })} className="h-4 w-4 accent-[#0F766E]" /> Same date every year</label>
                <label className="inline-flex items-center gap-2 text-sm">Colours
                  <select value={edit.theme} onChange={(e) => setEdit({ ...edit, theme: e.target.value })} data-testid="daily-fest-theme" className="px-2 py-1.5 rounded-lg border border-[#D9E6E3] text-sm bg-white">
                    {THEME_NAMES.map((n) => <option key={n} value={n}>{n[0].toUpperCase() + n.slice(1)}</option>)}
                  </select>
                </label>
                <span className="flex-1" />
                <button type="button" onClick={() => setEdit(null)} className="pill-btn inline-flex items-center gap-1 px-3 py-1.5 border border-[#D9E6E3] text-xs"><X size={13} /> Cancel</button>
                <button type="button" onClick={saveFest} disabled={busy} data-testid="daily-fest-save" className="pill-btn inline-flex items-center gap-1 px-3 py-1.5 bg-[#0F766E] text-white text-xs disabled:opacity-40"><Check size={13} /> Save</button>
              </div>
            </div>
          )}

          <ul className="mt-3 divide-y divide-[#EAF3F1] rounded-2xl border border-[#D9E6E3] bg-white" data-testid="daily-fest-list">
            {list.map((f, i) => {
              const t = themeOf(f.theme);
              return (
                <li key={`${f.date}-${f.name}`} className="flex items-center gap-3 px-3 py-2">
                  <span aria-hidden="true" className="w-3 h-8 rounded-full shrink-0" style={{ background: `linear-gradient(${t.from}, ${t.via || t.to}, ${t.to})` }} />
                  <span className="min-w-0 flex-1">
                    <span className="block text-sm font-medium text-[#1A2E2C] truncate">{f.name}</span>
                    <span className="block text-xs text-[#5B6F6B]">{showDate(f.date)}</span>
                  </span>
                  <button type="button" onClick={() => shareFestivalPicture(f, daily.shop_name)} aria-label={`Greeting picture for ${f.name}`} title="Greeting picture"
                    className="p-2 rounded-full text-[#0F766E] hover:bg-[#EAF3F1]"><ImageDown size={15} /></button>
                  <button type="button" onClick={() => startEdit(f, i)} aria-label={`Edit ${f.name}`} className="p-2 rounded-full text-[#5B6F6B] hover:bg-[#EAF3F1]"><Pencil size={15} /></button>
                  <button type="button" onClick={() => remove(i)} aria-label={`Delete ${f.name}`} className="p-2 rounded-full text-[#B42318] hover:bg-[#FEECEC]"><Trash2 size={15} /></button>
                </li>
              );
            })}
          </ul>
        </div>
      </div>
    </SettingsSection>
  );
}
