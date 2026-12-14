import csv
import json
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path


def normalize_key(value):
    value = str(value or "").strip()
    return value[:-2] if value.endswith(".0") else value


def read_rows(path):
    with Path(path).open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        return list(reader), list(reader.fieldnames or [])


def write_rows(path, rows, fieldnames):
    with Path(path).open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def remove_prediction(predictions_csv, ticket):
    rows, fieldnames = read_rows(predictions_csv)
    key = normalize_key(ticket)
    remaining = [row for row in rows if normalize_key(row.get("ticket") or row.get("id")) != key]
    removed = len(rows) - len(remaining)
    if removed:
        write_rows(predictions_csv, remaining, fieldnames)
    return {"removed": removed, "remaining": len(remaining)}


def append_approval(audit_csv, payload):
    audit_csv = Path(audit_csv)
    fieldnames = [
        "ticket",
        "lat",
        "lng",
        "confianza",
        "direccion",
        "ticket_vecino_principal",
        "approved_at",
    ]
    exists = audit_csv.exists() and audit_csv.stat().st_size > 0
    audit_csv.parent.mkdir(parents=True, exist_ok=True)
    with audit_csv.open("a", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        if not exists:
            writer.writeheader()
        writer.writerow(
            {
                "ticket": normalize_key(payload.get("ticket")),
                "lat": payload.get("lat"),
                "lng": payload.get("lng"),
                "confianza": payload.get("confianza", ""),
                "direccion": payload.get("reference_address") or payload.get("direccion", ""),
                "ticket_vecino_principal": payload.get("ticket_vecino_principal", ""),
                "approved_at": datetime.now(timezone.utc).isoformat(),
            }
        )


def mark_for_neighbor_call(corrections_path, payload):
    corrections_path = Path(corrections_path)
    if corrections_path.exists():
        corrections = json.loads(corrections_path.read_text(encoding="utf-8"))
    else:
        corrections = {}
    if isinstance(corrections, list):
        corrections = {
            normalize_key(item.get("ticket") or item.get("id")): item
            for item in corrections
            if normalize_key(item.get("ticket") or item.get("id"))
        }
    ticket = normalize_key(payload.get("ticket"))
    if not ticket:
        raise ValueError("Falta el numero de ticket.")
    previous = corrections.get(ticket, {})
    corrections[ticket] = {
        "ticket": ticket,
        "id": str(payload.get("id") or previous.get("id") or "").strip(),
        "correctedAddress": str(previous.get("correctedAddress") or "").strip(),
        "note": str(
            payload.get("note")
            or previous.get("note")
            or "Requiere llamada al vecino para precisar ubicacion."
        ).strip(),
        "needsPrecision": True,
        "updatedAt": datetime.now(timezone.utc).isoformat(),
    }
    corrections_path.parent.mkdir(parents=True, exist_ok=True)
    corrections_path.write_text(
        json.dumps(corrections, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return corrections[ticket]


def reverse_geocode(lat, lng):
    params = urllib.parse.urlencode(
        {
            "lat": lat,
            "lon": lng,
            "format": "jsonv2",
            "addressdetails": 1,
            "zoom": 18,
        }
    )
    request = urllib.request.Request(
        f"https://nominatim.openstreetmap.org/reverse?{params}",
        headers={
            "User-Agent": "reclamos-hidricos-kmz/1.0",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        data = json.loads(response.read().decode("utf-8"))
    address = data.get("address") or {}
    road = address.get("road") or address.get("pedestrian") or address.get("path") or ""
    number = address.get("house_number") or ""
    suburb = address.get("suburb") or address.get("neighbourhood") or address.get("quarter") or ""
    concise = " ".join(part for part in [road, number] if part).strip()
    if suburb and suburb.casefold() not in concise.casefold():
        concise = ", ".join(part for part in [concise, suburb] if part)
    return {
        "reference_address": concise or data.get("display_name") or f"{lat}, {lng}",
        "display_name": data.get("display_name", ""),
    }
