import React from "react";
import { Link } from "react-router-dom";
import { ShieldCheck, Database, Users, HardDrive, Download, Ban, Mic, Trash2, ArrowLeft } from "lucide-react";
import { LogoMark } from "../components/Logo";
import { useAppFeatures } from "../lib/appFeatures";

const UPDATED = "9 December 2026";

const PROMISES = [
  { icon: Database, title: "Your data stays your shop's", text: "Your lists, suppliers, customers and reports belong to your shop. We never sell them or share them with anyone." },
  { icon: Users, title: "Only your team can open it", text: "Every person gets their own login. Only logins made by your shop's admin can see your shop's data." },
  { icon: HardDrive, title: "Backed up every day", text: "A copy is saved every day on the server. You can also turn on a backup to your own Gmail every 12 hours." },
  { icon: Download, title: "Take it with you any time", text: "Download a full backup, PDFs or spreadsheets whenever you like. If you stop using Stockbook, your data goes with you." },
  { icon: Ban, title: "No ads, no tracking", text: "Stockbook shows no advertisements and does not track you for marketing." },
];

/** Public page: "Your data is yours", privacy policy and terms of use, in simple English. */
export default function PrivacyPage() {
  const { data } = useAppFeatures();
  const contact = data?.contact || "";
  return (
    <div className="min-h-screen bg-[#F5FAF9] text-[#1A2E2C]" data-testid="privacy-page">
      <header className="bg-gradient-to-br from-[#0F766E] to-[#0B5F58] text-white">
        <div className="max-w-3xl mx-auto px-5 sm:px-8 pt-8 pb-10">
          <Link to="/" className="inline-flex items-center gap-1.5 text-sm text-[#CFEDE8] hover:text-white"><ArrowLeft size={15} /> Stockbook</Link>
          <div className="mt-5 flex items-center gap-3">
            <LogoMark size={40} />
            <h1 className="font-serif text-3xl sm:text-4xl">Your data is yours</h1>
          </div>
          <p className="mt-3 text-[#D7F0EC] max-w-xl">How Stockbook looks after your shop's information, in plain words. Updated {UPDATED}.</p>
        </div>
      </header>

      <main className="max-w-3xl mx-auto px-5 sm:px-8 py-8 space-y-8">
        <section className="grid gap-3 sm:grid-cols-2" aria-label="Our promises">
          {PROMISES.map((p) => (
            <div key={p.title} className="rounded-2xl bg-white border border-[#D9E6E3] p-4 flex gap-3">
              <span className="w-9 h-9 shrink-0 rounded-xl bg-[#E3F4F0] text-[#0F766E] flex items-center justify-center"><p.icon size={18} /></span>
              <div>
                <div className="font-semibold">{p.title}</div>
                <p className="text-sm text-[#5B6F6B] mt-0.5">{p.text}</p>
              </div>
            </div>
          ))}
        </section>

        <Section id="privacy" icon={ShieldCheck} title="Privacy policy">
          <H>What we keep</H>
          <ul>
            <li>Items you note, order lists, return lists, suppliers and their phone numbers.</li>
            <li>Customer orders and refill reminders you add: the customer's name, phone and medicines.</li>
            <li>Photos you take of items or bills, and the H1 register if you use it.</li>
            <li>Logins of your team, and a record of who changed what (so mistakes can be undone).</li>
            <li>Feedback you send us: your shop's name, phone number and message. Only the Stockbook team sees it.</li>
          </ul>
          <H>Why we keep it</H>
          <p>Only to run Stockbook for your shop: show your lists, send them to suppliers, make reports and keep backups. Nothing else.</p>
          <H>Who can see it</H>
          <p>People in your shop who have a login. The person who runs the Stockbook server can reach the data only to keep it working, fix problems or restore a backup when you ask.</p>
          <p>If you switch on the QR code for a return list, anyone who has that paper or file can open that one list for 1 week, or longer if you extend it. You can stop it at any time. It shows nothing else.</p>
          <H>Customer details</H>
          <p>Add a customer's phone number only when they agree to get messages from your shop. WhatsApp messages are sent from your own phone; Stockbook does not send them by itself.</p>
          <H>Voice typing and scanning</H>
          <p><Mic size={14} className="inline -mt-0.5" /> When you speak an item name, your phone's own voice typing turns it into text. Barcodes are read on your phone. Stockbook only keeps the text and the barcode number.</p>
          <H>Deleting</H>
          <p><Trash2 size={14} className="inline -mt-0.5" /> You can delete items, customers, photos and logins at any time. Most deleted things go to Activity & Trash first, so a mistake can be undone. Old backups are kept for up to a year, then removed.</p>
        </Section>

        <Section id="terms" icon={ShieldCheck} title="Terms of use">
          <ul>
            <li>Stockbook helps you keep track. Always check the medicine, strength and quantity before you order or sell.</li>
            <li>Keep your passwords private. Remove a login when someone leaves the shop.</li>
            <li>Use Stockbook only for your shop's own work, and follow the law for medicines and patient details.</li>
            <li>We keep improving Stockbook. New versions come to your phone by themselves.</li>
            <li>You can stop using Stockbook at any time and take a full copy of your data.</li>
          </ul>
        </Section>

        <section className="rounded-3xl bg-[#0F766E] text-white p-6" data-testid="privacy-contact">
          <h2 className="font-serif text-2xl">Questions?</h2>
          <p className="mt-1 text-[#D7F0EC]">{contact ? <>Talk to us: <b className="text-white">{contact}</b></> : "Ask the person who set up Stockbook for your shop."}</p>
        </section>

        <p className="pb-6 text-center text-xs text-[#5B6F6B]">
          <Link to="/features" className="text-[#0F766E]">What Stockbook can do</Link> · <Link to="/login" className="text-[#0F766E]">Log in</Link>
        </p>
      </main>
    </div>
  );
}

function Section({ id, icon: Icon, title, children }) {
  return (
    <section id={id} className="rounded-3xl bg-white border border-[#D9E6E3] p-5 sm:p-7">
      <h2 className="font-serif text-2xl flex items-center gap-2"><Icon size={20} className="text-[#0F766E]" /> {title}</h2>
      <div className="mt-2 text-[0.9375rem] leading-relaxed text-[#3E4F4C] [&_ul]:list-disc [&_ul]:pl-5 [&_ul]:space-y-1.5 [&_p]:mt-1">{children}</div>
    </section>
  );
}
const H = ({ children }) => <h3 className="mt-5 font-semibold text-[#1A2E2C]">{children}</h3>;
