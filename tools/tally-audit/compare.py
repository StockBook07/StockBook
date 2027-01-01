"""Stockbook Tally audit, step 3 (on the laptop): compares what Tally says with what StockBook has.

Reads the two PRIVATE files made by step 1 and step 2, changes neither, corrects nothing, uses no internet.
Writes in the results folder:
  SAFE-report-....txt      counts and references only: this one can be shown to Claude
  PRIVATE-details-....csv  every difference with names and rates: stays with the owner

Three words are used strictly:
  CONFIRMED  both sides were read completely and they differ (or StockBook's own data proves it)
  SUSPECTED  something points to a problem, but another explanation is possible
  UNCHECKED  a part needed for the answer was not read, or not read completely"""
import csv
import json
import re
import sys
import time
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
IST = timezone(timedelta(hours=5, minutes=30))
CENT = 0.0101

# ---------- The same reading rules as the app (the tests check that they give the same answers) ----------
_NUM = re.compile(r"-?\d[\d,]*(?:\.\d+)?")
_MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}


def number(text):
    m = _NUM.search(text or "")
    return float(m.group(0).replace(",", "")) if m else 0.0


def unit_of(text):
    t = (text or "").strip()
    if "/" in t:
        t = t.split("/", 1)[1]
    return _NUM.sub("", t, count=1).strip().split("=")[0].strip()[:20]


def expiry_of(text):
    import calendar
    t = (text or "").strip().lower().replace("/", "-").replace(".", "-").replace(" ", "-")
    if not t:
        return ""
    if t.isdigit() and len(t) == 8:
        y, m, d = int(t[:4]), int(t[4:6]), int(t[6:])
    else:
        parts = [x for x in t.split("-") if x]
        try:
            if len(parts) == 3:
                d, m, y = int(parts[0]), _MONTHS.get(parts[1][:3]) or int(parts[1]), int(parts[2])
            elif len(parts) == 2:
                d, m, y = 0, _MONTHS.get(parts[0][:3]) or int(parts[0]), int(parts[1])
            else:
                return ""
        except ValueError:
            return ""
    y += 2000 if y < 100 else 0
    if not (1 <= m <= 12 and 2000 <= y <= 2100):
        return ""
    last = calendar.monthrange(y, m)[1]
    return "%04d-%02d-%02d" % (y, m, last if not d or d > last else d)


def clean_name(name):
    return " ".join((name or "").replace("#", "").split())


def app_key(name):
    """How the app matches names today: letters and digits only ("2.5" becomes "25")."""
    return "".join(ch for ch in (name or "").lower() if ch.isalnum())


def tidy_safe_key(name):
    """The same, but numbers stay apart: "2.5" is not "25" and "5/25" is not "52/5"."""
    t = re.sub(r"(?<![^\s])\.(?=\d)", "0.", (name or "").lower())
    t = re.sub(r"(?<=\d)[^a-z0-9]+(?=\d)", lambda m: "." if m.group(0).strip() == "." else "_", t)
    t = "".join(ch for ch in t if ch.isalnum() or ch in "._")
    return re.sub(r"(?<!\d)[._]+|[._]+(?!\d)", "", t)


TABLET = re.compile(r"\b(TAB|TABS|TABLET|TABLETS|CAP|CAPS|CAPSULE|CAPSULES)\b", re.I)


def loose_key(name):
    return tidy_safe_key(TABLET.sub(" ", name or ""))


def words(name):
    return re.findall(r"[a-z0-9]+", (name or "").lower().replace("&", " and "))


def names_match(name, wanted):
    have, want = words(name), words(wanted)
    if not want:
        return False
    if all(any(h == w or (len(w) >= 3 and h.startswith(w)) for h in have) for w in want):
        return True
    return len("".join(want)) >= 6 and "".join(want) in "".join(have)


def app_takes(bill):
    """'' if the app's rules take this purchase voucher, else why the app leaves it out."""
    t = (bill["type"] or "").lower()
    if "purchase" not in t:
        return "voucher type name has no 'purchase' in it"
    if "order" in t or "return" in t:
        return "voucher type name says order or return"
    if not (bill.get("party") or "").strip():
        return "no party name"
    if not any(clean_name(l["item"]) for l in bill["lines"]):
        return "no stock items in it"
    return ""


def app_lines(bill):
    """The lines the app would save for this voucher (one per batch)."""
    out = []
    for l in bill["lines"]:
        item = clean_name(l["item"])
        if not item:
            continue
        for b in l["batches"] or [None]:
            a = (b and b["actual"]) or l["actual"]
            q = (b and b["billed"]) or l["billed"] or a
            qty, paid = abs(number(a)), abs(number(q))
            out.append({"item": item, "batch": b["batch"] if b else "", "expiry": expiry_of(b["expiry"]) if b else "",
                        "qty": qty, "free_qty": max(0.0, qty - paid), "unit": unit_of(l["actual"] or l["billed"]),
                        "rate": abs(number(l["rate"])), "amount": abs(number((b and b["amount"]) or l["amount"])),
                        "billed": paid, "rate_unit": unit_of(l["rate"]) if "/" in (l["rate"] or "") else "",
                        "discount": number(l.get("discount"))})
    return out


def app_effective(rate, qty, free):
    return round(rate * qty / (qty + free), 2) if free > 0 and qty > 0 else round(rate, 2)


def fy(day):
    if not re.match(r"\d{4}-\d\d", day or ""):
        return "date not known"
    y = int(day[:4]) - (int(day[5:7]) < 4)
    return "%d-%02d" % (y, (y + 1) % 100)


def iso(d):
    d = d or ""
    return "%s-%s-%s" % (d[:4], d[4:6], d[6:8]) if re.fullmatch(r"\d{8}", d) else d


