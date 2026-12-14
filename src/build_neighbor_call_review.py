import argparse
import csv
import json
from pathlib import Path

try:
    from safe_io import atomic_write_text
except ImportError:  # importado como src.<modulo> desde las pruebas
    from src.safe_io import atomic_write_text

try:
    from html_safe import fill_template, html_text, json_for_script
except ImportError:  # importado como src.<modulo> desde las pruebas
    from src.html_safe import fill_template, html_text, json_for_script


HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Revision de tickets para llamar al vecino</title>
  <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
  <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
  <style>
    * { box-sizing: border-box; }
    html, body { height: 100%; margin: 0; }
    body { font-family: Arial, Helvetica, sans-serif; color: #17212b; background: #eef3f1; overflow: hidden; }
    .app { height: 100vh; display: grid; grid-template-rows: auto 1fr; }
    header {
      display: grid; grid-template-columns: minmax(260px, 1fr) auto; gap: 12px; align-items: center;
      padding: 10px 14px; color: #fff; background: #254d46;
    }
    h1 { margin: 0; font-size: 18px; line-height: 1.2; }
    header p { margin: 4px 0 0; color: #e0efeb; font-size: 12px; }
    .tools { display: flex; gap: 7px; align-items: center; flex-wrap: wrap; justify-content: flex-end; }
    select, input, button {
      height: 34px; border: 1px solid #c8d4da; border-radius: 4px; background: #fff;
      color: #17212b; font-size: 13px; padding: 0 9px;
    }
    input { width: 270px; }
    button { cursor: pointer; color: #254d46; font-weight: 700; }
    button:disabled { cursor: wait; opacity: .65; }
    .main { min-height: 0; display: grid; grid-template-columns: 390px 1fr; }
    aside { min-height: 0; display: grid; grid-template-rows: auto auto 1fr; background: #fff; border-right: 1px solid #cbd8d5; }
    .stats { display: grid; grid-template-columns: repeat(3, 1fr); gap: 7px; padding: 10px; }
    .stat { border: 1px solid #d7e1df; border-radius: 6px; padding: 8px; background: #f7faf9; }
    .stat b { display: block; font-size: 20px; color: #254d46; }
    .stat span { display: block; margin-top: 3px; font-size: 11px; color: #61736f; }
    .legend { display: flex; gap: 12px; padding: 8px 11px; border-top: 1px solid #e1e8e6; border-bottom: 1px solid #e1e8e6; font-size: 12px; }
    .legend span { display: flex; align-items: center; gap: 5px; }
    .dot { width: 11px; height: 11px; border-radius: 50%; border: 1px solid rgba(0,0,0,.25); display: inline-block; }
    .list { min-height: 0; overflow-y: auto; }
    .ticket {
      width: 100%; min-height: 88px; padding: 9px 11px; border: 0; border-bottom: 1px solid #e1e8e6;
      border-radius: 0; text-align: left; background: #fff; color: #17212b; font-weight: 400;
    }
    .ticket:hover, .ticket.active { background: #ecf6f3; }
    .ticket-top { display: flex; align-items: center; gap: 7px; }
    .ticket-number { font-weight: 700; }
    .badge { margin-left: auto; padding: 2px 5px; border-radius: 3px; font-size: 10px; font-weight: 700; color: #fff; }
    .address { margin-top: 5px; font-size: 12px; color: #455b56; line-height: 1.3; }
    .summary { margin-top: 4px; font-size: 11px; color: #71837f; line-height: 1.25; }
    #map { width: 100%; height: 100%; background: #dce5e2; }
    .marker {
      width: 18px; height: 18px; border-radius: 50%; border: 3px solid #fff;
      box-shadow: 0 1px 4px rgba(0,0,0,.45);
    }
    .popup { min-width: 300px; max-width: 430px; font-size: 12px; line-height: 1.4; }
    .popup h2 { margin: 0 0 7px; font-size: 16px; color: #254d46; }
    .row { margin: 4px 0; }
    .label { font-weight: 700; }
    .reference-input { width: 100%; height: 34px; margin-top: 4px; border: 1px solid #aebdc5; background: #fff; color: #17212b; }
    .note { margin-top: 8px; padding: 7px; background: #fff4d6; border-left: 3px solid #d89b16; }
    .popup-actions { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; margin-top: 9px; }
    .popup-actions button { width: 100%; height: auto; min-height: 34px; padding: 6px 8px; }
    .move-button { border-color: #1f6682; background: #e9f4f8; color: #174c5f; }
    .test-button { border-color: #626c29; background: #f4f6df; color: #4e551d; }
    .approve-button { grid-column: 1 / -1; border-color: #126b49; background: #16865a; color: #fff; }
    .no-point { color: #8a470d; font-weight: 700; }
    .status { min-height: 18px; margin-top: 5px; color: #e0efeb; font-size: 12px; }
    @media (max-width: 820px) {
      header { grid-template-columns: 1fr; }
      .tools { justify-content: flex-start; }
      input { width: min(100%, 270px); }
      .main { grid-template-columns: 1fr; grid-template-rows: 46vh 1fr; }
      aside { border-right: 0; border-bottom: 1px solid #cbd8d5; }
    }
  </style>
</head>
<body>
  <div class="app">
    <header>
      <div>
        <h1>Revision de tickets para llamar al vecino</h1>
        <p>Control de casos marcados para pedir mas precision, con sugerencias generadas por el reintento ML.</p>
        <div id="status" class="status"></div>
      </div>
      <div class="tools">
        <select id="pointFilter" aria-label="Filtrar estado de punto">
          <option value="">Todos</option>
          <option value="with">Con punto sugerido</option>
          <option value="without">Sin punto sugerido</option>
        </select>
        <select id="confidenceFilter" aria-label="Filtrar confianza">
          <option value="">Todas las confianzas</option>
          <option value="MEDIA">Confianza media</option>
          <option value="BAJA">Confianza baja</option>
        </select>
        <input id="search" type="search" placeholder="Buscar ticket, calle o descripcion" />
        <button id="fit" type="button">Ver todos</button>
      </div>
    </header>
    <div class="main">
      <aside>
        <div class="stats">
          <div class="stat"><b id="visible">0</b><span>visibles</span></div>
          <div class="stat"><b id="withPoint">0</b><span>con punto</span></div>
          <div class="stat"><b id="withoutPoint">0</b><span>sin punto</span></div>
        </div>
        <div class="legend">
          <span><i class="dot" style="background:#d69b12"></i>Media</span>
          <span><i class="dot" style="background:#c7463b"></i>Baja</span>
          <span><i class="dot" style="background:#61736f"></i>Sin punto</span>
        </div>
        <div id="list" class="list"></div>
      </aside>
      <div id="map"></div>
    </div>
  </div>
  <script>
    const TICKETS = __DATA__;
    const API_ORIGIN = window.location.protocol.startsWith("http")
      ? window.location.origin
      : "http://127.0.0.1:18765";
    const APPROVE_ENDPOINT = API_ORIGIN + "/api/approve-ml-location";
    const REVERSE_ENDPOINT = API_ORIGIN + "/api/reverse-geocode";
    const GEOCODE_ENDPOINT = API_ORIGIN + "/api/test-geocode";
    const COLORS = { MEDIA: "#d69b12", BAJA: "#c7463b", "": "#61736f" };
    const map = L.map("map", { preferCanvas: true }).setView([-27.45, -58.99], 12);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: "&copy; OpenStreetMap"
    }).addTo(map);
    const layer = L.layerGroup().addTo(map);
    const list = document.getElementById("list");
    const markerByTicket = new Map();
    let visibleRows = [];

    function escapeHtml(value) {
      return String(value ?? "").replace(/[&<>"']/g, char => ({
        "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#039;"
      }[char]));
    }

    function setStatus(text, isError = false) {
      const node = document.getElementById("status");
      node.textContent = text;
      node.style.color = isError ? "#ffd2d2" : "#e0efeb";
    }

    function hasPoint(row) {
      return Number.isFinite(row.lat_sugerida) && Number.isFinite(row.lng_sugerida);
    }

    function markerIcon(confidence) {
      return L.divIcon({
        className: "",
        html: `<div class="marker" style="background:${COLORS[confidence] || COLORS.BAJA}"></div>`,
        iconSize: [18, 18],
        iconAnchor: [9, 9],
        popupAnchor: [0, -10]
      });
    }

    function popupHtml(row) {
      const pointWarning = hasPoint(row) ? "" : '<div class="row no-point">Todavia no tiene punto sugerido.</div>';
      const moveAction = hasPoint(row)
        ? `<button class="move-button" type="button" data-action="enableMove" data-ticket="${escapeHtml(row.ticket)}">Mover punto</button>`
        : "";
      const approveLabel = row.manuallyMoved
        ? "Guardar nueva ubicacion y aprobar geolocalizacion"
        : "Aprobar geolocalizacion";
      const approveAction = `<button class="approve-button" type="button"
          ${hasPoint(row) ? "" : "disabled"}
          data-action="approve" data-ticket="${escapeHtml(row.ticket)}">
          ${hasPoint(row) ? approveLabel : "Primero probar direccion"}
        </button>`;
      const actions = `<div class="popup-actions">
        ${moveAction}
        <button class="test-button" type="button" data-action="testReference" data-ticket="${escapeHtml(row.ticket)}">Probar direccion</button>
        ${approveAction}
      </div>`;
      return `<div class="popup">
        <h2>Ticket ${escapeHtml(row.ticket)}</h2>
        <div class="row"><span class="label">Fecha:</span> ${escapeHtml(row.fecha)}</div>
        <div class="row"><span class="label">Estado:</span> ${escapeHtml(row.estado)}</div>
        <div class="row"><span class="label">Problema:</span> ${escapeHtml(row.problema)}</div>
        <div class="row"><span class="label">Direccion informada:</span> ${escapeHtml(row.direccion || "Sin direccion")}</div>
        <div class="row"><span class="label">Direccion corregida:</span> ${escapeHtml(row.direccion_corregida || "Sin correccion")}</div>
        <div class="row"><span class="label">Descripcion:</span> ${escapeHtml(row.descripcion)}</div>
        <div class="row"><span class="label">Nota:</span> ${escapeHtml(row.nota_correccion || "Requiere llamada al vecino")}</div>
        <div class="row"><span class="label">Confianza reintento:</span> ${escapeHtml(row.confianza || "Sin punto")}</div>
        <div class="row"><span class="label">Metodo:</span> ${escapeHtml(row.metodo_geolocalizacion || "")}</div>
        <div class="row"><span class="label">Resultado prueba direccion:</span> ${escapeHtml(row.geocodeDisplay || "Sin prueba")}</div>
        <div class="row"><span class="label">Referencia ML:</span> ticket ${escapeHtml(row.ticket_vecino_principal || "")} ${escapeHtml(row.direccion_vecino_principal || "")}</div>
        <div class="row">
          <label class="label" for="reference-${escapeHtml(row.ticket)}">Direccion de referencia:</label>
          <input id="reference-${escapeHtml(row.ticket)}" class="reference-input" type="text"
            value="${escapeHtml(row.referenceAddress || row.direccion_corregida || row.direccion || "")}"
            data-input-action="updateReference" data-ticket="${escapeHtml(row.ticket)}" />
        </div>
        ${pointWarning}
        <div class="note">${escapeHtml(row.accion_recomendada || "Llamar al vecino para precisar ubicacion.")}</div>
        ${actions}
      </div>`;
    }

    function updateReference(ticket, value) {
      const row = TICKETS.find(item => String(item.ticket) === String(ticket));
      if (row) row.referenceAddress = value;
    }

    async function testReferenceAddress(ticket, button) {
      const row = TICKETS.find(item => String(item.ticket) === String(ticket));
      if (!row) return;
      const input = document.getElementById(`reference-${ticket}`);
      const address = (input?.value || row.referenceAddress || "").trim();
      if (!address) {
        setStatus(`Ingrese una direccion de referencia para ticket ${ticket}.`, true);
        return;
      }
      button.disabled = true;
      button.textContent = "Probando...";
      setStatus(`Probando direccion para ticket ${ticket}...`);
      try {
        const response = await fetch(GEOCODE_ENDPOINT, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ address })
        });
        const payload = await response.json();
        if (!response.ok || !payload.ok) throw new Error(payload.error || "No se pudo probar la direccion.");
        if (!payload.found) throw new Error(payload.message || "No se encontro la direccion.");
        row.referenceAddress = address;
        row.lat_sugerida = Number(Number(payload.lat).toFixed(7));
        row.lng_sugerida = Number(Number(payload.lng).toFixed(7));
        row.confianza = row.confianza || "MEDIA";
        row.manuallyMoved = true;
        row.geocodeDisplay = payload.display_name || payload.query || address;
        let marker = markerByTicket.get(String(ticket));
        if (!marker) {
          marker = L.marker([row.lat_sugerida, row.lng_sugerida], {
            icon: markerIcon(row.confianza),
            draggable: false
          }).addTo(layer);
          marker.on("dragend", async () => {
            const position = marker.getLatLng();
            row.lat_sugerida = Number(position.lat.toFixed(7));
            row.lng_sugerida = Number(position.lng.toFixed(7));
            row.manuallyMoved = true;
            await updateReferenceFromCoordinates(row, marker);
          });
          markerByTicket.set(String(ticket), marker);
        } else {
          marker.setLatLng([row.lat_sugerida, row.lng_sugerida]);
          marker.setIcon(markerIcon(row.confianza));
        }
        marker.bindPopup(popupHtml(row));
        map.setView([row.lat_sugerida, row.lng_sugerida], 18, { animate: true });
        marker.openPopup();
        setStatus(`Ticket ${ticket}: direccion encontrada. El punto fue movido; revise y apruebe si corresponde.`);
        document.getElementById("withPoint").textContent = TICKETS.filter(hasPoint).filter(matches).length;
        document.getElementById("withoutPoint").textContent = TICKETS.filter(row => !hasPoint(row)).filter(matches).length;
      } catch (error) {
        setStatus(`No se pudo probar la direccion: ${error.message}`, true);
      } finally {
        button.disabled = false;
        button.textContent = "Probar direccion";
      }
    }

    async function updateReferenceFromCoordinates(row, marker) {
      setStatus(`Buscando direccion de referencia para ticket ${row.ticket}...`);
      try {
        const response = await fetch(REVERSE_ENDPOINT, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ lat: row.lat_sugerida, lng: row.lng_sugerida })
        });
        const payload = await response.json();
        if (!response.ok || !payload.ok) throw new Error(payload.error || "No se pudo buscar la direccion.");
        row.referenceAddress = payload.reference_address || row.referenceAddress || "";
        marker.bindPopup(popupHtml(row));
        marker.openPopup();
        setStatus(`Direccion de referencia actualizada para ticket ${row.ticket}.`);
      } catch (error) {
        marker.bindPopup(popupHtml(row));
        marker.openPopup();
        setStatus(`Punto movido. No se pudo obtener direccion: ${error.message}`, true);
      }
    }

    function enableMove(ticket) {
      const row = TICKETS.find(item => String(item.ticket) === String(ticket));
      const marker = markerByTicket.get(String(ticket));
      if (!row || !marker) return;
      marker.dragging.enable();
      row.manuallyMoved = true;
      marker.bindPopup(popupHtml(row));
      marker.openPopup();
      setStatus(`Edicion activa para ticket ${ticket}. Arrastre el punto y despues apruebe.`);
    }

    async function approveLocation(ticket, button) {
      const row = TICKETS.find(item => String(item.ticket) === String(ticket));
      if (!row) return;
      if (!hasPoint(row)) {
        setStatus(`Primero pruebe una direccion o asigne un punto para ticket ${ticket}.`, true);
        return;
      }
      button.disabled = true;
      button.textContent = "Guardando...";
      try {
        const response = await fetch(APPROVE_ENDPOINT, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            ticket: row.ticket,
            lat: row.lat_sugerida,
            lng: row.lng_sugerida,
            confianza: row.confianza,
            direccion: row.direccion,
            reference_address: row.referenceAddress || row.direccion_corregida || row.direccion,
            ticket_vecino_principal: row.ticket_vecino_principal
          })
        });
        const payload = await response.json();
        if (!response.ok || !payload.ok) throw new Error(payload.error || "No se pudo guardar.");
        const index = TICKETS.indexOf(row);
        if (index >= 0) TICKETS.splice(index, 1);
        map.closePopup();
        render();
        setStatus(`Ticket ${ticket} aprobado e incorporado a la base geolocalizada.`);
      } catch (error) {
        button.disabled = false;
        button.textContent = row.manuallyMoved
          ? "Guardar nueva ubicacion y aprobar geolocalizacion"
          : "Aprobar geolocalizacion";
        setStatus(`No se pudo aprobar: ${error.message}`, true);
      }
    }

    function matches(row) {
      const pointFilter = document.getElementById("pointFilter").value;
      const confidence = document.getElementById("confidenceFilter").value;
      const query = document.getElementById("search").value.trim().toLowerCase();
      if (pointFilter === "with" && !hasPoint(row)) return false;
      if (pointFilter === "without" && hasPoint(row)) return false;
      if (confidence && row.confianza !== confidence) return false;
      if (!query) return true;
      return [
        row.ticket, row.id, row.fecha, row.estado, row.direccion, row.direccion_corregida,
        row.problema, row.descripcion, row.nota_correccion, row.ticket_vecino_principal,
        row.direccion_vecino_principal
      ].join(" ").toLowerCase().includes(query);
    }

    function fitVisible() {
      const points = visibleRows.filter(hasPoint).map(row => [row.lat_sugerida, row.lng_sugerida]);
      if (!points.length) return;
      map.fitBounds(points, { padding: [28, 28], maxZoom: 17 });
    }

    function render() {
      visibleRows = TICKETS.filter(matches);
      layer.clearLayers();
      markerByTicket.clear();
      list.innerHTML = "";
      const fragment = document.createDocumentFragment();
      visibleRows.forEach(row => {
        let marker = null;
        if (hasPoint(row)) {
          marker = L.marker([row.lat_sugerida, row.lng_sugerida], {
            icon: markerIcon(row.confianza),
            draggable: false
          }).bindPopup(popupHtml(row));
          marker.on("dragend", async () => {
            const position = marker.getLatLng();
            row.lat_sugerida = Number(position.lat.toFixed(7));
            row.lng_sugerida = Number(position.lng.toFixed(7));
            row.manuallyMoved = true;
            await updateReferenceFromCoordinates(row, marker);
          });
          marker.addTo(layer);
          markerByTicket.set(String(row.ticket), marker);
        }

        const button = document.createElement("button");
        button.type = "button";
        button.className = "ticket";
        const confidence = row.confianza || "SIN PUNTO";
        const color = hasPoint(row) ? (COLORS[row.confianza] || COLORS.BAJA) : COLORS[""];
        button.innerHTML = `<div class="ticket-top">
          <i class="dot" style="background:${color}"></i>
          <span class="ticket-number">Ticket ${escapeHtml(row.ticket)}</span>
          <span class="badge" style="background:${color}">${escapeHtml(confidence)}</span>
        </div>
        <div class="address">${escapeHtml(row.direccion_corregida || row.direccion || "Sin direccion")}</div>
        <div class="summary">${escapeHtml(row.problema || "")} · ${escapeHtml(row.descripcion || "")}</div>`;
        button.addEventListener("click", () => {
          document.querySelectorAll(".ticket.active").forEach(item => item.classList.remove("active"));
          button.classList.add("active");
          if (marker) {
            map.setView(marker.getLatLng(), 17, { animate: true });
            marker.openPopup();
          } else {
            L.popup()
              .setLatLng(map.getCenter())
              .setContent(popupHtml(row))
              .openOn(map);
          }
        });
        fragment.appendChild(button);
      });
      list.appendChild(fragment);
      document.getElementById("visible").textContent = visibleRows.length;
      document.getElementById("withPoint").textContent = visibleRows.filter(hasPoint).length;
      document.getElementById("withoutPoint").textContent = visibleRows.filter(row => !hasPoint(row)).length;
      fitVisible();
    }

    document.getElementById("pointFilter").addEventListener("change", render);
    document.getElementById("confidenceFilter").addEventListener("change", render);
    document.getElementById("search").addEventListener("input", render);
    document.getElementById("fit").addEventListener("click", fitVisible);
    window.neighborReview = { approve: approveLocation, enableMove, updateReference, testReference: testReferenceAddress };

    document.addEventListener("click", event => {
      const target = event.target && event.target.closest ? event.target.closest("[data-action]") : null;
      if (!target || target.disabled) return;
      const handler = window.neighborReview[target.dataset.action];
      if (typeof handler === "function") handler(target.dataset.ticket, target);
    }, true);
    document.addEventListener("input", event => {
      const target = event.target;
      if (!target || !target.dataset || !target.dataset.inputAction) return;
      const handler = window.neighborReview[target.dataset.inputAction];
      if (typeof handler === "function") handler(target.dataset.ticket, target.value);
    });
    render();
  </script>
</body>
</html>
"""


def clean_value(value):
    return str(value or "").strip()


def normalize_key(value):
    value = clean_value(value)
    return value[:-2] if value.endswith(".0") else value


def parse_number(value):
    text = clean_value(value).replace(",", ".")
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def read_csv(path):
    path = Path(path)
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def merge_rows(call_rows, prediction_rows):
    predictions = {
        normalize_key(row.get("ticket") or row.get("id")): row
        for row in prediction_rows
        if normalize_key(row.get("ticket") or row.get("id"))
    }
    tickets = []
    for row in call_rows:
        key = normalize_key(row.get("ticket") or row.get("id"))
        prediction = predictions.get(key, {})
        merged = {**row, **prediction}
        lat = parse_number(prediction.get("lat_sugerida"))
        lng = parse_number(prediction.get("lng_sugerida"))
        tickets.append(
            {
                "excel_row": clean_value(merged.get("excel_row")),
                "id": normalize_key(merged.get("id")),
                "ticket": key,
                "fecha": clean_value(merged.get("fecha")),
                "estado": clean_value(merged.get("estado")),
                "direccion": clean_value(merged.get("direccion")),
                "problema": clean_value(merged.get("problema")),
                "descripcion": clean_value(merged.get("descripcion")),
                "direccion_corregida": clean_value(merged.get("direccion_corregida")),
                "nota_correccion": clean_value(merged.get("nota_correccion")),
                "requiere_llamada_vecino": clean_value(merged.get("requiere_llamada_vecino")),
                "lat_sugerida": lat,
                "lng_sugerida": lng,
                "confianza": clean_value(prediction.get("confianza")),
                "similitud_maxima": clean_value(prediction.get("similitud_maxima")),
                "dispersion_vecinos_km": clean_value(prediction.get("dispersion_vecinos_km")),
                "ticket_vecino_principal": clean_value(prediction.get("ticket_vecino_principal")),
                "direccion_vecino_principal": clean_value(prediction.get("direccion_vecino_principal")),
                "metodo_geolocalizacion": clean_value(prediction.get("metodo_geolocalizacion")),
                "verificacion_geocoder": clean_value(prediction.get("verificacion_geocoder")),
                "accion_recomendada": clean_value(
                    prediction.get("accion_recomendada")
                    or "Llamar al vecino para precisar ubicacion."
                ),
                "referenceAddress": clean_value(
                    prediction.get("direccion_vecino_principal")
                    or merged.get("direccion_corregida")
                    or merged.get("direccion")
                ),
            }
        )
    return tickets


def build_review(call_csv, predictions_csv, output_html):
    tickets = merge_rows(read_csv(call_csv), read_csv(predictions_csv))
    output_path = Path(output_html)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(output_path, fill_template(HTML_TEMPLATE, {"DATA": json_for_script(tickets)}))
    return {
        "tickets": len(tickets),
        "with_point": sum(1 for row in tickets if row["lat_sugerida"] is not None and row["lng_sugerida"] is not None),
        "without_point": sum(1 for row in tickets if row["lat_sugerida"] is None or row["lng_sugerida"] is None),
        "output": str(output_path),
    }


def main():
    parser = argparse.ArgumentParser(description="Genera un HTML para revisar tickets marcados como llamar al vecino.")
    parser.add_argument("--call-csv", default="../outputs/reclamos_para_llamar_vecino.csv")
    parser.add_argument(
        "--predictions-csv",
        default="../outputs/ml_reintento_llamar_vecino_2026-06-07/reintento_llamar_vecino_ml.csv",
    )
    parser.add_argument(
        "--output-html",
        default="../outputs/ml_reintento_llamar_vecino_2026-06-07/revision_llamar_vecino.html",
    )
    args = parser.parse_args()
    print(json.dumps(build_review(args.call_csv, args.predictions_csv, args.output_html), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
