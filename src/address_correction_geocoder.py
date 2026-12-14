import csv
import json
import re
import time
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

from apply_location_corrections import generate_kmz
from build_interactive_map import build_map
from geocode_reclamos import geocode, in_bounds, parse_number

try:
    from safe_io import atomic_write_csv, atomic_write_text
except ImportError:  # importado como src.<modulo> desde las pruebas
    from src.safe_io import atomic_write_csv, atomic_write_text


def load_json(path, default):
    path = Path(path)
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path, data):
    atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=2))


def ticket_key(row):
    value = str(row.get("ticket") or row.get("id") or "").strip()
    return value[:-2] if value.endswith(".0") else value


def normalized_corrections(items):
    corrections = {}
    for item in items or []:
        key = str(item.get("ticket") or item.get("id") or "").strip()
        if key.endswith(".0"):
            key = key[:-2]
        corrected = str(item.get("correctedAddress") or "").strip()
        note = str(item.get("note") or "").strip()
        needs_precision = bool(item.get("needsPrecision"))
        if key and (corrected or note or needs_precision):
            corrections[key] = {
                "ticket": key,
                "id": str(item.get("id") or "").strip(),
                "correctedAddress": corrected,
                "note": note,
                "needsPrecision": needs_precision,
                "updatedAt": str(item.get("updatedAt") or "").strip(),
            }
    return corrections


def deleted_correction_keys(items):
    keys = set()
    for item in items or []:
        if isinstance(item, dict) and item.get("delete") is True:
            key = str(item.get("ticket") or item.get("id") or "").strip()
            if key.endswith(".0"):
                key = key[:-2]
            if key:
                keys.add(key)
    return keys


def save_address_corrections(path, items, allow_empty=False):
    """Agrega o actualiza correcciones sin borrar las demas.

    Solo se borra una correccion si llega explicitamente con "delete": true.
    Un envio vacio se rechaza (salvo allow_empty=True) para que nunca pueda vaciar el archivo.
    """
    if items is None:
        items = []
    if not isinstance(items, list):
        raise ValueError("El campo corrections debe ser una lista.")
    deletes = deleted_correction_keys(items)
    incoming = normalized_corrections(
        item for item in items if isinstance(item, dict) and item.get("delete") is not True
    )
    if not incoming and not deletes:
        if allow_empty:
            return {"saved": 0, "deleted": 0, "total": len(load_address_corrections(path)), "path": str(Path(path))}
        raise ValueError("No llego ninguna correccion para guardar. No se cambio nada.")
    merged = dict(load_address_corrections(path))
    merged.update(incoming)
    deleted = 0
    for key in deletes:
        if key not in incoming and merged.pop(key, None) is not None:
            deleted += 1
    save_json(path, merged)
    return {"saved": len(incoming), "deleted": deleted, "total": len(merged), "path": str(Path(path))}


def load_address_corrections(path):
    data = load_json(path, {})
    if isinstance(data, list):
        return normalized_corrections(data)
    return data


def row_needs_precision(row, corrections):
    correction = corrections.get(ticket_key(row), {})
    return correction.get("needsPrecision") or str(row.get("requiere_llamada_vecino", "")).strip().upper() == "SI"


def is_cached_error(value):
    return isinstance(value, dict) and value.get("error")


def user_facing_geocode_error(error):
    message = str(error)
    if "HTTP Error 503" in message or "Service Unavailable" in message:
        return "El servicio externo de geolocalizacion no esta disponible ahora. Reintente en unos minutos."
    if "HTTP Error 429" in message:
        return "El servicio externo limito las consultas por exceso de uso. Espere unos minutos y reintente."
    return message


def normalize_text(value):
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = text.casefold()
    replacements = {
        "pje": "pasaje",
        "avda": "avenida",
        "av.": "avenida",
        "av ": "avenida ",
        "gral": "general",
        "pte": "presidente",
    }
    for old, new in replacements.items():
        text = text.replace(old, new)
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def address_words(address):
    text = normalize_text(address)
    text = re.sub(r"\b\d+\b", " ", text)
    stopwords = {
        "al",
        "altura",
        "entre",
        "calle",
        "casa",
        "chacra",
        "ciudad",
        "dpto",
        "manzana",
        "mz",
        "parcela",
        "pasaje",
        "pc",
        "resistencia",
        "chaco",
        "argentina",
        "y",
    }
    words = [word for word in text.split() if len(word) > 2 and word not in stopwords]
    return words[:5]


def geocode_candidates(query, bounds, limit=8):
    params = {
        "q": query,
        "format": "jsonv2",
        "limit": limit,
        "addressdetails": 0,
        "bounded": 1,
        "countrycodes": "ar",
        "viewbox": f"{bounds['lng_min']},{bounds['lat_max']},{bounds['lng_max']},{bounds['lat_min']}",
    }
    url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "reclamos-hidricos-kmz/1.0",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        data = json.loads(response.read().decode("utf-8"))
    candidates = []
    for result in data:
        lat = parse_number(result.get("lat"))
        lng = parse_number(result.get("lon"))
        if lat is not None and lng is not None and in_bounds(lat, lng, bounds):
            candidates.append(
                {
                    "lat": lat,
                    "lng": lng,
                    "display_name": result.get("display_name", ""),
                    "importance": result.get("importance"),
                }
            )
    return candidates


