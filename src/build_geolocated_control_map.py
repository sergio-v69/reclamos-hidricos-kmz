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
  <title>Control de tickets geolocalizados</title>
  <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
  <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
  <style>
    * { box-sizing: border-box; }
    html, body { height: 100%; margin: 0; }
    body { font-family: Arial, Helvetica, sans-serif; color: #17212b; background: #eef2f5; overflow: hidden; }
    .app { height: 100vh; display: grid; grid-template-rows: auto auto 1fr; }
    header {
      display: grid; grid-template-columns: minmax(260px, 1fr) auto; gap: 12px; align-items: center;
      padding: 10px 14px; color: #fff; background: #174c5f;
    }
    h1 { margin: 0; font-size: 18px; line-height: 1.2; }
    header p { margin: 3px 0 0; color: #d9edf2; font-size: 12px; }
    .filters { display: flex; gap: 7px; align-items: center; flex-wrap: wrap; justify-content: flex-end; }
    .address-search {
      display: flex; gap: 7px; align-items: center; padding: 8px 14px;
      background: #e8f1f4; border-bottom: 1px solid #cbd8de;
    }
    .address-search input { flex: 1; width: auto; min-width: 220px; }
    .address-search button { background: #174c5f; color: #fff; border-color: #174c5f; }
    .address-result { min-width: 0; color: #40545e; font-size: 12px; }
    select, input, button {
      height: 34px; border: 1px solid #c8d4da; border-radius: 4px; background: #fff;
      color: #17212b; font-size: 13px; padding: 0 9px;
    }
    input { width: 250px; }
    button { cursor: pointer; color: #174c5f; font-weight: 700; }
    button:disabled { cursor: wait; opacity: .65; }
    .main { min-height: 0; display: grid; grid-template-columns: 370px 1fr; }
    aside {
      min-height: 0; display: grid; grid-template-rows: auto auto 1fr;
      border-right: 1px solid #cbd5dc; background: #fff;
    }
    .stats { display: grid; grid-template-columns: repeat(3, 1fr); gap: 7px; padding: 10px; }
    .stat { border: 1px solid #d9e1e6; border-radius: 6px; padding: 8px; background: #f7fafb; }
    .stat b { display: block; font-size: 20px; color: #174c5f; }
    .stat span { display: block; margin-top: 3px; font-size: 11px; color: #61717b; }
    .legend {
      display: flex; gap: 13px; padding: 8px 11px; border-top: 1px solid #e2e8ec;
      border-bottom: 1px solid #e2e8ec; font-size: 12px;
    }
    .legend span { display: flex; align-items: center; gap: 5px; }
    .dot { width: 11px; height: 11px; border-radius: 50%; border: 1px solid rgba(0,0,0,.25); display: inline-block; }
    .results { min-height: 0; overflow-y: auto; }
    .ticket {
      width: 100%; min-height: 78px; padding: 9px 11px; border: 0; border-bottom: 1px solid #e2e8ec;
      border-radius: 0; text-align: left; background: #fff; color: #17212b; font-weight: 400;
    }
    .ticket:hover, .ticket.active { background: #edf6f8; }
    .ticket-top { display: flex; align-items: center; gap: 7px; }
    .ticket-number { font-weight: 700; }
    .badge { margin-left: auto; padding: 2px 5px; border-radius: 3px; font-size: 10px; font-weight: 700; color: #fff; }
    .address { margin-top: 5px; font-size: 12px; color: #455660; line-height: 1.3; }
    .evidence { margin-top: 4px; font-size: 11px; color: #73828b; }
    #map { width: 100%; height: 100%; background: #dce4e8; }
    .marker {
      width: 18px; height: 18px; border-radius: 50%; border: 3px solid #fff;
      box-shadow: 0 1px 4px rgba(0,0,0,.45);
    }
    .popup { min-width: 300px; max-width: 430px; font-size: 12px; line-height: 1.4; }
    .popup h2 { margin: 0 0 7px; font-size: 16px; color: #174c5f; }
    .row { margin: 4px 0; }
    .label { font-weight: 700; }
    .reference-input {
      width: 100%; height: 34px; margin-top: 4px; border: 1px solid #aebdc5;
      background: #fff; color: #17212b;
    }
    .popup-actions { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; margin-top: 9px; }
    .popup-actions button { width: 100%; height: auto; min-height: 34px; padding: 6px 8px; }
    .move-button { border-color: #1f6682; background: #e9f4f8; color: #174c5f; }
    .test-button { border-color: #626c29; background: #f4f6df; color: #4e551d; }
    .save-button { grid-column: 1 / -1; border: 1px solid #126b49; background: #16865a; color: #fff; }
    .save-status { min-height: 18px; margin-top: 5px; color: #d9edf2; font-size: 12px; }
    @media (max-width: 820px) {
      header { grid-template-columns: 1fr; }
      .filters { justify-content: flex-start; }
      input { width: min(100%, 250px); }
      .main { grid-template-columns: 1fr; grid-template-rows: 44vh 1fr; }
      aside { border-right: 0; border-bottom: 1px solid #cbd5dc; }
    }
  </style>
</head>
<body>
  <div class="app">
    <header>
      <div>
        <h1>Control de tickets geolocalizados</h1>
        <p>Todos los tickets con coordenadas. Edita direccion, prueba ubicacion, mueve el punto y guarda cambios en CSV/KMZ.</p>
        <div id="saveStatus" class="save-status"></div>
      </div>
      <div class="filters">
        <select id="stateFilter" aria-label="Filtrar estado"><option value="">Todos los estados</option></select>
        <select id="sourceFilter" aria-label="Filtrar fuente"><option value="">Todas las fuentes</option></select>
        <input id="search" type="search" placeholder="Buscar ticket, direccion o descripcion" />
        <button id="fit" type="button">Ver todos</button>
      </div>
    </header>
    <div class="address-search">
      <input id="addressSearch" type="search" placeholder="Buscar/probar direccion en el mapa" />
      <button id="searchAddress" type="button">Buscar ubicacion</button>
      <span id="addressResult" class="address-result"></span>
    </div>
    <div class="main">
      <aside>
        <div class="stats">
          <div class="stat"><b id="visible">0</b><span>visibles</span></div>
          <div class="stat"><b id="total">0</b><span>geolocalizados</span></div>
          <div class="stat"><b id="manual">0</b><span>manuales</span></div>
        </div>
        <div class="legend">
          <span><i class="dot" style="background:#16865a"></i>Manual</span>
          <span><i class="dot" style="background:#2276b9"></i>Automatica</span>
          <span><i class="dot" style="background:#d69b12"></i>Editando</span>
        </div>
        <div id="results" class="results"></div>
      </aside>
      <div id="map"></div>
    </div>
  </div>
  <script>
    const TICKETS = __DATA__;
    const API_ORIGIN = window.location.protocol.startsWith("http")
      ? window.location.origin
      : "http://127.0.0.1:18765";
    const GEOCODE_ENDPOINT = API_ORIGIN + "/api/test-geocode";
    const APPLY_ENDPOINT = API_ORIGIN + "/api/apply-corrections";
    const REVERSE_ENDPOINT = API_ORIGIN + "/api/reverse-geocode";
    const map = L.map("map", { preferCanvas: true }).setView([-27.45, -58.99], 12);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: "&copy; OpenStreetMap"
    }).addTo(map);
    const layer = L.layerGroup().addTo(map);
    const results = document.getElementById("results");
    const markerByTicket = new Map();
    let addressMarker = null;
    let visibleRows = [];

    function escapeHtml(value) {
      return String(value ?? "").replace(/[&<>"']/g, char => ({
        "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#039;"
      }[char]));
    }

    function setStatus(text, isError = false) {
      const node = document.getElementById("saveStatus");
      node.textContent = text;
      node.style.color = isError ? "#ffd2d2" : "#d9edf2";
    }

    function isManual(row) {
      return String(row.fuente || "").toLowerCase().includes("manual");
    }

    function colorFor(row) {
      if (row.edited || row.manuallyMoved) return "#d69b12";
      return isManual(row) ? "#16865a" : "#2276b9";
    }

    function markerIcon(row) {
      return L.divIcon({
        className: "",
        html: `<div class="marker" style="background:${colorFor(row)}"></div>`,
        iconSize: [18, 18],
        iconAnchor: [9, 9],
        popupAnchor: [0, -10]
      });
    }

    function updateReference(ticket, value) {
      const row = TICKETS.find(item => String(item.ticket) === String(ticket));
      if (row) row.referenceAddress = value;
    }

    async function postJson(url, payload) {
      const response = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      });
      const data = await response.json();
      if (!response.ok || !data.ok) throw new Error(data.error || `HTTP ${response.status}`);
      return data;
    }

    async function updateReferenceFromCoordinates(row, marker) {
      try {
        const payload = await postJson(REVERSE_ENDPOINT, { lat: row.lat, lng: row.lng });
        row.referenceAddress = payload.reference_address || row.referenceAddress || "";
        marker.bindPopup(popupHtml(row)).openPopup();
        setStatus(`Direccion de referencia actualizada para ticket ${row.ticket}.`);
      } catch (error) {
        setStatus(`Punto movido. No se pudo obtener direccion: ${error.message}`, true);
      }
    }

    function enableMove(ticket) {
      const row = TICKETS.find(item => String(item.ticket) === String(ticket));
      const marker = markerByTicket.get(String(ticket));
      if (!row || !marker) return;
      marker.dragging.enable();
      row.manuallyMoved = true;
      row.edited = true;
      marker.setIcon(markerIcon(row));
      marker.bindPopup(popupHtml(row)).openPopup();
      setStatus(`Edicion activa para ticket ${ticket}. Arrastre el punto y luego guarde.`);
    }

    async function testReference(ticket, button) {
      const row = TICKETS.find(item => String(item.ticket) === String(ticket));
      if (!row) return;
      const input = document.getElementById(`reference-${ticket}`);
      const address = (input?.value || row.referenceAddress || "").trim();
      if (!address) {
        setStatus(`Ingrese una direccion para ticket ${ticket}.`, true);
        return;
      }
      button.disabled = true;
        button.textContent = "Buscando...";
      try {
        const payload = await postJson(GEOCODE_ENDPOINT, { address });
        if (!payload.found) throw new Error(payload.message || "No se encontro la direccion.");
        row.referenceAddress = address;
        row.lat = Number(Number(payload.lat).toFixed(7));
        row.lng = Number(Number(payload.lng).toFixed(7));
        row.edited = true;
        const marker = markerByTicket.get(String(ticket));
        if (marker) {
          marker.setLatLng([row.lat, row.lng]);
          marker.setIcon(markerIcon(row));
          marker.bindPopup(popupHtml(row)).openPopup();
        }
        map.setView([row.lat, row.lng], 18, { animate: true });
        setStatus(`Ticket ${ticket}: ubicacion encontrada. Revise el punto y guarde si corresponde.`);
      } catch (error) {
        setStatus(`No se pudo buscar/probar la direccion: ${error.message}`, true);
      } finally {
        button.disabled = false;
        button.textContent = "Buscar/probar ubicacion";
      }
    }

    async function searchAddressOnMap() {
      const input = document.getElementById("addressSearch");
      const result = document.getElementById("addressResult");
      const button = document.getElementById("searchAddress");
      const address = input.value.trim();
      if (!address) {
        result.textContent = "Ingrese una direccion.";
        return;
      }
      button.disabled = true;
      button.textContent = "Buscando...";
      result.textContent = "";
      try {
        const payload = await postJson(GEOCODE_ENDPOINT, { address });
        if (!payload.found) throw new Error(payload.message || "No se encontro la direccion.");
        if (addressMarker) map.removeLayer(addressMarker);
        addressMarker = L.marker([payload.lat, payload.lng], {
          icon: L.divIcon({
            className: "",
            html: '<div class="marker" style="background:#7c3aed;border-radius:3px"></div>',
            iconSize: [18, 18],
            iconAnchor: [9, 9]
          })
        })
          .bindPopup(
            `<div class="popup"><h2>Ubicacion buscada</h2>` +
            `<div class="row">${escapeHtml(payload.display_name || address)}</div>` +
            `<div class="row"><span class="label">Coordenadas:</span> ${payload.lat}, ${payload.lng}</div></div>`
          )
          .addTo(map);
        map.setView([payload.lat, payload.lng], 18, { animate: true });
        addressMarker.openPopup();
        result.textContent = payload.display_name || address;
      } catch (error) {
        result.textContent = error.message;
      } finally {
        button.disabled = false;
        button.textContent = "Buscar ubicacion";
      }
    }

    async function saveTicket(ticket, button) {
      const row = TICKETS.find(item => String(item.ticket) === String(ticket));
      if (!row) return;
      const input = document.getElementById(`reference-${ticket}`);
      const address = (input?.value || row.referenceAddress || row.direccion || "").trim();
      button.disabled = true;
      button.textContent = "Guardando...";
      try {
        const payload = await postJson(APPLY_ENDPOINT, {
          corrections: [{
            ticket: row.ticket,
            id: row.id,
            lat: row.lat,
            lng: row.lng,
            direccion_corregida: address,
            nota_correccion: "Revisado desde control de geolocalizados."
          }]
        });
        if (!payload.updated) throw new Error("No se encontro el ticket en la base.");
        row.referenceAddress = address;
        row.direccion_corregida = address;
        row.fuente = "Correccion manual";
        row.edited = false;
        row.manuallyMoved = false;
        const marker = markerByTicket.get(String(ticket));
        if (marker) marker.setIcon(markerIcon(row)).bindPopup(popupHtml(row)).openPopup();
        renderListOnly();
        updateStats();
        setStatus(`Ticket ${ticket} guardado en CSV/KMZ.`);
      } catch (error) {
        setStatus(`No se pudo guardar: ${error.message}`, true);
      } finally {
        button.disabled = false;
        button.textContent = "Guardar cambios";
      }
    }

    function popupHtml(row) {
      return `<div class="popup">
        <h2>Ticket ${escapeHtml(row.ticket)}</h2>
        <div class="row"><span class="label">Fecha:</span> ${escapeHtml(row.fecha)}</div>
        <div class="row"><span class="label">Estado:</span> ${escapeHtml(row.estado)}</div>
        <div class="row"><span class="label">Problema:</span> ${escapeHtml(row.problema)}</div>
        <div class="row"><span class="label">Direccion informada:</span> ${escapeHtml(row.direccion)}</div>
        <div class="row"><span class="label">Direccion corregida actual:</span> ${escapeHtml(row.direccion_corregida || "Sin correccion")}</div>
        <div class="row"><span class="label">Fuente:</span> ${escapeHtml(row.fuente)}</div>
        <div class="row"><span class="label">Coordenadas:</span> ${row.lat}, ${row.lng}</div>
        <div class="row"><span class="label">Descripcion:</span> ${escapeHtml(row.descripcion)}</div>
        <div class="row">
          <label class="label" for="reference-${escapeHtml(row.ticket)}">Direccion de referencia:</label>
          <input id="reference-${escapeHtml(row.ticket)}" class="reference-input" type="text"
            value="${escapeHtml(row.referenceAddress || row.direccion_corregida || row.direccion || "")}"
            data-input-action="updateReference" data-ticket="${escapeHtml(row.ticket)}" />
        </div>
        <div class="popup-actions">
          <button class="move-button" type="button" data-action="enableMove" data-ticket="${escapeHtml(row.ticket)}">Mover punto</button>
          <button class="test-button" type="button" data-action="testReference" data-ticket="${escapeHtml(row.ticket)}">Buscar/probar ubicacion</button>
          <button class="save-button" type="button" data-action="saveTicket" data-ticket="${escapeHtml(row.ticket)}">Guardar cambios</button>
        </div>
      </div>`;
    }

    function addOptions() {
      const states = [...new Set(TICKETS.map(row => row.estado || "Sin estado"))].sort();
      const sources = [...new Set(TICKETS.map(row => row.fuente || "Sin fuente"))].sort();
      const stateSelect = document.getElementById("stateFilter");
      const sourceSelect = document.getElementById("sourceFilter");
      states.forEach(value => {
        const option = document.createElement("option");
        option.value = value;
        option.textContent = value;
        stateSelect.appendChild(option);
      });
      sources.forEach(value => {
        const option = document.createElement("option");
        option.value = value;
        option.textContent = value;
        sourceSelect.appendChild(option);
      });
    }

    function matches(row) {
      const state = document.getElementById("stateFilter").value;
      const source = document.getElementById("sourceFilter").value;
      const query = document.getElementById("search").value.trim().toLowerCase();
      if (state && row.estado !== state) return false;
      if (source && row.fuente !== source) return false;
      if (!query) return true;
      return [
        row.ticket, row.id, row.fecha, row.estado, row.problema,
        row.direccion, row.direccion_corregida, row.descripcion, row.fuente
      ].join(" ").toLowerCase().includes(query);
    }

    function renderListOnly() {
      results.innerHTML = "";
      const fragment = document.createDocumentFragment();
      visibleRows.forEach(row => {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "ticket";
        button.innerHTML = `<div class="ticket-top">
          <i class="dot" style="background:${colorFor(row)}"></i>
          <span class="ticket-number">Ticket ${escapeHtml(row.ticket)}</span>
          <span class="badge" style="background:${colorFor(row)}">${escapeHtml(row.estado)}</span>
        </div>
        <div class="address">${escapeHtml(row.direccion_corregida || row.direccion || "Sin direccion")}</div>
        <div class="evidence">${escapeHtml(row.fuente)} · ${escapeHtml(row.problema)}</div>`;
        button.addEventListener("click", () => {
          document.querySelectorAll(".ticket.active").forEach(item => item.classList.remove("active"));
          button.classList.add("active");
          const marker = markerByTicket.get(String(row.ticket));
          if (marker) {
            map.setView(marker.getLatLng(), 17, { animate: true });
            marker.openPopup();
          }
        });
        fragment.appendChild(button);
      });
      results.appendChild(fragment);
    }

    function render() {
      visibleRows = TICKETS.filter(matches);
      layer.clearLayers();
      markerByTicket.clear();
      visibleRows.forEach(row => {
        const marker = L.marker([row.lat, row.lng], {
          icon: markerIcon(row),
          draggable: false
        }).bindPopup(popupHtml(row));
        marker.on("dragend", async () => {
          const position = marker.getLatLng();
          row.lat = Number(position.lat.toFixed(7));
          row.lng = Number(position.lng.toFixed(7));
          row.edited = true;
          row.manuallyMoved = true;
          marker.setIcon(markerIcon(row));
          await updateReferenceFromCoordinates(row, marker);
          renderListOnly();
        });
        marker.addTo(layer);
        markerByTicket.set(String(row.ticket), marker);
      });
      renderListOnly();
      updateStats();
      fitVisible();
    }

    function updateStats() {
      document.getElementById("visible").textContent = visibleRows.length;
      document.getElementById("total").textContent = TICKETS.length;
      document.getElementById("manual").textContent = TICKETS.filter(isManual).length;
    }

    function fitVisible() {
      if (!visibleRows.length) return;
      map.fitBounds(visibleRows.map(row => [row.lat, row.lng]), { padding: [28, 28], maxZoom: 16 });
    }

    document.getElementById("stateFilter").addEventListener("change", render);
    document.getElementById("sourceFilter").addEventListener("change", render);
    document.getElementById("search").addEventListener("input", render);
    document.getElementById("fit").addEventListener("click", fitVisible);
    document.getElementById("searchAddress").addEventListener("click", searchAddressOnMap);
    document.getElementById("addressSearch").addEventListener("keydown", event => {
      if (event.key === "Enter") searchAddressOnMap();
    });
    window.geoControl = { updateReference, enableMove, testReference, saveTicket };

    document.addEventListener("click", event => {
      const target = event.target && event.target.closest ? event.target.closest("[data-action]") : null;
      if (!target || target.disabled) return;
      const handler = window.geoControl[target.dataset.action];
      if (typeof handler === "function") handler(target.dataset.ticket, target);
    }, true);
    document.addEventListener("input", event => {
      const target = event.target;
      if (!target || !target.dataset || !target.dataset.inputAction) return;
      const handler = window.geoControl[target.dataset.inputAction];
      if (typeof handler === "function") handler(target.dataset.ticket, target.value);
    });
    addOptions();
    render();
  </script>
</body>
</html>
"""


def clean_value(value):
    value = "" if value is None else str(value).strip()
    return value[:-2] if value.endswith(".0") else value


def parse_number(value):
    return float(str(value).replace(",", "."))


def build_map(input_csv, output_html):
    tickets = []
    with Path(input_csv).open("r", encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file):
            if not row.get("lat") or not row.get("lng"):
                continue
            tickets.append(
                {
                    "excel_row": clean_value(row.get("excel_row")),
                    "id": clean_value(row.get("id")),
                    "ticket": clean_value(row.get("ticket")),
                    "fecha": clean_value(row.get("fecha")),
                    "estado": clean_value(row.get("estado")) or "Sin estado",
                    "direccion": clean_value(row.get("direccion")),
                    "direccion_corregida": clean_value(row.get("direccion_corregida")),
                    "problema": clean_value(row.get("problema")) or "Sin problema",
                    "descripcion": clean_value(row.get("descripcion")),
                    "fuente": clean_value(row.get("fuente")) or "Sin fuente",
                    "lat": parse_number(row.get("lat")),
                    "lng": parse_number(row.get("lng")),
                    "referenceAddress": clean_value(row.get("direccion_corregida")) or clean_value(row.get("direccion")),
                }
            )
    output_path = Path(output_html)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(output_path, fill_template(HTML_TEMPLATE, {"DATA": json_for_script(tickets)}))
    return {"tickets": len(tickets), "output": str(output_path)}


def main():
    parser = argparse.ArgumentParser(description="Genera mapa de control para todos los tickets geolocalizados.")
    parser.add_argument("input_csv")
    parser.add_argument("output_html")
    args = parser.parse_args()
    print(json.dumps(build_map(args.input_csv, args.output_html), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
