import csv
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core import (HEADERS, DuplicateSerialError, FailureLogger,  # noqa: E402
                  LoggerError)


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.lg = FailureLogger(self.tmp.name)
        self.lg.add_unit("PSU-200")

    def tearDown(self):
        self.tmp.cleanup()

    def test_log_defaults_date_and_time(self):
        row = self.lg.log_failure("psu-200", "SN1")
        self.assertEqual(len(row["Date"]), 10)
        self.assertEqual(len(row["Time"]), 8)
        self.assertEqual(self.lg.read_rows("PSU-200")[0]["Serial Number"], "SN1")

    def test_all_fields(self):
        self.lg.log_failure("PSU-200", "SN1", "30/11/2026", "2:05 pm", "EOL",
                            "No power", "Ana", "bench 3")
        r = self.lg.read_rows("PSU-200")[0]
        self.assertEqual((r["Date"], r["Time"], r["Test Type"], r["Operator"]),
                         ("2026-11-30", "14:05:00", "EOL", "Ana"))

    def test_serial_required(self):
        with self.assertRaises(LoggerError):
            self.lg.log_failure("PSU-200", "  ")

    def test_unknown_unit(self):
        with self.assertRaises(LoggerError):
            self.lg.log_failure("Nope", "SN1")

    def test_duplicate(self):
        self.lg.log_failure("PSU-200", "SN1")
        with self.assertRaises(DuplicateSerialError):
            self.lg.log_failure("PSU-200", "sn1")
        self.lg.log_failure("PSU-200", "sn1", allow_duplicate=True)
        self.assertEqual(len(self.lg.read_rows("PSU-200")), 2)

    def test_excel_bom_and_headers(self):
        with open(self.lg.path_for("PSU-200"), "rb") as f:
            self.assertTrue(f.read().startswith(b"\xef\xbb\xbf"))
        with open(self.lg.path_for("PSU-200"), encoding="utf-8-sig") as f:
            self.assertEqual(next(csv.reader(f)), HEADERS)

    def test_rename_archive_restore(self):
        self.lg.set_reasons("PSU-200", ["A", "B"])
        self.lg.rename_unit("PSU-200", "PSU-300")
        self.assertEqual(self.lg.list_units(), ["PSU-300"])
        self.assertEqual(self.lg.get_reasons("PSU-300"), ["A", "B"])
        self.lg.archive_unit("PSU-300")
        self.assertEqual(self.lg.list_units(), [])
        self.assertEqual(self.lg.list_units(archived=True), ["PSU-300"])
        with self.assertRaises(LoggerError):
            self.lg.add_unit("psu-300")
        self.lg.restore_unit("PSU-300")
        self.assertEqual(self.lg.list_units(), ["PSU-300"])

    def test_pattern_change_renames_files(self):
        self.lg.add_unit("Old")
        self.lg.archive_unit("Old")
        self.lg.set_pattern("{unit}_failures")
        self.assertTrue(os.path.exists(os.path.join(self.tmp.name, "PSU-200_failures.csv")))
        self.assertTrue(os.path.exists(os.path.join(self.tmp.name, "archive",
                                                    "Old_failures.csv")))
        self.assertEqual(self.lg.list_units(), ["PSU-200"])
        self.lg.log_failure("PSU-200", "SN1")
        reopened = FailureLogger(self.tmp.name)
        self.assertEqual(reopened.pattern, "{unit}_failures")
        self.assertEqual(len(reopened.read_rows("PSU-200")), 1)

    def test_bad_pattern_and_names(self):
        for p in ("failures", "{unit}_{unit}", "{unit}/x", "{date}_{unit}"):
            with self.assertRaises(LoggerError):
                self.lg.set_pattern(p)
        with self.assertRaises(LoggerError):
            self.lg.add_unit("bad/name")

    def test_search_and_report(self):
        self.lg.add_unit("Fan")
        self.lg.log_failure("PSU-200", "SN1", "2026-11-01", test_type="EOL", reason="No power")
        self.lg.log_failure("Fan", "SN1", "2026-11-05", test_type="Verification",
                            reason="Noise")
        self.lg.log_failure("Fan", "XSN1X", "2026-11-20", test_type="EOL", reason="Noise")
        self.assertEqual(len(self.lg.search_serial("sn1")), 2)
        self.assertEqual(len(self.lg.search_serial("sn1", partial=True)), 3)
        rep = self.lg.report(start="2026-11-02")
        self.assertEqual(rep["total"], 2)
        self.assertEqual(rep["by_reason"]["Noise"], 2)
        rep = self.lg.report(test_type="eol")
        self.assertEqual(rep["total"], 2)
        self.assertIn("Total failures: 2", self.lg.format_report(rep))

    def test_backups_are_pruned(self):
        self.lg.set_max_backups(3)
        for i in range(6):
            self.lg.log_failure("PSU-200", f"SN{i}")
        self.assertEqual(len(os.listdir(self.lg.backup_dir)), 3)

    def test_old_four_column_file_is_upgraded(self):
        path = os.path.join(self.tmp.name, "Legacy.csv")
        with open(path, "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerows([["Date", "Time", "Serial Number", "Failure Reason"],
                                     ["2026-01-01", "10:00:00", "S0", "Old"]])
        lg = FailureLogger(self.tmp.name)
        lg.log_failure("Legacy", "S1", test_type="EOL")
        rows = lg.read_rows("Legacy")
        self.assertEqual(rows[0]["Failure Reason"], "Old")
        self.assertEqual(rows[1]["Test Type"], "EOL")

    def test_export_xlsx(self):
        from openpyxl import load_workbook
        self.lg.log_failure("PSU-200", "SN1", reason="No power")
        out = os.path.join(self.tmp.name, "out.xlsx")
        self.lg.export_xlsx(out)
        ws = load_workbook(out)["PSU-200"]
        self.assertEqual(ws["C2"].value, "SN1")


if __name__ == "__main__":
    unittest.main()
