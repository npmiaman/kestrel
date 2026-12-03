"""Pigeon's invoice and agreement: PDFs in Pigeon's own formats, named well, numbered in order, recorded, previewable, and honest
about what's missing.

Run:  uv run pytest tests/test_documents.py
"""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import kestrel.client as lc
from kestrel import documents as d
from tests.test_clients import app  # noqa: F401  (a signed-in Kestrel app, as a fixture)

US = {"phone": "+91 70000 00000", "email": "hello@example.com", "address": "Sample Road, Mumbai 400077", "bank_account_name": "SAMPLE NAME",
      "bank_name": "Sample Bank", "bank_account_number": "000123456789", "bank_ifsc": "SMPL0000001", "bank_swift": "SMPLINBB"}
AGREEMENT = dict(start_date="2026-12-15", n_weeks=6, n_dms=120, n_comments=200, n_posts=8, fee="40000", client_company="Indic Roots")


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(lc, "HOME", tmp_path)
    monkeypatch.setattr(lc, "CONFIG", tmp_path / "config.json")
    return tmp_path


def text_of(path) -> str:
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(str(path))
    try:
        return "\n".join(doc[i].get_textpage().get_text_range() for i in range(len(doc)))
    finally:
        doc.close()


def test_money_formats():
    assert d.amount(3000) == "INR 3000.00"  # the invoice's way
    assert d.money(4000000) == "INR 40,00,000" and d.money(40000.5) == "INR 40,000.50" and d.money(1234567, "USD") == "USD 1,234,567"


def test_the_invoice_reads_like_pigeons_own(home):
    d.set_billing(US)
    a = d.make_invoice("Titru", [{"description": "Pigeon 6 Week Pilot", "quantity": 1, "rate": 3000}], client_company="TITRU PRODUCTS PRIVATE LIMITED",
                       client_phone="+91 99192 44112", client_address="Civil Lines, Prayagraj", date="2026-11-30", due_date="2026-12-01")
    p = Path(a["path"])
    assert p.name == "Invoice_36916_TITRU-PRODUCTS-PRIVATE-LIMITED_2026-11-30.pdf" and p.read_bytes()[:5] == b"%PDF-"
    t = text_of(p)
    for want in ("Pigeon", "Invoice", "Invoice No: 36916", "Date: Nov 30, 2026", "Billed to:", "TITRU PRODUCTS PRIVATE LIMITED",
                 "Phone: +91 99192 44112", "Description", "Quantity", "Amount", "Pigeon 6 Week Pilot", "INR 3000.00",
                 "Due Date: December 01, 2026", "Sub-Total", "Processing Fee", "00.00", "Total", "Contact", "Payment Info",
                 "Beneficiary: SAMPLE NAME", "IFSC: SMPL0000001", "SWIFT/BIC: SMPLINBB"):
        assert want in t, want
    assert "GST" not in t and "Tax" not in t and a["missing"] == [] and a["amount"] == 3000  # Pigeon charges no GST, ever
    b = d.make_invoice("Acme", [{"description": "Setup", "quantity": 2, "rate": 500}], processing_fee=50, date="2026-12-05")
    assert b["number"] == "36917" and b["amount"] == 1000 + 50 and "GST" not in text_of(b["path"])
    with pytest.raises(TypeError):  # there is no tax option to pass
        d.make_invoice("Acme", [{"description": "x", "rate": 1}], tax_rate=18)
    assert b["data"]["due"] == "2026-12-12"  # 7 days by default
    with pytest.raises(ValueError, match="already a document numbered 36917"):
        d.make_invoice("Acme", [{"description": "x", "rate": 1}], number="36917")
    with pytest.raises(ValueError, match="at least one line"):
        d.make_invoice("Acme", [])


def test_an_invoice_says_what_it_is_missing(home):
    a = d.make_invoice("Ishit", [{"description": "Pilot", "rate": 100}])
    assert {"our contact phone", "our bank", "our account number", "the client's company or address"} <= set(a["missing"])


def test_the_agreement_is_filled_in_never_a_form(home):
    g = d.make_agreement("Ishit", **AGREEMENT)
    p = Path(g["path"])
    assert p.name == "Pigeon x Indic Roots Agreement.pdf"  # simple, like the original's own name
    assert Path(d.make_agreement("Ishit", **AGREEMENT)["path"]).name == "Pigeon x Indic Roots Agreement (2).pdf"
    t = text_of(p)
    for want in ("Pigeon × Indic Roots", "starting 15 December 2026", "weeks", "120", "DMs", "200", "comments", "posts", "INR 40,000",
                 "plus applicable taxes, billed in advance", "1. What we do", "17. The legal details",
                 "valid electronic acceptance under the Information Technology Act, 2000", "Reddit marketing services agreement 1 of"):
        assert want in t, want
    assert "[missing" not in t and "{" not in t and g["missing"] == []
    pages = d.preview(g["path"])
    from PIL import Image
    assert len(pages) >= 4 and Image.open(pages[0]).size[0] > 1700  # rendered at 3x, sharp when zoomed in
    assert d.preview(g["path"]) == pages  # made once, then reused


