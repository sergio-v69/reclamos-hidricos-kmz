import argparse
import csv
import json
import math
import re
import time
import unicodedata
from datetime import date
from pathlib import Path

import joblib
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import precision_recall_fscore_support, roc_auc_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.neighbors import NearestNeighbors

try:
    from apply_location_corrections import generate_kmz
    from geocode_missing_csv import expanded_address_values
    from geocode_reclamos import geocode, in_bounds
except ModuleNotFoundError:
    from src.apply_location_corrections import generate_kmz
    from src.geocode_missing_csv import expanded_address_values
    from src.geocode_reclamos import geocode, in_bounds


MANUAL_SOURCES = {"direccion corregida manual", "correccion manual"}
WEAK_ADDRESS_TERMS = {
    "por",
    "para",
    "con",
    "sin",
    "entre",
    "hasta",
    "barrio",
    "casa",
    "solicito",
    "pide",
    "mantenimiento",
}


def clean_key(value):
    value = str(value or "").strip()
    return value[:-2] if value.endswith(".0") else value


def parse_coord(value):
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None


def normalize_text(value):
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(char for char in text if not unicodedata.combining(char)).lower()
    replacements = {
        r"\bavda?\b|\bavenida\b": " avenida ",
        r"\bpje\b|\bpas\.\b": " pasaje ",
        r"\bfortin\b": " fortin ",
        r"\bmac\s+lean\b": " maclean ",
        r"\bmachagay\b": " machagai ",
        r"\bkistemacher\b": " kistenmacher ",
    }
    for pattern, replacement in replacements.items():
        text = re.sub(pattern, replacement, text)
    text = re.sub(r"\b(?:mz|mza|manzana|pc|parcela|casa)\s*\.?\s*\w+\b", " ", text)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def feature_text(row):
    corrected = normalize_text(row.get("direccion_corregida"))
    address = normalize_text(row.get("direccion"))
    description = normalize_text(row.get("descripcion"))
    problem = normalize_text(row.get("problema"))
    primary = corrected or address
    return " ".join(part for part in [primary, primary, primary, address, description, problem] if part)


def classification_feature_text(row):
    address = normalize_text_for_classification(row.get("direccion"))
    description = normalize_text_for_classification(row.get("descripcion"))
    problem = normalize_text_for_classification(row.get("problema"))
    return " ".join(part for part in [address, address, address, description, problem] if part)


def normalize_text_for_classification(value):
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(char for char in text if not unicodedata.combining(char)).lower()
    text = re.sub(r"\bavda?\b|\bavenida\b", " avenida ", text)
    text = re.sub(r"\bpje\b|\bpas\.\b", " pasaje ", text)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def read_csv(path):
    with Path(path).open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        return list(reader), list(reader.fieldnames or [])