def when(text):
    try:
        d = datetime.fromisoformat((text or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).astimezone(IST)


def show(d):
    return d.strftime("%d %b %Y %H:%M IST") if d else "not known"


def yes(v):
    return (v or "").strip().lower() == "yes"


# ---------- Files ----------
def load(path):
    data = defaultdict(list)
    with open(path, encoding="utf-8-sig") as f:
        for line in f:
            if line.strip():
                r = json.loads(line)
                data[r["k"]].append(r)
    if not data["end"]:
        raise SystemExit("STOPPED: %s is not complete. Please make it again." % Path(path).name)
    return data


class Report:
    def __init__(self):
        self.lines, self.rows, self.codes, self.hide = [], [], Counter(), set()

    def head(self, t):
        self.lines += ["", "== " + t]

    def say(self, t):
        self.lines.append(t)

    def found(self, status, code, count, text):
        """One finding with its number (0 is said too: checked and clean)."""
        self.codes[(status, code)] += count
        self.lines.append("[%s] %s: %d  %s" % (status if count or status == "UNCHECKED" else "CHECKED, NONE", code, count, text))

    def row(self, status, code, co="", bill="", day="", item="", sb="", tally="", note=""):
        self.rows.append([len(self.rows) + 1, status, code, co, bill, day, item, sb, tally, note])

    def safe_text(self):
        text = "\n".join(self.lines) + "\n"
        for name in sorted((n for n in self.hide if len(n) >= 4), key=len, reverse=True):
            if name in text:
                text = text.replace(name, "[name hidden]")
        return text


class Audit:
    def __init__(self, sb, ta, today=None):
        self.sb, self.ta, self.r = sb, ta, Report()
        self.today = today or date.today()
        self.settings = {x["key"]: x["value"] for x in sb["setting"]}
        self.alters = {x["company"]: int(x["value"]) for x in sb["alter"] if str(x["value"]).isdigit()}
        self.companies = {c["co"]: c for c in ta["tally_company"]}
        self.ok = {(s["co"], s["name"]): s["ok"] for s in ta["section"]}
        self.check = {c["co"]: c for c in ta["bills_check"]}
        self.items = defaultdict(list)
        for i in ta["item"]:
            i["name"] = clean_name(i["name"])
            if i["name"]:
                self.items[i["co"]].append(i)
        self.meds = sb["medicine"]
        self.med_keys = defaultdict(list)
        for m in self.meds:
            self.med_keys[app_key(m["name"])].append(m)
        self.sb_bills = {b["key"]: b for b in sb["bill"]}
        self.sb_lines = defaultdict(list)
        for l in sorted(sb["line"], key=lambda l: (l["bill_key"], l["line"])):
            self.sb_lines[l["bill_key"]].append(l)
        self.bills = {}
        for b in ta["bill"]:
            b["day"] = iso(b["date"])
            self.bills[b["guid"]] = b
        self.heads = {}
        for h in ta["head"]:
            h["day"] = iso(h["date"])
            self.heads[h["guid"]] = h
        self.r.hide |= {c["name"] for c in ta["tally_company"]} | {s["name"] for s in sb["supplier"]} | {m["name"] for m in self.meds}
        self.r.hide |= {b.get("party") or "" for b in ta["bill"]} | {c["company"] for c in sb["company"]} | {i["name"] for i in ta["item"]}
        self.r.hide |= {a["company"] for a in sb["alter"]} | {l["party"] for l in sb["line"]} | {l["item"] for l in sb["line"]}
        self._sup = {}

    # ---------- helpers ----------
    def complete(self, co):
        return bool(self.check.get(co, {}).get("complete"))

    def cutoff(self, co):
        """The highest Tally change number StockBook says it has for this company (None = not known)."""
        name = self.companies[co]["name"].strip()
        if name in self.alters:
            return self.alters[name]
        return self.alters.get("") if len(self.companies) == 1 else None

    def supplier(self, party):
        if party not in self._sup:
            if not hasattr(self, "_names"):
                self._names = {" ".join(s["name"].split()).lower(): s["id"] for s in self.sb["supplier"]}
                self._alias = {a["name_key"]: a["supplier_id"] for a in self.sb["alias"]}
            k = " ".join((party or "").split()).lower()
            sid = self._names.get(k) or self._alias.get(k)
            if k and not sid:
                close = [s["id"] for s in self.sb["supplier"] if names_match(s["name"], party) and names_match(party, s["name"])]
                sid = close[0] if len(close) == 1 else None
            self._sup[party] = sid
        return self._sup[party]

    # ---------- the parts ----------
    def scope(self):
        r = self.r
        r.say("STOCKBOOK - TALLY GROUND TRUTH REPORT (safe to share: no names, no rates, no keys)")
        r.say("Made %s. Nothing was changed on either side." % datetime.now(IST).strftime("%d %b %Y %H:%M IST"))
        r.head("What was read, and the time of each side")
        r.say("StockBook server read at: %s" % show(when(self.sb["meta"][0]["now"])))
        r.say("Tally read at: %s to %s" % (show(when(self.ta["meta"][0]["started"])), show(when(self.ta["end"][0]["ended"]))))
        r.say("StockBook's last sync: %s" % show(when(self.settings.get("tally_last_run"))))
        if not self.companies:
            r.found("UNCHECKED", "no-company", 0, "Tally gave no open company: everything below about Tally is unchecked")
        for co, c in sorted(self.companies.items()):
            ck, cut = self.check.get(co), self.cutoff(co)
            r.say("Company %d: books from %s, %d items, %s purchase bills listed, %s read, list complete: %s, StockBook's change number: %s" % (
                co, iso(c.get("books") or c.get("from")) or "not given", len(self.items[co]), ck["listed"] if ck else "?", ck["read"] if ck else "?",
                "YES" if self.complete(co) else "NO", "known" if cut is not None else "NOT KNOWN"))
        for s in self.ta["section"]:
            if not s["ok"]:
                r.found("UNCHECKED", "part-not-read", 1, "company %s: %s (%s)" % (s["co"], s["name"], s["why"]))
        known = {c["name"].strip() for c in self.companies.values()}
        gone = [c for c in set(self.alters) | {c["company"] for c in self.sb["company"]} if c and c not in known]
        if gone:
            r.found("UNCHECKED", "company-not-open", len(gone), "companies StockBook had synced that were not open in Tally now (older years?): open them and run step 2 again")

    def medicines(self):
        r = self.r
        r.head("Medicines")
        names = defaultdict(set)
        for co, items in self.items.items():
            for i in items:
                names[app_key(i["name"])].add(i["name"])
            low = Counter(app_key(i["name"]) for i in items)
            have = sum(1 for k in low if k in self.med_keys)
            r.say("Company %d: %d Tally items, %d different to the app's matching; %d of those are in StockBook, %d are not" % (co, len(items), len(low), have, len(low) - have))
        r.say("StockBook medicines: %d (%d different to the app's matching)" % (len(self.meds), len(self.med_keys)))
        deleted = {app_key(d["name"]) for d in self.sb["deleted_medicine"]}
        last = when(self.settings.get("tally_last_run"))
        missing = [k for k in names if k not in self.med_keys]
        r.found("CONFIRMED", "med-not-in-stockbook", len([k for k in missing if k not in deleted]),
                "Tally items missing in StockBook (new since the last sync, or never taken)")
        r.found("CONFIRMED", "med-deleted-in-stockbook", len([k for k in missing if k in deleted]), "Tally items the owner deleted in StockBook (not an error)")
        for k in missing:
            r.row("CONFIRMED", "med-deleted-in-stockbook" if k in deleted else "med-not-in-stockbook", item=" | ".join(sorted(names[k])))
        if names:
            only = [m for m in self.meds if app_key(m["name"]) not in names]
            r.found("SUSPECTED", "med-only-in-stockbook", len(only), "StockBook medicines not in any Tally company read now (typed by hand, from an unopened company, renamed or deleted in Tally)")
            for m in only:
                r.row("SUSPECTED", "med-only-in-stockbook", item=m["name"])
        # Different medicines that the app takes for one
        mixed = 0
        every = defaultdict(set)
        for k, v in names.items():
            every[k] |= v
        for l in self.sb["line"]:
            every[l["item_key"]].add(l["item"])
        for m in self.meds:
            every[app_key(m["name"])].add(m["name"])
        for k, v in sorted(every.items()):
            if len({tidy_safe_key(n) for n in v}) > 1:
                mixed += 1
                one = len(self.med_keys.get(k, [])) <= 1
                r.row("CONFIRMED", "med-mixed-up", item=" | ".join(sorted(v)), sb="one medicine" if one else "separate medicines, but rates and stock are shared")
        r.found("CONFIRMED", "med-mixed-up", mixed, "groups of names with different numbers (like 2.5 and 25) that the app treats as one medicine")
        dup = [v for v in self.med_keys.values() if len(v) > 1]
        r.found("CONFIRMED", "med-twice", len(dup), "medicines that are in StockBook more than once with the same letters and digits")
        for v in dup:
            r.row("CONFIRMED", "med-twice", item=" | ".join(m["name"] for m in v))
        loose = defaultdict(set)
        for m in self.meds:
            loose[loose_key(m["name"])].add(app_key(m["name"]))
        pairs = {k: v for k, v in loose.items() if k and len(v) > 1}
        r.found("SUSPECTED", "med-maybe-twice", len(pairs), "names that differ only by a word like TAB or CAP (may be real: a tablet and a capsule)")
        for v in pairs.values():
            r.row("SUSPECTED", "med-maybe-twice", item=" | ".join(self.med_keys[k][0]["name"] for k in v))

    def details(self):
        r = self.r
        r.head("Packing, manufacturer, MRP, units and stable identity")
        allit = [i for v in self.items.values() for i in v]
        n = len(allit)
        if not n:
            r.found("UNCHECKED", "details", 0, "no Tally items were read")
            return
        r.say("Tally has, out of %d items: stable ID %d, base unit %d, second unit %d, MRP %d, category %d, group %d, description %d, batches switched on %d" % (
            n, *(sum(1 for i in allit if i.get(f)) for f in ("guid", "unit", "unit2", "mrp", "cat", "group", "descr")), sum(yes(i.get("batchwise")) for i in allit)))
        m = len(self.meds)
        r.say("StockBook has, out of %d medicines: stable Tally ID 0 (there is no place for it), packing %d, MRP %d, manufacturer %d; dosage form and strength are only part of the name" % (
            m, *(sum(1 for x in self.meds if (x.get(f) or "").strip()) for f in ("pack", "mrp", "company"))))
        ids = Counter((i["co"], i["guid"]) for i in allit if i["guid"])
        r.found("CONFIRMED", "tally-id-repeated", sum(1 for v in ids.values() if v > 1), "Tally IDs used by two items of one company (must be 0 for the ID to be trusted)")
        same = Counter()
        for i in allit:
            meds = self.med_keys.get(app_key(i["name"]), [])
            if len(meds) != 1:
                continue
            x = meds[0]
            dated = sorted((expiry_of(d) or iso(d), number(v)) for d, v in (i.get("mrp") or []) if number(v) > 0)
            dated = [v for d, v in dated if not d or d <= self.today.isoformat()]
            if dated and number(x.get("mrp")):
                good = abs(dated[-1] - number(x["mrp"])) < CENT
                same["mrp", good] += 1
                if not good:
                    r.row("SUSPECTED", "mrp-differs", i["co"], item=i["name"], sb=x["mrp"], tally=dated[-1], note="check the unit: Tally's MRP may be for another unit")
            if (x.get("company") or "").strip() and (i.get("cat") or i.get("group")):
                same["maker", app_key(x["company"]) in (app_key(i.get("cat")), app_key(i.get("group")))] += 1
            if (x.get("pack") or "").strip() and i.get("unit"):
                same["pack", True] += 1
        r.found("SUSPECTED", "mrp-differs", same["mrp", False], "MRP differs, out of %d medicines that have one on both sides" % (same["mrp", True] + same["mrp", False]))
        r.say("Manufacturer: of %d medicines with one in StockBook, Tally's group or category is the same for %d" % (same["maker", True] + same["maker", False], same["maker", True]))
        r.say("Packing: %d medicines have packing in StockBook and a unit in Tally; the two are written differently, so they are listed as facts, not as errors" % same["pack", True])
        units = Counter((i.get("unit") or "none") for i in allit)
        r.say("Tally units used: %s" % ", ".join("%s %d" % u for u in units.most_common(12)))
        for f in self.ta["fields"]:
            r.say("Company %d, field names on stock items (names only): %s" % (f["co"], " ".join(f["names"]) or "none"))

    def purchase_bills(self):
        r = self.r
        r.head("Purchase bills, by company and financial year")
        r.say("Compared only up to StockBook's last change number, so bills made later are not called errors.")
        prefix = {}
        left = set(self.sb_bills)
        waiting = lost = ruled = cancelled = changed = 0
        self.same = []  # (Tally bill, StockBook lines) with no change after the last sync
        for co in sorted(self.companies):
            cut, table = self.cutoff(co), defaultdict(Counter)
            heads = [h for h in self.heads.values() if h["co"] == co]
            for h in heads:
                prefix.setdefault(h["guid"][:36], co)
                t, year = table[fy(h["day"])], fy(h["day"])
                in_sb, g = h["guid"] in self.sb_bills, h["guid"]
                left.discard(g)
                off = yes(h["cancelled"]) or yes(h["optional"]) or yes(h.get("deleted"))
                t["off" if off else "tally"] += 1
                t["both"] += in_sb and not off
                late = cut is not None and h["alter"].isdigit() and int(h["alter"]) > cut
                if off and in_sb:
                    cancelled += 1
                    t["bad"] += 1
                    r.row("CONFIRMED", "bill-cancelled-but-kept", co, g, h["day"], sb="still used", tally="cancelled" if yes(h["cancelled"]) else "optional or deleted",
                          note="changed in Tally after the last sync" if late else "")
                elif not off and not in_sb:
                    b = self.bills.get(g)
                    why = app_takes(b) if b else ""
                    if why:
                        ruled += 1
                        t["ruled"] += 1
                        r.row("CONFIRMED", "bill-left-out-by-rule", co, g, h["day"], note=why)
                    elif late:
                        waiting += 1
                        t["waiting"] += 1
                    else:
                        lost += 1
                        t["lost"] += 1
                        r.row("CONFIRMED" if cut is not None else "SUSPECTED", "bill-missing", co, g, h["day"], note="" if b else "its items were not read")
                elif in_sb and late and not off:
                    changed += 1
                    t["changed"] += 1
                elif in_sb and not off and g in self.bills:
                    self.same.append((self.bills[g], self.sb_lines.get(g, [])))
            for year in sorted(table):
                t = table[year]
                r.say("Company %d, %s: Tally %d (+%d cancelled/optional) | in StockBook %d | waiting for the next sync %d | changed after the last sync %d | left out by the app's rule %d | missing %d" % (
                    co, year, t["tally"], t["off"], t["both"], t["waiting"], t["changed"], t["ruled"], t["lost"]))
        cut_known = all(self.cutoff(c) is not None for c in self.companies)
        r.found("CONFIRMED", "bill-cancelled-but-kept", cancelled, "bills cancelled (or made optional) in Tally that StockBook still uses")
        r.found("CONFIRMED" if cut_known else "SUSPECTED", "bill-missing", lost, "bills StockBook should have by its own change number, but does not")
        r.found("CONFIRMED", "bill-left-out-by-rule", ruled, "purchase bills the app never takes (voucher type name, no party or no items)")
        r.found("CONFIRMED", "bill-waiting", waiting, "bills made in Tally after the last sync")
        r.found("CONFIRMED", "bill-changed-later", changed, "bills changed in Tally after the last sync, old version in StockBook")
        # In StockBook, not in Tally's list
        gone = unknown = odd = unread = 0
        days = defaultdict(list)
        for h in self.heads.values():
            if h["day"]:
                days[h["co"]].append(h["day"])
        for co in sorted(days):
            r.say("Company %d: the bills Tally listed are from %s to %s" % (co, min(days[co]), max(days[co])))
        extra, files = Counter(), Counter(g[:36] for g in self.sb_bills if len(g) >= 40)
        for g in sorted(left):
            co = prefix.get(g[:36])
            day = next((l["date"] for l in self.sb_lines.get(g, [])), "")
            extra[(("company %d" % co) if co else "another company file", fy(day) if day else "date not saved")] += 1
            if len(g) < 40 or "|" in g:
                odd += 1
                r.row("UNCHECKED", "bill-without-tally-id", bill=g, day=day)
            elif co and self.complete(co) and not (day and min(days[co]) <= day <= max(days[co])):
                # Tally may answer only for the period set on its screen: outside the dates it listed nothing is known
                unread += 1
                r.row("UNCHECKED", "bill-outside-the-dates-read", co, g, day)
            elif co and self.complete(co):
                gone += 1
                r.row("SUSPECTED", "bill-gone-from-tally", co, g, day, sb="still used", tally="not in the complete list", note="probably deleted in Tally; look it up before anything is removed")
            else:
                unknown += 1
                r.row("UNCHECKED", "bill-company-not-read", bill=g, day=day)
        r.found("SUSPECTED", "bill-gone-from-tally", gone, "StockBook bills that are not in a COMPLETE Tally list any more (probably deleted)")
        self.unread = unread + unknown
        r.found("UNCHECKED", "bill-outside-the-dates-read", unread, "StockBook bills from before or after the dates Tally listed (or with no date saved): not evidence of anything")
        for (who, year), n in sorted(extra.items()):
            r.say("  in StockBook but not in Tally's list: %s, %s: %d" % (who, year, n))
        r.say("StockBook's bills come from %d Tally company file(s): %s bills each" % (len(files), " / ".join(str(n) for _, n in files.most_common())))
        r.found("UNCHECKED", "bill-company-not-read", unknown, "StockBook bills of a company that was not open or not read completely: not evidence of anything")
        r.found("UNCHECKED", "bill-without-tally-id", odd, "StockBook bills saved without a Tally ID")
        r.say("StockBook bills with no item lines saved: %d of %d (synced before lines were kept, so no rate, batch or expiry from them)" % (
            sum(1 for k in self.sb_bills if k not in self.sb_lines), len(self.sb_bills)))
        kinds = Counter(h["type"] for h in self.heads.values())
        r.say("Purchase voucher types in use: %d, of which %d have no 'purchase' in their name" % (len(kinds), sum("purchase" not in k.lower() for k in kinds)))

    def same_tally(self):
        """Is the Tally read now the one StockBook was synced from? Bills are compared by what is in them, not by their ID."""
        r = self.r
        r.head("Is this the same Tally data that StockBook was synced from?")
        tail = lambda g: int(g[37:], 16) if re.fullmatch(r"[0-9a-fA-F]{1,12}", g[37:]) else None
        months = lambda days: " ".join("%s:%d" % x for x in sorted(Counter(d[:7] for d in days if d).items())) or "none"
        mine = {g: ls for g, ls in self.sb_lines.items() if g in self.sb_bills}
        for co, c in sorted(self.companies.items()):
            r.say("Company %d: last voucher of any kind in this Tally: %s; its change numbers: vouchers %s, items %s" % (
                co, iso(c.get("lastv")) or "not given", c.get("altv") or "?", c.get("altm") or "?"))
            r.say("Company %d: purchase bills by month: %s" % (co, months(h["day"] for h in self.heads.values() if h["co"] == co)))
            for name in sorted({a for a in self.alters if a} | {x["company"] for x in self.sb["company"] if x["company"]}):
                a, b = set(words(name)), set(words(c["name"]))
                r.say("  a company StockBook was synced from: its change number %s; name the same: %s (%d words, %d words now, %d in common)" % (
                    self.alters.get(name, "?"), "yes" if name.strip() == c["name"].strip() else "no", len(a), len(b), len(a & b)))
        r.say("StockBook bills with lines, by month of the bill: %s" % months(ls[0]["date"] for ls in mine.values()))
        r.say("StockBook bills, by month they were synced: %s" % months(str(b["imported_at"]) for b in self.sb_bills.values()))
        r.say("StockBook medicine-supplier links, by month of the last purchase: %s" % months(str(l["last_date"] or "") for l in self.sb["link"]))
        for who, ids in (("StockBook", list(self.sb_bills)), ("Tally now", list(self.heads))):
            n = sorted(x for x in map(tail, ids) if x is not None)
            if n:
                r.say("%s: %d bill numbers inside the IDs, from %d to %d, middle one %d" % (who, len(n), n[0], n[-1], n[len(n) // 2]))
        in_tally = {app_key(i["name"]) for i in self.ta["item"]}
        ta = [m for m in self.meds if app_key(m["name"]) not in in_tally]
        r.say("Of the %d medicines only in StockBook, %d are marked as coming from Tally" % (len(ta), sum(bool(m.get("in_tally")) for m in ta)))
        # Pair by content: same date, at least half of the items the same, and only one such bill
        by_day, taken, pairs = defaultdict(list), set(), []
        for b in self.bills.values():
            if not app_takes(b):
                by_day[b["day"]].append((b, Counter(app_key(x["item"]) for x in app_lines(b))))
        loose = same_id = 0
        for g, ls in sorted(mine.items()):
            if g in self.heads:
                same_id += 1
                continue
            have = Counter(app_key(x["item"]) for x in ls)
            fits = sorted(((sum((have & k).values()) / max(sum(have.values()), sum(k.values())), b["guid"]) for b, k in by_day[ls[0]["date"]] if b["guid"] not in taken), reverse=True)
            if fits and fits[0][0] >= 0.5 and (len(fits) == 1 or fits[1][0] < fits[0][0]):
                taken.add(fits[0][1])
                pairs.append((self.bills[fits[0][1]], ls))
            else:
                loose += 1
                r.row("UNCHECKED", "bill-not-in-this-tally", bill=g, day=ls[0]["date"], sb=ls[0]["party"])
        exact = sum(Counter((app_key(x["item"]), x["batch"] or "", round(x["qty"] or 0, 2)) for x in ls) ==
                    Counter((app_key(x["item"]), x["batch"], round(x["qty"], 2)) for x in app_lines(b)) for b, ls in pairs)
        r.say("StockBook bills with lines: %d; the same ID in this Tally %d; the same bill under another ID %d (items, batches and quantities exactly the same: %d); not in this Tally at all %d" % (
            len(mine), same_id, len(pairs), exact, loose))
        r.found("CONFIRMED", "bill-id-changed", len(pairs), "bills that are in both but with different Tally IDs: a new sync would take them again as new bills")
        r.found("UNCHECKED", "bill-not-in-this-tally", loose, "StockBook bills this Tally does not have under any ID")
        self.same += pairs

    def bill_lines(self):
        r = self.r
        r.head("Purchase bill lines (only bills not changed since the last sync)")
        diff, renamed, bills, lines, twice, nolines = Counter(), {}, 0, 0, 0, 0
        for b, mine in self.same:
            if not mine:
                nolines += 1
                continue
            theirs = app_lines(b)
            bills += 1
            if b["both"]:
                twice += len(mine) == 2 * len(theirs)
                if len(mine) == 2 * len(theirs):
                    r.row("CONFIRMED", "line-saved-twice", b["co"], b["guid"], b["day"], sb=len(mine), tally=len(theirs))
                    mine = mine[:len(theirs)]
            if clean_name(b["party"]) != clean_name(mine[0]["party"]):
                diff["party"] += 1
                r.row("CONFIRMED", "line-differs-party", b["co"], b["guid"], b["day"], sb=mine[0]["party"], tally=b["party"])
            if len(mine) != len(theirs):
                diff["number of lines"] += 1
                r.row("CONFIRMED", "line-count-differs", b["co"], b["guid"], b["day"], sb=len(mine), tally=len(theirs))
                continue
            for x, y in zip(mine, theirs):
                lines += 1
                for f in ("qty", "free_qty", "rate", "amount"):
                    if abs((x[f] or 0) - y[f]) > CENT:
                        diff[f] += 1
                        r.row("CONFIRMED", "line-differs-" + f, b["co"], b["guid"], b["day"], y["item"], x[f], y[f])
                for f in ("batch", "expiry", "unit"):
                    if (x[f] or "") != y[f]:
                        diff[f] += 1
                        r.row("CONFIRMED", "line-differs-" + f, b["co"], b["guid"], b["day"], y["item"], x[f], y[f])
                if x["item"] != y["item"]:
                    renamed.setdefault((x["item"], y["item"]), (b, abs(x["qty"] - y["qty"]) <= CENT and abs(x["rate"] - y["rate"]) <= CENT))
        r.say("Bills compared: %d with %d lines; %d more have no lines in StockBook" % (bills, lines, nolines))
        if not bills:
            r.found("UNCHECKED", "lines", 0, "no bill could be compared line by line")
        for f in ("party", "number of lines", "qty", "free_qty", "rate", "amount", "batch", "expiry", "unit"):
            r.found("CONFIRMED", "line-differs: " + f, diff[f], "")
        r.found("CONFIRMED", "line-saved-twice", twice, "bills whose lines were saved twice (Tally gave them under two names)")
        # The bill did not change but its item has another name now: the item was renamed in Tally
        split = 0
        for (old, new), (b, sure) in sorted(renamed.items()):
            both = app_key(old) != app_key(new) and app_key(old) in self.med_keys and app_key(new) in self.med_keys
            split += both
            r.row("CONFIRMED" if sure else "SUSPECTED", "item-renamed", b["co"], b["guid"], b["day"], sb=old, tally=new, note="now two medicines in StockBook" if both else "")
        r.found("CONFIRMED", "item-renamed", len(renamed), "items renamed in Tally since they were synced (same bill, same line, new name)")
        r.found("CONFIRMED", "item-renamed-split", split, "of those, both names are separate medicines in StockBook")

    def costs(self):
        r = self.r
        r.head("Real purchase cost (worked out from quantity received and the line amount, not from the app's formula)")
        tested, add_up, bad_sum, why = Counter(), 0, 0, Counter()
        first = {}
        for b in self.bills.values():
            if yes(b["cancelled"]) or yes(b["optional"]):
                continue
            lines = app_lines(b)
            total = sum(l["amount"] for l in lines)
            ch, sign = b.get("charges") or {}, -1 if sum(number(l["amount"]) for l in b["lines"]) < 0 else 1
            off = -sign * ch.get("discount", 0.0)
            tax, rest = sign * ch.get("tax", 0.0), sign * (ch.get("round", 0.0) + ch.get("other", 0.0))
            if ch.get("party") and total:
                good = abs(total - off + tax + rest - abs(ch["party"])) <= 1.0
                add_up += good
                bad_sum += not good
                if not good:
                    r.row("SUSPECTED", "bill-does-not-add-up", b["co"], b["guid"], b["day"], sb=round(total - off + tax + rest, 2), tally=abs(ch["party"]))
            tested["bills with GST"] += tax > 0
            tested["bills with a discount for the whole bill"] += off > 0
            free = {clean_name(l["item"]) for l in lines if l["amount"] == 0 and l["qty"] > 0}
            for l in lines:
                if l["qty"] <= 0 or l["amount"] <= 0:
                    continue
                qty, amount = l["qty"], l["amount"]
                if l["item"] in free:  # free pieces written as a line of their own
                    same = [x for x in lines if x["item"] == l["item"]]
                    qty, amount = sum(x["qty"] for x in same), sum(x["amount"] for x in same)
                    why["free pieces on a separate line"] += 1
                real = amount / qty
                app = app_effective(l["rate"], l["qty"], l["free_qty"])
                tested["lines"] += 1
                units = l["rate_unit"] and l["unit"] and l["rate_unit"].lower() != l["unit"].lower()
                explained = abs(l["rate"] * l["billed"] * (1 - l["discount"] / 100) - l["amount"]) <= max(0.02, 0.006 * l["billed"])
                tested["lines with free pieces"] += l["free_qty"] > 0
                tested["lines with a discount"] += l["discount"] != 0
                tested["lines whose rate is for another unit"] += bool(units)
                tested["lines where rate x billed - discount = amount"] += explained
                gap = abs(app - real) / real
                if abs(app - real) <= max(CENT, 0.0005 * real):
                    tested["right"] += 1
                    continue
                tested["wrong"] += 1
                tested["wrong by more than 5%"] += gap > 0.05
                tested["wrong by more than 20%"] += gap > 0.20
                cause = ("rate is for another unit" if units else "free pieces and discount" if l["free_qty"] > 0 and l["discount"] else
                         "free pieces" if l["free_qty"] > 0 else "discount" if l["discount"] else
                         "free pieces on a separate line" if l["item"] in free else "not explained")
                why["wrong because: " + cause] += 1
                r.row("CONFIRMED" if cause not in ("not explained", "rate is for another unit") else "SUSPECTED", "cost-wrong", b["co"], b["guid"], b["day"], l["item"], app, round(real, 4),
                      "%s; with GST about %.2f" % (cause, (amount - off * amount / total + tax * amount / total) / qty if total else 0))
        if not tested["lines"]:
            r.found("UNCHECKED", "cost", 0, "no purchase lines were read from Tally")
        for k, v in tested.items():
            r.say("%s: %d" % (k, v))
        for k, v in why.most_common():
            r.say("%s: %d" % (k, v))
        r.say("Bills whose items, discount, tax and rounding add up to the party's amount: %d; that do not: %d" % (add_up, bad_sum))
        r.found("CONFIRMED", "cost-wrong", tested["wrong"], "Tally lines for which the app's formula gives a wrong cost (GST left out on both sides)")
        # What StockBook shows today, from its own saved lines
        since = (self.today - timedelta(days=730)).isoformat()
        best = defaultdict(dict)
        for l in sorted(self.sb["line"], key=lambda l: l["date"]):
            if l["rate"] > 0 and l["date"] >= since:
                sid = self.supplier(l["party"])
                if sid and (sid not in best[l["item_key"]] or l["date"] > best[l["item_key"]][sid]["date"]):
                    best[l["item_key"]][sid] = l
        shown = wrong = more = flips = 0
        for k, offers in best.items():
            rows = []
            for sid, l in offers.items():
                shown += 1
                app = app_effective(l["rate"], l["qty"], l["free_qty"])
                real = l["amount"] / l["qty"] if l["qty"] > 0 and l["amount"] > 0 else None
                wrong += real is not None and abs(app - real) > max(CENT, 0.0005 * real)
                rows.append((sid, app, real, l))
            if len(rows) > 1 and all(x[2] is not None for x in rows):
                more += 1
                a, t = min(rows, key=lambda x: x[1]), min(rows, key=lambda x: x[2])
                if a[0] != t[0] and a[2] - t[2] > CENT:
                    flips += 1
                    r.row("CONFIRMED", "cheapest-wrong", item=a[3]["item"], sb="%s at %.2f (really %.2f)" % (a[3]["party"], a[1], a[2]), tally="%s really %.2f" % (t[3]["party"], t[2]))
        r.found("CONFIRMED", "rate-shown-wrong", wrong, "supplier rates StockBook shows now that are wrong, out of %d" % shown)
        r.found("CONFIRMED", "cheapest-wrong", flips, "medicines where the wrong supplier is shown as cheapest, out of %d with two or more suppliers" % more)

    def stock(self):
        r = self.r
        r.head("Current stock")
        r.say("Stock rows in StockBook: %d" % len(self.sb["stock"]))
        if not self.sb["stock"]:
            r.found("CONFIRMED", "stock-empty", 1, "StockBook has no stock from Tally at all, so there is no accuracy to measure")
        for co, items in sorted(self.items.items()):
            q = [number(i["closing"]) for i in items]
            r.say("Company %d in Tally: %d items with stock, %d with zero or nothing, %d below zero, %d written in two units" % (
                co, sum(x > 0 for x in q), sum(x == 0 for x in q), sum(x < 0 for x in q),
                sum(len(_NUM.findall((i["closing"] or "").split("=")[0])) > 1 for i in items)))
            now = {clean_name(x["name"]): x["closing"] for x in self.ta["stock_today"] if x["co"] == co}
            if now:
                off = [i for i in items if i["name"] in now and abs(number(i["closing"]) - number(now[i["name"]])) > 0.001]
                r.found("CONFIRMED", "stock-date-differs", len(off), "company %d: items whose stock differs between the connector's way of asking and today's date" % co)
            mine = {s["item_key"]: s for s in self.sb["stock"] if s["company"].strip() == self.companies[co]["name"].strip()}
            if mine:
                off = 0
                for i in items:
                    s = mine.get(app_key(i["name"]))
                    if s and abs(s["qty"] - number(i["closing"])) > 0.001:
                        off += 1
                        r.row("SUSPECTED", "stock-differs", co, item=i["name"], sb=s["qty"], tally=i["closing"], note="StockBook's is of " + s["updated_at"])
                r.found("SUSPECTED", "stock-differs", off, "company %d: stock differs, out of %d (sales since the last sync also cause this)" % (co, len(mine)))

    def expiry(self):
        r = self.r
        r.head("Batches and expiry")
        lines = self.sb["line"]
        r.say("Purchase lines in StockBook: %d, with a batch %d, with an expiry %d" % (len(lines), sum(bool(l["batch"]) for l in lines), sum(bool(l["expiry"]) for l in lines)))
        odd = [l for l in lines if l["expiry"] and l["date"] and l["expiry"] < l["date"]]
        r.found("SUSPECTED", "expiry-before-purchase", len(odd), "lines whose expiry is before the purchase date")
        for l in odd:
            r.row("SUSPECTED", "expiry-before-purchase", bill=l["bill_key"], day=l["date"], item=l["item"], sb=l["expiry"])
        probe = [b for b in self.ta["batches"]]
        usable = [b for b in probe if b["rows"] and abs(sum(number(x["closing"]) for x in b["rows"]) - number(b["closing"])) < 0.01]
        if not probe or not usable:
            r.found("UNCHECKED", "batch-stock", len(probe), "items tried; this Tally did not give usable stock per batch this way, so another way has to be tested")
            return
        r.say("Batch stock sample: %d items tried, for %d the batches add up to the item's stock (only those are used)" % (len(probe), len(usable)))
        by_key = defaultdict(list)
        for l in lines:
            by_key[l["item_key"]].append(l)
        wrong = missed = 0
        for b in usable:
            real = {x["batch"]: number(x["closing"]) for x in b["rows"] if number(x["closing"]) > 0}
            left, guess = number(b["closing"]), Counter()
            for l in sorted(sorted(by_key[app_key(b["item"])], key=lambda l: l["line"]), key=lambda l: (l["date"], l["bill_key"]), reverse=True):
                if left <= 0:
                    break
                take = min(left, l["qty"] or 0)
                left -= take
                guess[l["batch"]] += take
            if {k: round(v, 2) for k, v in guess.items() if v} != {k: round(v, 2) for k, v in real.items()}:
                wrong += 1
                missed += len(set(real) - set(guess))
                r.row("CONFIRMED", "expiry-guess-wrong", b["co"], item=b["item"], sb=dict(guess), tally=real)
        r.found("CONFIRMED", "expiry-guess-wrong", wrong, "of %d sample items, StockBook's guess (stock is from the newest bills) differs from Tally's real batches" % len(usable))
        r.found("CONFIRMED", "expiry-batch-missed", missed, "real batches on the shelf that the guess would not show")

    def returns(self):
        r = self.r
        r.head("Purchase returns")
        if not any(ok for (co, n), ok in self.ok.items() if n == "purchase returns"):
            r.found("UNCHECKED", "returns", 0, "Debit Notes could not be read")
            return
        by = Counter((x["co"], fy(iso(x["date"]))) for x in self.ta["return"] if x["lines"] and not yes(x["cancelled"]))
        for (co, year), n in sorted(by.items()):
            r.say("Company %d, %s: %d Debit Notes with stock items" % (co, year, n))
        r.found("CONFIRMED", "return-not-used", sum(by.values()), "purchase returns in Tally that StockBook does not know about (the feature does not exist)")
        r.found("UNCHECKED", "credit-notes", 0, "Credit Notes were not asked for: in Tally they are sales returns and carry customer names")

    def links(self):
        r = self.r
        r.head("Medicine and supplier links")
        real, sure = defaultdict(set), bool(self.companies) and all(self.complete(c) for c in self.companies) and not self.unread
        sure = sure and not any(k == ("UNCHECKED", "bill-company-not-read") and n for k, n in self.r.codes.items()) and not any(k == ("UNCHECKED", "company-not-open") and n for k, n in self.r.codes.items())
        for b in self.bills.values():
            if not yes(b["cancelled"]) and not yes(b["optional"]):
                sid = self.supplier(b.get("party") or "")
                for l in b["lines"]:
                    real[app_key(clean_name(l["item"]))].add(sid)
        ids = {m["id"]: m["name"] for m in self.meds}
        sup = {s["id"]: s["name"] for s in self.sb["supplier"]}
        bad = 0
        for l in self.sb["link"]:
            if l["bills"] > 0 and l["medicine_id"] in ids and l["supplier_id"] not in real.get(app_key(ids[l["medicine_id"]]), ()):
                bad += 1
                r.row("SUSPECTED" if sure else "UNCHECKED", "link-without-bill", item=ids[l["medicine_id"]], sb=sup.get(l["supplier_id"], "?"), tally="no bill")
        r.found("SUSPECTED" if sure else "UNCHECKED", "link-without-bill", bad, "links made by a bill, for which Tally has no bill now" + ("" if sure else " (not every company was read completely)"))

    def sync(self):
        r, s = self.r, self.settings
        r.head("Why the sync stopped, and how the connector behaves")
        c = self.ta["connector"][0] if self.ta["connector"] else {}
        last, seen = when(s.get("tally_last_run")), when(s.get("tally_agent_seen"))
        r.say("Last sync %s, shown as OK: %s" % (show(last), "yes" if s.get("tally_last_ok") == "1" else "no"))
        r.say("Last status text: %s" % (s.get("tally_last_status") or "none"))
        r.say("Connector last checked in: %s, version %s" % (show(seen), s.get("tally_agent_version") or "?"))
        auto = s.get("tally_agent_auto") != "0"
        r.say("Automatic sync in StockBook: %s" % ("ON" if auto else "OFF"))
        for a in self.sb["activity"][-25:]:
            r.say("  pressed %s: %s" % (show(when(a["at"])), a["action"]))
        for x in self.sb["log"]:
            r.say("  server log %s %s: %s %s x%d" % (x["day"], x["who"], x["what"], x["code"] or "", x["n"]))
        if self.sb["log_range"]:
            r.say("  (server log covers %s to %s; only refused or failed requests are logged)" % (self.sb["log_range"][0]["first"], self.sb["log_range"][0]["last"]))
        for k, v in c.items():
            if k != "k":
                r.say("  connector %s: %s" % (k, ", ".join(map(str, v)) if isinstance(v, list) else v))
        stamp = lambda t: re.match(r"\d{4}-\d\d-\d\d \d\d:\d\d", t or "")
        day0 = last.strftime("%Y-%m-%d %H:%M") if last else ""
        log = [x["t"] for x in self.ta["clog"]]
        after = [t for t in log if stamp(t) and t[:16] > day0]
        near = [i for i, t in enumerate(log) if stamp(t) and t[:16] <= day0]
        cut = near[-1] + 1 if near else 0
        r.say("Connector log around the last sync (names and addresses hidden):")
        for t in log[max(0, cut - 8):cut + 25]:
            r.say("  | " + t)
        problems = Counter(re.sub(r"\d+", "#", t[18:]) for t in after if "PROBLEM" in t or "could not" in t.lower() or "skipped" in t)
        for t, n in problems.most_common(8):
            r.say("  after the last sync, x%d: %s" % (n, t))
        tried = (c.get("last-sync-time.txt") or [""])[0]
        r.say("Connector's own last attempt: %s" % (tried or "not known"))
        # A verdict only when the evidence leaves no other reading
        if not auto and seen and last and seen > last + timedelta(hours=1):
            verdict = "CONFIRMED", ("automatic sync is OFF in StockBook. The connector is alive (it checked in after the last sync), is told not to sync, "
                                    "and stops without writing anything; StockBook keeps showing the old OK")
        elif not c.get("found"):
            verdict = "UNCHECKED", "the connector's folder was not found on the Tally computer, so its log and last attempt are not known"
        elif not auto and (not tried or not last or tried[:16] <= (last + timedelta(hours=1)).strftime("%Y-%m-%d %H:%M")):
            verdict = "CONFIRMED", "automatic sync is OFF in StockBook. The connector checks in, is told not to sync, and stops without writing anything; StockBook keeps showing the old OK"
        elif problems:
            verdict = "CONFIRMED", "the connector tries and fails; its log names the problem (lines above)"
        elif auto and tried and last and tried[:16] > (last + timedelta(hours=1)).strftime("%Y-%m-%d %H:%M") and not after:
            verdict = "SUSPECTED", "the connector tries but ends without a word. In this version that happens when Tally is not open or not answering on its port"
        else:
            verdict = "SUSPECTED", "the evidence does not point to one cause; read the lines above"
        self.verdict = verdict
        r.say("[%s] ROOT CAUSE: %s" % verdict)
        jobs = Counter((j["kind"], j["status"]) for j in self.sb["job"])
        r.say("Send to Tally jobs in StockBook: %s" % (", ".join("%s %s %d" % (k + (n,)) for k, n in sorted(jobs.items())) or "none, it was never used"))
        minutes = s.get("tally_auto_minutes") or "0"
        r.say("Direct sync from the server (the older way): %s" % ("off" if minutes == "0" else "every %s minutes" % minutes))

    def summary(self):
        r = self.r
        r.head("All findings together")
        for status in ("CONFIRMED", "SUSPECTED", "UNCHECKED"):
            found = [(c, n) for (s, c), n in r.codes.items() if s == status and (n or s == "UNCHECKED")]
            r.say("%s: %s" % (status, "; ".join("%s %d" % x for x in found) or "none"))

    def run(self):
        for part in (self.scope, self.medicines, self.details, self.purchase_bills, self.same_tally, self.bill_lines, self.costs, self.stock,
                     self.expiry, self.returns, self.links, self.sync, self.summary):
            t = time.time()
            print("  %s ..." % part.__name__.replace("_", " "), end=" ", flush=True)
            part()
            print("%.0f seconds" % (time.time() - t), flush=True)
        return self.r


def cell(v):
    v = json.dumps(v, ensure_ascii=False) if isinstance(v, dict) else str(v)
    return "'" + v if v[:1] in "=+-@\t" and not re.fullmatch(r"-?\d+(\.\d+)?", v) else v  # Excel must not run it


def newest(folder, pattern, what):
    files = sorted(folder.glob(pattern), key=lambda f: f.name)
    if not files:
        raise SystemExit("STOPPED: %s is not in the results folder yet." % what)
    return files[-1]


def main(folder=None):
    folder = Path(folder or HERE / "results")
    a = newest(folder, "PRIVATE-stockbook-data-*.jsonl", "the StockBook file (step 1)")
    b = newest(folder, "PRIVATE-tally-data-*.jsonl", "the Tally file (step 2, copied from the Tally computer)")
    print("Comparing (tool 5)\n  %s\n  %s\n" % (a.name, b.name), flush=True)
    r = Audit(load(a), load(b)).run()
    stamp = time.strftime("%Y-%m-%d-%H%M")
    safe, private = folder / ("SAFE-report-%s.txt" % stamp), folder / ("PRIVATE-details-%s.csv" % stamp)
    safe.write_text(r.safe_text(), encoding="utf-8")
    with open(private, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["ref", "status", "finding", "company no", "bill", "date", "item", "StockBook", "Tally", "note"])
        w.writerows([[cell(v) for v in row] for row in r.rows])
    print(r.safe_text())
    print("DONE.\n  To show Claude: %s\n  Only for you:   %s" % (safe, private))
    return 0


if __name__ == "__main__":
    code = 1
    try:
        code = main(sys.argv[1] if len(sys.argv) > 1 else None)
    except SystemExit as e:
        print(e)
    if sys.stdin.isatty():
        input("\nPress Enter to close.")
    sys.exit(code)
