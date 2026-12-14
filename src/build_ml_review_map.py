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
  <title>Control de geolocalizaciones ML</title>
  <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
  <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
  <style>
    * { box-sizing: border-box; }
    html, body { height: 100%; margin: 0; }
    body { font-family: Arial, Helvetica, sans-serif; color: #17212b; background: #eef2f5; overflow: hidden; }
    .app { height: 100vh; display: grid; grid-template-rows: auto auto 1fr; }
    header {
      display: grid; grid-template-columns: minmax(240px, 1fr) auto; gap: 12px; align-items: center;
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
    input { width: 240px; }
    button { cursor: pointer; color: #174c5f; font-weight: 700; }
    button:disabled { cursor: wait; opacity: .65; }
    .retrain-button { background: #ffefc4; border-color: #d6a62b; color: #684d08; }
    .main { min-height: 0; display: grid; grid-template-columns: 350px 1fr; }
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
    .dot { width: 11px; height: 11px; border-radius: 50%; border: 1px solid rgba(0,0,0,.25); }
    .results { min-height: 0; overflow-y: auto; }
    .ticket {
      width: 100%; min-height: 74px; padding: 9px 11px; border: 0; border-bottom: 1px solid #e2e8ec;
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
    .popup { min-width: 280px; max-width: 390px; font-size: 12px; line-height: 1.4; }
    .popup h2 { margin: 0 0 7px; font-size: 16px; color: #174c5f; }
    .row { margin: 4px 0; }
    .label { font-weight: 700; }
    .reference-input {
      width: 100%; height: 34px; margin-top: 4px; border: 1px solid #aebdc5;
      background: #fff; color: #17212b;
    }
    .warning { margin-top: 8px; padding: 7px; background: #fff4d6; border-left: 3px solid #d89b16; }
    .approve-button {
      width: 100%; margin-top: 9px; border: 1px solid #126b49; background: #16865a;
      color: #fff; font-weight: 700;
    }
    .popup-actions { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; margin-top: 9px; }
    .popup-actions button { width: 100%; height: auto; min-height: 34px; padding: 6px 8px; }
    .move-button { border-color: #1f6682; background: #e9f4f8; color: #174c5f; }
    .call-button { border-color: #a65c16; background: #fff0dc; color: #8a470d; }
    .approve-button { grid-column: 1 / -1; margin-top: 0; }
    .approve-button:disabled { cursor: wait; opacity: .65; }
    .save-status { min-height: 18px; margin-top: 5px; color: #d9edf2; font-size: 12px; }
    @media (max-width: 800px) {
      header { grid-template-columns: 1fr; }
      .filters { justify-content: flex-start; }
      input { width: min(100%, 240px); }
      .main { grid-template-columns: 1fr; grid-template-rows: 42vh 1fr; }
      aside { border-right: 0; border-bottom: 1px solid #cbd5dc; }
    }
  </style>
</head>
<body>
  <div class="app">
    <header>
      <div>
        <h1>Control de geolocalizaciones reconocidas por ML</h1>
        <p>Revise cada sugerencia y apruebela solamente si la ubicacion es correcta.</p>
        <div id="saveStatus" class="save-status"></div>
      </div>
      <div class="filters">
        <select id="confidenceFilter" aria-label="Filtrar confianza">
          <option value="">Todas las confianzas</option>
          <option value="ALTA">Confianza alta</option>
          <option value="MEDIA">Confianza media</option>
          <option value="BAJA">Confianza baja</option>
        </select>
        <input id="search" type="search" placeholder="Buscar ticket, calle o descripcion" />
        <button id="fit" type="button">Ver todos</button>
        <button id="retrain" class="retrain-button" type="button">Relocalizar con datos manuales</button>
      </div>
    </header>
    <div class="address-search">
      <input id="addressSearch" type="search"
        placeholder="Buscar direccion: calle, altura o interseccion" />
      <button id="searchAddress" type="button">Buscar direccion</button>
      <span id="addressResult" class="address-result"></span>
    </div>
    <div class="main">
      <aside>
        <div class="stats">
          <div class="stat"><b id="visible">0</b><span>visibles</span></div>
          <div class="stat"><b id="high">0</b><span>confianza alta</span></div>
          <div class="stat"><b id="medium">0</b><span>confianza media</span></div>
        </div>
        <div class="legend">
          <span><i class="dot" style="background:#16865a"></i>Alta</span>
          <span><i class="dot" style="background:#d69b12"></i>Media</span>
          <span><i class="dot" style="background:#c7463b"></i>Baja</span>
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
    const APPROVE_ENDPOINT = API_ORIGIN + "/api/approve-ml-location";
    const CALL_ENDPOINT = API_ORIGIN + "/api/mark-ml-neighbor-call";
    const REVERSE_ENDPOINT = API_ORIGIN + "/api/reverse-geocode";
    const RETRAIN_ENDPOINT = API_ORIGIN + "/api/retrain-ml";
    const GEOCODE_ENDPOINT = API_ORIGIN + "/api/test-geocode";
    const COLORS = { ALTA: "#16865a", MEDIA: "#d69b12", BAJA: "#c7463b" };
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
      const question = row.pregunta_sugerida_vecino
        ? `<div class="row"><span class="label">Pregunta para el vecino:</span> ${escapeHtml(row.pregunta_sugerida_vecino)}</div>`
        : "";
      return `<div class="popup">
        <h2>Ticket ${escapeHtml(row.ticket)}</h2>
        <div class="row"><span class="label">Direccion informada:</span> ${escapeHtml(row.direccion || "Sin direccion")}</div>
        <div class="row"><span class="label">Direccion corregida:</span> ${escapeHtml(row.direccion_corregida || "Sin correccion")}</div>
        <div class="row"><span class="label">Descripcion:</span> ${escapeHtml(row.descripcion)}</div>
        <div class="row"><span class="label">Grupo:</span> ${escapeHtml(row.grupo_origen)}</div>
        <div class="row"><span class="label">Confianza:</span> ${escapeHtml(row.confianza)}</div>
        <div class="row"><span class="label">Coordenada sugerida:</span> ${row.lat_sugerida}, ${row.lng_sugerida}</div>
        <div class="row"><span class="label">Similitud maxima:</span> ${escapeHtml(row.similitud_maxima)}</div>
        <div class="row"><span class="label">Dispersion:</span> ${escapeHtml(row.dispersion_vecinos_km)} km</div>
        <div class="row"><span class="label">Metodo:</span> ${escapeHtml(row.metodo_geolocalizacion || "ML")}</div>
        <div class="row"><span class="label">Anclaje por altura:</span> ${escapeHtml(row.anclado_altura || "NO")}</div>
        <div class="row"><span class="label">Diferencia de altura referencia:</span> ${escapeHtml(row.altura_referencia_delta || "")}</div>
        <div class="row"><span class="label">Verificacion geocoder:</span> ${escapeHtml(row.verificacion_geocoder || "sin dato")}</div>
        <div class="row"><span class="label">Consulta geocoder:</span> ${escapeHtml(row.consulta_geocoder || "Sin candidato")}</div>
        <div class="row"><span class="label">Distancia ML/geocoder:</span> ${escapeHtml(row.distancia_ml_geocoder_km || "")} km</div>
        <div class="row"><span class="label">Ticket de referencia:</span> ${escapeHtml(row.ticket_vecino_principal)}</div>
        <div class="row">
          <label class="label" for="reference-${escapeHtml(row.ticket)}">Direccion de referencia:</label>
          <input id="reference-${escapeHtml(row.ticket)}" class="reference-input" type="text"
            value="${escapeHtml(row.referenceAddress || row.direccion_vecino_principal || "")}"
            data-input-action="updateReference" data-ticket="${escapeHtml(row.ticket)}" />
        </div>
        ${question}
        <div class="warning">${escapeHtml(row.accion_recomendada)}</div>
        <div class="popup-actions">
          <button class="move-button" type="button"
            data-action="enableMove" data-ticket="${escapeHtml(row.ticket)}">
            Mover punto
          </button>
          <button class="call-button" type="button"
            data-action="markCall" data-ticket="${escapeHtml(row.ticket)}">
            Llamar al vecino
          </button>
          <button class="approve-button" type="button"
            data-action="approve" data-ticket="${escapeHtml(row.ticket)}">
            ${row.manuallyMoved ? "Guardar nueva ubicacion y aprobar" : "Aprobar ubicacion"}
          </button>
        </div>
      </div>`;
    }

    function setStatus(message, error = false) {
      const status = document.getElementById("saveStatus");
      status.textContent = message;
      status.style.color = error ? "#ffd7d2" : "#d9edf2";
    }

    async function approveLocation(ticket, button) {
      const row = TICKETS.find(item => String(item.ticket) === String(ticket));
      if (!row) return;
      if (!confirm(`Aprobar la ubicacion sugerida del ticket ${ticket}?`)) return;
      button.disabled = true;
      button.textContent = "Guardando...";
      setStatus(`Guardando ticket ${ticket}...`);
      try {
        const response = await fetch(APPROVE_ENDPOINT, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            ticket: row.ticket,
            lat: row.lat_sugerida,
            lng: row.lng_sugerida,
            confianza: row.confianza,
            direccion: row.direccion_corregida || row.direccion,
            reference_address: row.referenceAddress || row.direccion_vecino_principal || row.direccion,
            ticket_vecino_principal: row.ticket_vecino_principal
          })
        });
        const payload = await response.json();
        if (!response.ok || !payload.ok) throw new Error(payload.error || "No se pudo guardar.");
        const index = TICKETS.indexOf(row);
        if (index >= 0) TICKETS.splice(index, 1);
        map.closePopup();
        render();
        setStatus(`Ticket ${ticket} incorporado. Quedan ${payload.remaining_predictions} sugerencias.`);
      } catch (error) {
        button.disabled = false;
        button.textContent = "Aprobar ubicacion";
        setStatus(`No se pudo aprobar: ${error.message}`, true);
      }
    }

    function enableMove(ticket) {
      const row = TICKETS.find(item => String(item.ticket) === String(ticket));
      const marker = markerByTicket.get(String(ticket));
      if (!row || !marker) return;
      marker.dragging.enable();
      row.manuallyMoved = true;
      marker.bindPopup(popupHtml(row)).openPopup();
      setStatus(`Arrastre el punto del ticket ${ticket}. Luego guarde y apruebe la nueva ubicacion.`);
    }

    function updateReference(ticket, value) {
      const row = TICKETS.find(item => String(item.ticket) === String(ticket));
      if (row) row.referenceAddress = value;
    }

    async function updateReferenceFromCoordinates(row, marker) {
      row.referenceAddress = `${row.lat_sugerida}, ${row.lng_sugerida}`;
      marker.bindPopup(popupHtml(row)).openPopup();
      setStatus(`Buscando direccion para la nueva ubicacion del ticket ${row.ticket}...`);
      try {
        const response = await fetch(REVERSE_ENDPOINT, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ lat: row.lat_sugerida, lng: row.lng_sugerida })
        });
        const payload = await response.json();
        if (!response.ok || !payload.ok) throw new Error(payload.error || "No se encontro una direccion.");
        row.referenceAddress = payload.reference_address;
        marker.bindPopup(popupHtml(row)).openPopup();
        setStatus(`Direccion de referencia actualizada. Puede editarla antes de aprobar.`);
      } catch (error) {
        marker.bindPopup(popupHtml(row)).openPopup();
        setStatus(`No se obtuvo la calle automaticamente. Edite la direccion de referencia.`, true);
      }
    }

    async function markNeighborCall(ticket, button) {
      const row = TICKETS.find(item => String(item.ticket) === String(ticket));
      if (!row) return;
      if (!confirm(`Mover el ticket ${ticket} al listado Llamar al vecino?`)) return;
      button.disabled = true;
      button.textContent = "Guardando...";
      setStatus(`Marcando ticket ${ticket} para llamar...`);
      try {
        const response = await fetch(CALL_ENDPOINT, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            ticket: row.ticket,
            note: "Requiere llamada al vecino para precisar ubicacion."
          })
        });
        const payload = await response.json();
        if (!response.ok || !payload.ok) throw new Error(payload.error || "No se pudo guardar.");
        const index = TICKETS.indexOf(row);
        if (index >= 0) TICKETS.splice(index, 1);
        map.closePopup();
        render();
        setStatus(`Ticket ${ticket} agregado a Llamar al vecino.`);
      } catch (error) {
        button.disabled = false;
        button.textContent = "Llamar al vecino";
        setStatus(`No se pudo guardar: ${error.message}`, true);
      }
    }

    async function retrainModel() {
      if (!confirm("Reentrenar y relocalizar usando todas las correcciones manuales guardadas?")) return;
      const button = document.getElementById("retrain");
      button.disabled = true;
      button.textContent = "Relocalizando...";
      setStatus("Entrenando nuevamente y recalculando los tickets pendientes...");
      try {
        const response = await fetch(RETRAIN_ENDPOINT, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({})
        });
        const payload = await response.json();
        if (!response.ok || !payload.ok) throw new Error(payload.error || "No se pudo reentrenar.");
        setStatus(
          `Modelo actualizado: ${payload.training_examples_with_coordinates} ejemplos, ` +
          `${payload.predictions} sugerencias. Recargando mapa...`
        );
        window.location.href = `${window.location.pathname}?v=${Date.now()}&reentrenado=1`;
      } catch (error) {
        button.disabled = false;
        button.textContent = "Relocalizar con datos manuales";
        setStatus(`No se pudo relocalizar: ${error.message}`, true);
      }
    }

    async function searchAddress() {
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
        const response = await fetch(GEOCODE_ENDPOINT, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ address })
        });
        const payload = await response.json();
        if (!response.ok || !payload.ok) throw new Error(payload.error || "No se pudo buscar.");
        if (!payload.found) throw new Error(payload.message || "No se encontro la direccion.");
        if (addressMarker) map.removeLayer(addressMarker);
        addressMarker = L.marker([payload.lat, payload.lng], {
          icon: L.divIcon({
            className: "",
            html: '<div class="marker" style="background:#2276b9;border-radius:3px"></div>',
            iconSize: [18, 18],
            iconAnchor: [9, 9]
          })
        })
          .bindPopup(
            `<div class="popup"><h2>Direccion encontrada</h2>` +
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
        button.textContent = "Buscar direccion";
      }
    }

    function matches(row) {
      const confidence = document.getElementById("confidenceFilter").value;
      const query = document.getElementById("search").value.trim().toLowerCase();
      if (confidence && row.confianza !== confidence) return false;
      if (!query) return true;
      return [
        row.ticket, row.direccion, row.direccion_corregida, row.descripcion,
        row.ticket_vecino_principal, row.direccion_vecino_principal
      ].join(" ").toLowerCase().includes(query);
    }

    function fitVisible() {
      if (!visibleRows.length) return;
      map.fitBounds(visibleRows.map(row => [row.lat_sugerida, row.lng_sugerida]), {
        padding: [28, 28], maxZoom: 17
      });
    }

    function render() {
      visibleRows = TICKETS.filter(matches);
      layer.clearLayers();
      markerByTicket.clear();
      results.innerHTML = "";
      const fragment = document.createDocumentFragment();
      visibleRows.forEach(row => {
        const marker = L.marker([row.lat_sugerida, row.lng_sugerida], {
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

        const button = document.createElement("button");
        button.type = "button";
        button.className = "ticket";
        button.innerHTML = `<div class="ticket-top">
          <i class="dot" style="background:${COLORS[row.confianza]}"></i>
          <span class="ticket-number">Ticket ${escapeHtml(row.ticket)}</span>
          <span class="badge" style="background:${COLORS[row.confianza]}">${escapeHtml(row.confianza)}</span>
        </div>
        <div class="address">${escapeHtml(row.direccion_corregida || row.direccion || row.descripcion)}</div>
        <div class="evidence">Referencia: ticket ${escapeHtml(row.ticket_vecino_principal)} · ${escapeHtml(row.grupo_origen)}</div>`;
        button.addEventListener("click", () => {
          document.querySelectorAll(".ticket.active").forEach(item => item.classList.remove("active"));
          button.classList.add("active");
          map.setView(marker.getLatLng(), 17, { animate: true });
          marker.openPopup();
        });
        fragment.appendChild(button);
      });
      results.appendChild(fragment);
      document.getElementById("visible").textContent = visibleRows.length;
      document.getElementById("high").textContent = visibleRows.filter(row => row.confianza === "ALTA").length;
      document.getElementById("medium").textContent = visibleRows.filter(row => row.confianza === "MEDIA").length;
      fitVisible();
    }

    document.getElementById("confidenceFilter").addEventListener("change", render);
    document.getElementById("search").addEventListener("input", render);
    document.getElementById("fit").addEventListener("click", fitVisible);
    document.getElementById("retrain").addEventListener("click", retrainModel);
    document.getElementById("searchAddress").addEventListener("click", searchAddress);
    document.getElementById("addressSearch").addEventListener("keydown", event => {
      if (event.key === "Enter") searchAddress();
    });
    window.mlReview = {
      approve: approveLocation,
      enableMove,
      updateReference,
      markCall: markNeighborCall
    };

    document.addEventListener("click", event => {
      const target = event.target && event.target.closest ? event.target.closest("[data-action]") : null;
      if (!target || target.disabled) return;
      const handler = window.mlReview[target.dataset.action];
      if (typeof handler === "function") handler(target.dataset.ticket, target);
    }, true);
    document.addEventListener("input", event => {
      const target = event.target;
      if (!target || !target.dataset || !target.dataset.inputAction) return;
      const handler = window.mlReview[target.dataset.inputAction];
      if (typeof handler === "function") handler(target.dataset.ticket, target.value);
    });
    render();
  </script>
</body>
</html>
"""


def clean_value(value):
    return str(value or "").strip()


def parse_number(value):
    return float(str(value).replace(",", "."))


def build_map(input_csv, output_html):
    tickets = []
    with Path(input_csv).open("r", encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file):
            if not row.get("lat_sugerida") or not row.get("lng_sugerida"):
                continue
            tickets.append(
                {
                    "ticket": clean_value(row.get("ticket")),
                    "fecha": clean_value(row.get("fecha")),
                    "estado": clean_value(row.get("estado")),
                    "direccion": clean_value(row.get("direccion")),
                    "direccion_corregida": clean_value(row.get("direccion_corregida")),
                    "problema": clean_value(row.get("problema")),
                    "descripcion": clean_value(row.get("descripcion")),
                    "grupo_origen": clean_value(row.get("grupo_origen")),
                    "lat_sugerida": parse_number(row["lat_sugerida"]),
                    "lng_sugerida": parse_number(row["lng_sugerida"]),
                    "confianza": clean_value(row.get("confianza")),
                    "similitud_maxima": clean_value(row.get("similitud_maxima")),
                    "dispersion_vecinos_km": clean_value(row.get("dispersion_vecinos_km")),
                    "ticket_vecino_principal": clean_value(row.get("ticket_vecino_principal")),
                    "direccion_vecino_principal": clean_value(row.get("direccion_vecino_principal")),
                    "referenceAddress": clean_value(row.get("direccion_vecino_principal")),
                    "accion_recomendada": clean_value(row.get("accion_recomendada")),
                    "pregunta_sugerida_vecino": clean_value(row.get("pregunta_sugerida_vecino")),
                    "metodo_geolocalizacion": clean_value(row.get("metodo_geolocalizacion")),
                    "verificacion_geocoder": clean_value(row.get("verificacion_geocoder")),
                    "consulta_geocoder": clean_value(row.get("consulta_geocoder")),
                    "direccion_geocoder": clean_value(row.get("direccion_geocoder")),
                    "distancia_ml_geocoder_km": clean_value(row.get("distancia_ml_geocoder_km")),
                    "anclado_altura": clean_value(row.get("anclado_altura")),
                    "altura_referencia_delta": clean_value(row.get("altura_referencia_delta")),
                    "coincidencias_misma_calle": clean_value(row.get("coincidencias_misma_calle")),
                }
            )
    output_path = Path(output_html)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(output_path, fill_template(HTML_TEMPLATE, {"DATA": json_for_script(tickets)}))
    return {"tickets": len(tickets), "output": str(output_path)}


def main():
    parser = argparse.ArgumentParser(description="Genera un mapa HTML para revisar sugerencias de geolocalizacion ML.")
    parser.add_argument("input_csv")
    parser.add_argument("output_html")
    args = parser.parse_args()
    print(json.dumps(build_map(args.input_csv, args.output_html), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