def write_csv(path, rows, fieldnames=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if fieldnames is None:
        fieldnames = []
        for row in rows:
            for key in row.keys():
                if key not in fieldnames:
                    fieldnames.append(key)
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def load_json(path, default):
    path = Path(path)
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def haversine_km(lat1, lng1, lat2, lng2):
    radius = 6371.0088
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    value = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return radius * 2 * math.atan2(math.sqrt(value), math.sqrt(1 - value))


def candidate_queries(row, max_candidates=8):
    values = []
    corrected = str(row.get("direccion_corregida") or "").strip()
    if corrected:
        values.append(corrected)
    values.extend(height_range_candidates(row.get("direccion")))
    values.extend(height_range_candidates(row.get("descripcion")))
    values.extend(expanded_address_values(row))
    candidates = []
    for value in values:
        value = str(value or "").strip(" .,-")
        if not is_useful_address_candidate(value):
            continue
        candidates.extend(
            [
                f"{value}, Resistencia, Chaco, Argentina",
                f"{value}, Chaco, Argentina",
            ]
        )
    seen = set()
    unique = []
    for query in candidates:
        key = query.casefold()
        if key in seen:
            continue
        seen.add(key)
        unique.append(query)
        if len(unique) >= max_candidates:
            break
    return unique


def height_range_candidates(value):
    text = str(value or "")
    candidates = []
    pattern = re.compile(
        r"(?P<street>[A-Za-zÁÉÍÓÚÑáéíóúñ .'-]{4,60}?)\s+entre\s+"
        r"(?P<first>\d{3,4})\s+y\s+(?P<second>\d{3,4})",
        flags=re.I,
    )
    for match in pattern.finditer(text):
        street = re.sub(r"\b(?:pje|pasaje|calle|av\.?|avenida)\b\.?", "", match.group("street"), flags=re.I)
        street = re.sub(r"\s+", " ", street).strip(" .,-")
        if not street:
            continue
        first = int(match.group("first"))
        second = int(match.group("second"))
        midpoint = int(round((first + second) / 2 / 50) * 50)
        candidates.extend([f"{street} {midpoint}", f"{street} {first}", f"{street} {second}"])
    return candidates


def is_useful_address_candidate(value):
    text = normalize_text_for_classification(value)
    if not text or text in WEAK_ADDRESS_TERMS:
        return False
    tokens = text.split()
    if len(text) < 5:
        return False
    if all(token.isdigit() or token == "y" for token in tokens):
        return False
    has_street_signal = any(
        token in {"av", "avenida", "calle", "pasaje", "pje", "fortin", "dr", "doctor"}
        for token in tokens
    )
    has_number = any(token.isdigit() for token in tokens)
    has_intersection = " y " in f" {text} "
    has_named_street = len(tokens) >= 2 and any(token.isalpha() and len(token) >= 4 for token in tokens)
    return has_street_signal or has_number or has_intersection or has_named_street


def street_tokens(value):
    text = normalize_text(value)
    tokens = [
        token[:-1] if token.endswith("s") and len(token) > 5 else token
        for token in text.split()
        if not token.isdigit()
        and token
        not in {
            "calle",
            "avenida",
            "av",
            "pasaje",
            "pje",
            "del",
            "de",
            "la",
            "las",
            "los",
            "el",
            "entre",
            "y",
            "al",
        }
        and len(token) >= 4
    ]
    return set(tokens)


def row_street_tokens(row):
    parts = [
        row.get("direccion_corregida", ""),
        row.get("direccion", ""),
        row.get("descripcion", ""),
    ]
    tokens = set()
    for part in parts:
        tokens.update(street_tokens(part))
    return tokens


def parse_street_height(value):
    match = re.search(
        r"\b(?:calle|av\.?|avenida|pje|pasaje)?\s*"
        r"(?P<street>[A-Za-zÁÉÍÓÚÑáéíóúñ .'-]{3,55}?)\s+"
        r"(?P<height>\d{2,4})\b",
        str(value or ""),
        flags=re.I,
    )
    if not match:
        return None
    street = re.sub(r"\b(?:calle|av\.?|avenida|pje|pasaje)\b\.?", "", match.group("street"), flags=re.I)
    street = re.sub(r"\s+", " ", street).strip(" .,-")
    if not street:
        return None
    return {"street": street, "height": int(match.group("height")), "tokens": street_tokens(street)}


def row_street_height(row):
    for field in ["direccion_corregida", "direccion", "descripcion"]:
        parsed = parse_street_height(row.get(field))
        if parsed:
            return parsed
    return None


def predict_by_street_height(row, training_rows, exclude_key=None):
    target = row_street_height(row)
    if not target or not target["tokens"]:
        return None
    matches = []
    for neighbor in training_rows:
        if exclude_key and clean_key(neighbor.get("ticket") or neighbor.get("id")) == exclude_key:
            continue
        parsed = row_street_height(neighbor)
        if not parsed or not parsed["tokens"]:
            continue
        overlap = target["tokens"] & parsed["tokens"]
        if len(overlap) < min(2, len(target["tokens"])):
            continue
        matches.append(
            {
                "row": neighbor,
                "height": parsed["height"],
                "lat": neighbor["_lat"],
                "lng": neighbor["_lng"],
                "height_delta": abs(parsed["height"] - target["height"]),
            }
        )
    if not matches:
        return None
    matches.sort(key=lambda item: item["height_delta"])
    lower = [item for item in matches if item["height"] <= target["height"]]
    upper = [item for item in matches if item["height"] >= target["height"]]
    nearest = matches[0]

    if lower and upper and lower[-1]["height"] != upper[0]["height"]:
        low = lower[-1]
        high = upper[0]
        ratio = (target["height"] - low["height"]) / (high["height"] - low["height"])
        lat = low["lat"] + ratio * (high["lat"] - low["lat"])
        lng = low["lng"] + ratio * (high["lng"] - low["lng"])
        method = "Interpolacion por calle y altura"
        confidence = "MEDIA"
    elif len(matches) >= 2 and nearest["height_delta"] <= 500:
        first, second = matches[0], matches[1]
        if first["height"] == second["height"]:
            lat, lng = first["lat"], first["lng"]
        else:
            ratio = (target["height"] - first["height"]) / (second["height"] - first["height"])
            ratio = max(-0.75, min(1.75, ratio))
            lat = first["lat"] + ratio * (second["lat"] - first["lat"])
            lng = first["lng"] + ratio * (second["lng"] - first["lng"])
        method = "Extrapolacion por calle y altura"
        confidence = "MEDIA" if nearest["height_delta"] <= 300 else "BAJA"
    elif nearest["height_delta"] <= 250:
        lat, lng = nearest["lat"], nearest["lng"]
        method = "Vecino mas cercano por calle y altura"
        confidence = "BAJA"
    else:
        return None

    return {
        "lat": round(lat, 7),
        "lng": round(lng, 7),
        "confidence": confidence,
        "method": method,
        "reference": nearest,
        "height_delta": nearest["height_delta"],
        "matches": len(matches),
    }


def should_anchor_to_top_neighbor(row, neighbor, similarity):
    if similarity < 0.34:
        return False
    target_tokens = row_street_tokens(row)
    neighbor_tokens = row_street_tokens(neighbor)
    if not target_tokens or not neighbor_tokens:
        return False
    overlap = target_tokens & neighbor_tokens
    if len(overlap) < 2:
        return False
    return True


def geocode_candidates(row, args, bounds, cache, network_state):
    matches = []
    for order, query in enumerate(candidate_queries(row, args.max_geocode_candidates), start=1):
        cached = cache.get(query)
        if isinstance(cached, dict) and "error" in cached:
            # Error temporal guardado por una version anterior: se reintenta.
            cache.pop(query, None)
            cached = None
        if cached is None and not args.no_geocode_network:
            if (
                args.max_geocode_network_queries is not None
                and network_state["queries"] >= args.max_geocode_network_queries
            ):
                network_state["limit_reached"] = True
                break
            try:
                cached = geocode(query, bounds)
                cache[query] = cached
            except Exception as exc:
                cached = None
                cache.pop(query, None)
                print(f"Error temporal geolocalizando '{query}': {exc}")
            save_json(args.geocode_cache, cache)
            network_state["queries"] += 1
            time.sleep(args.geocode_delay)
        if not isinstance(cached, dict) or "lat" not in cached:
            continue
        lat = parse_coord(cached.get("lat"))
        lng = parse_coord(cached.get("lng"))
        if lat is None or lng is None or not in_bounds(lat, lng, bounds):
            continue
        matches.append(
            {
                "query": query,
                "lat": lat,
                "lng": lng,
                "display_name": cached.get("display_name", ""),
                "importance": cached.get("importance") or 0,
                "order": order,
            }
        )
    return matches


def choose_hybrid_prediction(ml_prediction, geocoder_matches):
    if not ml_prediction:
        return None
    output = dict(ml_prediction)
    output["ml_lat_sugerida"] = output["lat_sugerida"]
    output["ml_lng_sugerida"] = output["lng_sugerida"]
    output["consulta_geocoder"] = ""
    output["direccion_geocoder"] = ""
    output["distancia_ml_geocoder_km"] = ""
    output["metodo_geolocalizacion"] = output.get("metodo_base_ml") or "ML por vecinos textuales"
    output["verificacion_geocoder"] = "sin_candidato"
    if not geocoder_matches:
        return output

    for match in geocoder_matches:
        match["distance_to_ml"] = haversine_km(
            output["ml_lat_sugerida"],
            output["ml_lng_sugerida"],
            match["lat"],
            match["lng"],
        )
    best = min(
        geocoder_matches,
        key=lambda item: (
            item["distance_to_ml"],
            item["order"],
            -float(item.get("importance") or 0),
        ),
    )
    distance = best["distance_to_ml"]
    output["consulta_geocoder"] = best["query"]
    output["direccion_geocoder"] = best["display_name"]
    output["distancia_ml_geocoder_km"] = round(distance, 3)
    if distance <= 1.2:
        output["lat_sugerida"] = round(best["lat"], 7)
        output["lng_sugerida"] = round(best["lng"], 7)
        output["metodo_geolocalizacion"] = "Geocoder verificado por ML"
        output["verificacion_geocoder"] = "acuerdo"
        if output["confianza"] == "BAJA":
            output["confianza"] = "MEDIA"
    elif output["confianza"] == "BAJA" and best["order"] <= 2:
        output["lat_sugerida"] = round(best["lat"], 7)
        output["lng_sugerida"] = round(best["lng"], 7)
        output["metodo_geolocalizacion"] = "Geocoder por direccion textual"
        output["verificacion_geocoder"] = "geocoder_preferido"
    else:
        output["metodo_geolocalizacion"] = "ML con geocoder divergente"
        output["verificacion_geocoder"] = "divergente"
    return output


def prepare_training_rows(rows):
    training = []
    for row in rows:
        lat, lng = parse_coord(row.get("lat")), parse_coord(row.get("lng"))
        if lat is None or lng is None or not feature_text(row):
            continue
        item = dict(row)
        item["_lat"] = lat
        item["_lng"] = lng
        item["_manual"] = normalize_text(row.get("fuente")) in MANUAL_SOURCES
        training.append(item)
    return training


def prepare_targets(unresolved_rows, call_rows):
    targets = {}
    for origin, rows in [("pendiente", unresolved_rows), ("llamar_vecino", call_rows)]:
        for row in rows:
            key = clean_key(row.get("ticket") or row.get("id"))
            if not key:
                continue
            item = dict(row)
            item["_origin"] = origin
            targets[key] = item
    return list(targets.values())


def prepare_classification_training(source_rows, call_rows):
    examples = []
    for row in source_rows:
        if parse_coord(row.get("lat")) is None or parse_coord(row.get("lng")) is None:
            continue
        if classification_feature_text(row):
            examples.append((dict(row), 0))
    for row in call_rows:
        if classification_feature_text(row):
            examples.append((dict(row), 1))
    return examples


def fit_call_classifier(examples, threshold=0.50, review_threshold=0.25):
    texts = [classification_feature_text(row) for row, _label in examples]
    labels = np.array([label for _row, label in examples])
    vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), min_df=1, sublinear_tf=True)
    matrix = vectorizer.fit_transform(texts)
    classifier = LogisticRegression(class_weight="balanced", C=2.0, max_iter=2000, random_state=42)
    folds = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    probabilities = cross_val_predict(
        classifier,
        matrix,
        labels,
        cv=folds,
        method="predict_proba",
    )[:, 1]
    predicted = (probabilities >= threshold).astype(int)
    precision, recall, f1, _support = precision_recall_fscore_support(
        labels, predicted, average="binary", zero_division=0
    )
    classifier.fit(matrix, labels)
    return {
        "vectorizer": vectorizer,
        "classifier": classifier,
        "threshold": threshold,
        "review_threshold": review_threshold,
        "metrics": {
            "examples": len(examples),
            "positive_call_examples": int(labels.sum()),
            "negative_geolocatable_examples": int((labels == 0).sum()),
            "threshold": threshold,
            "review_threshold": review_threshold,
            "precision": round(float(precision), 3),
            "recall": round(float(recall), 3),
            "f1": round(float(f1), 3),
            "roc_auc": round(float(roc_auc_score(labels, probabilities)), 3),
        },
    }


