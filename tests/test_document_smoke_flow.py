import tempfile
import unittest
from pathlib import Path

from scripts.smoke_application_flow import is_cv, report_path
from stellenpilot.server import find_doc


class SmokePathTests(unittest.TestCase):
    def test_report_prefers_returned_path_and_falls_back_to_both_layouts(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "edit").mkdir()
            old, new = base / "report.md", base / "edit/report.md"
            old.touch()
            result = {"folder": str(base), "files": []}
            self.assertEqual(report_path(result), old)
            new.touch()
            self.assertEqual(report_path(result), new)
            result["files"] = [str(old)]
            self.assertEqual(report_path(result), old)

    def test_cv_and_word_files_in_both_layouts(self):
        self.assertTrue(is_cv(Path("Applicant_CV.pdf")))
        self.assertTrue(is_cv(Path("Applicant_CV_Company.pdf")))
        self.assertFalse(is_cv(Path("Applicant_Anschreiben.pdf")))
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp).resolve()
            folder = out / "Test"
            (folder / "edit").mkdir(parents=True)
            pdf = folder / "Person_CV.pdf"
            docx = folder / "edit/Person_CV.docx"
            pdf.touch()
            docx.touch()
            job = {"folder": str(folder)}
            self.assertEqual(find_doc(job, "cv", out), pdf)
            self.assertEqual(find_doc(job, "cv-docx", out), docx)
            self.assertIsNone(find_doc(job, "cv-../../etc", out))
