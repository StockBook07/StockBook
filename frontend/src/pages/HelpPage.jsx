import React, { useState } from "react";
import { Link } from "react-router-dom";
import { MessageCircle, Phone, ChevronDown, ShieldCheck, Sparkles, Search, GraduationCap } from "lucide-react";
import AppShell from "../components/AppShell";
import { useAuth } from "../context/AuthContext";
import { useAppFeatures, contactPhone, contactWhatsapp } from "../lib/appFeatures";
import { whatsappUrl, openExternal } from "../lib/device";
import { PageHeader } from "../components/PageBits";
import StaffGuide from "../components/StaffGuide";

// Short answers in simple English. admin: true = only the admin sees it.
const FAQ = [
  { q: "How do I note a medicine that is running low?", a: "Tap the round + at the bottom (or type in the box at the top). Pick the medicine, type how much is left, then Save. It shows on today's list at once, on every phone." },
  { q: "Can I add a whole list at once?", a: "Yes. Tap Paste list, paste or type the items one per line (like your notebook), check them and tap Add. “1LB” means 1 left, and a dash after the name means Nil." },
  { q: "Can I add items from a photo of our notebook?", a: "Yes, on Stockbook's paid plans. Stockbook gives you a plan code: the admin types it in Settings → Notebook photo to list. Then tap Notebook photo (next to Paste list), take a photo of the page (or pick several), check the items it found, and tap Add. Lines marked “not read clearly” need a quick look." },
  { q: "How do I scan a barcode or speak a name?", a: "Tap the microphone to speak the name. In the Android app, tap the barcode button to scan a box. The first time, type the name once; next time the same box is found by itself." },
  { q: "How do I send the list to a supplier?", a: "On the Board, drag each item to its supplier (or set a default supplier in the Medicine Database). Then tap the copy or WhatsApp button on that supplier's list, or Download PDF.", admin: true },
  { q: "What does the tick on an item mean?", a: "Tick an item when you have ordered it. It moves down to “Ordered” and is not sent on WhatsApp again.", admin: true },
  { q: "Can a supplier tick what they have without coming to the shop?", a: "Yes. On the Board, tap the link button on that supplier's list, then Send on WhatsApp. They open the link (no login needed) and tick what they can bring. Their ticks show on your board as “Can bring”.", admin: true },
  { q: "How do I see which supplier is cheapest?", a: "If a medicine has rates, a small yellow price shows on its card: tap it to see every supplier's last rate and scheme (like 10+1), cheapest first. Rates come from Tally bills, or add a quote by hand (pencil → ₹ Rates).", admin: true },
  { q: "How do I connect Tally?", a: "Do this once, on the computer where Tally is.\n1) In Tally: F1 → Settings → Connectivity → TallyPrime acts as Both, port 9000. Open your company.\n2) On that computer open Stockbook → Settings → Tally connection → Connect Tally.\n3) Type your Stockbook password and tap Download file.\n4) Double-click the file within 30 minutes.\n5) Back in Settings, choose your company.\nStockbook first only counts; nothing is saved until you press Start sync.", to: "/admin/settings?find=tally connection", link: "Open Tally connection", admin: true },
  { q: "Can I sync Tally from my phone?", a: "Yes. After Tally is connected once, press Sync now in Settings → Tally connection on any phone or computer. The computer with Tally must be on, with your company open in Tally.", admin: true },
  { q: "How do I check new suppliers from Tally?", a: "Open Settings → Tally connection → New suppliers from Tally. Each name that Stockbook doesn't know is listed there. Tap Merge if you already have that supplier under another name, Edit name to change it, or Save as new. Delete keeps a supplier and its bills out of Stockbook; you can bring it back there. Tally bills with the old name still go to the right supplier.", admin: true },
  { q: "Which Windows and Tally does it work with?", a: "TallyPrime on Windows 7, 8, 10 or 11. Windows XP and Vista are too old. On Windows 7, install Service Pack 1 and the Windows updates first. Stockbook only reads Tally and never changes it.", admin: true },
  { q: "How do I keep a customer's credit (udhaar)?", a: "Open the menu → Credit Book → New. Add what they take on credit and what they pay back. The book shows the total to collect, and Remind on WhatsApp sends a polite message." },
  { q: "I use Marg or Busy. Can I bring my items in?", a: "Yes. In Marg or Busy, export the item list (or the purchase register) to Excel. Then open Medicine Database → Import Excel (Marg, Busy) and pick the file. Items, companies and suppliers come in; a purchase register also fills the supplier rates.", admin: true },
  { q: "What is the Form box beside a medicine's name?", a: "TAB, CAP, SYRUP, CREAM and so on, kept apart from the name. Type the form there, or write \"Rosuvas 10 tab\" in the name box and it moves there by itself. For the names you already have, open Medicine Database → Medicine forms: you see every change first, and nothing happens until you press Move. You can undo it. Tally is not touched.", admin: true },
  { q: "Can the app be in Hindi?", a: "Yes. Open the menu (or Settings → Language) and tap हिन्दी. Only that phone or computer changes, so each person can choose. Medicine names stay as they are." },
  { q: "How do I delete old photos?", a: "Settings → Photos. Tick the photos you don't need and tap Delete. The items stay on the lists; only the picture goes.", admin: true },
  { q: "How do I note items to return?", a: "Open Returns, type the item, quantity, packing and MRP, then press Enter. Items stay on your list until they are sent back." },
  { q: "A customer wants a medicine we don't have. What do I do?", a: "Open Customers → New order. Type the name, phone and medicine. When it comes, tap Arrived, then Tell on WhatsApp." },
  { q: "How do I add a login for my staff?", a: "Settings → Team accounts → New employee → type their mobile number, a username and a password → Create account. Each person should have their own login.", admin: true },
  { q: "How do I put Stockbook on a phone?", a: "Settings → Android app → send the install message on WhatsApp. Open the link on the phone and install. It updates by itself after that.", admin: true },
  { q: "Is my data safe? Is it backed up?", a: "Yes. A backup is made every day on the server, and you can also send one to your own Gmail every 12 hours (Settings → Gmail backup)." },
  { q: "How do I switch to dark mode?", a: "Tap More at the bottom (or open the menu), then pick sun (light), moon (dark) or the phone icon (same as your phone)." },
  { q: "Something looks old or isn't working.", a: "Close the app and open it again; it fetches the newest version by itself. If it still doesn't work, send us a message on WhatsApp below." },
];