def classify_targets(classifier_model, rows):
    texts = [classification_feature_text(row) for row in rows]
    matrix = classifier_model["vectorizer"].transform(texts)
    probabilities = classifier_model["classifier"].predict_proba(matrix)[:, 1]
    output = []
    for row, probability in zip(rows, probabilities):
        result = dict(row)
        result["ticket"] = clean_key(row.get("ticket"))
        result["probabilidad_llamar_vecino"] = round(float(probability), 4)
        if probability >= classifier_model["threshold"]:
            result["clasificacion_ml"] = "LLAMAR_AL_VECINO"
            result["motivo_clasificacion"] = (
                "La direccion y descripcion se parecen fuertemente a casos que requirieron mas precision."
            )
        elif probability >= classifier_model["review_threshold"]:
            result["clasificacion_ml"] = "REVISAR_POSIBLE_LLAMADA"
            result["motivo_clasificacion"] = (
                "El modelo detecto informacion ambigua. Revisar antes de intentar una coordenada."
            )
        else:
            result["clasificacion_ml"] = "GEOLOCALIZABLE"
            result["motivo_clasificacion"] = (
                "Hay informacion textual suficiente para intentar una geolocalizacion."
            )
        output.append(result)
    return output


def fit_model(training_rows):
    vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), min_df=1, sublinear_tf=True)
    matrix = vectorizer.fit_transform([feature_text(row) for row in training_rows])
    neighbors = NearestNeighbors(metric="cosine", algorithm="brute")
    neighbors.fit(matrix)
    return {"vectorizer": vectorizer, "neighbors": neighbors, "training_rows": training_rows, "matrix": matrix}


