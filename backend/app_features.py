"""The Features list (app_features.json): shown in Settings, on the public /features page, and as a brochure PDF
to hand to other pharmacists. Nothing private is in it, so it is open without a login."""
import io
from typing import Optional
import json
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph
from reportlab.lib.styles import ParagraphStyle

FILE = Path(__file__).with_name("app_features.json")
ICON = Path(__file__).with_name("static") / "icons" / "icon-192.png"

TEAL = colors.HexColor("#0F766E")
INK = colors.HexColor("#1A2E2C")
MUTED = colors.HexColor("#5B6F6B")
LINE = colors.HexColor("#D9E6E3")
SOFT = colors.HexColor("#F5FAF9")
MINT = colors.HexColor("#EAF3F1")
GOLD = colors.HexColor("#B45309")


def load() -> dict:
    data = json.loads(FILE.read_text(encoding="utf-8"))
    data.pop("_note", None)
    data["count"] = sum(len(g["items"]) for g in data["groups"])
    return data


def _para(text, size=9.5, color=MUTED, font="Helvetica", leading=None):
    return Paragraph(escape(text), ParagraphStyle("p", fontName=font, fontSize=size, leading=leading or size * 1.35, textColor=color))


def brochure_pdf(contact: str = "", site: str = "", reviews: Optional[list] = None) -> bytes:
    """An A4 brochure: a header, three reasons to use it, then every feature group as a card, two per row."""
    d = load()
    buf = io.BytesIO()
    W, H = A4
    M = 16 * mm
    c = canvas.Canvas(buf, pagesize=A4)
    full = f"{d['name']} – {d['subtitle']}" if d.get("subtitle") else d["name"]
    c.setTitle(f"{full} — Features")
    c.setAuthor(d["name"])

    def footer():
        c.setFillColor(MUTED)
        c.setFont("Helvetica", 8)
        bits = [b for b in (contact.strip(), site.strip()) if b]
        c.drawString(M, 10 * mm, "   ·   ".join(bits) if bits else full)
        c.drawRightString(W - M, 10 * mm, f"Page {c.getPageNumber()}")

    # ---- header band
    band = 62 * mm
    c.setFillColor(TEAL)
    c.rect(0, H - band, W, band, stroke=0, fill=1)
    x = M
    if ICON.exists():
        c.drawImage(str(ICON), M, H - 30 * mm, 14 * mm, 14 * mm, mask="auto")
        x = M + 18 * mm
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 26)
    c.drawString(x, H - 23.5 * mm, d["name"])
    if d.get("subtitle"):
        c.setFillColor(colors.HexColor("#BFE5DF"))
        c.setFont("Helvetica-Bold", 8.5)
        c.drawString(x + 0.5 * mm, H - 29 * mm, " ".join(d["subtitle"].upper()))
        c.setFillColor(colors.white)
    c.setFont("Helvetica", 12.5)
    c.drawString(M, H - 40 * mm, d["tagline"])
    intro = Paragraph(escape(d["intro"]), ParagraphStyle("i", fontName="Helvetica", fontSize=10, leading=14,
                                                          textColor=colors.HexColor("#D7F0EC")))
    _, ih = intro.wrap(W - 2 * M, 30 * mm)
    intro.drawOn(c, M, H - 46 * mm - ih)

    # ---- three highlights
    y = H - band - 8 * mm
    gap = 5 * mm
    hw = (W - 2 * M - 2 * gap) / 3
    hh = 0
    paras = []
    for h in d["highlights"]:
        t = _para(h["title"], 11, INK, "Helvetica-Bold")
        s = _para(h["text"], 9, MUTED)
        th = t.wrap(hw - 8 * mm, 40 * mm)[1]
        sh = s.wrap(hw - 8 * mm, 60 * mm)[1]
        paras.append((t, th, s, sh))
        hh = max(hh, th + sh + 15 * mm)
    for i, (t, th, s, sh) in enumerate(paras):
        hx = M + i * (hw + gap)
        c.setFillColor(MINT)
        c.setStrokeColor(LINE)
        c.roundRect(hx, y - hh, hw, hh, 4 * mm, stroke=0, fill=1)
        c.setFillColor(TEAL)
        c.roundRect(hx + 4 * mm, y - 6.5 * mm, 8 * mm, 1.3 * mm, 0.6 * mm, stroke=0, fill=1)
        t.drawOn(c, hx + 4 * mm, y - 9.5 * mm - th)
        s.drawOn(c, hx + 4 * mm, y - 11 * mm - th - sh)
    y -= hh + 9 * mm

    c.setFillColor(INK)
    c.setFont("Helvetica-Bold", 15)
    c.drawString(M, y, f"Everything inside  ·  {d['count']} features")
    y -= 7 * mm

    # ---- groups as cards, two columns
    cw = (W - 2 * M - gap) / 2
    pad = 5 * mm

    def card_parts(g):
        parts = []
        for it in g["items"]:
            t = Paragraph(escape(it["title"]) + (' <font color="#B45309" size="7">  NEW</font>' if it.get("new") else ""),
                          ParagraphStyle("t", fontName="Helvetica-Bold", fontSize=9.5, leading=12, textColor=INK))
            s = _para(it["text"], 8.6, MUTED, leading=11.2)
            parts.append((t, t.wrap(cw - 2 * pad - 5 * mm, 50 * mm)[1], s, s.wrap(cw - 2 * pad - 5 * mm, 80 * mm)[1]))
        height = 16 * mm + sum(th + sh + 3.2 * mm for _, th, _, sh in parts)
        return parts, height

    def draw_card(g, parts, height, cx, top):
        c.setFillColor(SOFT)
        c.setStrokeColor(LINE)
        c.setLineWidth(0.6)
        c.roundRect(cx, top - height, cw, height, 4 * mm, stroke=1, fill=1)
        c.setFillColor(TEAL)
        c.roundRect(cx + pad, top - 7.5 * mm, 1.2 * mm, 5 * mm, 0.6 * mm, stroke=0, fill=1)
        c.setFillColor(INK)
        c.setFont("Helvetica-Bold", 12)
        c.drawString(cx + pad + 3.5 * mm, top - 6.6 * mm, g["title"])
        c.setFillColor(MUTED)
        c.setFont("Helvetica-Oblique", 8.5)
        c.drawString(cx + pad + 3.5 * mm, top - 11 * mm, g.get("lead", ""))
        yy = top - 15 * mm
        for t, th, s, sh in parts:
            c.setFillColor(TEAL)
            c.circle(cx + pad + 1.2 * mm, yy - 2.6 * mm, 0.9 * mm, stroke=0, fill=1)
            t.drawOn(c, cx + pad + 4.5 * mm, yy - th)
            s.drawOn(c, cx + pad + 4.5 * mm, yy - th - sh - 0.4 * mm)
            yy -= th + sh + 3.2 * mm

    # cards go into whichever column has more room left (no gaps under short cards)
    bottom = 18 * mm
    cols = [y, y]
    for g in d["groups"]:
        parts, h = card_parts(g)
        j = 0 if cols[0] >= cols[1] else 1
        if cols[j] - h < bottom:
            footer()
            c.showPage()
            cols = [H - M, H - M]
            j = 0
        draw_card(g, parts, h, M + j * (cw + gap), cols[j])
        cols[j] -= h + gap
    y = min(cols) + gap - 3 * mm

    # ---- what shop owners say (only real reviews the owner typed in)
    revs = [r for r in (reviews or []) if (r.get("text") or "").strip()]
    if revs:
        if y - 30 * mm < bottom:
            footer()
            c.showPage()
            y = H - M
        y -= 3 * mm
        c.setFillColor(INK)
        c.setFont("Helvetica-Bold", 15)
        c.drawString(M, y, "What shop owners say")
        y -= 5 * mm
        for r in revs:
            q = Paragraph("\u201c" + escape(r["text"].strip()) + "\u201d",
                          ParagraphStyle("q", fontName="Helvetica-Oblique", fontSize=10, leading=14, textColor=INK))
            qh = q.wrap(W - 2 * M - 14 * mm, 60 * mm)[1]
            who = ", ".join(x.strip() for x in (r.get("name", ""), r.get("shop", ""), r.get("city", "")) if x and x.strip())
            bh = qh + (13 * mm if who else 9 * mm)
            if y - bh < bottom:
                footer()
                c.showPage()
                y = H - M
            c.setFillColor(MINT)
            c.roundRect(M, y - bh, W - 2 * M, bh, 4 * mm, stroke=0, fill=1)
            c.setFillColor(TEAL)
            c.roundRect(M + 4 * mm, y - bh + 4 * mm, 1.2 * mm, bh - 8 * mm, 0.6 * mm, stroke=0, fill=1)
            q.drawOn(c, M + 9 * mm, y - 4.5 * mm - qh)
            if who:
                c.setFillColor(MUTED)
                c.setFont("Helvetica-Bold", 8.5)
                c.drawString(M + 9 * mm, y - qh - 9.5 * mm, "\u2014 " + who[:120])
            y -= bh + 4 * mm
        y -= 2 * mm

    # ---- closing band
    close_h = 26 * mm + (6 * mm if contact.strip() else 0)
    if y - close_h < bottom:
        footer()
        c.showPage()
        y = H - M
    c.setFillColor(TEAL)
    c.roundRect(M, y - close_h, W - 2 * M, close_h, 4 * mm, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 15)
    c.drawString(M + 7 * mm, y - 11 * mm, d["closing"]["title"])
    c.setFont("Helvetica", 10)
    c.drawString(M + 7 * mm, y - 18 * mm, d["closing"]["text"])
    if contact.strip():
        c.setFont("Helvetica-Bold", 10.5)
        c.drawString(M + 7 * mm, y - 25 * mm, contact.strip()[:110])
    footer()
    c.save()
    return buf.getvalue()
