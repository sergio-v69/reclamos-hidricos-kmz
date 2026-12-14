import argparse
import csv
import json
import re
from collections import defaultdict
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.neighbors import NearestNeighbors

try:
    from ml_geolocation import feature_text, haversine_km, normalize_text, parse_street_height
except ModuleNotFoundError:
    from src.ml_geolocation import feature_text, haversine_km, normalize_text, parse_street_height


OUTPUT_FIELDS = [
    "excel_row",
    "id",
    "ticket",
    "fecha",
    "estado",
    "direccion",
    "problema",
    "descripcion",
    "lat",
    "lng",
    "fuente",
    "direccion_corregida",
    "nota_correccion",
    "puntaje_chequeo",
    "nivel_chequeo",
    "motivo_chequeo",
    "consulta_sugerida",
    "ticket_vecino_similar",
    "direccion_vecino_similar",
    "similitud_texto",
    "distancia_vecino_km",
    "calle_detectada",
    "altura_detectada",
    "ticket_misma_calle_referencia",
    "distancia_misma_calle_km",
    "delta_altura_misma_calle",
]


WEAK_LOCATION_RE = re.compile(
    r"\b(?:mz|mza|manzana|pc|parcela|chacra|tira|sector|uf|unidad funcional|casa)\b",
    flags=re.I,
)


def clean(value):
    return str(value or "").strip()


def normalize_key(value):
    value = clean(value)
    return value[:-2] if value.endswith(".0") else value


def parse_float(value):
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None


def read_csv(path):
    with Path(path).open("r", encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def write_csv(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=OUTPUT_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def geolocated_rows(rows):
    prepared = []
    for row in rows:
        lat = parse_float(row.get("lat"))
        lng = parse_float(row.get("lng"))
        if lat is None or lng is None:
            continue
        item = dict(row)
        item["_lat"] = lat
        item["_lng"] = lng
        item["_key"] = normalize_key(row.get("ticket") or row.get("id"))
        item["_text"] = feature_text(row)
        parsed = parse_street_height(row.get("direccion_corregida") or row.get("direccion"))
        if parsed:
            item["_street"], item["_height"] = parsed.get("street", ""), parsed.get("height")
        else:
            item["_street"], item["_height"] = "", None
        prepared.append(item)
    return prepared


def nearest_text_neighbors(rows, n_neighbors=6):
    if len(rows) < 2:
        return {}
    texts = [row["_text"] or "sin texto" for row in rows]
    vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), min_df=1, sublinear_tf=True)
    matrix = vectorizer.fit_transform(texts)
    neighbors = NearestNeighbors(metric="cosine", algorithm="brute", n_neighbors=min(n_neighbors, len(rows)))
    neighbors.fit(matrix)
    distances, indices = neighbors.kneighbors(matrix)
    result = {}
    for row_index, row in enumerate(rows):
        candidates = []
        for distance, candidate_index in zip(distances[row_index], indices[row_index]):
            if candidate_index == row_index:
                continue
            other = rows[candidate_index]
            geo_distance = haversine_km(row["_lat"], row["_lng"], other["_lat"], other["_lng"])
            candidates.append(
                {
                    "row": other,
                    "similarity": round(max(0, 1 - float(distance)), 4),
                    "distance_km": round(geo_distance, 4),
                }
            )
        result[row["_key"]] = candidates
    return result


def same_street_index(rows):
    index = defaultdict(list)
    for row in rows:
        street = row.get("_street")
        height = row.get("_height")
        if street and height is not None:
            index[normalize_text(street)].append(row)
    return index


def nearest_same_street(row, street_index):
    street = normalize_text(row.get("_street"))
    height = row.get("_height")
    if not street or height is None:
        return None
    candidates = [
        other
        for other in street_index.get(street, [])
        if other["_key"] != row["_key"] and other.get("_height") is not None
    ]
    if not candidates:
        return None
    best = min(candidates, key=lambda other: abs(int(other["_height"]) - int(height)))
    return {
        "row": best,
        "height_delta": abs(int(best["_height"]) - int(height)),
        "distance_km": haversine_km(row["_lat"], row["_lng"], best["_lat"], best["_lng"]),
    }


