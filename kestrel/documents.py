"""Invoices and agreements for Pigeon's clients, as PDFs in Pigeon's own formats.

Ask in Kestrel's chat ("make Ishit an invoice for the 6 week pilot, 3000") and Claude collects the details and calls
invoice_create / agreement_create, which land here. The PDF is saved under ~/.kestrel-app/documents/<client>/ and recorded in
~/.kestrel-app/documents.db. Later the same calls can run on their own (a to-do, or a trigger when a client says yes).

- The invoice is Pigeon's invoice, laid out like Aman's (Nov 30, 2026, no. 36915): the pixel pigeon and "Pigeon", Invoice No and
  Date, Billed to, Description / Quantity / Amount, Due Date, Sub-Total / Processing Fee / Total, Contact and Payment Info.
  Numbers are plain and run in order. Our side (contact, bank) is ~/.kestrel-app/billing.json (billing_details).
- The agreement is Pigeon's Reddit marketing services agreement (templates/agreement.md, word for word), set in Instrument
  Sans like the original. Page 1 is filled in from its 7 fields (client_name, start_date, n_weeks 4 or 6, n_dms, n_comments,
  n_posts, fee) so it reads as a finished document, never a form: all 7 are needed before it's made.
"""
from __future__ import annotations

import datetime as dt
import contextlib
import json
import re
import sqlite3
import threading
from pathlib import Path

TEMPLATES = Path(__file__).with_name("templates")
FONTS = TEMPLATES / "fonts"
LOGO = TEMPLATES / "pigeon.png"
BILLING_FIELDS = {  # our side, filled in once; every document reads these
    "name": "Business name", "phone": "Contact phone", "email": "Contact email", "address": "Contact address",
    "bank_account_name": "Beneficiary (account holder)", "bank_name": "Bank", "bank_account_number": "Account number",
    "bank_ifsc": "IFSC", "bank_swift": "SWIFT/BIC", "upi": "UPI ID", "currency": "Currency",
    "payment_terms_days": "Invoice due after (days)", "invoice_start": "First invoice number, when there are none yet",
}
DEFAULTS = {"name": "Pigeon", "currency": "INR", "payment_terms_days": 7, "invoice_start": 36916}
# Pigeon doesn't charge GST or any other tax: invoices are the amount and nothing else (Aman, 2 Dec 2026). No tax lines, no GSTINs.
WEEKS = (4, 6)  # the agreement's weeks box offers these two


# ---- where things live ------------------------------------------------------------------------------------------------
def home() -> Path:
    from .client import HOME
    return Path(HOME)


def billing() -> dict:
    """Our side, from the documents database (table billing)."""
    with records().con() as c:
        saved = {r["key"]: json.loads(r["value"]) for r in c.execute("SELECT key, value FROM billing")}
    return {**DEFAULTS, **{k: v for k, v in saved.items() if k in BILLING_FIELDS and v not in (None, "")}}


