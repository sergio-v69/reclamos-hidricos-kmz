import csv
import json
import math
from pathlib import Path
from xml.sax.saxutils import escape

try:
    from safe_io import atomic_write_bytes, atomic_write_csv, kmz_bytes
except ImportError:  # importado como src.<modulo> desde las pruebas
    from src.safe_io import atomic_write_bytes, atomic_write_csv, kmz_bytes


def display_value(value):
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value or "")


def placemark(row):
    description = (
        f"<b>Ticket:</b> {escape(display_value(row.get('ticket')))}<br/>"
        f"<b>ID:</b> {escape(display_value(row.get('id')))}<br/>"
        f"<b>Fecha:</b> {escape(display_value(row.get('fecha')))}<br/>"
        f"<b>Estado:</b> {escape(display_value(row.get('estado')))}<br/>"
        f"<b>Problema:</b> {escape(display_value(row.get('problema')))}<br/>"
        f"<b>Direccion:</b> {escape(display_value(row.get('direccion')))}<br/>"
        f"<b>Descripcion del reclamo:</b> {escape(display_value(row.get('descripcion')))}<br/>"
        f"<b>Fuente:</b> {escape(display_value(row.get('fuente')))}"
    )
    name = escape(display_value(row.get("ticket")) or "Sin ticket")
    return f"""
    <Placemark>
      <name>{name}</name>
      <description><![CDATA[{description}]]></description>
      <Point><coordinates>{row['lng']},{row['lat']},0</coordinates></Point>
    </Placemark>"""


def generate_kmz(rows, kmz_path, name="Reclamos Hidricos geolocalizados"):
    mapped = [row for row in rows if row.get("lat") not in ("", None) and row.get("lng") not in ("", None)]
    kml = f"""<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2">
  <Document>
    <name>{escape(name)}</name>
    <description>{len(mapped)} reclamos geolocalizados.</description>
    {''.join(placemark(row) for row in mapped)}
  </Document>
</kml>
"""
    atomic_write_bytes(kmz_path, kmz_bytes(kml))
    return len(mapped)


def normalize_key(value):
    value = str(value or "").strip()
    return value[:-2] if value.endswith(".0") else value


def correction_key(correction):
    return normalize_key(correction.get("ticket") or correction.get("id"))


def row_key(row):
    return normalize_key(row.get("ticket") or row.get("id"))


def read_csv_rows(csv_path):
    with Path(csv_path).open("r", encoding="utf-8", newline="") as file:
        reader = csv.DictReader(file)
        return list(reader), list(reader.fieldnames or [])


def write_csv_rows(csv_path, fieldnames, rows):
    atomic_write_csv(csv_path, fieldnames, rows)


RESISTENCIA_BOUNDS = {"lat_min": -27.55, "lat_max": -27.30, "lng_min": -59.10, "lng_max": -58.85}


def parse_coordinate(value):
    if isinstance(value, bool):
        return None
    try:
        number = float(str(value).strip().replace(",", "."))
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def validate_corrections(corrections, bounds=None):
    """Revisa todas las correcciones antes de escribir. Devuelve {ticket: (lat, lng)} o lanza ValueError."""
    bounds = bounds or RESISTENCIA_BOUNDS
    if not isinstance(corrections, list):
        raise ValueError("El campo corrections debe ser una lista.")
    valid = {}
    problems = []
    for index, item in enumerate(corrections, start=1):
        if not isinstance(item, dict):
            problems.append(f"fila {index}: formato invalido")
            continue
        key = correction_key(item)
        label = key or f"fila {index}"
        if not key:
            problems.append(f"fila {index}: falta el numero de ticket")
            continue
        lat = parse_coordinate(item.get("lat"))
        lng = parse_coordinate(item.get("lng"))
        if lat is None or lng is None:
            problems.append(f"ticket {label}: coordenadas vacias o no numericas")
            continue
        if not (bounds["lat_min"] <= lat <= bounds["lat_max"] and bounds["lng_min"] <= lng <= bounds["lng_max"]):
            problems.append(f"ticket {label}: la coordenada ({lat}, {lng}) queda fuera del area de Resistencia")
            continue
        valid[key] = (lat, lng)
    if problems:
        shown = "; ".join(problems[:10])
        extra = f" (y {len(problems) - 10} mas)" if len(problems) > 10 else ""
        raise ValueError(f"No se guardo nada. Revise estas correcciones: {shown}{extra}.")
    return valid


def apply_corrections(csv_path, kmz_path, corrections):
    csv_path = Path(csv_path)
    coordinates = validate_corrections(corrections)
    rows, fieldnames = read_csv_rows(csv_path)

    correction_by_key = {correction_key(item): item for item in corrections if correction_key(item)}
    for field in ["direccion_corregida", "nota_correccion"]:
        if any(item.get(field) for item in corrections) and field not in fieldnames:
            fieldnames.append(field)
    updated = 0
    for row in rows:
        correction = correction_by_key.get(row_key(row))
        if not correction:
            continue
        lat, lng = coordinates[row_key(row)]
        row["lat"] = str(lat)
        row["lng"] = str(lng)
        if correction.get("direccion_corregida"):
            row["direccion_corregida"] = str(correction["direccion_corregida"]).strip()
        if correction.get("nota_correccion"):
            row["nota_correccion"] = str(correction["nota_correccion"]).strip()
        if "fuente" in row:
            row["fuente"] = "Correccion manual"
        updated += 1

    write_csv_rows(csv_path, fieldnames, rows)

    mapped = generate_kmz(rows, kmz_path)
    return {"updated": updated, "mapped": mapped, "csv": str(csv_path), "kmz": str(kmz_path)}


def sync_manual_corrections(source_csv, target_csv, target_kmz):
    source_rows, _source_fields = read_csv_rows(source_csv)
    target_rows, target_fields = read_csv_rows(target_csv)
    manual_by_key = {
        row_key(row): row
        for row in source_rows
        if row_key(row)
        and str(row.get("fuente", "")).strip().lower() == "correccion manual"
        and row.get("lat")
        and row.get("lng")
    }

    updated = 0
    for row in target_rows:
        source = manual_by_key.get(row_key(row))
        if not source:
            continue
        if row.get("lat") == source.get("lat") and row.get("lng") == source.get("lng"):
            continue
        row["lat"] = source["lat"]
        row["lng"] = source["lng"]
        if "fuente" in row:
            row["fuente"] = "Correccion manual"
        updated += 1

    if updated:
        write_csv_rows(target_csv, target_fields, target_rows)
    mapped = generate_kmz(target_rows, target_kmz)
    return {"updated": updated, "mapped": mapped, "csv": str(Path(target_csv)), "kmz": str(Path(target_kmz))}


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Aplica correcciones manuales de ubicacion al CSV y regenera KMZ.")
    parser.add_argument("csv_path")
    parser.add_argument("kmz_path")
    parser.add_argument("corrections_json")
    args = parser.parse_args()

    corrections = json.loads(Path(args.corrections_json).read_text(encoding="utf-8"))
    print(json.dumps(apply_corrections(args.csv_path, args.kmz_path, corrections), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
