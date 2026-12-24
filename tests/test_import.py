import unittest

from clinic.config import Config
from clinic.core import Clinic
from import_patients import import_rows, phone_number


class Import(unittest.TestCase):
    def test_numbers_and_rows(self):
        for raw in ("9800000000", "098000 00000", "91-9800000000", "+91 98000 00000"):
            self.assertEqual(phone_number(raw), "+919800000000")
        self.assertIsNone(phone_number("12345"))
        c = Clinic(Config(MODE="demo"), ":memory:")
        rows = [{"name": "A B", "phone": "9800000000", "last_visit": "20/05/2026"},
                {"name": "A B", "phone": "9800000000"}, {"name": "", "phone": "9800000001"}]
        added, skipped = import_rows(c, rows)
        self.assertEqual((added, len(skipped)), (1, 2))


if __name__ == "__main__":
    unittest.main()