def test_the_agreement_refuses_until_every_field_is_there(home):
    with pytest.raises(ValueError, match="needs: start date, number of DMs, fee"):
        d.make_agreement("Ishit", n_comments=10, n_posts=2)
    with pytest.raises(ValueError, match="4 or 6 weeks"):
        d.make_agreement("Ishit", **dict(AGREEMENT, n_weeks=5))
    with pytest.raises(ValueError, match="whole number"):
        d.make_agreement("Ishit", **dict(AGREEMENT, n_dms="lots"))
    g = d.make_agreement("Ishit", **dict(AGREEMENT, fee="₹40,000 for the 6 weeks"))
    assert g["data"]["fee"] == "INR 40,000 for the 6 weeks"  # the font has no rupee sign


def test_status_follows_the_document_kind(home):
    a = d.make_invoice("Ishit", [{"description": "Pilot", "rate": 100}])
    r = d.records()
    assert r.set_status(a["id"], "paid")["status"] == "paid"
    with pytest.raises(ValueError, match="draft, sent, paid, cancelled"):
        r.set_status(a["id"], "signed")


def test_billing_rejects_unknown_fields(home):
    with pytest.raises(ValueError, match="unknown billing field"):
        d.set_billing({"favourite_colour": "blue"})
    for gone in ("gstin", "tax_rate", "tax_label"):  # no tax settings at all
        with pytest.raises(ValueError, match="unknown billing field"):
            d.set_billing({gone: "x"})
    assert d.set_billing({"upi": "x@upi"})["upi"] == "x@upi" and d.billing()["name"] == "Pigeon"


def test_the_app_makes_lists_and_previews_documents(app):
    from kestrel.desktop import api_key
    h = {"X-API-Key": api_key()}
    app.post("/api/clients", json={"name": "Ishit"})
    assert "bank_account_number" in app.get("/v1/billing", headers=h).json()["missing"]
    assert app.put("/v1/billing", json=US, headers=h).json()["missing"] == ["upi"]
    r = app.post("/v1/documents/invoice", json={"client": "ishit", "items": [{"description": "Pilot", "rate": 40000}], "client_company": "Ishit Co"}, headers=h)
    assert r.status_code == 200, r.text
    doc = r.json()
    assert doc["file_name"].startswith("Invoice_36916_") and doc["preview"] and Path(doc["preview"][0]).exists()
    assert doc["client"] == "Ishit" and doc["client_id"]  # tied to the client, under its own spelling
    assert app.post("/v1/documents/invoice", json={"client": "Ishit", "items": []}, headers=h).status_code == 400
    assert app.post("/v1/documents/agreement", json={"client": "Ishit", **AGREEMENT}, headers=h).status_code == 200
    assert app.post("/v1/documents/agreement", json={"client": "Ishit"}, headers=h).status_code == 400
    assert [x["kind"] for x in app.get("/v1/documents", headers=h).json()] == ["agreement", "invoice"]
    assert app.patch(f"/v1/documents/{doc['id']}", json={"status": "sent"}, headers=h).json()["status"] == "sent"
    assert app.get("/v1/documents/999", headers=h).status_code == 404


def test_every_document_belongs_to_a_client_and_old_ones_link_up_when_the_client_is_added(app):
    from kestrel.desktop import api_key
    h = {"X-API-Key": api_key()}
    r = app.post("/v1/documents/invoice", json={"client": "Chitra", "items": [{"description": "Pilot", "rate": 3000}]}, headers=h)
    assert r.status_code == 400 and "isn't one of your clients yet" in r.json()["detail"]
    assert app.post("/v1/documents/agreement", json={"client": "Chitra", **AGREEMENT}, headers=h).status_code == 400
    old = d.make_invoice("Chitra", [{"description": "Pilot", "rate": 3000}])  # made before documents needed a client
    assert app.get("/v1/documents", headers=h).json()[0]["client_id"] is None
    cid = app.post("/api/clients", json={"name": "Chitra"}).json()["id"]
    assert app.get("/v1/documents", headers=h).json()[0]["client_id"] == cid  # linked by name once she's a client
    assert [x["number"] for x in app.get(f"/v1/documents?client_id={cid}", headers=h).json()] == [old["number"]]
    app.patch(f"/api/clients/{cid}", json={"name": "Chitra S"})  # renamed: still hers, by id
    assert [x["number"] for x in app.get(f"/v1/documents?client_id={cid}", headers=h).json()] == [old["number"]]
    by_id = app.post("/v1/documents/invoice", json={"client_id": cid, "items": [{"description": "x", "rate": 1}]}, headers=h).json()
    assert by_id["client"] == "Chitra S" and by_id["client_id"] == cid


