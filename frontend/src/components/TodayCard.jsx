import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ShoppingCart, AlertTriangle, Truck, CalendarClock, Users } from "lucide-react";
import { api } from "../lib/api";

/**
 * "Today at a glance": the whole shop in one look — what's left to order, urgent items,
 * suppliers still to call, medicines expiring soon and open customer orders.
 */
export default function TodayCard({ logs, pendingSuppliers, urgentOn, onShowUrgent, className = "", compact = false }) {
  const [extra, setExtra] = useState({ expiring: null, customers: null });
  useEffect(() => {
    let alive = true;
    Promise.all([
      api.get("/expiry", { params: { months: 1 } }).then((r) => (r.data?.items || []).length).catch(() => null),
      api.get("/customer-orders", { params: { show: "open" } }).then((r) => (Array.isArray(r.data) ? r.data.length : null)).catch(() => null),
    ]).then(([expiring, customers]) => { if (alive) setExtra({ expiring, customers }); });
    return () => { alive = false; };
  }, []);
  const pending = logs.filter((l) => !l.ordered_supplier_id);
  const urgent = urgentOn ? pending.filter((l) => l.urgent).length : 0;
  const ordered = logs.length - pending.length;
  const tiles = [
    { key: "order", n: pending.length, label: "to order", sub: ordered ? `${ordered} ordered` : "", icon: ShoppingCart, tone: "teal" },
    urgentOn && { key: "urgent", n: urgent, label: "urgent", icon: AlertTriangle, tone: urgent ? "red" : "calm", onClick: urgent ? onShowUrgent : undefined },
    { key: "suppliers", n: pendingSuppliers, label: pendingSuppliers === 1 ? "supplier left" : "suppliers left", icon: Truck, tone: "calm" },
    extra.expiring !== null && { key: "expiry", n: extra.expiring, label: "expiring soon", icon: CalendarClock, tone: extra.expiring ? "amber" : "calm", to: "/admin/expiry" },
    extra.customers !== null && { key: "customers", n: extra.customers, label: "customer orders", icon: Users, tone: "calm", to: "/customers" },
  ].filter(Boolean);
  const tone = {
    teal: "bg-gradient-to-br from-[#14998A] to-[#0F766E] text-white border-transparent",
    red: "bg-[#FDEDEA] text-[#B04A3A] border-[#F3C9C0]",
    amber: "bg-[#FFF6E6] text-[#9A6B1F] border-[#F1DDB5]",
    calm: "bg-white text-[#1A2E2C] border-[#D9E6E3]",
  };
  // Phones: one quiet line instead of the cards (numbers that are zero stay out of it)
  if (compact) {
    const shown = tiles.filter((t) => t.key === "order" || t.n > 0);
    return (
      <section aria-label="Today at a glance" data-testid="today-card" className={`flex flex-wrap items-center gap-x-2 text-[0.9375rem] text-[#5B6F6B] ${className}`}>
        {shown.map((t, i) => {
          const body = <><b className={t.key === "urgent" ? "text-[#B04A3A]" : "text-[#1A2E2C]"}>{t.n}</b> {t.label}</>;
          const props = { "data-testid": `today-${t.key}`, className: "py-1 whitespace-nowrap" };
          return (
            <React.Fragment key={t.key}>
              {i > 0 && <span aria-hidden="true">·</span>}
              {t.to ? <Link to={t.to} {...props}>{body}</Link> : t.onClick ? <button type="button" onClick={t.onClick} {...props}>{body}</button> : <span {...props}>{body}</span>}
            </React.Fragment>
          );
        })}
      </section>
    );
  }
  return (
    <section aria-label="Today at a glance" data-testid="today-card" className={className}>
      <div className="text-[0.6875rem] uppercase tracking-[0.22em] text-[#5B6F6B] mb-2">Today at a glance</div>
      <div className="flex gap-2 overflow-x-auto no-scrollbar -mx-3 px-3 sm:mx-0 sm:px-0 sm:flex-wrap">
        {tiles.map((t) => {
          const body = (
            <>
              <div className="flex items-center justify-between gap-2">
                <span className="font-serif text-3xl leading-none tabular-nums">{t.n}</span>
                <t.icon size={17} className="opacity-70" />
              </div>
              <div className="mt-1.5 text-xs font-medium leading-tight whitespace-nowrap">{t.label}</div>
              {t.sub && <div className="text-[0.6875rem] opacity-75 whitespace-nowrap">{t.sub}</div>}
            </>
          );
          const cls = `shrink-0 min-w-[7.5rem] sm:min-w-[8.5rem] rounded-2xl border px-3.5 py-3 text-left transition-transform active:scale-[0.98] ${tone[t.tone]}`;
          if (t.to) return <Link key={t.key} to={t.to} data-testid={`today-${t.key}`} className={cls}>{body}</Link>;
          if (t.onClick) return <button key={t.key} type="button" onClick={t.onClick} data-testid={`today-${t.key}`} className={cls}>{body}</button>;
          return <div key={t.key} data-testid={`today-${t.key}`} className={cls}>{body}</div>;
        })}
      </div>
    </section>
  );
}