def weak_address(row):
    text = " ".join([clean(row.get("direccion")), clean(row.get("direccion_corregida"))])
    return bool(WEAK_LOCATION_RE.search(text))


def score_row(row, text_neighbors, street_reference):
    score = 0
    reasons = []
    best_text = text_neighbors[0] if text_neighbors else None

    if best_text and best_text["similarity"] >= 0.65 and best_text["distance_km"] >= 2.0:
        score += 40
        reasons.append(
            f"Texto muy parecido al ticket {best_text['row']['_key']} pero a {best_text['distance_km']:.2f} km."
        )
    elif best_text and best_text["similarity"] >= 0.55 and best_text["distance_km"] >= 4.0:
        score += 30
        reasons.append(
            f"Texto parecido al ticket {best_text['row']['_key']} pero muy lejos ({best_text['distance_km']:.2f} km)."
        )

    if street_reference:
        delta = street_reference["height_delta"]
        distance = street_reference["distance_km"]
        if delta <= 250 and distance >= 1.2:
            score += 35
            reasons.append(
                f"Misma calle y altura cercana al ticket {street_reference['row']['_key']}, pero separado {distance:.2f} km."
            )
        elif delta <= 500 and distance >= 2.0:
            score += 25
            reasons.append(
                f"Misma calle con altura comparable al ticket {street_reference['row']['_key']}, distancia {distance:.2f} km."
            )

    source = normalize_text(row.get("fuente"))
    if weak_address(row):
        score += 15
        reasons.append("Direccion contiene manzana/parcela/chacra/casa u otra referencia imprecisa.")
    if "nominatim" in source and weak_address(row):
        score += 15
        reasons.append("Geolocalizacion automatica sobre direccion imprecisa.")
    if "no resuelto" in source:
        score += 25
        reasons.append("Fuente marcada como no resuelta aunque tiene coordenadas.")
    if not clean(row.get("direccion_corregida")) and "correccion manual" in source:
        score += 10
        reasons.append("Figura como correccion manual sin direccion corregida registrada.")

    if not reasons and best_text and best_text["similarity"] >= 0.75 and best_text["distance_km"] >= 1.0:
        score += 20
        reasons.append(
            f"Ticket muy parecido al {best_text['row']['_key']} con separacion moderada ({best_text['distance_km']:.2f} km)."
        )

    return score, reasons


def level_for(score):
    if score >= 70:
        return "ALTA"
    if score >= 45:
        return "MEDIA"
    return "BAJA"


def build_output_row(row, score, reasons, text_neighbors, street_reference):
    best_text = text_neighbors[0] if text_neighbors else None
    street_row = street_reference["row"] if street_reference else {}
    suggested = clean(row.get("direccion_corregida")) or clean(row.get("direccion"))
    if not suggested:
        suggested = clean(row.get("descripcion"))
    return {
        "excel_row": clean(row.get("excel_row")),
        "id": normalize_key(row.get("id")),
        "ticket": normalize_key(row.get("ticket")),
        "fecha": clean(row.get("fecha")),
        "estado": clean(row.get("estado")),
        "direccion": clean(row.get("direccion")),
        "problema": clean(row.get("problema")),
        "descripcion": clean(row.get("descripcion")),
        "lat": row["_lat"],
        "lng": row["_lng"],
        "fuente": clean(row.get("fuente")),
        "direccion_corregida": clean(row.get("direccion_corregida")),
        "nota_correccion": clean(row.get("nota_correccion")),
        "puntaje_chequeo": score,
        "nivel_chequeo": level_for(score),
        "motivo_chequeo": " | ".join(reasons),
        "consulta_sugerida": suggested,
        "ticket_vecino_similar": best_text["row"]["_key"] if best_text else "",
        "direccion_vecino_similar": clean(best_text["row"].get("direccion")) if best_text else "",
        "similitud_texto": best_text["similarity"] if best_text else "",
        "distancia_vecino_km": best_text["distance_km"] if best_text else "",
        "calle_detectada": clean(row.get("_street")),
        "altura_detectada": clean(row.get("_height")),
        "ticket_misma_calle_referencia": street_row.get("_key", ""),
        "distancia_misma_calle_km": round(street_reference["distance_km"], 4) if street_reference else "",
        "delta_altura_misma_calle": street_reference["height_delta"] if street_reference else "",
    }