def score_candidate(address, candidate):
    words = address_words(address)
    if not words:
        return 1
    display = normalize_text(candidate.get("display_name", ""))
    matches = sum(1 for word in words if word in display)
    return matches / max(len(words), 1)


def best_geocode_candidate(address, query, bounds):
    candidates = geocode_candidates(query, bounds)
    if not candidates:
        return None, []
    scored = sorted(
        ((score_candidate(address, candidate), candidate) for candidate in candidates),
        key=lambda item: (item[0], item[1].get("importance") or 0),
        reverse=True,
    )
    best_score, best = scored[0]
    if best_score < 0.5 and address_words(address):
        return None, candidates
    best = dict(best)
    best["match_score"] = round(best_score, 3)
    return best, candidates


def test_geocode_address(address, cache_path, bounds=None):
    bounds = bounds or {
        "lat_min": -27.55,
        "lat_max": -27.30,
        "lng_min": -59.10,
        "lng_max": -58.85,
    }
    address = str(address or "").strip()
    if not address:
        raise ValueError("Ingrese una direccion corregida para probar.")

    cache_path = Path(cache_path)
    query = f"{address}, Resistencia, Chaco, Argentina"
    cache_key = f"test-v2::{query}"
    cache = load_json(cache_path, {})
    if is_cached_error(cache.get(query)):
        cache.pop(query, None)
        save_json(cache_path, cache)
    if is_cached_error(cache.get(cache_key)):
        cache.pop(cache_key, None)
        save_json(cache_path, cache)
    from_cache = cache_key in cache
    if not from_cache:
        try:
            best, candidates = best_geocode_candidate(address, query, bounds)
            cache[cache_key] = {
                "best": best,
                "candidates": candidates,
            }
        except Exception as exc:
            return {
                "found": False,
                "query": query,
                "from_cache": False,
                "temporary_error": True,
                "message": user_facing_geocode_error(exc),
            }
        save_json(cache_path, cache)

    cached = cache.get(cache_key)
    if not cached:
        return {"found": False, "query": query, "from_cache": from_cache, "message": "No se encontro una ubicacion."}
    if is_cached_error(cached):
        return {
            "found": False,
            "query": query,
            "from_cache": from_cache,
            "temporary_error": True,
            "message": user_facing_geocode_error(cached["error"]),
        }
    if isinstance(cached, dict) and "best" in cached:
        best = cached.get("best")
        if not best:
            return {
                "found": False,
                "query": query,
                "from_cache": from_cache,
                "message": "No se encontro una coincidencia confiable con la calle ingresada.",
                "candidates": cached.get("candidates", []),
            }
        cached = best
    elif not isinstance(cached, dict):
        cached = geocode(query, bounds)

    lat = parse_number(cached.get("lat"))
    lng = parse_number(cached.get("lng"))
    if lat is None or lng is None or not in_bounds(lat, lng, bounds):
        return {"found": False, "query": query, "from_cache": from_cache, "message": "La ubicacion queda fuera del area esperada."}

    return {
        "found": True,
        "query": query,
        "from_cache": from_cache,
        "lat": lat,
        "lng": lng,
        "display_name": cached.get("display_name", ""),
        "importance": cached.get("importance"),
        "match_score": cached.get("match_score"),
    }


def write_unresolved(rows, unresolved_csv, corrections):
    unresolved_csv = Path(unresolved_csv)
    unresolved_csv.parent.mkdir(parents=True, exist_ok=True)
    unresolved = [
        row
        for row in rows
        if (not row.get("lat") or not row.get("lng")) and not row_needs_precision(row, corrections)
    ]
    base_fields = list(rows[0].keys()) if rows else []
    for field in ["direccion_corregida", "nota_correccion", "requiere_llamada_vecino"]:
        if field not in base_fields:
            base_fields.append(field)
    if "consulta_sugerida" not in base_fields:
        base_fields.append("consulta_sugerida")
    output_rows = []
    for row in unresolved:
        correction = corrections.get(ticket_key(row), {})
        output = {field: row.get(field, "") for field in base_fields}
        output["direccion_corregida"] = correction.get("correctedAddress", row.get("direccion_corregida", ""))
        output["nota_correccion"] = correction.get("note", row.get("nota_correccion", ""))
        output["requiere_llamada_vecino"] = "SI" if correction.get("needsPrecision") else row.get(
            "requiere_llamada_vecino", ""
        )
        output_rows.append(output)
    atomic_write_csv(unresolved_csv, base_fields, output_rows)
    return len(unresolved)


