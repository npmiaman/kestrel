"""Invoices and agreements: PDFs with professional names, numbered in order, recorded, previewable, and honest about what's missing.

Run:  uv run pytest tests/test_documents.py
"""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import kestrel.client as lc
from kestrel import documents as d

US = {"name": "Sample Agency", "address": "12 Sample Road, Bengaluru", "gstin": "29ABCDE1234F1Z5", "upi": "sample@upi",
      "signatory_name": "A. Founder", "signatory_title": "Founder", "jurisdiction": "Bengaluru", "invoice_prefix": "PGN"}


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(lc, "HOME", tmp_path)
    monkeypatch.setattr(lc, "CONFIG", tmp_path / "config.json")
    return tmp_path


def test_money_reads_the_indian_way():
    assert d.money(5605000.5) == "INR 56,05,000.50" and d.money(999) == "INR 999.00" and d.money(1234567, "USD") == "USD 1,234,567.00"


def test_an_invoice_is_a_named_numbered_pdf_with_the_right_totals(home):
    d.set_billing(US)
    a = d.make_invoice("Ishit", [{"description": "Reddit pilot – December", "rate": 40000}, {"description": "Setup", "quantity": 2, "rate": 3750}],
                       client_company="Indic Roots Pvt Ltd", date="2026-12-02")
    p = Path(a["path"])
    assert p.name == "Invoice_PGN-2026-001_Indic-Roots-Pvt-Ltd_2026-12-02.pdf" and p.read_bytes()[:5] == b"%PDF-"
    assert p.parent == home / "documents" / "Ishit"
    assert a["data"]["subtotal"] == 47500 and a["data"]["tax"] == 8550 and a["amount"] == 56050 and a["missing"] == []
    assert a["data"]["due"] == "2026-12-09"  # 7 days by default
    b = d.make_invoice("Acme", [{"description": "Setup", "rate": 1000}], date="2026-12-05", tax_rate=0)
    assert b["number"] == "PGN-2026-002" and b["amount"] == 1000
    assert d.make_invoice("Acme", [{"description": "x", "rate": 1}], date="2027-01-03")["number"] == "PGN-2027-001"  # new year, new run
    with pytest.raises(ValueError, match="already a document numbered PGN-2026-002"):
        d.make_invoice("Acme", [{"description": "x", "rate": 1}], number="PGN-2026-002")
    with pytest.raises(ValueError, match="at least one line"):
        d.make_invoice("Acme", [])


def test_what_we_dont_know_is_printed_as_missing_and_reported(home):
    a = d.make_invoice("Ishit", [{"description": "Pilot", "rate": 100}])
    assert set(a["missing"]) == {"our business name", "our address", "our GSTIN", "our bank account or UPI"}
    g = d.make_agreement("Ishit", ["Comments"], "INR 40,000 per month")
    assert {"provider", "jurisdiction", "term", "who signs for us"} <= set(g["missing"])


def test_an_agreement_fills_the_template_and_signs_off(home):
    d.set_billing(US)
    g = d.make_agreement("Ishit", ["Reddit research", "Comments approved by the client"], "INR 40,000 per month",
                         client_company="Indic Roots Pvt Ltd", client_address="Mumbai", start_date="2026-12-15", term_months=3)
    assert Path(g["path"]).name == "Agreement_AGR-2026-001_Indic-Roots-Pvt-Ltd_2026-12-15.pdf" and g["missing"] == []
    pages = d.preview(g["path"])
    assert len(pages) >= 1 and all(p.suffix == ".png" and p.stat().st_size > 1000 for p in pages)
    from PIL import Image
    assert Image.open(pages[0]).size[0] > 1700  # rendered at 3x, so it stays sharp when zoomed in
    assert d.preview(g["path"]) == pages  # made once, then reused


def test_status_follows_the_document_kind(home):
    a = d.make_invoice("Ishit", [{"description": "Pilot", "rate": 100}])
    r = d.records()
    assert r.set_status(a["id"], "paid")["status"] == "paid"
    with pytest.raises(ValueError, match="draft, sent, paid, cancelled"):
        r.set_status(a["id"], "signed")


def test_billing_rejects_unknown_fields(home):
    with pytest.raises(ValueError, match="unknown billing field"):
        d.set_billing({"favourite_colour": "blue"})
    assert d.set_billing({"gstin": "X"})["gstin"] == "X" and d.billing()["tax_rate"] == 18


def test_the_app_makes_lists_and_previews_documents(home):
    from kestrel.desktop import api_key, make_app
    app = TestClient(make_app(), base_url="http://127.0.0.1")
    h = {"X-API-Key": api_key()}
    b = app.get("/v1/billing", headers=h).json()
    assert "gstin" in b["missing"] and b["details"]["currency"] == "INR"
    assert app.put("/v1/billing", json=US, headers=h).json()["missing"] == ["legal_name", "email", "phone", "pan", "website",
        "bank_account_name", "bank_account_number", "bank_ifsc", "bank_name"]
    r = app.post("/v1/documents/invoice", json={"client": "Ishit", "items": [{"description": "Pilot", "rate": 40000}]}, headers=h)
    assert r.status_code == 200, r.text
    doc = r.json()
    assert doc["file_name"].startswith("Invoice_PGN-") and doc["preview"] and Path(doc["preview"][0]).exists()
    assert app.post("/v1/documents/invoice", json={"client": "Ishit", "items": []}, headers=h).status_code == 400
    assert app.post("/v1/documents/agreement", json={"client": "Ishit", "services": ["x"], "fee": "INR 1"}, headers=h).status_code == 200
    assert [x["kind"] for x in app.get("/v1/documents", headers=h).json()] == ["agreement", "invoice"]
    assert app.patch(f"/v1/documents/{doc['id']}", json={"status": "sent"}, headers=h).json()["status"] == "sent"
    assert app.get("/v1/documents/999", headers=h).status_code == 404
