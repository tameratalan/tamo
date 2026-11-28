"""UBL-TR invoice XML → taslak PDF / HTML önizleme.

Bu çıktı GİB aslı değildir: imza uygulanmaz, yasal belge üretmez.
Yalnızca XML içeriğinin kâğıt üzerindeki görünümünü gösterir.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree as ET
import base64
import html
import re
from typing import Any

import fitz
import qrcode


NS = {
    "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
    "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
}

DRAFT_BANNER = "TASLAK ÖNİZLEME — GİB aslı değildir"
SAMPLE_XML = """<?xml version="1.0" encoding="UTF-8"?>
<!-- TASLAK ÖRNEK — GİB e-Fatura aslı değildir. -->
<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
         xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
         xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
  <cbc:UBLVersionID>2.1</cbc:UBLVersionID>
  <cbc:CustomizationID>TR1.2</cbc:CustomizationID>
  <cbc:ProfileID>TICARIFATURA</cbc:ProfileID>
  <cbc:ID>BCE2026000052487</cbc:ID>
  <cbc:UUID>1a50dae3-a74d-42f8-800d-adeb6a0c5a59</cbc:UUID>
  <cbc:IssueDate>2026-10-16</cbc:IssueDate>
  <cbc:IssueTime>14:01:28</cbc:IssueTime>
  <cbc:InvoiceTypeCode>SATIS</cbc:InvoiceTypeCode>
  <cbc:Note>YALNIZ #BİRMİLYONDÖRTYÜZYİRMİSEKİZBİNALTIYÜZ TL#</cbc:Note>
  <cbc:DocumentCurrencyCode>TRY</cbc:DocumentCurrencyCode>
  <cbc:LineCountNumeric>2</cbc:LineCountNumeric>
  <cac:OrderReference>
    <cbc:ID>SIP20638520</cbc:ID>
    <cbc:IssueDate>2026-10-16</cbc:IssueDate>
  </cac:OrderReference>
  <cac:AccountingSupplierParty>
    <cac:Party>
      <cac:PartyIdentification>
        <cbc:ID schemeID="VKN">1601372135</cbc:ID>
      </cac:PartyIdentification>
      <cac:PartyName>
        <cbc:Name>BEAUTYCARE GROUP KOZMETİK TİCARET A.Ş</cbc:Name>
      </cac:PartyName>
      <cac:PostalAddress>
        <cbc:StreetName>MASLAK MAHALLESİ AOS 55.SOKAK NO:2</cbc:StreetName>
        <cbc:CitySubdivisionName>SARIYER</cbc:CitySubdivisionName>
        <cbc:CityName>İSTANBUL</cbc:CityName>
        <cac:Country><cbc:Name>Türkiye</cbc:Name></cac:Country>
      </cac:PostalAddress>
      <cac:PartyTaxScheme>
        <cac:TaxScheme><cbc:Name>MASLAK VERGİ DAİRESİ</cbc:Name></cac:TaxScheme>
      </cac:PartyTaxScheme>
    </cac:Party>
  </cac:AccountingSupplierParty>
  <cac:AccountingCustomerParty>
    <cac:Party>
      <cac:PartyIdentification>
        <cbc:ID schemeID="TCKN">10174439346</cbc:ID>
      </cac:PartyIdentification>
      <cac:PartyName>
        <cbc:Name>SAMİRA ÖZGÜL</cbc:Name>
      </cac:PartyName>
      <cac:PostalAddress>
        <cbc:StreetName>ALİDEDE MAH. 29002 SK. NO 2 A</cbc:StreetName>
        <cbc:CitySubdivisionName>SEYHAN</cbc:CitySubdivisionName>
        <cbc:CityName>ADANA</cbc:CityName>
        <cac:Country><cbc:Name>Türkiye</cbc:Name></cac:Country>
      </cac:PostalAddress>
    </cac:Party>
  </cac:AccountingCustomerParty>
  <cac:TaxTotal>
    <cbc:TaxAmount currencyID="TRY">238100.00</cbc:TaxAmount>
    <cac:TaxSubtotal>
      <cbc:TaxableAmount currencyID="TRY">1190500.00</cbc:TaxableAmount>
      <cbc:TaxAmount currencyID="TRY">238100.00</cbc:TaxAmount>
      <cbc:Percent>20</cbc:Percent>
      <cac:TaxCategory>
        <cac:TaxScheme>
          <cbc:Name>KDV</cbc:Name>
          <cbc:TaxTypeCode>0015</cbc:TaxTypeCode>
        </cac:TaxScheme>
      </cac:TaxCategory>
    </cac:TaxSubtotal>
  </cac:TaxTotal>
  <cac:LegalMonetaryTotal>
    <cbc:LineExtensionAmount currencyID="TRY">1190500.00</cbc:LineExtensionAmount>
    <cbc:TaxInclusiveAmount currencyID="TRY">1428600.00</cbc:TaxInclusiveAmount>
    <cbc:PayableAmount currencyID="TRY">1428600.00</cbc:PayableAmount>
  </cac:LegalMonetaryTotal>
  <cac:InvoiceLine>
    <cbc:ID>1</cbc:ID>
    <cbc:InvoicedQuantity unitCode="C62">250</cbc:InvoicedQuantity>
    <cbc:LineExtensionAmount currencyID="TRY">203750.00</cbc:LineExtensionAmount>
    <cac:TaxTotal>
      <cbc:TaxAmount currencyID="TRY">40750.00</cbc:TaxAmount>
      <cac:TaxSubtotal>
        <cbc:Percent>20</cbc:Percent>
      </cac:TaxSubtotal>
    </cac:TaxTotal>
    <cac:Item>
      <cbc:Name>OLAPLEX NO:0 INTENSIVE BOND BUILDER 155ML</cbc:Name>
      <cac:SellersItemIdentification><cbc:ID>2283</cbc:ID></cac:SellersItemIdentification>
      <cac:StandardItemIdentification><cbc:ID>896364002923</cbc:ID></cac:StandardItemIdentification>
    </cac:Item>
    <cac:Price><cbc:PriceAmount currencyID="TRY">815.00</cbc:PriceAmount></cac:Price>
  </cac:InvoiceLine>
  <cac:InvoiceLine>
    <cbc:ID>2</cbc:ID>
    <cbc:InvoicedQuantity unitCode="C62">250</cbc:InvoicedQuantity>
    <cbc:LineExtensionAmount currencyID="TRY">202500.00</cbc:LineExtensionAmount>
    <cac:TaxTotal>
      <cbc:TaxAmount currencyID="TRY">40500.00</cbc:TaxAmount>
      <cac:TaxSubtotal>
        <cbc:Percent>20</cbc:Percent>
      </cac:TaxSubtotal>
    </cac:TaxTotal>
    <cac:Item>
      <cbc:Name>OLAPLEX NO:3 HAIR PERFECTOR 100ML</cbc:Name>
      <cac:SellersItemIdentification><cbc:ID>2193</cbc:ID></cac:SellersItemIdentification>
      <cac:StandardItemIdentification><cbc:ID>896364002749</cbc:ID></cac:StandardItemIdentification>
    </cac:Item>
    <cac:Price><cbc:PriceAmount currencyID="TRY">810.00</cbc:PriceAmount></cac:Price>
  </cac:InvoiceLine>