def test_an_invoice_can_be_in_another_currency_and_a_draft_remade_under_its_number(home):
    d.set_billing(US)
    a = d.make_invoice("Ishit", [{"description": "Pigeon 6 Week Pilot", "rate": 40000}], client_company="Indic Roots")
    first = Path(a["path"])
    b = d.make_invoice("Ishit", [{"description": "Pigeon 6 Week Pilot", "rate": 100}], client_company="Indic Roots", currency="usd",
                       number=a["number"], replace=True)
    assert b["number"] == a["number"] and b["currency"] == "USD" and b["amount"] == 100
    assert "USD 100.00" in text_of(b["path"]) and "INR" not in text_of(b["path"])
    assert [x["number"] for x in d.records().list("Ishit")] == [a["number"]]  # one record, not two
    assert Path(b["path"]).exists() and (first == Path(b["path"]) or not first.exists())
    d.records().set_status(b["id"], "sent")
    with pytest.raises(ValueError, match="only a draft invoice can be remade"):  # once it's sent, it stays as sent
        d.make_invoice("Ishit", [{"description": "x", "rate": 1}], number=a["number"], replace=True)
    with pytest.raises(ValueError, match="3-letter code"):
        d.make_invoice("Ishit", [{"description": "x", "rate": 1}], currency="dollars")


def test_a_draft_agreement_is_remade_under_its_number_with_a_new_fee(home):
    g = d.make_agreement("Ishit", **AGREEMENT)
    h = d.make_agreement("Ishit", **dict(AGREEMENT, fee="USD 100"), number=g["number"], replace=True)
    assert h["number"] == g["number"] and h["data"]["fee"] == "USD 100" and "USD 100" in text_of(h["path"])
    assert h["currency"] == "USD" and g["currency"] == "INR"  # the record follows the fee
    assert [x["number"] for x in d.records().list("Ishit")] == [g["number"]]
    assert Path(h["path"]).name == "Pigeon x Indic Roots Agreement.pdf"  # a remade draft keeps the simple name
    with pytest.raises(ValueError, match="already a document numbered"):
        d.make_agreement("Ishit", **AGREEMENT, number=g["number"])  # without replace, a number is never reused


def test_deleting_a_document_hides_it_keeps_the_pdf_in_trash_and_never_reuses_its_number(home):
    d.set_billing(US)
    a = d.make_invoice("Chitra", [{"description": "Pilot", "rate": 3000}], client_company="Chitra Co")
    pdf = Path(a["path"])
    assert d.preview(a["path"])
    out = d.records().delete(a["id"])
    assert not pdf.exists() and Path(out["trash"]).exists() and Path(out["trash"]).parent.name == ".trash"
    assert not list(pdf.parent.joinpath(".previews").glob(f"{pdf.stem}-p*.png"))
    assert d.records().get(a["id"]) is None and d.records().list("Chitra") == []
    assert d.make_invoice("Chitra", [{"description": "Pilot", "rate": 3000}])["number"] == str(int(a["number"]) + 1)  # never reused
    with pytest.raises(ValueError, match="no document"):
        d.records().delete(a["id"])


def test_the_app_deletes_a_document(app):
    from kestrel.desktop import api_key
    h = {"X-API-Key": api_key()}
    app.post("/api/clients", json={"name": "Chitra"})
    doc = app.post("/v1/documents/invoice", json={"client": "Chitra", "items": [{"description": "Pilot", "rate": 3000}]}, headers=h).json()
    r = app.delete(f"/v1/documents/{doc['id']}", headers=h)
    assert r.status_code == 200 and r.json()["number"] == doc["number"]
    assert app.get(f"/v1/documents/{doc['id']}", headers=h).status_code == 404 and app.get("/v1/documents", headers=h).json() == []
    assert app.delete(f"/v1/documents/{doc['id']}", headers=h).status_code == 404


