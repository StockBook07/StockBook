import React, { useCallback, useEffect, useState } from "react";
import AppShell from "../components/AppShell";
import MedicineAutocomplete from "../components/MedicineAutocomplete";
import { api, formatApiError } from "../lib/api";
import { toast } from "sonner";
import { Plus, Trash2, Download, Printer } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { useLiveRefresh } from "../lib/live";
import { quickUndoToast } from "../lib/undo";
import { PageHeader, Card, Field, input, primaryBtn, lightBtn, shortDate, todayStr, downloadCsv } from "../components/PageBits";
import MedName from "../components/MedName";

const thisMonth = () => todayStr().slice(0, 7);
const monthName = (m) => {
  try { return new Date(m + "-01T00:00:00").toLocaleDateString(undefined, { month: "long", year: "numeric" }); } catch { return m; }
};

// Schedule H1 register: every sale of an H1 medicine (patient, doctor, medicine, quantity), kept for inspection
export default function H1Register() {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  const blank = { date: todayStr(), patient: "", address: "", doctor: "", medicine_name: "", quantity: "", batch: "", bill_no: "" };
  const [f, setF] = useState(blank);
  const [busy, setBusy] = useState(false);
  const [month, setMonth] = useState(thisMonth());
  const [items, setItems] = useState(null);
  const [h1Meds, setH1Meds] = useState([]);
  const load = useCallback(() => api.get("/h1", { params: { month } }).then((r) => setItems(r.data.items)).catch(() => {}), [month]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { api.get("/h1/medicines").then((r) => setH1Meds(r.data)).catch(() => {}); }, []);
  useLiveRefresh(load);
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: e.target.value }));

  const save = async (e) => {
    e.preventDefault();
    if (!f.patient.trim() || !f.medicine_name.trim()) { toast.error("Type the patient's name and the medicine"); return; }
    setBusy(true);
    try {
      await api.post("/h1", f);
      toast.success("Written in the register");
      setF({ ...blank, date: f.date, doctor: f.doctor });
      if (f.date.slice(0, 7) !== month) setMonth(f.date.slice(0, 7)); else load();
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setBusy(false); }
  };
  const remove = async (x) => {
    try { const { data } = await api.delete(`/h1/${x.id}`); load(); quickUndoToast("Entry deleted", data.quick_undo, load); } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };
  const head = ["Date", "Patient", "Address", "Doctor", "Medicine", "Quantity", "Batch", "Bill no."];
  const csv = () => downloadCsv(`H1-register-${month}.csv`, [head, ...(items || []).map((x) =>
    [x.date, x.patient, x.address, x.doctor, x.medicine_name, x.quantity, x.batch, x.bill_no])]);

  return (
    <AppShell>
      <div className="max-w-7xl mx-auto px-4 md:px-6 py-8 md:py-12">
        <div className="print:hidden">
          <PageHeader kicker="Rules" title="Schedule H1 register">
            Write every sale of a Schedule H1 medicine here (antibiotics, sleeping pills, TB medicines…). Print or download a month for the drug inspector.
          </PageHeader>
          <Card className="mb-5">
            <form onSubmit={save} className="grid gap-3 md:grid-cols-4" data-testid="h1-form">
              <Field label="Date"><input type="date" className={input} value={f.date} onChange={set("date")} /></Field>
              <Field label="Patient name"><input className={input} value={f.patient} onChange={set("patient")} data-main-input data-testid="h1-patient" /></Field>
              <Field label="Address"><input className={input} value={f.address} onChange={set("address")} /></Field>
              <Field label="Doctor (prescribed by)"><input className={input} value={f.doctor} onChange={set("doctor")} data-testid="h1-doctor" /></Field>
              <Field label="Medicine" className="md:col-span-2">
                <MedicineAutocomplete compact value={f.medicine_name} testid="h1-medicine" placeholder="H1 medicine sold"
                  onChange={(v) => setF((x) => ({ ...x, medicine_name: v }))} onSelect={(m) => setF((x) => ({ ...x, medicine_name: m.name }))} />
              </Field>
              <Field label="Quantity"><input className={input} value={f.quantity} onChange={set("quantity")} placeholder="e.g. 1 strip" data-testid="h1-qty" /></Field>
              <Field label="Batch / Bill no.">
                <div className="flex gap-2">
                  <input className={input} value={f.batch} onChange={set("batch")} placeholder="Batch" />
                  <input className={input} value={f.bill_no} onChange={set("bill_no")} placeholder="Bill" />
                </div>
              </Field>
              <div className="md:col-span-4 flex flex-wrap items-center gap-3">
                {h1Meds.length > 0 && (
                  <span className="text-xs text-[#5B6F6B]">H1 medicines known: {h1Meds.slice(0, 8).join(", ")}{h1Meds.length > 8 ? ` and ${h1Meds.length - 8} more` : ""}</span>
                )}
                <button type="submit" disabled={busy} className={`${primaryBtn} ml-auto`} data-testid="h1-save"><Plus size={15} /> Add to register</button>
              </div>
            </form>
          </Card>
          <div className="flex flex-wrap items-center gap-2 mb-3">
            <input type="month" value={month} onChange={(e) => setMonth(e.target.value || thisMonth())}
              className="h-9 px-2 rounded-lg border border-[#D9E6E3] bg-white text-sm" data-testid="h1-month" />
            <button type="button" className={lightBtn} onClick={() => window.print()}><Printer size={13} /> Print</button>
            <button type="button" className={lightBtn} onClick={csv} disabled={!items?.length}><Download size={13} /> Excel (CSV)</button>
          </div>
        </div>
        <h2 className="hidden print:block text-xl font-semibold mb-3">Schedule H1 register — {monthName(month)}</h2>
        {items && items.length === 0 && <p className="text-sm text-[#5B6F6B]">No entries in {monthName(month)}.</p>}
        {items && items.length > 0 && (
          <div className="overflow-x-auto bg-white rounded-2xl border border-[#D9E6E3] print:border-0">
            <table className="w-full text-sm" data-testid="h1-table">
              <thead className="text-left text-xs text-[#5B6F6B] border-b border-[#D9E6E3]">
                <tr>{head.map((h) => <th key={h} className="px-3 py-2 font-medium">{h}</th>)}{isAdmin && <th className="print:hidden" />}</tr>
              </thead>
              <tbody className="divide-y divide-[#D9E6E3]">
                {items.map((x) => (
                  <tr key={x.id} data-testid="h1-row">
                    <td className="px-3 py-2 whitespace-nowrap">{shortDate(x.date)}</td>
                    <td className="px-3 py-2">{x.patient}</td>
                    <td className="px-3 py-2">{x.address}</td>
                    <td className="px-3 py-2">{x.doctor}</td>
                    <td className="px-3 py-2 font-medium"><MedName name={x.medicine_name} id={x.medicine_id} /></td>
                    <td className="px-3 py-2">{x.quantity}</td>
                    <td className="px-3 py-2">{x.batch}</td>
                    <td className="px-3 py-2">{x.bill_no}</td>
                    {isAdmin && <td className="px-2 py-2 print:hidden"><button type="button" onClick={() => remove(x)} className="p-1.5 text-[#5B6F6B] hover:text-[#B04A3A]" aria-label="Delete"><Trash2 size={14} /></button></td>}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </AppShell>
  );
}