</Invoice>
"""


@dataclass
class PartyInfo:
    name: str = ""
    tax_id: str = ""
    tax_scheme: str = ""
    scheme: str = ""
    address: str = ""
    city: str = ""
    district: str = ""
    email: str = ""
    phone: str = ""
    website: str = ""


@dataclass
class InvoiceLineInfo:
    line_id: str = ""
    name: str = ""
    quantity: str = ""
    unit: str = ""
    price: str = ""
    line_amount: str = ""
    vat_amount: str = ""
    vat_percent: str = ""
    sellers_id: str = ""
    barcode: str = ""


@dataclass
class InvoicePreview:
    profile_id: str = ""
    invoice_type: str = ""
    invoice_id: str = ""
    uuid: str = ""
    issue_date: str = ""
    issue_time: str = ""
    currency: str = "TRY"
    notes: list[str] = field(default_factory=list)
    order_id: str = ""
    order_date: str = ""
    supplier: PartyInfo = field(default_factory=PartyInfo)
    customer: PartyInfo = field(default_factory=PartyInfo)
    lines: list[InvoiceLineInfo] = field(default_factory=list)
    tax_amount: str = ""
    taxable_amount: str = ""
    tax_percent: str = ""
    line_extension: str = ""
    tax_inclusive: str = ""
    payable: str = ""
    signed: bool = False
    warnings: list[str] = field(default_factory=list)


class UblPreviewError(ValueError):
    """XML fatura olarak okunamadı."""


def _local(tag: str) -> str:
    if "}" in tag:
        return tag.rsplit("}", 1)[1]
    return tag


def _text(el: ET.Element | None) -> str:
    if el is None or el.text is None:
        return ""
    return el.text.strip()


def _find(el: ET.Element | None, path: str) -> ET.Element | None:
    if el is None:
        return None
    return el.find(path, NS)


def _first_text(el: ET.Element | None, path: str) -> str:
    return _text(_find(el, path))


def _party(el: ET.Element | None) -> PartyInfo:
    party = _find(el, "cac:Party") if el is not None and _local(el.tag) != "Party" else el
    if party is None:
        return PartyInfo()
    ident = _find(party, "cac:PartyIdentification/cbc:ID")
    scheme = ident.get("schemeID", "") if ident is not None else ""
    address_parts = [
        _first_text(party, "cac:PostalAddress/cbc:StreetName"),
        _first_text(party, "cac:PostalAddress/cbc:BuildingName"),
        _first_text(party, "cac:PostalAddress/cbc:BuildingNumber"),
        _first_text(party, "cac:PostalAddress/cbc:Room"),
    ]
    return PartyInfo(
        name=_first_text(party, "cac:PartyName/cbc:Name")
        or " ".join(
            part
            for part in (
                _first_text(party, "cac:Person/cbc:FirstName"),
                _first_text(party, "cac:Person/cbc:FamilyName"),
            )
            if part
        ),
        tax_id=_text(ident),
        tax_scheme=_first_text(party, "cac:PartyTaxScheme/cac:TaxScheme/cbc:Name"),
        scheme=scheme,
        address=" ".join(part for part in address_parts if part),
        city=_first_text(party, "cac:PostalAddress/cbc:CityName"),
        district=_first_text(party, "cac:PostalAddress/cbc:CitySubdivisionName"),
        email=_first_text(party, "cac:Contact/cbc:ElectronicMail"),
        phone=_first_text(party, "cac:Contact/cbc:Telephone"),
        website=_first_text(party, "cbc:WebsiteURI"),
    )


def format_try(value: str, currency: str = "TRY") -> str:
    raw = (value or "").strip().replace(" ", "").replace(",", ".")
    if not raw:
        return ""
    try:
        number = float(raw)
    except ValueError:
        return value
    formatted = f"{number:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    suffix = " TL" if currency in {"TRY", "TRL", ""} else f" {currency}"
    return formatted + suffix


def format_date(value: str) -> str:
    match = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", (value or "").strip())
    if not match:
        return value
    year, month, day = match.groups()
    return f"{day}.{month}.{year}"


def parse_ubl_invoice(xml_text: str) -> InvoicePreview:
    cleaned = xml_text.lstrip("\ufeff").strip()
    if not cleaned:
        raise UblPreviewError("XML boş.")
    if cleaned.startswith("%PDF"):
        raise UblPreviewError("Bu bir PDF. GİB XML'i <Invoice> ile başlar.")
    try:
        root = ET.fromstring(cleaned)
    except ET.ParseError as exc:
        raise UblPreviewError(f"XML okunamadı: {exc}") from exc

    root_name = _local(root.tag)
    if root_name == "document":
        raise UblPreviewError(
            "Bu PDF iskeletinin XML dökümü. GİB faturası değil. "
            "Kök etiket <Invoice> olmalı."
        )
    invoice = root
    if root_name != "Invoice":
        invoice = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:Invoice-2}Invoice")
        if invoice is None:
            invoice = root.find(".//Invoice")
    if invoice is None or _local(invoice.tag) != "Invoice":
        raise UblPreviewError(
            f"Kök etiket <{root_name}>. Beklenen GİB faturası: <Invoice>."
        )

    preview = InvoicePreview(
        profile_id=_first_text(invoice, "cbc:ProfileID"),
        invoice_type=_first_text(invoice, "cbc:InvoiceTypeCode"),
        invoice_id=_first_text(invoice, "cbc:ID"),
        uuid=_first_text(invoice, "cbc:UUID"),
        issue_date=_first_text(invoice, "cbc:IssueDate"),
        issue_time=_first_text(invoice, "cbc:IssueTime"),
        currency=_first_text(invoice, "cbc:DocumentCurrencyCode") or "TRY",
        notes=[_text(note) for note in invoice.findall("cbc:Note", NS) if _text(note)],
        order_id=_first_text(invoice, "cac:OrderReference/cbc:ID"),
        order_date=_first_text(invoice, "cac:OrderReference/cbc:IssueDate"),
        supplier=_party(_find(invoice, "cac:AccountingSupplierParty")),
        customer=_party(_find(invoice, "cac:AccountingCustomerParty")),
        tax_amount=_first_text(invoice, "cac:TaxTotal/cbc:TaxAmount"),
        taxable_amount=_first_text(invoice, "cac:TaxTotal/cac:TaxSubtotal/cbc:TaxableAmount"),
        tax_percent=_first_text(invoice, "cac:TaxTotal/cac:TaxSubtotal/cbc:Percent"),
        line_extension=_first_text(invoice, "cac:LegalMonetaryTotal/cbc:LineExtensionAmount"),
        tax_inclusive=_first_text(invoice, "cac:LegalMonetaryTotal/cbc:TaxInclusiveAmount"),
        payable=_first_text(invoice, "cac:LegalMonetaryTotal/cbc:PayableAmount"),
        signed=invoice.find(".//{http://www.w3.org/2000/09/xmldsig#}Signature") is not None,
    )
    for line in invoice.findall("cac:InvoiceLine", NS):
        qty = _find(line, "cbc:InvoicedQuantity")
        preview.lines.append(
            InvoiceLineInfo(
                line_id=_first_text(line, "cbc:ID"),
                name=_first_text(line, "cac:Item/cbc:Name"),
                quantity=_text(qty),
                unit=(qty.get("unitCode", "") if qty is not None else ""),
                price=_first_text(line, "cac:Price/cbc:PriceAmount"),
                line_amount=_first_text(line, "cbc:LineExtensionAmount"),
                vat_amount=_first_text(line, "cac:TaxTotal/cbc:TaxAmount"),
                vat_percent=_first_text(line, "cac:TaxTotal/cac:TaxSubtotal/cbc:Percent"),
                sellers_id=_first_text(line, "cac:Item/cac:SellersItemIdentification/cbc:ID"),
                barcode=_first_text(line, "cac:Item/cac:StandardItemIdentification/cbc:ID"),
            )
        )

    if not preview.signed:
        preview.warnings.append("Dijital imza yok — bu görüntü GİB aslı sayılamaz.")
    if not preview.invoice_id:
        preview.warnings.append("Fatura numarası (cbc:ID) boş.")
    if not preview.lines:
        preview.warnings.append("InvoiceLine yok; kalem tablosu boş kalacak.")
    return preview


def _esc(value: str) -> str:
    return html.escape(value or "—")


def _party_html(party: PartyInfo, heading: str) -> str:
    tax_label = party.scheme or "VKN/TCKN"
    city_line = " / ".join(part for part in (party.district, party.city) if part)
    rows = [
        f"<div class='party-name'>{_esc(party.name)}</div>",
        f"<div>{_esc(party.address)}</div>" if party.address else "",
        f"<div>{_esc(city_line)}</div>" if city_line else "",
        f"<div>{_esc(tax_label)}: {_esc(party.tax_id)}</div>" if party.tax_id else "",
        f"<div>VD: {_esc(party.tax_scheme)}</div>" if party.tax_scheme else "",
        f"<div>{_esc(party.email)}</div>" if party.email else "",
        f"<div>{_esc(party.phone)}</div>" if party.phone else "",
        f"<div>{_esc(party.website)}</div>" if party.website else "",
    ]
    return f"<div class='party'><div class='party-h'>{_esc(heading)}</div>{''.join(rows)}</div>"


def _unit_label(code: str) -> str:
    return {"C62": "Adet", "NIU": "Adet", "KGM": "Kg", "MTR": "m", "LTR": "Lt"}.get(code, code or "Adet")


def build_preview_html(preview: InvoicePreview, *, qr_src: str = "qr.png") -> str:
    currency = preview.currency or "TRY"
    line_rows = []
    for line in preview.lines:
        line_rows.append(
            "<tr>"
            f"<td>{_esc(line.line_id)}</td>"
            f"<td>{_esc(line.sellers_id or line.barcode)}</td>"
            f"<td>{_esc(line.name)}</td>"
            f"<td class='r'>{_esc(line.quantity)} {_esc(_unit_label(line.unit))}</td>"
            f"<td class='r'>{_esc(format_try(line.price, currency))}</td>"
            f"<td class='r'>{_esc(line.vat_percent and (line.vat_percent.rstrip('0').rstrip('.') + '%') or '')}</td>"
            f"<td class='r'>{_esc(format_try(line.vat_amount, currency))}</td>"
            f"<td class='r'>{_esc(format_try(line.line_amount, currency))}</td>"
            "</tr>"
        )
    if not line_rows:
        line_rows.append("<tr><td colspan='8' class='muted'>Kalem yok</td></tr>")

    notes = "".join(f"<div class='note'>{_esc(note)}</div>" for note in preview.notes)
    return f"""<!DOCTYPE html>