def write_needs_call_csv(rows, call_csv, corrections):
    call_csv = Path(call_csv)
    call_csv.parent.mkdir(parents=True, exist_ok=True)
    call_rows = [row for row in rows if not row.get("lat") or not row.get("lng") if row_needs_precision(row, corrections)]
    base_fields = list(rows[0].keys()) if rows else []
    for field in ["direccion_corregida", "nota_correccion", "requiere_llamada_vecino"]:
        if field not in base_fields:
            base_fields.append(field)
    output_rows = []
    for row in call_rows:
        correction = corrections.get(ticket_key(row), {})
        output = {field: row.get(field, "") for field in base_fields}
        output["direccion_corregida"] = correction.get("correctedAddress", row.get("direccion_corregida", ""))
        output["nota_correccion"] = correction.get("note", row.get("nota_correccion", ""))
        output["requiere_llamada_vecino"] = "SI"
        output_rows.append(output)
    atomic_write_csv(call_csv, base_fields, output_rows)
    return {"call_count": len(call_rows), "call_csv": str(call_csv)}


def refresh_needs_call_csv(source_csv, call_csv, corrections_path):
    corrections = load_address_corrections(corrections_path)
    with Path(source_csv).open("r", encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    return write_needs_call_csv(rows, call_csv, corrections)


def matched_location(address, cache, cache_path, bounds, delay):
    """Busca la direccion corregida con el mismo control de coincidencia de calle que "Probar".

    Devuelve (ubicacion, "") o (None, motivo). Los errores temporales no se guardan en la cache.
    """
    query = f"{address}, Resistencia, Chaco, Argentina"
    cache_key = f"test-v2::{query}"
    cached = cache.get(cache_key)
    if cached is None or is_cached_error(cached):
        try:
            best, candidates = best_geocode_candidate(address, query, bounds)
        except Exception as exc:
            cache.pop(cache_key, None)
            return None, f"Error temporal del servicio de mapas: {user_facing_geocode_error(exc)}"
        cached = {"best": best, "candidates": candidates}
        cache[cache_key] = cached
        save_json(cache_path, cache)
        time.sleep(delay)
    best = cached.get("best") if isinstance(cached, dict) else None
    if not best:
        if isinstance(cached, dict) and cached.get("candidates"):
            return None, "El mapa devolvio otra calle: no coincide con la direccion corregida."
        return None, "No se encontro la direccion corregida en el mapa."
    lat = parse_number(best.get("lat"))
    lng = parse_number(best.get("lng"))
    if lat is None or lng is None or not in_bounds(lat, lng, bounds):
        return None, "La ubicacion encontrada queda fuera de Resistencia."
    return {"lat": lat, "lng": lng}, ""


def geocode_corrected_addresses(
    csv_path,
    kmz_path,
    map_html_path,
    unresolved_csv,
    call_csv,
    corrections_path,
    cache_path,
    delay=1.1,
    bounds=None,
):
    bounds = bounds or {
        "lat_min": -27.55,
        "lat_max": -27.30,
        "lng_min": -59.10,
        "lng_max": -58.85,
    }
    csv_path = Path(csv_path)
    cache_path = Path(cache_path)
    corrections = load_address_corrections(corrections_path)
    cache = load_json(cache_path, {})

    with csv_path.open("r", encoding="utf-8", newline="") as file:
        reader = csv.DictReader(file)
        rows = list(reader)
        fieldnames = list(reader.fieldnames or [])

    for field in ["direccion_corregida", "nota_correccion"]:
        if field not in fieldnames:
            fieldnames.append(field)

    if "motivo_pendiente" not in fieldnames:
        fieldnames.append("motivo_pendiente")

    updated = 0
    attempted = 0
    pending = []
    for row in rows:
        if row.get("lat") and row.get("lng"):
            continue
        correction = corrections.get(ticket_key(row))
        if not correction or not correction.get("correctedAddress"):
            continue
        if correction.get("needsPrecision"):
            continue
        address = correction["correctedAddress"]
        row["direccion_corregida"] = address
        row["nota_correccion"] = correction.get("note", "")
        attempted += 1
        found, reason = matched_location(address, cache, cache_path, bounds, delay)
        if found:
            row["lat"] = str(found["lat"])
            row["lng"] = str(found["lng"])
            row["fuente"] = "Direccion corregida manual"
            row["motivo_pendiente"] = ""
            updated += 1
        else:
            row["motivo_pendiente"] = reason
            pending.append({"ticket": ticket_key(row), "motivo": reason})

    atomic_write_csv(csv_path, fieldnames, rows)

    mapped = generate_kmz(rows, kmz_path)
    build_map(csv_path, map_html_path, call_csv)
    call_result = write_needs_call_csv(rows, call_csv, corrections)
    unresolved = write_unresolved(rows, unresolved_csv, corrections)
    return {
        "attempted": attempted,
        "updated": updated,
        "pending": pending,
        "mapped": mapped,
        **call_result,
        "unresolved": unresolved,
        "csv": str(csv_path),
        "kmz": str(Path(kmz_path)),
        "map": str(Path(map_html_path)),
        "unresolved_csv": str(Path(unresolved_csv)),
    }