def confidence_label(top_similarity, dispersion_km, manual_neighbors):
    if top_similarity >= 0.72 and dispersion_km <= 0.6 and manual_neighbors >= 1:
        return "ALTA"
    if top_similarity >= 0.48 and dispersion_km <= 1.8:
        return "MEDIA"
    return "BAJA"


def predict_one(model, row, neighbor_count=5, exclude_key=None):
    vector = model["vectorizer"].transform([feature_text(row)])
    total = len(model["training_rows"])
    requested = min(total, neighbor_count + (1 if exclude_key else 0))
    distances, indices = model["neighbors"].kneighbors(vector, n_neighbors=requested)
    candidates = []
    for distance, index in zip(distances[0], indices[0]):
        neighbor = model["training_rows"][int(index)]
        if exclude_key and clean_key(neighbor.get("ticket") or neighbor.get("id")) == exclude_key:
            continue
        similarity = max(0.0, 1.0 - float(distance))
        candidates.append((neighbor, similarity))
        if len(candidates) == neighbor_count:
            break
    if not candidates:
        return None

    top_neighbor, top_similarity = candidates[0]
    manual_neighbors = sum(1 for neighbor, _ in candidates if neighbor["_manual"])
    height_prediction = predict_by_street_height(row, model["training_rows"], exclude_key=exclude_key)
    if height_prediction:
        reference = height_prediction["reference"]["row"]
        return {
            "lat_sugerida": height_prediction["lat"],
            "lng_sugerida": height_prediction["lng"],
            "confianza": height_prediction["confidence"],
            "similitud_maxima": round(top_similarity, 4),
            "dispersion_vecinos_km": 0.0,
            "vecinos_manuales": manual_neighbors,
            "ticket_vecino_principal": clean_key(reference.get("ticket") or reference.get("id")),
            "direccion_vecino_principal": reference.get("direccion_corregida") or reference.get("direccion", ""),
            "fuente_vecino_principal": reference.get("fuente", ""),
            "anclado_vecino_principal": "",
            "anclado_altura": "SI",
            "metodo_base_ml": height_prediction["method"],
            "altura_referencia_delta": height_prediction["height_delta"],
            "coincidencias_misma_calle": height_prediction["matches"],
        }

    weights = np.array([(similarity**3) * (1.25 if neighbor["_manual"] else 1.0) + 1e-9 for neighbor, similarity in candidates])
    lats = np.array([neighbor["_lat"] for neighbor, _ in candidates])
    lngs = np.array([neighbor["_lng"] for neighbor, _ in candidates])
    predicted_lat = float(np.average(lats, weights=weights))
    predicted_lng = float(np.average(lngs, weights=weights))
    dispersion = float(
        np.average(
            [haversine_km(predicted_lat, predicted_lng, lat, lng) for lat, lng in zip(lats, lngs)],
            weights=weights,
        )
    )
    anchored = should_anchor_to_top_neighbor(row, top_neighbor, top_similarity)
    if anchored:
        predicted_lat = top_neighbor["_lat"]
        predicted_lng = top_neighbor["_lng"]
        dispersion = 0.0
    return {
        "lat_sugerida": round(predicted_lat, 7),
        "lng_sugerida": round(predicted_lng, 7),
        "confianza": "MEDIA" if anchored else confidence_label(top_similarity, dispersion, manual_neighbors),
        "similitud_maxima": round(top_similarity, 4),
        "dispersion_vecinos_km": round(dispersion, 3),
        "vecinos_manuales": manual_neighbors,
        "ticket_vecino_principal": clean_key(top_neighbor.get("ticket") or top_neighbor.get("id")),
        "direccion_vecino_principal": top_neighbor.get("direccion_corregida") or top_neighbor.get("direccion", ""),
        "fuente_vecino_principal": top_neighbor.get("fuente", ""),
        "anclado_vecino_principal": "SI" if anchored else "",
        "anclado_altura": "",
    }


