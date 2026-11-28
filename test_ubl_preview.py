import unittest

from ubl_preview import (
    SAMPLE_XML,
    UblPreviewError,
    format_try,
    parse_ubl_invoice,
    render_invoice_preview,
)


class UblPreviewTests(unittest.TestCase):
    def test_sample_xml_parses(self) -> None:
        preview = parse_ubl_invoice(SAMPLE_XML)
        self.assertEqual(preview.invoice_id, "BCE2026000052487")
        self.assertEqual(preview.invoice_type, "SATIS")
        self.assertEqual(preview.customer.name, "SAMİRA ÖZGÜL")
        self.assertEqual(preview.supplier.tax_id, "1601372135")
        self.assertEqual(len(preview.lines), 2)
        self.assertFalse(preview.signed)

    def test_money_format(self) -> None:
        self.assertEqual(format_try("1428600.00"), "1.428.600,00 TL")
        self.assertEqual(format_try("815"), "815,00 TL")

    def test_pdf_dump_is_rejected(self) -> None:
        with self.assertRaises(UblPreviewError):
            parse_ubl_invoice("<document version='1.6'><objects/></document>")

    def test_render_produces_pdf(self) -> None:
        preview, pdf_bytes, png_bytes, html = render_invoice_preview(SAMPLE_XML)
        self.assertTrue(pdf_bytes.startswith(b"%PDF"))
        self.assertTrue(png_bytes.startswith(b"\x89PNG"))
        self.assertIn("TASLAK ÖNİZLEME", html)
        self.assertEqual(preview.payable, "1428600.00")


if __name__ == "__main__":
    unittest.main()
