import tempfile
import unittest
from pathlib import Path
from seller_analytics import load_report

class ReportTests(unittest.TestCase):
    def parse(self, content):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "report.csv"
            path.write_text(content, encoding="utf-8-sig")
            return load_report(path)

    def test_aggregate(self):
        self.assertEqual(self.parse("product_id,views,orders\na,10,2\na,20,3\nb,0,0\n"), {"a": (30,5), "b": (0,0)})

    def test_empty(self):
        self.assertEqual(self.parse("product_id,views,orders\n"), {})

    def test_invalid(self):
        for row in ("a,-1,0", "a,x,1", ",1,0", "a,1"):
            with self.subTest(row=row), self.assertRaises(ValueError):
                self.parse("product_id,views,orders\n" + row + "\n")

    def test_missing_columns(self):
        with self.assertRaises(ValueError):
            self.parse("product_id,views\na,10\n")

if __name__ == "__main__":
    unittest.main()
