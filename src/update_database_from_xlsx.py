import argparse
import csv
import datetime as dt
import shutil
import unicodedata
from pathlib import Path

import openpyxl

try:
    from geocode_reclamos import display_date, parse_number
except ModuleNotFoundError:
    from src.geocode_reclamos import display_date, parse_number


FIELDNAMES = [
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
]


def clean(value):
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def normalize_key(value):
    value = clean(value)
    return value[:-2] if value.endswith(".0") else value


def normalize_header(value):
    text = unicodedata.normalize("NFKD", clean(value))
    return "".join(char for char in text if not unicodedata.combining(char)).casefold()


def parse_date(value):
    if isinstance(value, dt.datetime):
        return value
    if isinstance(value, dt.date):
        return dt.datetime.combine(value, dt.time())
    text = clean(value)
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d", "%d/%m/%Y %H:%M", "%d/%m/%Y"):
        try:
            return dt.datetime.strptime(text, fmt)
        except ValueError:
            pass
    return None


def read_csv(path):
    with Path(path).open("r", encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def write_csv(path, rows):
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=FIELDNAMES, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def source_rows(xlsx_path, sheet_name):
    workbook = openpyxl.load_workbook(xlsx_path, data_only=True)
    sheet = workbook[sheet_name] if sheet_name else workbook.active
    headers = [normalize_header(cell.value) for cell in sheet[1]]
    positions = {header: index for index, header in enumerate(headers) if header}

    required = {
        "id": "id",
        "no": "ticket",
        "fecha": "fecha",
        "estado": "estado",
        "direccion del ticket": "direccion",
        "problema": "problema",
        "descripcion": "descripcion",
        "lat": "lat",
        "lng": "lng",
    }
    missing = [header for header in required if header not in positions]
    if missing:
        raise SystemExit(f"Faltan columnas en la planilla: {', '.join(missing)}")

    rows = []
    for excel_row, values in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
        values = list(values)

        def value(header):
            index = positions[header]
            return values[index] if index < len(values) else None

        ticket = value("no")
        address = value("direccion del ticket")
        description = value("descripcion")
        if not ticket and not address and not description:
            continue

        lat = parse_number(value("lat"))
        lng = parse_number(value("lng"))
        valid_coords = (
            lat is not None
            and lng is not None
            and -27.55 <= lat <= -27.30
            and -59.10 <= lng <= -58.85
        )
        rows.append(
            {
                "excel_row": str(excel_row),
                "id": clean(value("id")),
                "ticket": clean(ticket),
                "fecha": display_date(value("fecha")),
                "estado": clean(value("estado")),
                "direccion": clean(address),
                "problema": clean(value("problema")),
                "descripcion": clean(description),
                "lat": str(lat) if valid_coords else "",
                "lng": str(lng) if valid_coords else "",
                "fuente": "Lat/Lng existentes" if valid_coords else "No resuelto",
                "direccion_corregida": "",
                "nota_correccion": "",
            }
        )
    return rows


def merge_rows(existing, source):
    by_id = {normalize_key(row.get("id")): row for row in existing if normalize_key(row.get("id"))}
    by_ticket = {
        normalize_key(row.get("ticket")): row
        for row in existing
        if normalize_key(row.get("ticket"))
    }
    merged = []
    added = []
    matched = set()

    for fresh in source:
        current = by_id.get(normalize_key(fresh.get("id")))
        if current is None:
            current = by_ticket.get(normalize_key(fresh.get("ticket")))
        if current is None:
            row = {field: clean(fresh.get(field)) for field in FIELDNAMES}
            merged.append(row)
            added.append(row.copy())
            continue

        row = current.copy()
        matched.add(id(current))
        for field in ("excel_row", "id", "ticket", "fecha", "estado", "problema", "descripcion"):
            if clean(fresh.get(field)):
                row[field] = clean(fresh[field])
        if not clean(row.get("direccion")):
            row["direccion"] = clean(fresh.get("direccion"))
        if not clean(row.get("lat")) and clean(fresh.get("lat")):
            row["lat"] = clean(fresh.get("lat"))
            row["lng"] = clean(fresh.get("lng"))
            row["fuente"] = clean(fresh.get("fuente"))
        merged.append({field: clean(row.get(field)) for field in FIELDNAMES})

    for row in existing:
        if id(row) not in matched:
            merged.append({field: clean(row.get(field)) for field in FIELDNAMES})
    return merged, added


def apply_geocoded_rows(rows, geocoded_rows):
    by_id = {normalize_key(row.get("id")): row for row in geocoded_rows if normalize_key(row.get("id"))}
    by_ticket = {
        normalize_key(row.get("ticket")): row
        for row in geocoded_rows
        if normalize_key(row.get("ticket"))
    }
    for row in rows:
        geocoded = by_id.get(normalize_key(row.get("id")))
        if geocoded is None:
            geocoded = by_ticket.get(normalize_key(row.get("ticket")))
        if geocoded is None:
            continue
        for field in ("lat", "lng", "fuente", "direccion_corregida", "nota_correccion"):
            if clean(geocoded.get(field)):
                row[field] = clean(geocoded[field])


def main(args):
    existing = read_csv(args.existing_csv)
    source = source_rows(args.xlsx, args.sheet)
    merged, added = merge_rows(existing, source)
    if args.new_geocoded_csv:
        geocoded_rows = read_csv(args.new_geocoded_csv)
        apply_geocoded_rows(merged, geocoded_rows)
        apply_geocoded_rows(added, geocoded_rows)

    output = Path(args.output_csv)
    if output.exists() and output.resolve() == Path(args.existing_csv).resolve():
        backup = output.with_name(f"{output.stem}_antes_actualizacion_{dt.date.today().isoformat()}{output.suffix}")
        if not backup.exists():
            shutil.copy2(output, backup)

    write_csv(output, merged)
    write_csv(args.new_rows_csv, added)

    cutoff = dt.datetime.fromisoformat(args.from_date)
    period_rows = [row for row in merged if (parse_date(row.get("fecha")) or dt.datetime.min) >= cutoff]
    write_csv(args.period_csv, period_rows)

    located = sum(bool(clean(row.get("lat")) and clean(row.get("lng"))) for row in merged)
    period_located = sum(bool(clean(row.get("lat")) and clean(row.get("lng"))) for row in period_rows)
    print(
        {
            "source_rows": len(source),
            "previous_rows": len(existing),
            "updated_rows": len(merged),
            "added_rows": len(added),
            "located": located,
            "period_rows": len(period_rows),
            "period_located": period_located,
        }
    )


def build_parser():
    parser = argparse.ArgumentParser()
    parser.add_argument("xlsx")
    parser.add_argument("existing_csv")
    parser.add_argument("output_csv")
    parser.add_argument("--sheet", default="Reclamos - Hidricos")
    parser.add_argument("--new-rows-csv", required=True)
    parser.add_argument("--new-geocoded-csv")
    parser.add_argument("--from-date", default="2026-05-01")
    parser.add_argument("--period-csv", required=True)
    return parser


if __name__ == "__main__":
    main(build_parser().parse_args())