def set_billing(updates: dict) -> dict:
    bad = sorted(set(updates) - set(BILLING_FIELDS))
    if bad:
        raise ValueError(f"unknown billing field(s): {', '.join(bad)}. Fields: {', '.join(BILLING_FIELDS)}")
    with records().con() as c:
        c.executemany("INSERT INTO billing(key, value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                      [(k, json.dumps(v)) for k, v in updates.items()])
    return billing()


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
            c.execute("PRAGMA journal_mode=WAL")
            c.execute(self.SCHEMA)
            c.execute("CREATE TABLE IF NOT EXISTS billing(key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            cols = {r[1] for r in c.execute("PRAGMA table_info(documents)")}
            if "pdf" not in cols:
                c.execute("ALTER TABLE documents ADD COLUMN pdf BLOB")  # the PDF itself, so the database holds everything
            if "client_id" not in cols:
                c.execute("ALTER TABLE documents ADD COLUMN client_id INTEGER")  # the Kestrel client it belongs to
            self._take_in(c)

    def _take_in(self, c) -> None:
        """Older Kestrels kept the PDFs only as files and billing in billing.json: copy both into the database (once)."""
        for r in c.execute("SELECT id, path FROM documents WHERE pdf IS NULL AND status<>'deleted'").fetchall() + \
                c.execute("SELECT id, path FROM documents WHERE pdf IS NULL AND status='deleted' AND data NOT LIKE '%\"_erased\": true%'").fetchall():
            f = Path(r["path"])
            if f.exists():
                c.execute("UPDATE documents SET pdf=? WHERE id=?", (f.read_bytes(), r["id"]))
        old = self.path.parent / "billing.json"
        if old.exists():
            try:
                saved = json.loads(old.read_text())
            except ValueError:
                saved = {}
            for k, v in saved.items():
                if k in BILLING_FIELDS:
                    c.execute("INSERT INTO billing(key, value) VALUES(?,?) ON CONFLICT(key) DO NOTHING", (k, json.dumps(v)))
            old.replace(old.with_name("billing.json.moved-into-documents-db"))

    def ensure_file(self, did: int) -> None:
        """If a document's PDF file is gone but the database has it, put the file back."""
        with self.con() as c:
            r = c.execute("SELECT path, pdf FROM documents WHERE id=?", (did,)).fetchone()
        if r and r["pdf"] and not Path(r["path"]).exists():
            Path(r["path"]).parent.mkdir(parents=True, exist_ok=True)
            Path(r["path"]).write_bytes(r["pdf"])

    @contextlib.contextmanager
    def con(self):
        """A connection for one piece of work: committed (or rolled back) and always closed after."""
        c = sqlite3.connect(self.path, timeout=10)
        c.row_factory = sqlite3.Row
        try:
            with c:
                yield c
        finally:
            c.close()

    def next_number(self, c, kind: str, prefix: str, year: int) -> str:
        stem = f"{prefix}-{year}-"
        rows = c.execute("SELECT number FROM documents WHERE kind=? AND number LIKE ?", (kind, stem + "%")).fetchall()
        seq = max([int(m.group(1)) for r in rows if (m := re.search(r"-(\d+)$", r["number"]))] + [0]) + 1
        return f"{stem}{seq:03d}"

    def next_invoice(self, c, start: int) -> str:
        """Invoice numbers are plain and run in order (36915, 36916...), from the highest so far or `start`."""
        nums = [int(r["number"]) for r in c.execute("SELECT number FROM documents WHERE kind='invoice'") if str(r["number"]).isdigit()]
        return str(max(nums) + 1 if nums else int(start))

    def add(self, c, **row) -> int:
        cols = ",".join(row)
        return c.execute(f"INSERT INTO documents({cols}) VALUES({','.join('?' * len(row))})", tuple(row.values())).lastrowid

    def out(self, r) -> dict:
        d = dict(r)
        d.pop("pdf", None)  # the bytes stay in the database; callers get the path
        d["data"] = json.loads(d["data"])
        d["missing"] = json.loads(d["missing"])
        return d

    def link(self, clients: list[dict]) -> int:
        """Documents made before they belonged to a client (or for a name that later became one) get linked to the client whose
        name they carry. Returns how many were linked."""
        by_name = {str(c["name"]).strip().lower(): c["id"] for c in clients}
        n = 0
        with self.con() as c:
            for r in c.execute("SELECT id, client FROM documents WHERE client_id IS NULL").fetchall():
                cid = by_name.get(str(r["client"]).strip().lower())
                if cid:
                    c.execute("UPDATE documents SET client_id=? WHERE id=?", (cid, r["id"]))
                    n += 1
        return n

    def reassign(self, did: int, client: str, client_id: int) -> dict:
        """Move a document to another client (e.g. two client records that were the same client): its record, and its PDF into
        that client's folder. Works for trashed ones too."""
        with self.con() as c:
            r = c.execute("SELECT * FROM documents WHERE id=?", (did,)).fetchone()
            if not r:
                raise ValueError(f"no document {did}")
            src = Path(r["path"])
            dest = src
            if src.parent.name != ".trash":
                folder = home() / "documents" / slug(client)
                folder.mkdir(parents=True, exist_ok=True)
                dest, n = folder / src.name, 2
                while dest.exists() and dest != src:
                    dest = folder / f"{src.stem} ({n}){src.suffix}"
                    n += 1
                if src.exists() and dest != src:
                    src.replace(dest)
                for f in src.parent.joinpath(".previews").glob(f"{src.stem}-p*.png"):
                    f.unlink(missing_ok=True)
            data = json.loads(r["data"])
            data["client"] = client
            c.execute("UPDATE documents SET client=?, client_id=?, path=?, data=? WHERE id=?",
                      (client, int(client_id), str(dest), json.dumps(data), did))
        return self.get(did) or {"id": did, "client": client}

    def rename(self, did: int, name: str) -> dict:
        """Give a document a new name: its PDF file is renamed (same folder, ".pdf" kept, " (2)" if taken) and the name is what the
        panel shows. What's printed inside the PDF (the invoice number) doesn't change. A trashed one is restored first."""
        name = re.sub(r"[/\\:\x00-\x1f]+", " ", str(name or "")).strip()
        name = re.sub(r"\.pdf$", "", name, flags=re.I).strip().strip(".")[:120].strip()
        if not name:
            raise ValueError("a document needs a name")
        with self.con() as c:
            r = c.execute("SELECT * FROM documents WHERE id=?", (did,)).fetchone()
            if not r or r["status"] == "deleted":
                raise ValueError(f"no document {did}" if not r else "restore it from the trash before renaming it")
            src = Path(r["path"])
            dest, n = src.with_name(f"{name}.pdf"), 2
            while dest.exists() and dest != src:
                dest = src.with_name(f"{name} ({n}).pdf")
                n += 1
            if dest != src:
                if src.exists():
                    src.replace(dest)
                for f in src.parent.joinpath(".previews").glob(f"{src.stem}-p*.png"):
                    f.unlink(missing_ok=True)
            data = dict(json.loads(r["data"]), name=dest.stem)
            c.execute("UPDATE documents SET path=?, data=? WHERE id=?", (str(dest), json.dumps(data), did))
        return self.get(did)

    def list(self, client: str = "", kind: str = "", client_id: int | None = None) -> list[dict]:
        q, args = "SELECT * FROM documents WHERE status<>'deleted'", []
        if client_id is not None:
            q += " AND client_id=?"; args.append(int(client_id))
        if client:
            q += " AND lower(client)=lower(?)"; args.append(client)
        if kind:
            q += " AND kind=?"; args.append(kind)
        with self.con() as c:
            return [self.out(r) for r in c.execute(q + " ORDER BY id DESC", args)]

    def get(self, did: int) -> dict | None:
        with self.con() as c:
            r = c.execute("SELECT * FROM documents WHERE id=? AND status<>'deleted'", (did,)).fetchone()
            return self.out(r) if r else None

    def delete(self, did: int, forever: bool = False) -> dict:
        """Take a document off the books. Its PDF moves to documents/.trash/ (restore() brings it back), or with forever=True is
        erased. Its previews go. The record stays, marked deleted and hidden everywhere, so its number is never handed out again."""
        d = self.get(did)
        if not d:
            raise ValueError(f"no document {did}")
        src = Path(d["path"])
        for f in src.parent.joinpath(".previews").glob(f"{src.stem}-p*.png"):
            f.unlink(missing_ok=True)
        data = dict(d["data"], _status_before_delete=d["status"])
        if forever:
            src.unlink(missing_ok=True)
            dest, data["_erased"] = src, True
            with self.con() as c:
                c.execute("UPDATE documents SET pdf=NULL WHERE id=?", (did,))
        else:
            trash = home() / "documents" / ".trash"
            trash.mkdir(parents=True, exist_ok=True)
            dest = trash / src.name
            n = 1
            while dest.exists():
                dest = trash / f"{src.stem} ({n}){src.suffix}"
                n += 1
            if src.exists():
                src.replace(dest)
        with self.con() as c:
            c.execute("UPDATE documents SET status='deleted', path=?, data=? WHERE id=?", (str(dest), json.dumps(data), did))
        return {"id": did, "number": d["number"], "kind": d["kind"], "client": d["client"], "trash": None if forever else str(dest)}

    def trash(self) -> list[dict]:
        """Deleted documents whose PDF is still kept (in the trash folder, or in the database), newest first."""
        with self.con() as c:
            ids = [r["id"] for r in c.execute("SELECT id FROM documents WHERE status='deleted' AND pdf IS NOT NULL")]
        for i in ids:
            self.ensure_file(i)
        with self.con() as c:
            rows = [self.out(r) for r in c.execute("SELECT * FROM documents WHERE status='deleted' ORDER BY id DESC")]
        return [r for r in rows if not r["data"].get("_erased") and Path(r["path"]).exists()]

    def _trashed(self, did: int) -> dict:
        r = next((x for x in self.trash() if x["id"] == did), None)
        if not r:
            raise ValueError(f"document {did} isn't in the trash")
        return r

    def restore(self, did: int) -> dict:
        """Back from the trash into the client's folder, with the status it had."""
        r = self._trashed(did)
        src = Path(r["path"])
        folder = home() / "documents" / slug(r["client"])
        folder.mkdir(parents=True, exist_ok=True)
        name = re.sub(r" \(\d+\)(\.pdf)$", r"\1", src.name)  # the trash's " (2)" for clashes isn't part of the name
        dest, n = folder / name, 2
        while dest.exists():
            dest = folder / f"{Path(name).stem} ({n}).pdf"
            n += 1
        src.replace(dest)
        data = {k: v for k, v in r["data"].items() if k != "_status_before_delete"}
        with self.con() as c:
            c.execute("UPDATE documents SET status=?, path=?, data=? WHERE id=?",
                      (r["data"].get("_status_before_delete") or "draft", str(dest), json.dumps(data), did))
        return self.get(did)

    def erase(self, did: int) -> dict:
        """Delete a trashed document's PDF for good (the record stays hidden, so its number isn't reused)."""
        r = self._trashed(did)
        Path(r["path"]).unlink(missing_ok=True)
        with self.con() as c:
            c.execute("UPDATE documents SET data=?, pdf=NULL WHERE id=?", (json.dumps(dict(r["data"], _erased=True)), did))
        return {"id": did, "number": r["number"], "kind": r["kind"], "client": r["client"]}

    def empty_trash(self) -> dict:
        gone = [self.erase(r["id"]) for r in self.trash()]
        return {"erased": len(gone), "numbers": [g["number"] for g in gone]}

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


# ---- small helpers ----------------------------------------------------------------------------------------------------
_ASCII = {"\u2013": "-", "\u2014": "-", "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2026": "...", "\u2022": "-",
          "\u20b9": "INR ", "\u00a0": " ", "\u2212": "-"}


def latin(s) -> str:
    """The invoice uses the built-in Helvetica (Latin-1 only): map common punctuation, drop the rest."""
    s = "".join(_ASCII.get(ch, ch) for ch in str(s if s is not None else ""))
    return s.encode("latin-1", "replace").decode("latin-1")


def amount(x: float, currency: str = "INR") -> str:
    """INR 3000.00, the way the invoice writes money."""
    return f"{currency.upper()} {float(x):.2f}"


def money(x: float, currency: str = "INR") -> str:
    """INR 40,000 / INR 12,34,567.50 for text (the agreement's fee): Indian grouping, paise only when there are any."""
    neg, x = x < 0, abs(round(float(x), 2))
    whole, frac = f"{x:.2f}".split(".")
    if currency.upper() == "INR" and len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        whole = ",".join([head[max(0, i - 2):i] for i in range(len(head), 0, -2)][::-1]) + "," + tail
    else:
        whole = f"{int(whole):,}"
    return f"{'-' if neg else ''}{currency.upper()} {whole}" + (f".{frac}" if frac != "00" else "")


def day(s=None) -> dt.date:
    if not s:
        return dt.date.today()
    if isinstance(s, dt.date):
        return s
    for fmt in ("%Y-%m-%d", "%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return dt.datetime.strptime(str(s).strip(), fmt).date()
        except ValueError:
            pass
    raise ValueError(f"can't read the date {s!r}; use YYYY-MM-DD")


def slug(s: str) -> str:
    return re.sub(r"[^\w.-]+", "_", s).strip("_")[:60] or "client"


def agreement_name(folder: Path, party: str) -> str:
    """Pigeon x Indic Roots Agreement.pdf: simple, like the original's own name; " (2)" if the client already has one."""
    who = re.sub(r"\s+", " ", re.sub(r'[\\/:*?"<>|]+', " ", latin(party))).strip()[:60] or "Client"
    name, n = f"Pigeon x {who} Agreement.pdf", 2
    while (folder / name).exists():
        name, n = f"Pigeon x {who} Agreement ({n}).pdf", n + 1
    return name


def file_name(kind: str, number: str, party: str, on: dt.date) -> str:
    """Invoice_36916_Indic-Roots-Pvt-Ltd_2026-12-02.pdf: type, number, client, date; no spaces, so it attaches cleanly."""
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


def _clear_draft(c, num: str, kind: str, replace: bool) -> None:
    """A number is used once. With replace, a draft of the same kind is remade under it: its record, file and previews go."""
    old = c.execute("SELECT * FROM documents WHERE number=?", (num,)).fetchone()
    if not old:
        return
    if not (replace and old["kind"] == kind and old["status"] == "draft"):
        raise ValueError(f"there is already a document numbered {num}" + (f" (only a draft {kind} can be remade)" if replace else ""))
    c.execute("DELETE FROM documents WHERE id=?", (old["id"],))
    op = Path(old["path"])
    for f in [op, *op.parent.joinpath(".previews").glob(f"{op.stem}-p*.png")]:
        f.unlink(missing_ok=True)


def _save(db, c, kind, num, client, on, path, amount_, cur, data, missing, client_id=None) -> dict:
    did = db.add(c, kind=kind, number=num, client=client, client_id=client_id, date=on.isoformat(), amount=amount_, currency=cur, path=str(path),
                 data=json.dumps(data), missing=json.dumps(sorted(set(missing))), created=dt.datetime.now().timestamp(),
                 pdf=Path(path).read_bytes())
    return did


ARIAL = Path("/System/Library/Fonts/Supplemental")


def _invoice_font(pdf):
    """Arial (the face on Aman's invoice) embedded when this Mac has it, so every viewer shows the same thing; else the PDF's
    built-in Helvetica. Returns the font name and how to clean text for it (no font here has the rupee sign)."""
    if (ARIAL / "Arial.ttf").exists() and (ARIAL / "Arial Bold.ttf").exists():
        pdf.add_font("arial", "", str(ARIAL / "Arial.ttf"))
        pdf.add_font("arial", "B", str(ARIAL / "Arial Bold.ttf"))
        return "arial", lambda s: str(s if s is not None else "").replace("\u20b9", "INR ")
    return "helvetica", latin


# ---- the invoice: Aman's layout, in mm on A4 ---------------------------------------------------------------------------
def make_invoice(client: str, items: list[dict], client_company: str = "", client_phone: str = "", client_address: str = "",
                 client_email: str = "", date: str | None = None, due_date: str | None = None,
                 due_days: int | None = None, processing_fee: float = 0, number: str = "",
                 notes: str = "", period: str = "", currency: str = "", replace: bool = False, client_id: int | None = None) -> dict:
    """Make Pigeon's invoice PDF. items: [{description, quantity (default 1), rate}] (amount = quantity x rate). currency: this
    invoice's (e.g. "USD"), default ours. replace=True with a number remakes that invoice while it's still a draft (same
    number, the old file goes). Returns the record with `path` and `missing` (what the invoice needs and doesn't have)."""
    from fpdf import FPDF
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
    b, missing = billing(), []
    cur = (str(currency).strip() or str(b.get("currency") or "INR")).upper()
    if not re.fullmatch(r"[A-Z]{3}", cur):
        raise ValueError(f"currency is a 3-letter code like INR or USD, not {currency!r}")
    on = day(date)
    due = day(due_date) if due_date else on + dt.timedelta(days=int(b.get("payment_terms_days") if due_days is None else due_days))
    sub = round(sum(x["amount"] for x in lines), 2)
    fee = round(float(processing_fee or 0), 2)
    total = round(sub + fee, 2)  # no tax: Pigeon doesn't charge GST
    for k, label in (("phone", "our contact phone"), ("email", "our contact email"), ("address", "our address"),
                     ("bank_account_name", "the beneficiary"), ("bank_name", "our bank"), ("bank_account_number", "our account number"),
                     ("bank_ifsc", "our IFSC")):
        if not b.get(k):
            missing.append(label)
    if not (client_company or client_address):
        missing.append("the client's company or address")
    db = records()
    with db.lock, db.con() as c:
        num = str(number).strip() or db.next_invoice(c, int(b.get("invoice_start") or 1))
        _clear_draft(c, num, "invoice", replace)
        pdf = FPDF(format="A4", unit="mm")
        pdf.set_auto_page_break(False)
        pdf.set_margins(14.5, 14, 16)
        pdf.add_page()
        face, clean = _invoice_font(pdf)
        ink = lambda: pdf.set_text_color(17, 17, 17)
        ink()
        L, R, TABLE_R = 14.5, 125.1, 193.7  # left column, right column, right edge of the table and totals

        def text(x, y, s, size, bold=False, w=0, align="L"):
            pdf.set_font(face, "B" if bold else "", size)
            pdf.set_xy(x, y)
            pdf.cell(w, size * 0.42, clean(s), align=align)

        # the pixel pigeon and "Pigeon"
        if LOGO.exists():
            pdf.image(str(LOGO), x=L - 0.3, y=15.9, h=11.2)
        text(L + 16.4, 15.8, b.get("name") or "Pigeon", 33, True)
        # Invoice, number and date
        text(127.2, 15.4, "Invoice", 22, True)
        text(127.2, 29.0, f"Invoice No: {num}", 11.5)
        text(127.2, 36.2, f"Date: {on.strftime('%b %d, %Y').replace(' 0', ' ')}", 11.5)
        # Billed to
        text(110.3, 52.8, "Billed to:", 11.5, True)
        y = 61.6
        who = [client_company or client]
        if client_phone:
            who.append(f"Phone: {client_phone}")
        for line in who:
            text(110.3, y, line, 11.5)
            y += 8.6
        if client_address:
            pdf.set_font(face, "", 11.5)
            pdf.set_xy(110.3, y - 1.2)
            pdf.multi_cell(88, 6.5, clean(client_address), align="L")
        # Description / Quantity / Amount
        text(L, 119.6, "Description", 11.5, True)
        text(127.2, 119.6, "Quantity", 11.5, True)
        text(166.2, 119.6, "Amount", 11.5, True)
        pdf.set_draw_color(70, 70, 70)
        pdf.set_line_width(0.25)
        pdf.line(L, 127.8, TABLE_R, 127.8)
        y = 135.8
        for x in lines:
            pdf.set_font(face, "", 11.5)
            pdf.set_xy(L, y)
            pdf.multi_cell(105, 6.2, clean(x["description"]), align="L")
            text(127.2, y, f"{x['quantity']:g}", 11.5)
            text(150, y, amount(x["amount"], cur), 11.5, w=TABLE_R - 2 - 150, align="R")
            y = max(y + 8.5, pdf.get_y() + 2.3)
        bottom = max(188.1, y + 6)
        pdf.line(L, bottom, TABLE_R, bottom)
        # Due date and totals
        y = bottom + 7.8
        text(L, y, f"Due Date: {due.strftime('%B %d, %Y')}", 11.5)
        rows = [("Sub-Total", amount(sub, cur), False), ("Processing Fee", amount(fee, cur) if fee else "00.00", False)]
        rows.append(("Total", amount(total, cur), True))
        for k, v, bold in rows:
            text(R, y, k, 11.5, bold)
            text(150, y, v, 11.5, bold, w=TABLE_R - 150, align="R")
            y += 8.4
        # Contact and Payment Info
        y = max(y + 15, 236.5)
        text(L, y, "Contact", 19, True)
        text(R, y, "Payment Info", 19, True)
        cy = y + 12.6
        for v in (b.get("phone"), b.get("email"), b.get("address")):
            if v:
                text(L, cy, v, 9.8)
                cy += 7.1
        py = y + 9.6
        for k, v in (("Beneficiary", b.get("bank_account_name")), ("Bank", b.get("bank_name")), ("Account No.", b.get("bank_account_number")),
                     ("IFSC", b.get("bank_ifsc")), ("SWIFT/BIC", b.get("bank_swift")), ("UPI", b.get("upi"))):
            if v:
                text(R, py, f"{k}: {v}", 9.8)
                py += 5.75
        if notes:
            pdf.set_font(face, "", 8.5)
            pdf.set_text_color(110, 110, 110)
            pdf.set_xy(L, max(cy, py) + 4)
            pdf.multi_cell(TABLE_R - L, 4.2, clean(notes), align="L")
        folder = home() / "documents" / slug(client)
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / file_name("invoice", num, client_company or client, on)
        pdf.output(str(path))
        data = {"client": client, "client_company": client_company, "client_phone": client_phone, "client_address": client_address,
                "client_email": client_email, "items": lines, "date": on.isoformat(), "due": due.isoformat(),
                "subtotal": sub, "processing_fee": fee, "total": total, "notes": notes, "period": period}
        did = _save(db, c, "invoice", num, client, on, path, total, cur, data, missing, client_id)
    return db.get(did)


# ---- the agreement: Pigeon's Reddit marketing services agreement --------------------------------------------------------
INK, GREY, RULE = (17, 17, 17), (90, 90, 90), (200, 200, 200)


def _agreement_doc():
    from fpdf import FPDF

    class Doc(FPDF):
        def footer(self):
            self.set_draw_color(*INK)
            self.set_line_width(0.2)
            self.line(self.l_margin, self.h - 15, self.w - self.r_margin, self.h - 15)
            self.set_xy(self.l_margin, self.h - 13.6)
            self.set_font("inst", "", 7.5)
            self.set_text_color(*INK)
            self.cell(self.epw / 2, 4, "Pigeon  \u00b7  Reddit marketing services agreement")
            self.cell(self.epw / 2, 4, f"{self.page_no()} of {{nb}}", align="R")

    pdf = Doc(format="A4", unit="mm")
    pdf.add_font("inst", "", str(FONTS / "InstrumentSans-Regular.ttf"))
    pdf.add_font("inst", "B", str(FONTS / "InstrumentSans-SemiBold.ttf"))
    pdf.set_margins(18, 18, 18)
    pdf.set_auto_page_break(True, margin=24)
    pdf.add_page()
    pdf.set_text_color(*INK)
    return pdf


def _para(pdf, s, size=9.3, style="", color=INK, h=4.55, indent=0.0):
    from fpdf.enums import XPos, YPos
    pdf.set_font("inst", style, size)
    pdf.set_text_color(*color)
    pdf.set_x(pdf.l_margin + indent)
    pdf.multi_cell(pdf.epw - indent, h, s, align="L", new_x=XPos.LMARGIN, new_y=YPos.NEXT)


def _table(pdf, rows: list[list[str]], widths: list[float], header: bool, bold_first: bool):
    from fpdf.enums import MethodReturnValue
    size, lh, pad = 8.9, 4.25, 1.8
    ws = [pdf.epw * w / sum(widths) for w in widths]

    def height(row, bold):
        hs = []
        for i, cell in enumerate(row):
            pdf.set_font("inst", "B" if bold or (bold_first and i == 0) else "", size)
            hs.append(pdf.multi_cell(ws[i] - 3, lh, cell, align="L", dry_run=True, output=MethodReturnValue.HEIGHT))
        return max(hs) + 2 * pad

    def draw(row, bold, rule_w, rule_c):
        h = height(row, bold)
        if pdf.get_y() + h > pdf.page_break_trigger:
            pdf.add_page()
        y, x = pdf.get_y(), pdf.l_margin
        pdf.set_text_color(*INK)
        for i, cell in enumerate(row):
            pdf.set_font("inst", "B" if bold or (bold_first and i == 0) else "", size)
            pdf.set_xy(x, y + pad)
            pdf.multi_cell(ws[i] - 3, lh, cell, align="L")
            x += ws[i]
        pdf.set_draw_color(*rule_c)
        pdf.set_line_width(rule_w)
        pdf.line(pdf.l_margin, y + h, pdf.l_margin + pdf.epw, y + h)
        pdf.set_y(y + h)

    pdf.ln(1.5)
    if not header:  # a label / value table opens with a strong rule
        pdf.set_draw_color(*INK)
        pdf.set_line_width(0.35)
        pdf.line(pdf.l_margin, pdf.get_y(), pdf.l_margin + pdf.epw, pdf.get_y())
    body = rows[1:] if header else rows
    if header:
        draw(rows[0], True, 0.35, INK)
    for i, r in enumerate(body):
        last = i == len(body) - 1
        draw(r, False, 0.35 if last else 0.2, INK if last else RULE)
    pdf.ln(2.5)


def _render_body(pdf, md: str):
    md = re.sub(r"<!--.*?-->", "", md, flags=re.S).strip()
    lines = md.split("\n")
    i = 0
    while i < len(lines):
        line = lines[i].rstrip()
        if line.startswith("|"):
            block = []
            while i < len(lines) and lines[i].startswith("|"):
                block.append(lines[i].rstrip())
                i += 1
            first = block[0]
            kind = first[1] if len(first) > 1 and first[1] in "=-" else ""
            cells = lambda l: [c.strip() for c in l.lstrip("|=-").rstrip("|").split("|")]
            head = cells(first)
            widths = [float(m.group(1)) if (m := re.search(r"~(\d+)\s*$", c)) else 1.0 for c in head]
            head = [re.sub(r"\s*~\d+\s*$", "", c) for c in head]
            rows = [head] + [cells(l) for l in block[1:]]
            _table(pdf, rows, widths, header=kind != "=", bold_first=kind != "-")
            continue
        if line.startswith("## "):
            if pdf.get_y() > pdf.page_break_trigger - 30:  # don't leave a heading alone at the foot of a page
                pdf.add_page()
            pdf.ln(3.6)
            _para(pdf, line[3:], 13, "B", h=6.2)
            pdf.ln(0.8)
        elif line.startswith("- "):
            y = pdf.get_y()
            pdf.set_fill_color(*INK)
            pdf.circle(x=pdf.l_margin + 1.3, y=y + 2.3, radius=0.55, style="F")  # a round bullet, like the original
            pdf.set_xy(pdf.l_margin, y)
            _para(pdf, line[2:], indent=4.2)
            pdf.ln(0.7)
        elif line.startswith("> "):
            _para(pdf, line[2:], 8.2, color=GREY, h=3.9)
        elif line.strip():
            _para(pdf, line)
            pdf.ln(1.0)
        i += 1


def make_agreement(client: str, start_date: str = "", n_weeks: int | str = 4, n_dms: int | str | None = None,
                   n_comments: int | str | None = None, n_posts: int | str | None = None, fee: str | float | None = None,
                   client_company: str = "", number: str = "", replace: bool = False, client_id: int | None = None) -> dict:
    """Make Pigeon's Reddit marketing services agreement for a client, from the template's 7 fields. client_company (if given)
    is the name after "Pigeon x"; fee: "INR 40,000" or a number (in our currency). Refused while any field is missing, so
    no agreement ever goes out looking like a blank form. replace=True with a number remakes that agreement while it's still a
    draft (same number)."""
    shown = (client_company or client or "").strip()
    need = [k for k, v in (("client name", shown), ("start date", start_date), ("number of DMs", n_dms), ("number of comments", n_comments),
                           ("number of posts", n_posts), ("fee", fee)) if v in (None, "")]
    if need:
        raise ValueError(f"the agreement needs: {', '.join(need)}. Ask for them, then make it")
    try:
        weeks = int(n_weeks)
    except (TypeError, ValueError):
        raise ValueError("n_weeks is a number of weeks: 4 or 6")
    if weeks not in WEEKS:
        raise ValueError(f"the agreement runs for 4 or 6 weeks, not {weeks}")
    counts = {}
    for k, v in (("DMs", n_dms), ("comments", n_comments), ("posts", n_posts)):
        try:
            counts[k] = int(str(v).replace(",", "").strip())
        except ValueError:
            raise ValueError(f"the number of {k} must be a whole number, not {v!r}")
    b = billing()
    cur = str(b.get("currency") or "INR")
    fs = str(fee).strip()
    if re.fullmatch(r"[\d,]+(\.\d+)?", fs):  # a bare amount: in our currency, Indian grouping
        fee_text = money(float(fs.replace(",", "")), cur)
    else:  # their words ("INR 40,000 for the 6 weeks"); the font has no rupee sign, so it's written INR
        fee_text = re.sub(r"\s+", " ", fs.replace("\u20b9", "INR ").replace("Rs.", "INR "))
    m = re.match(r"([A-Za-z]{3})\b", fee_text)
    cur = m.group(1).upper() if m else cur  # the record's currency is the fee's ("USD 100"), else ours
    start = day(start_date)
    db = records()
    with db.lock, db.con() as c:
        num = number.strip() or db.next_number(c, "agreement", "AGR", start.year)
        _clear_draft(c, num, "agreement", replace)
        pdf = _agreement_doc()
        L = pdf.l_margin
        # Pigeon x <client>, and the date it starts
        pdf.set_font("inst", "B", 30)
        pdf.set_xy(L, 17)
        pdf.multi_cell(pdf.epw, 12, f"Pigeon \u00d7 {shown}", align="L")
        pdf.set_font("inst", "", 10.5)
        pdf.set_x(L)
        pdf.cell(0, 6, f"Reddit marketing services agreement  \u00b7  starting {start.strftime('%-d %B %Y')}")
        # the four boxes
        y, gap = pdf.get_y() + 10, 4.2
        bw, bh = (pdf.epw - 3 * gap) / 4, 27
        for i, (n, label, sub) in enumerate(((weeks, "weeks", "from the start date above"),
                                             (counts["DMs"], "DMs", "one-to-one messages to people in your ICP"),
                                             (counts["comments"], "comments", "in threads where your ICP is already talking"),
                                             (counts["posts"], "posts", "that get your ICP talking to us"))):
            x = L + i * (bw + gap)
            pdf.set_draw_color(*INK)
            pdf.set_line_width(0.3)
            pdf.rect(x, y, bw, bh)
            pdf.set_font("inst", "B", 19)
            pdf.set_xy(x + 3.5, y + 3.2)
            pdf.cell(bw - 7, 8, f"{n:,}")
            pdf.set_font("inst", "B", 10)
            pdf.set_xy(x + 3.5, y + 13.2)
            pdf.cell(bw - 7, 4.6, label)
            pdf.set_font("inst", "", 7.6)
            pdf.set_xy(x + 3.5, y + 17.8)
            pdf.multi_cell(bw - 7, 3.5, sub, align="L")
        # the fee
        y += bh + 6.5
        pdf.set_xy(L, y)
        pdf.set_font("inst", "B", 9)
        pdf.cell(11, 6, "Fee")
        pdf.set_font("inst", "B", 11)
        w = pdf.get_string_width(fee_text) + 5
        pdf.cell(w, 6, fee_text)
        pdf.set_font("inst", "", 8.4)
        pdf.set_text_color(*GREY)
        pdf.cell(0, 6, "plus applicable taxes, billed in advance")
        pdf.set_text_color(*INK)
        pdf.set_y(y + 13)
        _render_body(pdf, (TEMPLATES / "agreement.md").read_text())
        folder = home() / "documents" / slug(client or shown)
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / agreement_name(folder, shown)
        pdf.output(str(path))
        data = {"client": client, "client_company": client_company, "client_name": shown, "start_date": start.isoformat(), "n_weeks": weeks,
                "n_dms": counts["DMs"], "n_comments": counts["comments"], "n_posts": counts["posts"], "fee": fee_text}
        did = _save(db, c, "agreement", num, client or shown, start, path, None, cur, data, [], client_id)
    return db.get(did)