/** Help: common questions with short answers, and a WhatsApp / call button for support. */
export default function HelpPage() {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  const { data } = useAppFeatures();
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(-1);
  const [guide, setGuide] = useState(false);
  const contact = data?.contact || "";
  const wa = contactWhatsapp(contact);
  const tel = contactPhone(contact);
  const words = q.toLowerCase().split(/\s+/).filter(Boolean);
  const list = FAQ.filter((f) => isAdmin || !f.admin)
    .filter((f) => words.every((w) => `${f.q} ${f.a}`.toLowerCase().includes(w)));

  return (
    <AppShell>
      <div className="max-w-3xl mx-auto px-4 md:px-6 py-6 md:py-12">
        <PageHeader kicker="Help" title="How can we help?">Quick answers to common questions. Still stuck? Message us on WhatsApp.</PageHeader>

        <section className="rounded-3xl bg-gradient-to-br from-[#14998A] to-[#0F766E] text-white p-5 sm:p-6 mb-6" data-testid="help-support">
          <div className="font-serif text-2xl">Talk to us</div>
          {wa ? (
            <>
              <p className="mt-1 text-[#D7F0EC] text-sm">{contact}</p>
              <div className="mt-4 flex flex-wrap gap-2">
                <button type="button" data-testid="help-whatsapp"
                  onClick={() => openExternal(whatsappUrl(wa, "Hello, I need help with Stockbook."))}
                  className="pill-btn inline-flex items-center gap-2 px-5 py-2.5 bg-white text-[#0F766E] text-sm font-semibold">
                  <MessageCircle size={16} /> Message on WhatsApp
                </button>
                {tel && <a href={`tel:${tel}`} className="pill-btn inline-flex items-center gap-2 px-5 py-2.5 bg-white/15 text-white text-sm hover:bg-white/25"><Phone size={15} /> Call</a>}
              </div>
            </>
          ) : (
            <p className="mt-1 text-[#D7F0EC] text-sm" data-testid="help-no-contact">
              {isAdmin
                ? <>Write to us in <Link to="/admin/settings?find=feedback" className="underline text-white">Settings → Features</Link>, under “Give your feedback”.</>
                : "Ask your shop admin for help."}
            </p>
          )}
        </section>

        <button type="button" data-testid="help-show-guide" onClick={() => setGuide(true)}
          className="w-full mb-4 flex items-center gap-3 text-left rounded-2xl bg-white border border-[#D9E6E3] px-4 py-3.5 hover:bg-[#F5FAF9]">
          <span className="w-10 h-10 rounded-xl bg-[#E3F2EF] text-[#0F766E] flex items-center justify-center shrink-0"><GraduationCap size={20} /></span>
          <span className="flex-1 min-w-0">
            <span className="block font-medium text-[#1A2E2C]">{isAdmin ? "Staff guide" : "Quick guide"}</span>
            <span className="block text-sm text-[#5B6F6B]">{isAdmin ? "The 4 screens new staff see on their first day. Show it to someone new." : "How to note items, speak them, and work without internet."}</span>
          </span>
        </button>
        <StaffGuide open={guide} onClose={() => setGuide(false)} />

        <div className="relative mb-4">
          <Search size={17} className="absolute left-4 top-1/2 -translate-y-1/2 text-[#8BA09B] pointer-events-none" />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search help…" data-testid="help-search"
            className="w-full pl-11 pr-4 py-3 rounded-full bg-white border border-[#D9E6E3] text-base focus:outline-none focus:ring-2 focus:ring-[#0F766E]/30" />
        </div>

        <div className="space-y-2" data-testid="help-faq">
          {list.map((f, i) => {
            const on = open === i || words.length > 0;
            return (
              <div key={f.q} className="rounded-2xl bg-white border border-[#D9E6E3]">
                <button type="button" onClick={() => setOpen(open === i ? -1 : i)} aria-expanded={on}
                  className="w-full flex items-center gap-3 text-left px-4 py-3.5">
                  <span className="flex-1 font-medium text-[#1A2E2C]">{f.q}</span>
                  <ChevronDown size={18} className={`shrink-0 text-[#5B6F6B] transition-transform ${on ? "rotate-180" : ""}`} />
                </button>
                {on && <p className="px-4 pb-4 -mt-1 text-[0.9375rem] leading-relaxed whitespace-pre-line text-[#3E4F4C]">{f.a}{f.to && <> <Link to={f.to} className="underline font-medium text-[#0F766E] whitespace-nowrap">{f.link}</Link></>}</p>}
              </div>
            );
          })}
          {list.length === 0 && <p className="text-sm text-[#5B6F6B] px-1">No answer matches “{q.trim()}”. Message us on WhatsApp instead.</p>}
        </div>

        <div className="mt-8 grid gap-2 sm:grid-cols-2">
          <Link to="/privacy" className="rounded-2xl bg-white border border-[#D9E6E3] p-4 flex items-center gap-3 hover:bg-[#F5FAF9]" data-testid="help-privacy">
            <ShieldCheck size={20} className="text-[#0F766E]" /><span><b>Your data is yours</b><br /><span className="text-sm text-[#5B6F6B]">Privacy and terms in plain words</span></span>
          </Link>
          <Link to="/features" className="rounded-2xl bg-white border border-[#D9E6E3] p-4 flex items-center gap-3 hover:bg-[#F5FAF9]">
            <Sparkles size={20} className="text-[#0F766E]" /><span><b>Everything Stockbook can do</b><br /><span className="text-sm text-[#5B6F6B]">The full features list</span></span>
          </Link>
        </div>
      </div>
    </AppShell>
  );
}