<html lang="tr">
<head>
<meta charset="utf-8"/>
<style>
  @page {{ size: A4; margin: 0; }}
  * {{ box-sizing: border-box; }}
  body {{
    font-family: Arial, Helvetica, sans-serif;
    font-size: 9.5pt;
    color: #222;
    margin: 0;
    padding: 18pt 20pt 24pt;
  }}
  .banner {{
    background: #8b1e1e;
    color: #fff;
    text-align: center;
    font-weight: 700;
    letter-spacing: .4px;
    padding: 6pt;
    margin-bottom: 10pt;
  }}
  table.layout {{ width: 100%; border-collapse: collapse; margin-bottom: 8pt; }}
  table.layout td {{ vertical-align: top; border: none; padding: 0; }}
  .brand {{ font-size: 18pt; font-weight: 700; color: #1f4e79; }}
  .ettn {{ font-size: 8pt; color: #444; }}
  .qr {{ text-align: right; }}
  .qr img {{ width: 88pt; height: 88pt; }}
  table.parties {{ width: 100%; border-collapse: collapse; margin: 8pt 0 10pt; }}
  table.parties > tr > td {{ width: 50%; vertical-align: top; padding: 0 5pt 0 0; }}
  table.parties > tr > td + td {{ padding: 0 0 0 5pt; }}
  .party {{ border: 1px solid #c5c5c5; min-height: 90pt; padding: 7pt 8pt; }}
  .party-h {{ font-size: 8pt; color: #666; margin-bottom: 4pt; }}
  .party-name {{ font-weight: 700; margin-bottom: 3pt; }}
  table.meta, table.lines, table.totals {{
    width: 100%;
    border-collapse: collapse;
    margin-top: 8pt;
  }}
  table.meta td {{
    border: 1px solid #c5c5c5;
    padding: 4pt 6pt;
    font-size: 8.5pt;
  }}
  table.meta td.k {{ background: #f3f3f3; width: 28%; font-weight: 700; }}
  table.lines th, table.lines td {{
    border: 1px solid #c5c5c5;
    padding: 4pt;
    font-size: 8pt;
  }}
  table.lines th {{ background: #1f4e79; color: #fff; font-weight: 700; }}
  .r {{ text-align: right; white-space: nowrap; }}
  table.totals {{ width: 48%; margin-left: auto; }}
  table.totals td {{ border: 1px solid #c5c5c5; padding: 4pt 6pt; }}
  table.totals td.k {{ background: #f3f3f3; font-weight: 700; }}
  table.totals tr.pay td {{ background: #1f4e79; color: #fff; font-weight: 700; }}
  .note {{ margin-top: 8pt; font-size: 8.5pt; }}
  .muted {{ color: #777; text-align: center; }}
  .foot {{ margin-top: 14pt; font-size: 8pt; color: #666; }}
</style>
</head>
<body>
  <div class="banner">{_esc(DRAFT_BANNER)}</div>
  <table class="layout">
    <tr>
      <td>
        <div class="brand">e-FATURA</div>
        <div class="ettn">ETTN: {_esc(preview.uuid)}</div>
        <div class="ettn">Özelleştirme: TR1.2</div>
      </td>
      <td class="qr"><img src="{html.escape(qr_src)}" alt="QR"/></td>
    </tr>
  </table>
  <table class="parties">
    <tr>
      <td>{_party_html(preview.supplier, "SATICI")}</td>
      <td>{_party_html(preview.customer, "SAYIN")}</td>
    </tr>
  </table>
  <table class="meta">
    <tr><td class="k">Senaryo</td><td>{_esc(preview.profile_id)}</td></tr>
    <tr><td class="k">Fatura tipi</td><td>{_esc(preview.invoice_type)}</td></tr>
    <tr><td class="k">Belge no</td><td>{_esc(preview.invoice_id)}</td></tr>
    <tr><td class="k">Tarih</td><td>{_esc(format_date(preview.issue_date))} {_esc(preview.issue_time)}</td></tr>
    <tr><td class="k">Sipariş no</td><td>{_esc(preview.order_id)}</td></tr>
    <tr><td class="k">Sipariş tarihi</td><td>{_esc(format_date(preview.order_date))}</td></tr>
  </table>
  <table class="lines">
    <tr>
      <th>Sıra</th><th>Kod / barkod</th><th>Mal / hizmet</th><th>Miktar</th>
      <th>Birim fiyat</th><th>KDV</th><th>KDV tutarı</th><th>Tutar</th>
    </tr>
    {''.join(line_rows)}
  </table>
  <table class="totals">
    <tr><td class="k">Mal / hizmet toplamı</td><td class="r">{_esc(format_try(preview.line_extension, currency))}</td></tr>
    <tr><td class="k">KDV matrahı {_esc(preview.tax_percent)}%</td><td class="r">{_esc(format_try(preview.taxable_amount, currency))}</td></tr>
    <tr><td class="k">Hesaplanan KDV</td><td class="r">{_esc(format_try(preview.tax_amount, currency))}</td></tr>
    <tr><td class="k">Vergiler dahil</td><td class="r">{_esc(format_try(preview.tax_inclusive, currency))}</td></tr>
    <tr class="pay"><td class="k">Ödenecek tutar</td><td class="r">{_esc(format_try(preview.payable, currency))}</td></tr>
  </table>
  {notes}
  <div class="foot">Bu sayfa XML önizlemesidir. Mali mühür / e-imza uygulanmaz, GİB kaydı oluşturmaz.</div>
</body>
</html>
"""


def _qr_payload(preview: InvoicePreview) -> str:
    parts = {
        "vkntckn": preview.supplier.tax_id,
        "avkntckn": preview.customer.tax_id,
        "senaryo": preview.profile_id,
        "tip": preview.invoice_type,
        "tarih": preview.issue_date,
        "no": preview.invoice_id,
        "ettn": preview.uuid,
        "parbirimi": preview.currency,
        "malhizmettoplam": preview.line_extension,
        "vergidahil": preview.tax_inclusive,
        "odenecek": preview.payable,
    }
    return "".join(f"{key}={value};" for key, value in parts.items() if value)


def _qr_png(preview: InvoicePreview) -> bytes:
    image = qrcode.make(_qr_payload(preview) or DRAFT_BANNER, border=1)
    buffer = BytesIO()
    image.convert("RGB").save(buffer, format="PNG")
    return buffer.getvalue()


def _font_path() -> Path | None:
    candidates = [
        Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
        Path("/Library/Fonts/Arial.ttf"),
        Path("/System/Library/Fonts/Supplemental/Arial Unicode.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ]
    return next((path for path in candidates if path.exists()), None)


def html_to_pdf(html_text: str, qr_png: bytes) -> bytes:
    archive = fitz.Archive()
    archive.add(qr_png, "qr.png")
    font = _font_path()
    user_css = ""
    if font is not None:
        archive.add(font.read_bytes(), "invoice-font.ttf")
        user_css = "@font-face{font-family:Inv;src:url(invoice-font.ttf);} body{font-family:Inv,Arial,sans-serif;}"
    story = fitz.Story(html_text, user_css=user_css or None, archive=archive)
    output = BytesIO()
    writer = fitz.DocumentWriter(output)
    mediabox = fitz.paper_rect("A4")
    more = True
    while more:
        device = writer.begin_page(mediabox)
        more, _filled = story.place(mediabox)
        story.draw(device)
        writer.end_page()
    writer.close()
    document = fitz.open("pdf", output.getvalue())
    try:
        for page in document:
            _stamp_draft(page)
        return document.tobytes()
    finally:
        document.close()


def _stamp_draft(page: fitz.Page) -> None:
    font_path = _font_path()
    fontname = "helv"
    if font_path is not None:
        page.insert_font(fontname="inv", fontfile=str(font_path))
        fontname = "inv"
    center = fitz.Point(page.rect.width / 2, page.rect.height / 2)
    page.insert_text(
        center,
        DRAFT_BANNER,
        fontsize=26,
        fontname=fontname,
        color=(0.85, 0.18, 0.18),
        overlay=True,
        morph=(center, fitz.Matrix(1, 1).prerotate(45)),
        fill_opacity=0.2,
    )


def preview_png(pdf_bytes: bytes, dpi: int = 140) -> bytes:
    document = fitz.open("pdf", pdf_bytes)
    try:
        page = document[0]
        pixmap = page.get_pixmap(matrix=fitz.Matrix(dpi / 72, dpi / 72), alpha=False)
        return pixmap.tobytes("png")
    finally:
        document.close()


def render_invoice_preview(xml_text: str) -> tuple[InvoicePreview, bytes, bytes, str]:
    """Returns (model, pdf_bytes, png_bytes, html)."""
    preview = parse_ubl_invoice(xml_text)
    qr_png = _qr_png(preview)
    html_text = build_preview_html(preview)
    pdf_bytes = html_to_pdf(html_text, qr_png)
    png_bytes = preview_png(pdf_bytes)
    data_uri = "data:image/png;base64," + base64.b64encode(qr_png).decode("ascii")
    live_html = build_preview_html(preview, qr_src=data_uri)
    return preview, pdf_bytes, png_bytes, live_html