def audit_quality(input_csv, output_csv, min_score=35):
    source_rows = read_csv(input_csv)
    rows = geolocated_rows(source_rows)
    text_neighbors_by_key = nearest_text_neighbors(rows)
    street_index = same_street_index(rows)
    suspicious = []
    for row in rows:
        text_neighbors = text_neighbors_by_key.get(row["_key"], [])
        street_reference = nearest_same_street(row, street_index)
        score, reasons = score_row(row, text_neighbors, street_reference)
        if score >= min_score:
            suspicious.append(build_output_row(row, score, reasons, text_neighbors, street_reference))
    suspicious.sort(key=lambda item: (-int(item["puntaje_chequeo"]), item["ticket"]))
    write_csv(output_csv, suspicious)
    summary = {
        "input": str(input_csv),
        "geolocalizados_analizados": len(rows),
        "para_chequear": len(suspicious),
        "min_score": min_score,
        "por_nivel": {
            level: sum(1 for row in suspicious if row["nivel_chequeo"] == level)
            for level in ["ALTA", "MEDIA", "BAJA"]
        },
        "output_csv": str(output_csv),
    }
    return summary


def audit_quality_all(input_csv, output_csv, suspicious_csv, min_score=35):
    source_rows = read_csv(input_csv)
    summary = audit_quality(input_csv, suspicious_csv, min_score)
    suspicious_by_key = {
        normalize_key(row.get("ticket") or row.get("id")): row
        for row in read_csv(suspicious_csv)
    }
    output_rows = []
    for row in source_rows:
        key = normalize_key(row.get("ticket") or row.get("id"))
        flagged = suspicious_by_key.get(key, {})
        output = dict(row)
        for field in OUTPUT_FIELDS:
            output.setdefault(field, "")
        for field in [
            "puntaje_chequeo",
            "nivel_chequeo",
            "motivo_chequeo",
            "consulta_sugerida",
            "ticket_vecino_similar",
            "direccion_vecino_similar",
            "similitud_texto",
            "distancia_vecino_km",
            "calle_detectada",
            "altura_detectada",
            "ticket_misma_calle_referencia",
            "distancia_misma_calle_km",
            "delta_altura_misma_calle",
        ]:
            if flagged.get(field):
                output[field] = flagged[field]
        if not output.get("consulta_sugerida"):
            output["consulta_sugerida"] = (
                clean(output.get("direccion_corregida"))
                or clean(output.get("direccion"))
                or clean(output.get("descripcion"))
            )
        output_rows.append(output)
    write_csv(output_csv, output_rows)
    summary["all_output_csv"] = str(output_csv)
    summary["total_tickets_en_revision"] = len(output_rows)
    return summary


def build_parser():
    parser = argparse.ArgumentParser(description="Detecta puntos geolocalizados que conviene chequear manualmente.")
    parser.add_argument("--input-csv", default="../outputs/reclamos_hidricos_geolocalizados_copia.csv")
    parser.add_argument("--output-csv", default="../outputs/reclamos_para_chequear_geolocalizacion.csv")
    parser.add_argument("--all-output-csv", default="")
    parser.add_argument("--summary-json", default="../outputs/resumen_chequeo_geolocalizacion.json")
    parser.add_argument("--min-score", type=int, default=35)
    return parser


def main():
    args = build_parser().parse_args()
    if args.all_output_csv:
        summary = audit_quality_all(args.input_csv, args.all_output_csv, args.output_csv, args.min_score)
    else:
        summary = audit_quality(args.input_csv, args.output_csv, args.min_score)
    Path(args.summary_json).write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({**summary, "summary_json": args.summary_json}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