def test_the_trash_restores_or_deletes_for_good(home):
    d.set_billing(US)
    r = d.records()
    a = d.make_invoice("Chitra", [{"description": "Pilot", "rate": 3000}], client_company="Chitra Co")
    b = d.make_agreement("Chitra", **dict(AGREEMENT, client_company="Chitra Co"))
    d.records().set_status(a["id"], "sent")
    r.delete(a["id"])
    r.delete(b["id"])
    assert [x["number"] for x in r.trash()] == [b["number"], a["number"]]
    back = r.restore(a["id"])  # back to its folder, with the status it had
    assert back["status"] == "sent" and Path(back["path"]).exists() and Path(back["path"]).parent.name == "Chitra"
    assert [x["number"] for x in r.trash()] == [b["number"]]
    gone = Path(r.trash()[0]["path"])
    r.erase(b["id"])
    assert not gone.exists() and r.trash() == []
    with pytest.raises(ValueError, match="isn't in the trash"):
        r.restore(b["id"])
    c = d.make_invoice("Chitra", [{"description": "x", "rate": 1}])
    out = r.delete(c["id"], forever=True)  # straight past the trash
    assert out["trash"] is None and not Path(c["path"]).exists() and r.trash() == []
    assert d.make_invoice("Chitra", [{"description": "x", "rate": 1}])["number"] == str(int(c["number"]) + 1)  # still never reused


def test_the_app_lists_restores_erases_and_empties_the_trash(app):
    from kestrel.desktop import api_key
    h = {"X-API-Key": api_key()}
    app.post("/api/clients", json={"name": "Chitra"})
    mk = lambda: app.post("/v1/documents/invoice", json={"client": "Chitra", "items": [{"description": "Pilot", "rate": 3000}]}, headers=h).json()
    x, y, z = mk(), mk(), mk()
    for doc in (x, y, z):
        assert app.delete(f"/v1/documents/{doc['id']}", headers=h).status_code == 200
    assert [t["number"] for t in app.get("/v1/documents/trash", headers=h).json()] == [z["number"], y["number"], x["number"]]
    assert app.post(f"/v1/documents/{x['id']}/restore", headers=h).json()["status"] == "draft"
    assert app.delete(f"/v1/documents/{y['id']}/file", headers=h).status_code == 200
    assert app.delete("/v1/documents/trash", headers=h).json() == {"erased": 1, "numbers": [z["number"]]}
    assert app.get("/v1/documents/trash", headers=h).json() == [] and [d_["number"] for d_ in app.get("/v1/documents", headers=h).json()] == [x["number"]]
    w = mk()
    assert app.delete(f"/v1/documents/{w['id']}?forever=1", headers=h).json()["trash"] is None


def test_a_document_moves_to_another_client_with_its_file(home):
    d.set_billing(US)
    a = d.make_invoice("Chitra", [{"description": "Pilot", "rate": 3000}], client_id=3)
    moved = d.records().reassign(a["id"], "Titru", 2)
    assert moved["client"] == "Titru" and moved["client_id"] == 2 and Path(moved["path"]).parent.name == "Titru"
    assert Path(moved["path"]).exists() and not Path(a["path"]).exists()
    assert [x["number"] for x in d.records().list(client_id=2)] == [a["number"]] and d.records().list(client_id=3) == []


def test_a_document_can_be_renamed_and_its_pdf_follows(home):
    inv = d.make_invoice("Titru", [{"description": "Pilot", "rate": 3000}], client_id=2)
    old = Path(inv["path"])
    r = d.records().rename(inv["id"], "  Titru pilot invoice.pdf ")
    assert Path(r["path"]).name == "Titru pilot invoice.pdf" and Path(r["path"]).parent == old.parent
    assert Path(r["path"]).exists() and not old.exists() and r["data"]["name"] == "Titru pilot invoice"
    assert r["number"] == inv["number"]  # the number inside it doesn't change
    other = d.make_invoice("Titru", [{"description": "Second", "rate": 1}], client_id=2)
    assert Path(d.records().rename(other["id"], "Titru pilot invoice")["path"]).name == "Titru pilot invoice (2).pdf"
    assert Path(d.records().rename(other["id"], "a/b:c")["path"]).name == "a b c.pdf"  # no folders sneak in
    with pytest.raises(ValueError, match="needs a name"):
        d.records().rename(inv["id"], " .pdf ")
    d.records().delete(inv["id"])
    with pytest.raises(ValueError, match="restore it"):
        d.records().rename(inv["id"], "x")


def test_the_app_renames_a_document(app):
    from kestrel.desktop import api_key
    h = {"X-API-Key": api_key()}
    app.post("/api/clients", json={"name": "Titru"})
    app.put("/v1/billing", json=US, headers=h)
    doc = app.post("/v1/documents/invoice", json={"client": "Titru", "items": [{"description": "Pilot", "rate": 3000}]}, headers=h).json()
    r = app.patch(f"/v1/documents/{doc['id']}", json={"name": "Titru December"}, headers=h)
    assert r.status_code == 200 and r.json()["file_name"] == "Titru December.pdf" and r.json()["status"] == "draft"
    row = app.get("/v1/documents", headers=h).json()[0]
    assert row["name"] == "Titru December" and row["file_name"] == "Titru December.pdf"
    assert app.patch(f"/v1/documents/{doc['id']}", json={"name": "  "}, headers=h).status_code == 400
