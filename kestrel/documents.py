"""Invoices and agreements for the agency's clients, as PDFs.

Ask in Kestrel's chat ("make Ishit an invoice for the December pilot, 40,000 + GST"): Claude collects the details and calls
invoice_create / agreement_create, which land here. The PDF is saved under ~/.kestrel-app/documents/<client>/ and recorded in
~/.kestrel-app/documents.db (numbers run in order: <prefix>-<year>-001...). Later, the same calls can run on their own (a to-do or
a trigger when a client says yes); nothing does that yet.

The format is not final. What our side is (name, address, GSTIN, bank, UPI, signatory...) lives in ~/.kestrel-app/billing.json
(billing_details). The agreement's wording is kestrel/templates/agreement.txt and the invoice's labels are INVOICE_LABELS below:
change those to change the documents. Anything a document needs and doesn't have is printed as "[missing: ...]" and returned in
`missing`, so Claude asks for it instead of guessing.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sqlite3
import threading
from pathlib import Path

TEMPLATES = Path(__file__).with_name("templates")
BILLING_FIELDS = {  # our side, filled in once; every document reads these
    "name": "Business name on documents", "legal_name": "Registered legal name (if different)", "address": "Business address",
    "email": "Billing email", "phone": "Phone", "gstin": "GSTIN", "pan": "PAN", "website": "Website",
    "bank_account_name": "Bank account name", "bank_account_number": "Bank account number", "bank_ifsc": "IFSC",
    "bank_name": "Bank name and branch", "upi": "UPI ID", "signatory_name": "Who signs for us", "signatory_title": "Their title",
    "jurisdiction": "Courts / city for disputes", "invoice_prefix": "Invoice number prefix", "currency": "Currency",
    "tax_label": "Tax name (e.g. GST)", "tax_rate": "Tax rate %", "payment_terms_days": "Invoice due after (days)",
}
DEFAULTS = {"invoice_prefix": "INV", "currency": "INR", "tax_label": "GST", "tax_rate": 18, "payment_terms_days": 7}
INVOICE_LABELS = {"title": "TAX INVOICE", "bill_to": "Bill to", "from": "From", "number": "Invoice no.", "date": "Date",
                  "due": "Due by", "description": "Description", "qty": "Qty", "rate": "Rate", "amount": "Amount",
                  "subtotal": "Subtotal", "total": "Total", "pay_to": "Payment details", "notes": "Notes"}


# ---- where things live ------------------------------------------------------------------------------------------------
def home() -> Path:
    from .client import HOME
    return Path(HOME)


def billing() -> dict:
    try:
        saved = json.loads((home() / "billing.json").read_text())
    except (OSError, ValueError):
        saved = {}
    return {**DEFAULTS, **{k: v for k, v in saved.items() if k in BILLING_FIELDS}}


def set_billing(updates: dict) -> dict:
    bad = sorted(set(updates) - set(BILLING_FIELDS))
    if bad:
        raise ValueError(f"unknown billing field(s): {', '.join(bad)}. Fields: {', '.join(BILLING_FIELDS)}")
    cur = billing()
    cur.update({k: v for k, v in updates.items()})
    home().mkdir(parents=True, exist_ok=True)
    (home() / "billing.json").write_text(json.dumps(cur, indent=2))
    return cur


class Records:
    """documents.db: every document made, with its number, client, amount, status and the details it was made from."""
    SCHEMA = """CREATE TABLE IF NOT EXISTS documents(id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, number TEXT NOT NULL UNIQUE,
      client TEXT NOT NULL, date TEXT NOT NULL, amount REAL, currency TEXT, status TEXT NOT NULL DEFAULT 'draft', path TEXT NOT NULL,
      data TEXT NOT NULL, missing TEXT NOT NULL DEFAULT '[]', created REAL NOT NULL)"""
    STATUSES = {"invoice": ("draft", "sent", "paid", "cancelled"), "agreement": ("draft", "sent", "signed", "cancelled")}
    lock = threading.Lock()

    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.con() as c:
            c.execute(self.SCHEMA)

    def con(self):
        c = sqlite3.connect(self.path, timeout=10)
        c.row_factory = sqlite3.Row
        return c

    def next_number(self, c, kind: str, prefix: str, year: int) -> str:
        stem = f"{prefix}-{year}-"
        rows = c.execute("SELECT number FROM documents WHERE kind=? AND number LIKE ?", (kind, stem + "%")).fetchall()
        seq = max([int(m.group(1)) for r in rows if (m := re.search(r"-(\d+)$", r["number"]))] + [0]) + 1
        return f"{stem}{seq:03d}"

    def add(self, c, **row) -> int:
        cols = ",".join(row)
        return c.execute(f"INSERT INTO documents({cols}) VALUES({','.join('?' * len(row))})", tuple(row.values())).lastrowid

    def out(self, r) -> dict:
        d = dict(r)
        d["data"] = json.loads(d["data"])
        d["missing"] = json.loads(d["missing"])
        return d

    def list(self, client: str = "", kind: str = "") -> list[dict]:
        q, args = "SELECT * FROM documents WHERE 1=1", []
        if client:
            q += " AND lower(client)=lower(?)"; args.append(client)
        if kind:
            q += " AND kind=?"; args.append(kind)
        with self.con() as c:
            return [self.out(r) for r in c.execute(q + " ORDER BY id DESC", args)]

    def get(self, did: int) -> dict | None:
        with self.con() as c:
            r = c.execute("SELECT * FROM documents WHERE id=?", (did,)).fetchone()
            return self.out(r) if r else None

    def set_status(self, did: int, status: str) -> dict:
        d = self.get(did)
        if not d:
            raise ValueError(f"no document {did}")
        if status not in self.STATUSES[d["kind"]]:
            raise ValueError(f"a {d['kind']}'s status is one of: {', '.join(self.STATUSES[d['kind']])}")
        with self.con() as c:
            c.execute("UPDATE documents SET status=? WHERE id=?", (status, did))
        return self.get(did)


def records() -> Records:
    return Records(home() / "documents.db")


# ---- text helpers -----------------------------------------------------------------------------------------------------
_ASCII = {"–": "-", "—": "-", "‘": "'", "’": "'", "“": '"', "”": '"', "…": "...", "•": "-",
          "₹": "INR ", " ": " ", "−": "-"}


def latin(s) -> str:
    """The built-in PDF fonts are Latin-1 only (works on any machine, no font files): map common punctuation, drop the rest."""
    s = "".join(_ASCII.get(ch, ch) for ch in str(s if s is not None else ""))
    return s.encode("latin-1", "replace").decode("latin-1")


def money(x: float, currency: str = "INR") -> str:
    neg, x = x < 0, abs(round(float(x), 2))
    whole, frac = f"{x:.2f}".split(".")
    if currency.upper() == "INR" and len(whole) > 3:  # Indian grouping: 12,34,567.00
        head, tail = whole[:-3], whole[-3:]
        head = ",".join([head[max(0, i - 2):i] for i in range(len(head), 0, -2)][::-1])
        whole = f"{head},{tail}"
    else:
        whole = f"{int(whole):,}"
    return f"{'-' if neg else ''}{currency.upper()} {whole}.{frac}"


def day(s=None) -> dt.date:
    if not s:
        return dt.date.today()
    if isinstance(s, dt.date):
        return s
    for fmt in ("%Y-%m-%d", "%d %b %Y", "%d %B %Y", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return dt.datetime.strptime(str(s).strip(), fmt).date()
        except ValueError:
            pass
    raise ValueError(f"can't read the date {s!r}; use YYYY-MM-DD")


def nice(d: dt.date) -> str:
    return d.strftime("%-d %b %Y")


def slug(s: str) -> str:
    return re.sub(r"[^\w.-]+", "_", s).strip("_")[:60] or "client"


def file_name(kind: str, number: str, party: str, on: dt.date) -> str:
    """Invoice_PGN-2026-001_Indic-Roots-Pvt-Ltd_2026-12-02.pdf: type, number, client, date; no spaces, so it attaches cleanly."""
    who = re.sub(r"[^A-Za-z0-9]+", "-", latin(party)).strip("-")[:50] or "Client"
    return f"{kind.capitalize()}_{number}_{who}_{on.isoformat()}.pdf"


def preview(path: str | Path, scale: float = 3.0) -> list[Path]:
    """PNG images of a document's pages (for the preview in Kestrel), made once and kept next to the PDFs in .previews/. Rendered at
    3x (about 1800 px across an A4 page) so the preview stays sharp when zoomed in."""
    import pypdfium2 as pdfium
    path = Path(path)
    out = path.parent / ".previews"
    out.mkdir(exist_ok=True)
    stem = path.stem
    tag = f"@{scale:g}x"
    for old in out.glob(f"{stem}-p*.png"):  # previews made at another size (older versions made them small)
        if not old.stem.endswith(tag):
            old.unlink()
    done = sorted(out.glob(f"{stem}-p*{tag}.png"), key=lambda p: int(p.stem.rsplit("-p", 1)[1].split("@")[0]))
    if done and all(p.stat().st_mtime >= path.stat().st_mtime for p in done):
        return done
    for p in done:
        p.unlink()
    doc = pdfium.PdfDocument(str(path))
    try:
        pages = []
        for i in range(len(doc)):
            img = doc[i].render(scale=scale).to_pil()
            p = out / f"{stem}-p{i + 1}{tag}.png"
            img.save(p, optimize=True)
            pages.append(p)
        return pages
    finally:
        doc.close()


def _pdf():
    from fpdf import FPDF
    pdf = FPDF(format="A4", unit="mm")
    pdf.set_auto_page_break(True, margin=18)
    pdf.set_margins(18, 16, 18)
    pdf.add_page()
    return pdf


def _text(pdf, s, size=10, style="", h=5.2, align="L", w=0):
    from fpdf.enums import XPos, YPos
    pdf.set_font("helvetica", style, size)
    pdf.multi_cell(w, h, latin(s), align=align, new_x=XPos.LMARGIN, new_y=YPos.NEXT)


def _need(value, label: str, missing: list) -> str:
    if value in (None, "", []):
        missing.append(label)
        return f"[missing: {label}]"
    return str(value)


# ---- invoice ----------------------------------------------------------------------------------------------------------
def make_invoice(client: str, items: list[dict], client_company: str = "", client_address: str = "", client_gstin: str = "",
                 client_email: str = "", date: str | None = None, due_days: int | None = None, tax_rate: float | None = None,
                 notes: str = "", number: str = "", period: str = "") -> dict:
    """Make an invoice PDF. items: [{description, quantity (default 1), rate}]. Returns the record with `path` and `missing`."""
    from fpdf.enums import XPos, YPos
    if not str(client).strip():
        raise ValueError("an invoice needs the client's name")
    lines = []
    for it in items or []:
        desc = str(it.get("description") or "").strip()
        qty = float(it.get("quantity", 1) or 1)
        rate = float(it.get("rate", it.get("amount", 0)) or 0)
        if not desc:
            raise ValueError("every line needs a description")
        lines.append({"description": desc, "quantity": qty, "rate": rate, "amount": round(qty * rate, 2)})
    if not lines:
        raise ValueError("an invoice needs at least one line: what it's for and the amount")
    b, missing, L = billing(), [], INVOICE_LABELS
    cur = str(b.get("currency") or "INR")
    rate_pct = float(b.get("tax_rate") if tax_rate is None else tax_rate)
    on = day(date)
    due = on + dt.timedelta(days=int(b.get("payment_terms_days") if due_days is None else due_days))
    subtotal = round(sum(x["amount"] for x in lines), 2)
    tax = round(subtotal * rate_pct / 100, 2)
    total = round(subtotal + tax, 2)
    db = records()
    with db.lock, db.con() as c:
        num = number.strip() or db.next_number(c, "invoice", str(b.get("invoice_prefix") or "INV"), on.year)
        if c.execute("SELECT 1 FROM documents WHERE number=?", (num,)).fetchone():
            raise ValueError(f"there is already a document numbered {num}")
        pdf = _pdf()
        # header: us on the left, the title and number on the right
        top = pdf.get_y()
        _text(pdf, _need(b.get("name"), "our business name", missing), 15, "B", h=7)
        for v in (b.get("legal_name") if b.get("legal_name") and b.get("legal_name") != b.get("name") else None,
                  _need(b.get("address"), "our address", missing), b.get("email"), b.get("phone")):
            if v:
                _text(pdf, v, 9, h=4.6, w=105)
        _text(pdf, f"GSTIN: {_need(b.get('gstin'), 'our GSTIN', missing)}" + (f"   PAN: {b['pan']}" if b.get("pan") else ""), 9, h=4.6, w=105)
        after_left = pdf.get_y()
        pdf.set_xy(125, top)
        pdf.set_font("helvetica", "B", 16)
        pdf.cell(67, 8, L["title"], align="R", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        for k, v in ((L["number"], num), (L["date"], nice(on)), (L["due"], nice(due))) + (((("Period", period),) if period else ())):
            pdf.set_x(125)
            pdf.set_font("helvetica", "", 9.5)
            pdf.cell(67, 5.2, latin(f"{k}: {v}"), align="R", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.set_y(max(after_left, pdf.get_y()) + 6)
        # bill to
        _text(pdf, L["bill_to"].upper(), 8.5, "B", h=5)
        _text(pdf, client_company or client, 11, "B", h=5.6)
        if client_company and client != client_company:
            _text(pdf, f"Attn: {client}", 9.5, h=4.8)
        for v in (client_address, f"GSTIN: {client_gstin}" if client_gstin else "", client_email):
            if v:
                _text(pdf, v, 9.5, h=4.8, w=120)
        pdf.ln(5)
        # lines
        from fpdf.fonts import FontFace
        pdf.set_font("helvetica", "", 9.5)
        with pdf.table(col_widths=(96, 14, 32, 32), text_align=("LEFT", "RIGHT", "RIGHT", "RIGHT"), line_height=6.2,
                       headings_style=FontFace(emphasis="BOLD", fill_color=(243, 244, 246)), borders_layout="HORIZONTAL_LINES") as t:
            head = t.row()
            for x in (L["description"], L["qty"], L["rate"], L["amount"]):
                head.cell(x)
            for x in lines:
                r = t.row()
                r.cell(latin(x["description"]))
                r.cell(f"{x['quantity']:g}")
                r.cell(money(x["rate"], cur))
                r.cell(money(x["amount"], cur))
        pdf.ln(3)
        for k, v, bold in ((L["subtotal"], subtotal, False), (f"{b.get('tax_label') or 'Tax'} {rate_pct:g}%", tax, False), (L["total"], total, True)):
            pdf.set_x(110)
            pdf.set_font("helvetica", "B" if bold else "", 11 if bold else 9.5)
            pdf.cell(40, 6.5, latin(k), align="R")
            pdf.cell(42, 6.5, money(v, cur), align="R", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(6)
        # how to pay
        _text(pdf, L["pay_to"].upper(), 8.5, "B", h=5)
        bank = [("Account name", b.get("bank_account_name") or b.get("name")), ("Account no.", b.get("bank_account_number")),
                ("IFSC", b.get("bank_ifsc")), ("Bank", b.get("bank_name")), ("UPI", b.get("upi"))]
        if not (b.get("bank_account_number") or b.get("upi")):
            missing.append("our bank account or UPI")
            _text(pdf, "[missing: our bank account or UPI]", 9.5)
        for k, v in bank:
            if v:
                _text(pdf, f"{k}: {v}", 9.5, h=4.8)
        if notes:
            pdf.ln(3)
            _text(pdf, L["notes"].upper(), 8.5, "B", h=5)
            _text(pdf, notes, 9.5, h=4.8)
        folder = home() / "documents" / slug(client)
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / file_name("invoice", num, client_company or client, on)
        pdf.output(str(path))
        data = {"client": client, "client_company": client_company, "client_address": client_address, "client_gstin": client_gstin,
                "client_email": client_email, "items": lines, "date": on.isoformat(), "due": due.isoformat(), "tax_rate": rate_pct,
                "subtotal": subtotal, "tax": tax, "total": total, "notes": notes, "period": period}
        did = db.add(c, kind="invoice", number=num, client=client, date=on.isoformat(), amount=total, currency=cur, path=str(path),
                      data=json.dumps(data), missing=json.dumps(sorted(set(missing))), created=dt.datetime.now().timestamp())
    return db.get(did)


# ---- agreement --------------------------------------------------------------------------------------------------------
def _fill(template: str, values: dict, missing: list) -> str:
    def sub(m):
        key = m.group(1)
        v = values.get(key)
        if v in (None, "", []):
            missing.append(key.replace("_", " "))
            return f"[missing: {key.replace('_', ' ')}]"
        return str(v)
    return re.sub(r"\{(\w+)\}", sub, template)


def make_agreement(client: str, services: list[str] | str, fee: str, client_company: str = "", client_address: str = "",
                   client_signatory: str = "", client_title: str = "", start_date: str | None = None, term_months: int | None = None,
                   payment_terms: str = "", notice_days: int = 30, extra_terms: str = "", number: str = "") -> dict:
    """Make a services agreement PDF from kestrel/templates/agreement.txt. Returns the record with `path` and `missing`."""
    from fpdf.enums import XPos, YPos
    if not str(client).strip():
        raise ValueError("an agreement needs the client's name")
    svc = [s.strip() for s in (services.split("\n") if isinstance(services, str) else services or []) if str(s).strip()]
    b, missing = billing(), []
    start = day(start_date)
    values = {**{k: b.get(k) for k in BILLING_FIELDS}, "provider": b.get("legal_name") or b.get("name"),
              "client": client_company or client, "client_contact": client, "client_address": client_address,
              "client_signatory": client_signatory or client, "client_title": client_title, "start_date": nice(start),
              "term": f"{int(term_months)} month{'s' if int(term_months) != 1 else ''}" if term_months else "",
              "services": "\n".join(f"- {s}" for s in svc), "fee": fee, "payment_terms": payment_terms or
              f"Invoices are raised as agreed and are due within {b.get('payment_terms_days')} days.",
              "notice_days": notice_days, "extra_terms": extra_terms or "None."}
    text = _fill((TEMPLATES / "agreement.txt").read_text(), values, missing)
    db = records()
    with db.lock, db.con() as c:
        num = number.strip() or db.next_number(c, "agreement", "AGR", start.year)
        if c.execute("SELECT 1 FROM documents WHERE number=?", (num,)).fetchone():
            raise ValueError(f"there is already a document numbered {num}")
        pdf = _pdf()
        title, *body = text.strip().split("\n")
        _text(pdf, title.lstrip("# ").strip(), 15, "B", h=8, align="C")
        _text(pdf, f"Agreement no. {num}", 9, h=5, align="C")
        pdf.ln(4)
        for raw in body:
            line = raw.rstrip()
            if line.startswith("## "):
                pdf.ln(2.5)
                _text(pdf, line[3:], 10.5, "B", h=6)
            elif line.startswith("- "):
                pdf.set_x(pdf.l_margin + 4)
                _text(pdf, "- " + line[2:], 10, h=5.2, w=pdf.epw - 4)
            elif line.strip() == "":
                pdf.ln(2)
            elif line.startswith("SIGN"):
                pdf.ln(8)
                y = pdf.get_y()
                if y > pdf.h - 60:
                    pdf.add_page(); y = pdf.get_y()
                for i, (who, name, role) in enumerate(((values["provider"], b.get("signatory_name"), b.get("signatory_title")),
                                                       (values["client"], values["client_signatory"], client_title))):
                    x = pdf.l_margin + i * (pdf.epw / 2 + 4)
                    pdf.set_xy(x, y)
                    pdf.set_font("helvetica", "B", 9.5)
                    pdf.cell(pdf.epw / 2 - 8, 5, latin(f"For {who or '[missing: our business name]'}"), new_x=XPos.LEFT, new_y=YPos.NEXT)
                    pdf.ln(14)
                    pdf.set_x(x)
                    pdf.line(x, pdf.get_y(), x + pdf.epw / 2 - 12, pdf.get_y())
                    pdf.set_font("helvetica", "", 9)
                    pdf.cell(pdf.epw / 2 - 8, 5, latin(f"Name: {name or ''}"), new_x=XPos.LEFT, new_y=YPos.NEXT)
                    pdf.cell(pdf.epw / 2 - 8, 5, latin(f"Title: {role or ''}"), new_x=XPos.LEFT, new_y=YPos.NEXT)
                    pdf.cell(pdf.epw / 2 - 8, 5, "Date:", new_x=XPos.LEFT, new_y=YPos.NEXT)
            else:
                _text(pdf, line, 10, h=5.2)
        if not b.get("signatory_name"):
            missing.append("who signs for us")
        folder = home() / "documents" / slug(client)
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / file_name("agreement", num, client_company or client, start)
        pdf.output(str(path))
        data = {"client": client, "client_company": client_company, "client_address": client_address, "client_signatory": client_signatory,
                "client_title": client_title, "services": svc, "fee": fee, "start_date": start.isoformat(), "term_months": term_months,
                "payment_terms": payment_terms, "notice_days": notice_days, "extra_terms": extra_terms}
        did = db.add(c, kind="agreement", number=num, client=client, date=start.isoformat(), amount=None, currency=b.get("currency"),
                     path=str(path), data=json.dumps(data), missing=json.dumps(sorted(set(missing))), created=dt.datetime.now().timestamp())
    return db.get(did)