def evaluate_manual_rows(model):
    errors = []
    for row in model["training_rows"]:
        if not row["_manual"]:
            continue
        key = clean_key(row.get("ticket") or row.get("id"))
        prediction = predict_one(model, row, exclude_key=key)
        if not prediction:
            continue
        errors.append(haversine_km(row["_lat"], row["_lng"], prediction["lat_sugerida"], prediction["lng_sugerida"]))
    if not errors:
        return {"evaluated": 0}
    values = np.array(errors)
    return {
        "evaluated": len(errors),
        "median_error_km": round(float(np.median(values)), 3),
        "p75_error_km": round(float(np.percentile(values, 75)), 3),
        "p90_error_km": round(float(np.percentile(values, 90)), 3),
        "within_500m_percent": round(float(np.mean(values <= 0.5) * 100), 1),
        "within_1km_percent": round(float(np.mean(values <= 1.0) * 100), 1),
    }


def prediction_rows(model, targets, args=None, bounds=None, cache=None, network_state=None):
    output = []
    for row in targets:
        prediction = predict_one(model, row)
        if not prediction:
            continue
        if args is not None and bounds is not None and cache is not None and network_state is not None:
            prediction = choose_hybrid_prediction(
                prediction,
                geocode_candidates(row, args, bounds, cache, network_state),
            )
        result = {key: value for key, value in row.items() if not key.startswith("_")}
        result["ticket"] = clean_key(row.get("ticket"))
        result["grupo_origen"] = row["_origin"]
        result.update(prediction)
        result["accion_recomendada"] = (
            "Revisar en mapa y confirmar"
            if prediction["confianza"] in {"ALTA", "MEDIA"}
            else "No incorporar sin verificacion manual"
        )
        result["pregunta_sugerida_vecino"] = ""
        if row["_origin"] == "llamar_vecino":
            reference = prediction["direccion_vecino_principal"] or "la zona indicada en el reclamo"
            result["pregunta_sugerida_vecino"] = (
                "Confirmar nombre de calle, altura o esquina y barrio. "
                f"Referencia tentativa no confirmada: cerca de {reference}."
            )
        output.append(result)
    return output


