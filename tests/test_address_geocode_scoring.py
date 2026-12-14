import unittest
import sys
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from address_correction_geocoder import address_words, score_candidate  # noqa: E402


class AddressGeocodeScoringTest(unittest.TestCase):
    def test_scores_matching_street_higher_than_unrelated_street(self):
        matching = {
            "display_name": "Honduras 515, Resistencia, San Fernando, Chaco, Argentina",
        }
        unrelated = {
            "display_name": "Fortin Tapenaga 877, Villa Libertad, Resistencia, Chaco, Argentina",
        }

        self.assertIn("honduras", address_words("Honduras 515"))
        self.assertGreater(score_candidate("Honduras 515", matching), 0.5)
        self.assertEqual(score_candidate("Honduras 515", unrelated), 0)


if __name__ == "__main__":
    unittest.main()
