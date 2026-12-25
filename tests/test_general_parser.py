import unittest
from unittest.mock import patch

from reflint.parsing.general_parser import parse
from reflint.pipeline import review


class Parser(unittest.TestCase):
    def test_citation(self):
        t = "A. Rao and P. Roy. 2021. A new suspension, J. Mech. Engg., 15(2), 10–20. https://doi.org/10.1234/demo."
        z = parse(t)
        f = z["fields"]
        self.assertEqual(
            f,
            dict(
                authors=["Rao", "Roy"],
                year="2021",
                title="A new suspension",
                venue="J. Mech. Engg.",
                volume="15",
                issue="2",
                pages="10-20",
                doi="10.1234/demo",
            ),
        )
        self.assertEqual(z, parse(t))
        self.assertEqual(t[slice(*z["spans"]["pages"])], "10–20")

    def test_multicomma(self):
        z = parse(
            "R. Singh. 2019. Cars, buses and trucks, Journal of Transport, 5, 134-145."
        )
        self.assertEqual(z["fields"]["title"], "Cars, buses and trucks")
        self.assertNotIn("issue", z["fields"])

    def test_book(self):
        z = parse("R. Singh. 2019. Cars and trucks, Academic Press.")
        self.assertEqual(z["kind"], "book")
        self.assertNotIn("volume", z["fields"])

    def test_ambiguous(self):
        z = parse("R. Singh. 2019. Cars and trucks, Applied Science, 5, 001234.")
        self.assertIn("single locator has unknown role", z["notes"])
        self.assertEqual(z["fields"]["pages"], "001234")

    def test_suspicious(self):
        self.assertIn(
            "non-increasing range",
            parse("R. Singh. 2019. Review of cars, Journal of Transport, 5, 299-254.")[
                "notes"
            ],
        )
        self.assertIn("no year anchor", parse("Institution. Report on cars.")["notes"])

    def test_fragment(self):
        z = parse("P. Roy. 20 21. Suspension models, Journal of Transport, 1, 60-6 4.")
        self.assertEqual(z["fields"]["year"], "2021")
        self.assertIn("fragmented year", z["notes"])
        self.assertEqual(z["fields"]["pages"], "60-64")

    def test_multidoi(self):
        z = parse(
            "P. Roy. 2021. Suspension models, Journal of Transport, 1, 60-64. doi:10.1000/abc doi:10.1000/def"
        )
        self.assertNotIn("doi", z["fields"])
        self.assertIn("multiple DOI tokens", z["notes"])


class IntegratedReader(unittest.TestCase):
    text = "A. Rao. 2024. Road safety in cities, Transport Dynamics, 15, 12-23."

    @patch("reflint.pipeline.lookup")
    @patch("reflint.pipeline.extract")
    def test_standalone_and_approved_italics(self, extract, lookup):
        flags = [False] * len(self.text)
        (row,) = review([self.text], "local", None, italics=[flags])
        self.assertEqual(row["fields"]["venue"], "Transport Dynamics")
        self.assertFalse(row["glassbox"]["verification"])
        self.assertEqual(row["applicability"]["issue"], "optional")
        (change,) = [
            op["change"] for op in row["glassbox"]["operations"] if "change" in op
        ]
        lo, hi = change["start"], change["end"]
        self.assertEqual(self.text[lo:hi], "Transport Dynamics")
        self.assertTrue(change["italic"])
        replacement = change["replacement"]
        corrected = self.text[:lo] + replacement + self.text[hi:]
        flags[lo:hi] = [True] * len(replacement)
        (again,) = review([corrected], "local", None, italics=[flags])
        self.assertFalse(again["glassbox"]["needs_action"])
        extract.assert_not_called()
        lookup.assert_not_called()

    @patch("reflint.pipeline.extract")
    def test_model_gaps_and_disagreement(self, extract):
        extract.return_value = dict(authors=["Rao"], title="Road safety in cities", venue=None)
        for variant in ("crf", "deep"):
            (row,) = review([self.text], variant, None)
            self.assertIn("venue", row["from_print"])
            self.assertTrue(row["agreement"]["authors"])
            self.assertIsNone(row["grobid"]["venue"])
            self.assertFalse(row["review"])
        extract.return_value = dict(title="Road safety in cities, Transport", venue="Dynamics")
        (row,) = review([self.text], "crf", None)
        self.assertFalse(row["agreement"]["venue"])
        self.assertEqual(row["decisions"]["title"], "unresolved")
        self.assertTrue(row["glassbox"]["needs_review"])

    @patch("reflint.pipeline.lookup")
    @patch("reflint.pipeline.search")
    def test_fragmented_doi_never_leaves_device(self, search, lookup):
        for raw in ("10.1234/ab cd", "10.12 34/abcd"):
            (row,) = review([self.text + " " + raw], "local", None, True, True)
            self.assertIn("Check printed DOI boundaries", row["review"])
            self.assertIn("doi", [x["field"] for x in row["review_fields"]])
            self.assertFalse(
                any(op.get("replacement") for op in row["glassbox"]["operations"])
            )
        lookup.assert_not_called()
        search.assert_not_called()

    def test_no_automatic_fix_on_disputed_pages(self):
        text = self.text.replace("2024.", "2024,").replace("12-23.", "23-12")
        (row,) = review([text], "local", None)
        changes = [
            op["change"] for op in row["glassbox"]["operations"]
            if "change" in op and op["rule"] != "JOURNAL_ABBREVIATION"
        ]
        self.assertEqual(changes, [dict(start=12, end=13, replacement=".")])
        self.assertIn("Check pages", row["review"])