def kmz_rows(predictions):
    rows = []
    for item in predictions:
        row = dict(item)
        row["lat"] = item["lat_sugerida"]
        row["lng"] = item["lng_sugerida"]
        row["fuente"] = f"Sugerencia ML {item['confianza']}"
        row["descripcion"] = (
            f"{item.get('descripcion', '')} | Confianza: {item['confianza']} | "
            f"Similitud: {item['similitud_maxima']} | Vecino: {item['ticket_vecino_principal']}"
        )
        rows.append(row)
    return rows


def run(args):
    source_rows, source_fields = read_csv(args.source_csv)
    unresolved_rows, _ = read_csv(args.unresolved_csv)
    call_rows, _ = read_csv(args.call_csv)
    manual_rows = [
        row
        for row in source_rows
        if normalize_text(row.get("fuente")) in MANUAL_SOURCES
        and parse_coord(row.get("lat")) is not None
        and parse_coord(row.get("lng")) is not None
    ]
    classification_examples = prepare_classification_training(source_rows, call_rows)
    call_classifier = fit_call_classifier(
        classification_examples,
        threshold=args.call_threshold,
        review_threshold=args.call_review_threshold,
    )
    classified_pending = classify_targets(call_classifier, unresolved_rows)
    predicted_calls = [
        row for row in classified_pending if row["clasificacion_ml"] == "LLAMAR_AL_VECINO"
    ]
    review_calls = [
        row for row in classified_pending if row["clasificacion_ml"] == "REVISAR_POSIBLE_LLAMADA"
    ]
    geolocatable_pending = [
        row for row in classified_pending if row["clasificacion_ml"] == "GEOLOCALIZABLE"
    ]
    targets = []
    for row in geolocatable_pending:
        item = dict(row)
        item["_origin"] = "pendiente_geolocalizable"
        targets.append(item)
    training_rows = prepare_training_rows(source_rows)
    model = fit_model(training_rows)
    bounds = {
        "lat_min": args.lat_min,
        "lat_max": args.lat_max,
        "lng_min": args.lng_min,
        "lng_max": args.lng_max,
    }
    geocode_cache = load_json(args.geocode_cache, {})
    network_state = {"queries": 0, "limit_reached": False}
    predictions = prediction_rows(model, targets, args, bounds, geocode_cache, network_state)

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    obsolete_path = output_dir / "predicciones_ml_llamar_vecino.csv"
    if obsolete_path.exists():
        obsolete_path.unlink()
    write_csv(output_dir / "tickets_corregidos_manualmente.csv", manual_rows, source_fields)
    write_csv(output_dir / "tickets_para_llamar_vecino.csv", call_rows)
    write_csv(output_dir / "clasificacion_ml_pendientes.csv", classified_pending)
    write_csv(output_dir / "nuevos_para_llamar_vecino_ml.csv", predicted_calls)
    write_csv(output_dir / "revisar_posible_llamada_ml.csv", review_calls)
    write_csv(output_dir / "geolocalizables_para_intentar_ml.csv", geolocatable_pending)
    write_csv(output_dir / "predicciones_ml_revision.csv", predictions)
    write_csv(output_dir / "predicciones_ml_alta_confianza.csv", [row for row in predictions if row["confianza"] == "ALTA"])
    generate_kmz(kmz_rows(predictions), output_dir / "predicciones_ml_revision.kmz", "Sugerencias ML para revision")
    model_path = output_dir / "modelo_geolocalizacion.joblib"
    joblib.dump(
        {
            "vectorizer": model["vectorizer"],
            "neighbors": model["neighbors"],
            "training_rows": model["training_rows"],
            "call_classifier": call_classifier["classifier"],
            "call_vectorizer": call_classifier["vectorizer"],
            "call_threshold": call_classifier["threshold"],
            "call_review_threshold": call_classifier["review_threshold"],
        },
        model_path,
    )

    counts = {level: sum(row["confianza"] == level for row in predictions) for level in ["ALTA", "MEDIA", "BAJA"]}
    report = {
        "created": date.today().isoformat(),
        "manual_confirmed_examples": len(manual_rows),
        "training_examples_with_coordinates": len(training_rows),
        "known_call_examples_used_for_training": len(call_rows),
        "pending_targets_classified": len(classified_pending),
        "new_call_recommendations": len(predicted_calls),
        "possible_call_reviews": len(review_calls),
        "geolocatable_targets": len(geolocatable_pending),
        "predictions": len(predictions),
        "confidence_counts": counts,
        "geocoder_verification_counts": {
            status: sum(row.get("verificacion_geocoder") == status for row in predictions)
            for status in ["acuerdo", "geocoder_preferido", "divergente", "sin_candidato"]
        },
        "geocoder_network_queries": network_state["queries"],
        "geocoder_network_limit_reached": network_state["limit_reached"],
        "call_classifier_validation": call_classifier["metrics"],
        "manual_leave_one_out_validation": evaluate_manual_rows(model),
        "warning": "Las coordenadas son sugerencias. Revisar en el mapa antes de incorporarlas a la base.",
    }
    (output_dir / "reporte_modelo.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return report


def run_neighbor_call_relocation(args):
    source_rows, source_fields = read_csv(args.source_csv)
    call_rows, _ = read_csv(args.call_csv)
    manual_rows = [
        row
        for row in source_rows
        if normalize_text(row.get("fuente")) in MANUAL_SOURCES
        and parse_coord(row.get("lat")) is not None
        and parse_coord(row.get("lng")) is not None
    ]
    training_rows = prepare_training_rows(source_rows)
    model = fit_model(training_rows)
    targets = []
    for row in call_rows:
        item = dict(row)
        item["_origin"] = "llamar_vecino_reintento"
        targets.append(item)

    bounds = {
        "lat_min": args.lat_min,
        "lat_max": args.lat_max,
        "lng_min": args.lng_min,
        "lng_max": args.lng_max,
    }
    geocode_cache = load_json(args.geocode_cache, {})
    network_state = {"queries": 0, "limit_reached": False}
    predictions = prediction_rows(model, targets, args, bounds, geocode_cache, network_state)
    for row in predictions:
        row["accion_recomendada"] = (
            "Solo incorporar si se confirma manualmente; este ticket estaba marcado para llamar al vecino."
        )

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    write_csv(output_dir / "tickets_para_llamar_vecino.csv", call_rows)
    write_csv(output_dir / "reintento_llamar_vecino_ml.csv", predictions)
    write_csv(
        output_dir / "reintento_llamar_vecino_confianza_media.csv",
        [row for row in predictions if row.get("confianza") in {"MEDIA", "ALTA"}],
    )
    generate_kmz(
        kmz_rows(predictions),
        output_dir / "reintento_llamar_vecino_ml.kmz",
        "Reintento ML para tickets Llamar al vecino",
    )
    counts = {level: sum(row.get("confianza") == level for row in predictions) for level in ["ALTA", "MEDIA", "BAJA"]}
    report = {
        "created": date.today().isoformat(),
        "manual_confirmed_examples": len(manual_rows),
        "training_examples_with_coordinates": len(training_rows),
        "call_targets": len(call_rows),
        "predictions": len(predictions),
        "confidence_counts": counts,
        "geocoder_verification_counts": {
            status: sum(row.get("verificacion_geocoder") == status for row in predictions)
            for status in ["acuerdo", "geocoder_preferido", "divergente", "sin_candidato"]
        },
        "geocoder_network_queries": network_state["queries"],
        "geocoder_network_limit_reached": network_state["limit_reached"],
        "warning": "Estos tickets siguen requiriendo confirmacion. Las coordenadas son solo sugerencias para revisar.",
    }
    (output_dir / "reporte_reintento_llamar_vecino.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return report


def build_parser():
    parser = argparse.ArgumentParser(description="Entrena un modelo local y sugiere coordenadas para tickets pendientes.")
    parser.add_argument("--source-csv", default="../outputs/reclamos_hidricos_geolocalizados_copia.csv")
    parser.add_argument("--unresolved-csv", default="../outputs/reclamos_faltantes_sin_ubicacion.csv")
    parser.add_argument("--call-csv", default="../outputs/reclamos_para_llamar_vecino.csv")
    parser.add_argument("--output-dir", default=f"../outputs/ml_geolocalizacion_{date.today().isoformat()}")
    parser.add_argument("--call-threshold", type=float, default=0.50)
    parser.add_argument("--call-review-threshold", type=float, default=0.25)
    parser.add_argument("--geocode-cache", default="../work/geocode_missing_copia_cache.json")
    parser.add_argument("--max-geocode-candidates", type=int, default=8)
    parser.add_argument("--max-geocode-network-queries", type=int, default=40)
    parser.add_argument("--geocode-delay", type=float, default=1.1)
    parser.add_argument("--no-geocode-network", action="store_true")
    parser.add_argument("--lat-min", type=float, default=-27.55)
    parser.add_argument("--lat-max", type=float, default=-27.30)
    parser.add_argument("--lng-min", type=float, default=-59.10)
    parser.add_argument("--lng-max", type=float, default=-58.85)
    parser.add_argument("--neighbor-call-mode", action="store_true")
    return parser


def main():
    args = build_parser().parse_args()
    result = run_neighbor_call_relocation(args) if args.neighbor_call_mode else run(args)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
