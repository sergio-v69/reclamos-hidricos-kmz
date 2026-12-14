import unittest

from src.ml_geolocation import (
    classification_feature_text,
    clean_key,
    feature_text,
    haversine_km,
    choose_hybrid_prediction,
    candidate_queries,
    is_useful_address_candidate,
    height_range_candidates,
    normalize_text,
    parse_street_height,
    predict_by_street_height,
    should_anchor_to_top_neighbor,
)


class MlGeolocationTest(unittest.TestCase):
    def test_normalizes_ticket_and_address(self):
        self.assertEqual(clean_key("27901.0"), "27901")
        self.assertIn("maclean", normalize_text("Av. Mac Lean Mz. 20 Pc. 3"))

    def test_feature_text_prioritizes_corrected_address(self):
        text = feature_text(
            {
                "direccion": "direccion original",
                "direccion_corregida": "Farias 1440",
                "descripcion": "limpieza de cuneta",
                "problema": "zanjeo",
            }
        )
        self.assertGreaterEqual(text.count("farias 1440"), 3)

    def test_haversine_zero(self):
        self.assertEqual(haversine_km(-27.45, -59.0, -27.45, -59.0), 0)

    def test_classification_keeps_block_and_parcel_signals(self):
        text = classification_feature_text(
            {"direccion": "Mz 26 Pc 17", "descripcion": "Barrio Provincias Unidas"}
        )
        self.assertIn("mz 26 pc 17", text)

    def test_candidate_queries_use_address_and_description(self):
        queries = candidate_queries(
            {
                "direccion": "Leandro N Alem y C21",
                "descripcion": "en esquina de Jose Maria Paz y Santa Fe",
            },
            max_candidates=6,
        )
        text = " ".join(queries).lower()
        self.assertIn("leandro n alem", text)
        self.assertIn("resistencia", text)

    def test_height_range_generates_midpoint_candidate(self):
        candidates = height_range_candidates("Pje. Lagunas del Desierto entre 3500 y 3600")
        self.assertIn("Lagunas del Desierto 3550", candidates)

    def test_hybrid_prefers_geocoder_when_it_agrees_with_ml(self):
        prediction = {
            "lat_sugerida": -27.45,
            "lng_sugerida": -59.0,
            "confianza": "BAJA",
        }
        result = choose_hybrid_prediction(
            prediction,
            [
                {
                    "query": "Urquiza 655, Resistencia, Chaco, Argentina",
                    "lat": -27.451,
                    "lng": -59.001,
                    "display_name": "Urquiza 655",
                    "importance": 0.5,
                    "order": 1,
                }
            ],
        )
        self.assertEqual(result["verificacion_geocoder"], "acuerdo")
        self.assertEqual(result["metodo_geolocalizacion"], "Geocoder verificado por ML")
        self.assertEqual(result["confianza"], "MEDIA")

    def test_rejects_weak_geocoder_candidates(self):
        self.assertFalse(is_useful_address_candidate("por"))
        self.assertFalse(is_useful_address_candidate("3500 y 3600"))
        self.assertTrue(is_useful_address_candidate("Calle Bouvier 185"))

    def test_anchors_to_same_street_neighbor(self):
        self.assertTrue(
            should_anchor_to_top_neighbor(
                {"direccion": "Pje. Lagunas del Desierto entre 3500 y 3600"},
                {"direccion": "Laguna del Desierto 3854"},
                0.36,
            )
        )

    def test_parses_street_height(self):
        parsed = parse_street_height("Honduras 515")
        self.assertEqual(parsed["street"], "Honduras")
        self.assertEqual(parsed["height"], 515)

    def test_predicts_by_same_street_height(self):
        result = predict_by_street_height(
            {"direccion": "Honduras 515"},
            [
                {"direccion_corregida": "Honduras 745", "_lat": -27.478612, "_lng": -59.0037985},
                {"direccion_corregida": "Honduras 1300", "_lat": -27.482937, "_lng": -58.9991788},
            ],
        )
        self.assertEqual(result["method"], "Extrapolacion por calle y altura")
        self.assertLess(abs(result["lng"] - -59.0057), 0.002)


if __name__ == "__main__":
    unittest.main()
