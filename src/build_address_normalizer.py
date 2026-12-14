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

from address_correction_geocoder import load_address_corrections, ticket_key


HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>__TITLE__</title>
  <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
  <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
  <style>
    * { box-sizing: border-box; }
    html, body { height: 100%; margin: 0; overflow: hidden; }
    body { font-family: Arial, Helvetica, sans-serif; color: #1f2933; background: #f4f7f9; }
    .app { height: 100vh; min-height: 0; display: grid; grid-template-rows: auto minmax(0, 1fr); overflow: hidden; }
    header {
      background: #184e77; color: white; padding: 12px 14px;
      display: grid; grid-template-columns: minmax(240px, 1fr) auto; gap: 12px; align-items: center;
    }
    h1 { margin: 0; font-size: 18px; line-height: 1.2; }
    header p { margin: 3px 0 0; color: #d8e8f5; font-size: 12px; }
    .toolbar { display: flex; flex-wrap: wrap; gap: 8px; justify-content: flex-end; }
    input, textarea, select, button {
      font: inherit; border: 1px solid #cbd5e1; border-radius: 4px;
    }
    .toolbar input, .toolbar select, .toolbar button { height: 32px; padding: 0 9px; }
    button { cursor: pointer; background: #f8fafc; color: #184e77; }
    button.primary { background: #184e77; color: #fff; border-color: #184e77; }
    button.danger { color: #991b1b; }
    .main { min-height: 0; overflow: hidden; display: grid; grid-template-columns: 390px minmax(0, 1fr); }
    .list { height: 100%; min-height: 0; overflow-y: auto; overflow-x: hidden; background: #fff; border-right: 1px solid #d5dde5; }
    .summary { display: grid; grid-template-columns: repeat(6, 1fr); gap: 8px; padding: 10px; border-bottom: 1px solid #e5e7eb; }
    .stat { border: 1px solid #d9e2ec; border-radius: 6px; padding: 8px; background: #f8fbfd; }
    .stat b { display: block; font-size: 20px; color: #184e77; }
    .stat span { font-size: 12px; color: #52616f; }
    .ticket-row {
      width: 100%; text-align: left; border: 0; border-bottom: 1px solid #eef2f5;
      background: #fff; padding: 9px 12px; border-radius: 0;
    }
    .ticket-row:hover, .ticket-row.active { background: #edf6fb; }
    .ticket-row.saved .ticket-number::after { content: " corregido"; color: #166534; font-weight: 400; margin-left: 6px; }
    .ticket-row.call .ticket-number::after { content: " llamar"; color: #9a3412; font-weight: 400; margin-left: 6px; }
    .ticket-row.ai-review .ticket-address::after { content: "IA/ML"; display: inline-block; margin-left: 7px; padding: 1px 5px; border-radius: 4px; background: #fff7ed; color: #9a3412; font-size: 10px; font-weight: 700; }
    .ticket-main { display: flex; gap: 8px; align-items: baseline; }
    .ticket-number { font-weight: 700; color: #14213d; }
    .ticket-date, .ticket-status { font-size: 11px; color: #64748b; }
    .ticket-address { margin-top: 5px; font-size: 12px; line-height: 1.3; color: #405261; }
    .editor { height: 100%; min-width: 0; padding: 14px; overflow-y: auto; overflow-x: hidden; }
    .panel { max-width: 980px; margin: 0 auto; }
    .section { margin-bottom: 12px; }
    .label { display: block; font-size: 12px; font-weight: 700; color: #405261; margin-bottom: 5px; }
    .value, textarea, .corrected-input {
      width: 100%; background: #fff; border: 1px solid #cbd5e1; border-radius: 6px;
      padding: 9px; line-height: 1.35;
    }
    .value { min-height: 39px; white-space: pre-wrap; }
    textarea { min-height: 110px; resize: vertical; }
    .corrected-input { height: 38px; }
    .corrected-input[readonly], textarea[readonly] { background: #eef2f6; color: #52616f; }
    .actions { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }
    .status { min-height: 20px; font-size: 12px; margin-top: 8px; color: #475569; }
    .status.ok { color: #166534; }
    .status.error { color: #b91c1c; }
    .test-map { display: none; height: 300px; margin-top: 10px; border: 1px solid #cbd5e1; border-radius: 6px; background: #e5eef5; }
    .comparison-map { display: none; height: 380px; margin-top: 10px; border: 1px solid #cbd5e1; border-radius: 6px; background: #e5eef5; }
    .map-legend { display: none; gap: 14px; align-items: center; margin-top: 7px; font-size: 12px; color: #405261; }
    .legend-dot { width: 11px; height: 11px; border-radius: 50%; border: 1px solid rgba(0,0,0,.2); display: inline-block; margin-right: 5px; }
    .map-link { display: none; margin-top: 7px; font-size: 12px; }
    .map-link a { color: #184e77; }
    .empty { padding: 20px; color: #64748b; }
    @media (max-width: 860px) {
      header { grid-template-columns: 1fr; }
      .toolbar { justify-content: stretch; }
      .toolbar input, .toolbar select, .toolbar button { flex: 1 1 150px; }
      .main { grid-template-columns: 1fr; grid-template-rows: minmax(180px, 42vh) minmax(0, 1fr); }
      .list { max-height: none; border-right: 0; border-bottom: 1px solid #d5dde5; }
    }
  </style>
</head>
<body>
  <div class="app">
    <header>
      <div>
        <h1>__TITLE__</h1>
        <p>__SUBTITLE__</p>
      </div>
      <div class="toolbar">
        <input id="searchInput" type="search" placeholder="Buscar ticket, direccion o descripcion" />
        <select id="statusFilter"><option value="">Todos</option><option value="ml_review">Verificar IA/ML</option><option value="saved">Con correccion</option><option value="call">Llamar vecino</option><option value="pending">Sin correccion</option></select>
        <button id="showMlReviewOnly" type="button">Solo verificar ubicacion</button>
        <button id="saveAll" class="primary review-hidden" type="button">Guardar correcciones</button>
        <button id="geocodeAll" class="review-hidden" type="button">Geolocalizar corregidas</button>
        <button id="mlQualityCheck" class="review-only" type="button">Chequear con IA/ML</button>
      </div>
    </header>
    <main class="main">
      <aside class="list">
        <div class="summary">
          <div class="stat"><b id="visibleCount">0</b><span>visibles</span></div>
          <div class="stat"><b id="totalCount">0</b><span>pendientes</span></div>
          <div class="stat"><b id="savedCount">0</b><span>corregidos</span></div>
          <div class="stat"><b id="callCount">0</b><span>llamar</span></div>
          <div class="stat"><b id="mlReviewCount">0</b><span>IA/ML</span></div>
          <div class="stat"><b id="reviewedCount">0</b><span>revisados</span></div>
        </div>
        <div id="ticketList"></div>
      </aside>
      <section class="editor">
        <div id="editorPanel" class="panel">
          <div class="empty">Selecciona un ticket para normalizar su direccion.</div>
        </div>
      </section>
    </main>
  </div>

  <script>
    const TICKETS = __TICKETS__;
    const INITIAL_CORRECTIONS = __CORRECTIONS__;
    const REVIEW_MODE = __REVIEW_MODE__;
    const STORAGE_KEY = __STORAGE_KEY__;
    const REVIEWED_STORAGE_KEY = __REVIEWED_STORAGE_KEY__;
    const APPLY_CORRECTIONS_ENDPOINT = __APPLY_ENDPOINT__;
    const ADDRESS_ENDPOINT = __ADDRESS_ENDPOINT__;
    const GEOCODE_ENDPOINT = __GEOCODE_ENDPOINT__;
    let discardedDrafts = [];
    let corrections = loadCorrections();
    let reviewedTickets = loadReviewedTickets();
    let currentKey = TICKETS[0] ? ticketKey(TICKETS[0]) : "";
    let visibleTickets = [];
    let comparisonMap = null;
    let currentLocationMarker = null;
    let testedLocationMarker = null;
    let testedGeocodes = {};

    function ticketKey(ticket) {
      return String(ticket.ticket || ticket.id || "").replace(/\\.0$/, "");
    }

    function escapeHtml(value) {
      return String(value ?? "").replace(/[&<>"']/g, ch => ({
        "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#039;"
      }[ch]));
    }

    function apiBase() {
      if (location.protocol === "http:" || location.protocol === "https:") {
        return location.origin;
      }
      return "http://127.0.0.1:18765";
    }

    function apiUrl(path) {
      return `${apiBase()}${path}`;
    }

    function sameCorrection(a, b) {
      return String(a?.correctedAddress || "") === String(b?.correctedAddress || "")
        && String(a?.note || "") === String(b?.note || "")
        && !!a?.needsPrecision === !!b?.needsPrecision;
    }

    // Lo guardado en el servidor manda. Del borrador de este navegador solo se conservan
    // los tickets que el servidor todavia no tiene; si alguno difiere, se avisa.
    function loadCorrections() {
      let stored = {};
      try {
        stored = window.localStorage ? JSON.parse(localStorage.getItem(STORAGE_KEY) || "{}") : {};
      } catch (error) {
        stored = {};
      }
      discardedDrafts = Object.keys(stored).filter(key =>
        INITIAL_CORRECTIONS[key] && !sameCorrection(stored[key], INITIAL_CORRECTIONS[key])
      );
      return { ...stored, ...INITIAL_CORRECTIONS };
    }

    const DELETED_STORAGE_KEY = `${STORAGE_KEY}_borrados`;
    function loadDeletedKeys() {
      try {
        const saved = window.localStorage ? JSON.parse(localStorage.getItem(DELETED_STORAGE_KEY) || "[]") : [];
        return new Set(saved.filter(key => INITIAL_CORRECTIONS[key]));
      } catch (error) {
        return new Set();
      }
    }
    let deletedKeys = loadDeletedKeys();
    function persistDeletedKeys() {
      try {
        if (window.localStorage) localStorage.setItem(DELETED_STORAGE_KEY, JSON.stringify([...deletedKeys]));
      } catch (error) {
        console.warn("No se pudo guardar la lista de borrados", error);
      }
    }
    function correctionPayload() {
      const rows = correctionRows().filter(item => !deletedKeys.has(ticketKey(item)));
      const deletes = [...deletedKeys].map(key => ({ ticket: key, delete: true }));
      return rows.concat(deletes);
    }

    function loadReviewedTickets() {
      if (!REVIEW_MODE) return {};
      try {
        return window.localStorage ? JSON.parse(localStorage.getItem(REVIEWED_STORAGE_KEY) || "{}") : {};
      } catch (error) {
        return {};
      }
    }

    function persistReviewedTickets() {
      if (!REVIEW_MODE) return;
      try {
        if (window.localStorage) {
          localStorage.setItem(REVIEWED_STORAGE_KEY, JSON.stringify(reviewedTickets));
        }
      } catch (error) {
        console.warn("No se pudo guardar la revision local", error);
      }
      updateCounts();
    }

    function configureReviewMode() {
      document.querySelectorAll(".review-only").forEach(node => {
        node.style.display = REVIEW_MODE ? "" : "none";
      });
      if (!REVIEW_MODE) return;
      document.querySelectorAll(".review-hidden").forEach(node => {
        node.style.display = "none";
      });
    }

    function persistLocal() {
      try {
        if (window.localStorage) {
          localStorage.setItem(STORAGE_KEY, JSON.stringify(corrections));
        }
      } catch (error) {
        console.warn("No se pudo guardar el borrador local", error);
      }
      updateCounts();
    }

    function correctionRows() {
      return Object.values(corrections).filter(item => item.correctedAddress || item.note || item.needsPrecision);
    }

    function needsMlReview(ticket) {
      return !!(
        String(ticket.motivo_chequeo || "").trim() ||
        String(ticket.nivel_chequeo || "").trim() ||
        String(ticket.puntaje_chequeo || "").trim()
      );
    }

    function updateCurrentFromInputs({ rerenderList = false } = {}) {
      if (!currentKey) return;
      const ticket = TICKETS.find(item => ticketKey(item) === currentKey);
      const existing = corrections[currentKey] || {};
      corrections[currentKey] = {
        ticket: currentKey,
        id: ticket?.id || "",
        correctedAddress: document.getElementById("correctedAddress")?.value.trim() || "",
        note: document.getElementById("note")?.value.trim() || "",
        needsPrecision: !!existing.needsPrecision,
        updatedAt: new Date().toISOString()
      };
      if (!corrections[currentKey].correctedAddress && !corrections[currentKey].note && !corrections[currentKey].needsPrecision) {
        delete corrections[currentKey];
      } else if (deletedKeys.delete(currentKey)) {
        persistDeletedKeys();
      }
      persistLocal();
      if (rerenderList) renderList();
    }

    function matches(ticket) {
      const search = document.getElementById("searchInput").value.trim().toLowerCase();
      const mode = document.getElementById("statusFilter").value;
      const correction = corrections[ticketKey(ticket)] || {};
      const saved = !!correction.correctedAddress;
      const call = !!correction.needsPrecision;
      const mlReview = needsMlReview(ticket);
      if (REVIEW_MODE && reviewedTickets[ticketKey(ticket)]) return false;
      if (mode === "ml_review" && !mlReview) return false;
      if (mode === "saved" && !saved) return false;
      if (mode === "call" && !call) return false;
      if (mode === "pending" && (saved || call)) return false;
      if (!search) return true;
      return [ticket.ticket, ticket.id, ticket.fecha, ticket.estado, ticket.direccion, ticket.problema, ticket.descripcion, ticket.consulta_sugerida, ticket.motivo_chequeo, ticket.nivel_chequeo]
        .join(" ").toLowerCase().includes(search);
    }

    function renderList() {
      visibleTickets = TICKETS.filter(matches);
      const list = document.getElementById("ticketList");
      if (!visibleTickets.length) {
        list.innerHTML = '<div class="empty">No hay tickets para los filtros actuales.</div>';
      } else {
        list.innerHTML = visibleTickets.map(ticket => {
          const key = ticketKey(ticket);
          const correction = corrections[key] || {};
          const saved = !!correction.correctedAddress;
          const call = !!correction.needsPrecision;
          const mlReview = needsMlReview(ticket);
          return `<button class="ticket-row ${key === currentKey ? "active" : ""} ${saved ? "saved" : ""} ${call ? "call" : ""} ${mlReview ? "ai-review" : ""}" type="button" data-key="${escapeHtml(key)}">
            <div class="ticket-main"><span class="ticket-number">${escapeHtml(ticket.ticket)}</span><span class="ticket-date">${escapeHtml(ticket.fecha)}</span><span class="ticket-status">${escapeHtml(ticket.estado)}</span></div>
            <div class="ticket-address">${escapeHtml(ticket.direccion || ticket.descripcion || "Sin direccion")}</div>
          </button>`;
        }).join("");
      }
      list.querySelectorAll("[data-key]").forEach(button => {
        button.addEventListener("click", () => {
          updateCurrentFromInputs({ rerenderList: true });
          currentKey = button.dataset.key;
          renderEditor();
          renderList();
        });
      });
      updateCounts();
    }

    function renderEditor() {
      const ticket = TICKETS.find(item => ticketKey(item) === currentKey);
      const panel = document.getElementById("editorPanel");
      if (!ticket) {
        panel.innerHTML = '<div class="empty">Selecciona un ticket para normalizar su direccion.</div>';
        return;
      }
      const correction = corrections[currentKey] || {};
      panel.innerHTML = `
        <div class="section"><span class="label">Ticket</span><div class="value"><b>${escapeHtml(ticket.ticket)}</b> - ${escapeHtml(ticket.fecha)} - ${escapeHtml(ticket.estado)}</div></div>
        <div class="section"><span class="label">Direccion original</span><div class="value">${escapeHtml(ticket.direccion || "")}</div></div>
        <div class="section"><span class="label">Descripcion</span><div class="value">${escapeHtml(ticket.descripcion || "")}</div></div>
        ${ticket.lat && ticket.lng ? `<div class="section"><span class="label">Ubicacion actual</span><div class="value">${escapeHtml(ticket.lat)}, ${escapeHtml(ticket.lng)} · ${escapeHtml(ticket.fuente || "")}</div></div>` : ""}
        ${ticket.motivo_pendiente ? `<div class="section"><span class="label">Por que sigue pendiente</span><div class="value">${escapeHtml(ticket.motivo_pendiente)}</div></div>` : ""}
        ${ticket.motivo_chequeo ? `<div class="section"><span class="label">Motivo para chequear</span><div class="value">${escapeHtml(ticket.nivel_chequeo || "")} · puntaje ${escapeHtml(ticket.puntaje_chequeo || "")}<br>${escapeHtml(ticket.motivo_chequeo || "")}</div></div>` : ""}
        <div class="section"><span class="label">Consultas sugeridas</span><div class="value">${escapeHtml(ticket.consulta_sugerida || "")}</div></div>
        <div class="section"><label class="label" for="correctedAddress">Direccion corregida para geolocalizar</label><input id="correctedAddress" class="corrected-input" value="${escapeHtml(correction.correctedAddress || "")}" placeholder="Ej: Leandro N Alem 2900" readonly /></div>
        <div class="section"><label class="label" for="note">Nota interna</label><textarea id="note" placeholder="Motivo, referencia barrial, aclaracion..." readonly>${escapeHtml(correction.note || "")}</textarea></div>
        <div class="actions">
          <button id="editCurrent" type="button">Editar ticket</button>
          <button id="testGeocode" type="button">Probar geolocalizacion</button>
          <button id="moveTestedPoint" type="button">Mover nueva ubicacion</button>
          <button id="markCall" type="button">Llamar al vecino</button>
          ${REVIEW_MODE ? `<button id="noCheckNeeded" type="button">No necesita chequear</button>` : ""}
          <button id="saveCurrent" class="primary" type="button">Guardar este ticket</button>
          <button id="clearCurrent" class="danger" type="button">Borrar correccion</button>
        </div>
        <div id="editorStatus" class="status"></div>
        <div class="section">
          <span class="label">Mapa de comparacion</span>
          <div id="comparisonMap" class="comparison-map"></div>
          <div id="mapLegend" class="map-legend">
            <span><i class="legend-dot" style="background:#1d4ed8"></i>ubicacion actual</span>
            <span><i class="legend-dot" style="background:#16a34a"></i>nueva ubicacion probada</span>
          </div>
          <div id="mapLink" class="map-link"></div>
        </div>`;
      setEditing(false);
      resetComparisonMap();
      if (ticket.lat && ticket.lng) showCurrentLocation(Number(ticket.lat), Number(ticket.lng));
      document.getElementById("editCurrent").addEventListener("click", () => {
        setEditing(true);
        document.getElementById("correctedAddress").focus();
        setEditorStatus("Edicion activa para este ticket.", "ok");
      });
      document.getElementById("testGeocode").addEventListener("click", testCurrentGeocode);
      document.getElementById("moveTestedPoint").addEventListener("click", enableManualTestedMove);
      document.getElementById("markCall").addEventListener("click", markNeedsCall);
      document.getElementById("saveCurrent").addEventListener("click", () => {
        if (REVIEW_MODE) {
          saveReviewCorrectionAndRemove();
        } else {
          updateCurrentFromInputs({ rerenderList: true });
          setEditing(false);
          setEditorStatus("Correccion guardada en esta sesion. Usa Guardar correcciones para escribirla en disco.", "ok");
        }
      });
      if (REVIEW_MODE) {
        document.getElementById("noCheckNeeded").addEventListener("click", () => {
          markReviewedAndRemove("no_necesita_chequeo");
        });
      }
      document.getElementById("clearCurrent").addEventListener("click", () => {
        if (INITIAL_CORRECTIONS[currentKey]) {
          if (!confirm("Borrar la correccion guardada de este ticket? Se borra del servidor al presionar Guardar correcciones.")) return;
          deletedKeys.add(currentKey);
          persistDeletedKeys();
        }
        delete corrections[currentKey];
        persistLocal();
        renderEditor();
        renderList();
      });
      ["correctedAddress", "note"].forEach(id => {
        document.getElementById(id).addEventListener("input", persistCurrentDraft);
      });
    }

    function setEditing(enabled) {
      const corrected = document.getElementById("correctedAddress");
      const note = document.getElementById("note");
      const save = document.getElementById("saveCurrent");
      if (!corrected || !note || !save) return;
      corrected.readOnly = !enabled;
      note.readOnly = !enabled;
      save.disabled = !enabled;
    }

    function markReviewedAndRemove(reason, messageOverride = "") {
      if (!currentKey || !REVIEW_MODE) return;
      const ticket = TICKETS.find(item => ticketKey(item) === currentKey);
      reviewedTickets[currentKey] = {
        ticket: currentKey,
        id: ticket?.id || "",
        reason,
        reviewedAt: new Date().toISOString()
      };
      persistReviewedTickets();
      const index = TICKETS.findIndex(item => ticketKey(item) === currentKey);
      if (index !== -1) TICKETS.splice(index, 1);
      currentKey = TICKETS[index] ? ticketKey(TICKETS[index]) : (TICKETS[0] ? ticketKey(TICKETS[0]) : "");
      renderList();
      renderEditor();
      const message = reason === "no_necesita_chequeo"
        ? "Ticket quitado de la lista: no necesita chequear la ubicacion."
        : "Ticket guardado y quitado de la lista de chequeo.";
      setEditorStatus(messageOverride || message, "ok");
    }

    function persistCurrentDraft() {
      updateCurrentFromInputs();
    }

    function setEditorStatus(message, kind = "") {
      const node = document.getElementById("editorStatus");
      if (!node) return;
      node.textContent = message;
      node.className = `status ${kind}`.trim();
    }

    function clearTestMap() {
      const mapNode = document.getElementById("testMap");
      const linkNode = document.getElementById("mapLink");
      if (mapNode) {
        mapNode.style.display = "none";
        mapNode.innerHTML = "";
      }
      if (linkNode) {
        linkNode.style.display = "none";
        linkNode.innerHTML = "";
      }
    }

    function showTestMap(lat, lng, label) {
      const linkNode = document.getElementById("mapLink");
      if (!linkNode) return;
      const osmUrl = `https://www.openstreetmap.org/?mlat=${lat}&mlon=${lng}#map=18/${lat}/${lng}`;
      linkNode.innerHTML = `<a href="${osmUrl}" target="_blank" rel="noopener">Abrir nueva ubicacion en OpenStreetMap</a>`;
      linkNode.style.display = "block";
      showTestedLocation(Number(lat), Number(lng), label);
    }

    function postJson(path, payload, timeout = 30000) {
      return new Promise((resolve, reject) => {
        const request = new XMLHttpRequest();
        request.open("POST", apiUrl(path), true);
        request.setRequestHeader("Content-Type", "application/json;charset=UTF-8");
        request.timeout = timeout;
        request.onload = () => {
          try {
            const result = JSON.parse(request.responseText || "{}");
            if (request.status < 200 || request.status >= 300 || !result.ok) {
              reject(new Error(result.error || `HTTP ${request.status}`));
              return;
            }
            resolve(result);
          } catch (error) {
            reject(new Error("No se pudo interpretar la respuesta del servidor."));
          }
        };
        request.onerror = () => reject(new Error(`No se pudo conectar con el servidor editable (${apiBase()}).`));
        request.ontimeout = () => reject(new Error("La operacion tardo demasiado."));
        request.send(JSON.stringify(payload));
      });
    }

    async function geocodeCorrectedAddress(address) {
      const result = await postJson("/api/test-geocode", { address });
      if (!result.found) {
        throw new Error(result.message || result.error || "No se encontro una ubicacion.");
      }
      return result;
    }

    function resetComparisonMap() {
      if (comparisonMap) {
        comparisonMap.remove();
      }
      comparisonMap = null;
      currentLocationMarker = null;
      testedLocationMarker = null;
      const node = document.getElementById("comparisonMap");
      const legend = document.getElementById("mapLegend");
      const link = document.getElementById("mapLink");
      if (node) {
        node.style.display = "none";
        node.innerHTML = "";
      }
      if (legend) legend.style.display = "none";
      if (link) {
        link.style.display = "none";
        link.innerHTML = "";
      }
    }

    function ensureComparisonMap(lat, lng) {
      const node = document.getElementById("comparisonMap");
      const legend = document.getElementById("mapLegend");
      if (!node || !Number.isFinite(lat) || !Number.isFinite(lng)) return null;
      node.style.display = "block";
      if (legend) legend.style.display = "flex";
      if (!comparisonMap) {
        comparisonMap = L.map("comparisonMap", { preferCanvas: true }).setView([lat, lng], 17);
        L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
          maxZoom: 19,
          attribution: "&copy; OpenStreetMap"
        }).addTo(comparisonMap);
      }
      setTimeout(() => comparisonMap.invalidateSize(), 50);
      return comparisonMap;
    }

    function markerIcon(color) {
      return L.divIcon({
        className: "",
        html: `<div style="width:18px;height:18px;border-radius:50%;background:${color};border:3px solid white;box-shadow:0 1px 5px rgba(0,0,0,.45)"></div>`,
        iconSize: [18, 18],
        iconAnchor: [9, 9],
        popupAnchor: [0, -10]
      });
    }

    function fitComparisonMap() {
      if (!comparisonMap) return;
      const points = [];
      if (currentLocationMarker) points.push(currentLocationMarker.getLatLng());
      if (testedLocationMarker) points.push(testedLocationMarker.getLatLng());
      if (points.length === 1) comparisonMap.setView(points[0], 18);
      if (points.length > 1) comparisonMap.fitBounds(L.latLngBounds(points), { padding: [30, 30], maxZoom: 18 });
    }

    function showCurrentLocation(lat, lng) {
      const map = ensureComparisonMap(lat, lng);
      if (!map) return;
      if (currentLocationMarker) {
        currentLocationMarker.setLatLng([lat, lng]);
      } else {
        currentLocationMarker = L.marker([lat, lng], { icon: markerIcon("#1d4ed8") })
          .bindPopup("Ubicacion actual")
          .addTo(map);
      }
      fitComparisonMap();
    }

    function showTestedLocation(lat, lng, label) {
      const ticket = TICKETS.find(item => ticketKey(item) === currentKey);
      if (ticket?.lat && ticket?.lng) showCurrentLocation(Number(ticket.lat), Number(ticket.lng));
      const map = ensureComparisonMap(lat, lng);
      if (!map) return;
      if (testedLocationMarker) {
        testedLocationMarker.setLatLng([lat, lng]);
      } else {
        testedLocationMarker = L.marker([lat, lng], { icon: markerIcon("#16a34a"), draggable: true })
          .addTo(map);
        testedLocationMarker.on("dragend", updateAddressFromMovedTestedPoint);
      }
      testedLocationMarker.dragging.enable();
      testedLocationMarker.bindPopup(`Nueva ubicacion probada<br>${escapeHtml(label || "")}`).openPopup();
      fitComparisonMap();
    }

    async function updateAddressFromMovedTestedPoint() {
      if (!testedLocationMarker || !currentKey) return;
      const position = testedLocationMarker.getLatLng();
      const lat = Number(position.lat.toFixed(7));
      const lng = Number(position.lng.toFixed(7));
      setEditorStatus("Buscando direccion para el punto movido...", "");
      try {
        const result = await postJson("/api/reverse-geocode", { lat, lng });
        const address = result.reference_address || result.display_name || `${lat}, ${lng}`;
        const input = document.getElementById("correctedAddress");
        if (input) {
          input.readOnly = false;
          input.value = address;
        }
        testedGeocodes[currentKey] = {
          address,
          lat,
          lng,
          displayName: result.display_name || address,
          manual: true,
        };
        updateCurrentFromInputs({ rerenderList: true });
        testedLocationMarker.bindPopup(`Nueva ubicacion manual<br>${escapeHtml(address)}`).openPopup();
        setEditorStatus("Direccion corregida actualizada desde el punto movido.", "ok");
      } catch (error) {
        const fallback = `${lat}, ${lng}`;
        const input = document.getElementById("correctedAddress");
        if (input) {
          input.readOnly = false;
          input.value = fallback;
        }
        testedGeocodes[currentKey] = { address: fallback, lat, lng, displayName: fallback, manual: true };
        updateCurrentFromInputs({ rerenderList: true });
        setEditorStatus(`Punto movido. No se pudo obtener direccion: ${error.message}`, "error");
      }
    }

    function enableManualTestedMove() {
      const ticket = TICKETS.find(item => ticketKey(item) === currentKey);
      if (!ticket) return;
      let lat;
      let lng;
      const tested = testedGeocodes[currentKey];
      if (tested) {
        lat = Number(tested.lat);
        lng = Number(tested.lng);
      } else {
        lat = Number(ticket.lat);
        lng = Number(ticket.lng);
      }
      if (!Number.isFinite(lat) || !Number.isFinite(lng)) {
        setEditorStatus("No hay una ubicacion inicial para mover.", "error");
        return;
      }
      showTestedLocation(lat, lng, "Arrastre este punto hasta la ubicacion correcta");
      setEditorStatus("Arrastre el punto verde. Al soltarlo se actualiza la direccion corregida.", "ok");
    }

    async function testCurrentGeocode() {
      const address = document.getElementById("correctedAddress")?.value.trim() || "";
      if (!address) {
        setEditorStatus("Primero ingresa una direccion corregida.", "error");
        clearTestMap();
        return;
      }
      updateCurrentFromInputs();
      const button = document.getElementById("testGeocode");
      button.disabled = true;
      setEditorStatus("Probando geolocalizacion...", "");
      try {
        const result = await geocodeCorrectedAddress(address);
        testedGeocodes[currentKey] = {
          address,
          lat: Number(result.lat),
          lng: Number(result.lng),
          displayName: result.display_name || "",
        };
        const cacheText = result.from_cache ? "cache" : "Nominatim";
        const place = result.display_name ? ` - ${result.display_name}` : "";
        setEditorStatus(`Encontrada: ${result.lat}, ${result.lng} (${cacheText})${place}`, "ok");
        showTestMap(result.lat, result.lng, place || address);
      } catch (error) {
        setEditorStatus(`No se pudo probar: ${error.message}`, "error");
        clearTestMap();
      } finally {
        button.disabled = false;
      }
    }

    async function saveReviewCorrectionAndRemove() {
      updateCurrentFromInputs({ rerenderList: true });
      const ticket = TICKETS.find(item => ticketKey(item) === currentKey);
      const address = document.getElementById("correctedAddress")?.value.trim() || "";
      const note = document.getElementById("note")?.value.trim() || "Geolocalizacion revisada desde normalizador.";
      const button = document.getElementById("saveCurrent");
      if (!ticket) return;
      if (!address) {
        setEditorStatus("Primero ingresa una direccion corregida para geolocalizar.", "error");
        return;
      }
      button.disabled = true;
      setEditorStatus("Geolocalizando y guardando en la base...", "");
      try {
        let tested = testedGeocodes[currentKey];
        if (!tested || (tested.address !== address && !tested.manual)) {
          const result = await geocodeCorrectedAddress(address);
          tested = {
            address,
            lat: Number(result.lat),
            lng: Number(result.lng),
            displayName: result.display_name || "",
          };
          testedGeocodes[currentKey] = tested;
          showTestMap(tested.lat, tested.lng, tested.displayName || address);
        }
        const result = await postJson(APPLY_CORRECTIONS_ENDPOINT, {
          corrections: [
            {
              ticket: currentKey,
              id: ticket.id || "",
              lat: tested.lat,
              lng: tested.lng,
              direccion_corregida: address,
              nota_correccion: note,
            }
          ]
        }, 45000);
        if (!result.updated) {
          throw new Error("No se encontro el ticket en la base geolocalizada.");
        }
        delete corrections[currentKey];
        persistLocal();
        setEditing(false);
        markReviewedAndRemove("corregido", `Ticket guardado en la base geolocalizada (${tested.lat}, ${tested.lng}) y quitado de la lista.`);
      } catch (error) {
        button.disabled = false;
        setEditorStatus(`No se pudo guardar: ${error.message}`, "error");
      }
    }

    function markNeedsCall() {
      updateCurrentFromInputs();
      const ticket = TICKETS.find(item => ticketKey(item) === currentKey);
      const existing = corrections[currentKey] || {};
      const note = existing.note || document.getElementById("note")?.value.trim() || "";
      corrections[currentKey] = {
        ticket: currentKey,
        id: ticket?.id || "",
        correctedAddress: existing.correctedAddress || "",
        note: note || "Requiere llamada al vecino para precisar ubicacion.",
        needsPrecision: true,
        updatedAt: new Date().toISOString()
      };
      persistLocal();
      const button = document.getElementById("markCall");
      button.disabled = true;
      setEditorStatus("Guardando en CSV de llamados y quitando de la lista...", "");
      const request = new XMLHttpRequest();
      request.open("POST", apiUrl(ADDRESS_ENDPOINT), true);
      request.setRequestHeader("Content-Type", "application/json;charset=UTF-8");
      request.timeout = 30000;
      request.onload = () => {
        button.disabled = false;
        try {
          const result = JSON.parse(request.responseText || "{}");
          if (!result.ok) {
            setEditorStatus(`No se pudo guardar: ${result.error || "error desconocido"}`, "error");
            return;
          }
          const index = TICKETS.findIndex(item => ticketKey(item) === currentKey);
          if (index !== -1) TICKETS.splice(index, 1);
          currentKey = TICKETS[index] ? ticketKey(TICKETS[index]) : (TICKETS[0] ? ticketKey(TICKETS[0]) : "");
          persistLocal();
          renderList();
          renderEditor();
          setEditorStatus(`Ticket enviado a llamados. CSV: ${result.call_csv || "reclamos_para_llamar_vecino.csv"}`, "ok");
        } catch (error) {
          setEditorStatus("No se pudo interpretar la respuesta del servidor.", "error");
        }
      };
      request.onerror = () => {
        button.disabled = false;
        setEditorStatus(`No se pudo conectar con el servidor editable (${apiBase()}).`, "error");
      };
      request.ontimeout = () => {
        button.disabled = false;
        setEditorStatus("El guardado del llamado tardo demasiado.", "error");
      };
      request.send(JSON.stringify({ corrections: [corrections[currentKey]] }));
    }

    function updateCounts() {
      document.getElementById("visibleCount").textContent = visibleTickets.length;
      document.getElementById("totalCount").textContent = TICKETS.length;
      document.getElementById("savedCount").textContent = correctionRows().length;
      document.getElementById("callCount").textContent = Object.values(corrections).filter(item => item.needsPrecision).length;
      document.getElementById("mlReviewCount").textContent = TICKETS.filter(needsMlReview).length;
      document.getElementById("reviewedCount").textContent = Object.keys(reviewedTickets).length;
    }

    async function sendAllCorrections(endpoint, buttonId, timeout, resultQuery) {
      updateCurrentFromInputs({ rerenderList: true });
      const rows = correctionPayload();
      if (!rows.length) {
        alert("No hay direcciones corregidas para guardar.");
        return;
      }
      const button = document.getElementById(buttonId);
      if (button) button.disabled = true;
      setEditorStatus("Enviando al servidor...", "");
      try {
        const result = await postJson(endpoint, { corrections: rows }, timeout);
        deletedKeys = new Set();
        persistDeletedKeys();
        window.location.href = `${window.location.pathname}?${resultQuery(result)}`;
      } catch (error) {
        setEditorStatus(`No se pudo guardar: ${error.message}`, "error");
        if (button) button.disabled = false;
      }
    }

    async function runMlQualityCheck() {
      const button = document.getElementById("mlQualityCheck");
      button.disabled = true;
      button.textContent = "Chequeando...";
      setEditorStatus("Ejecutando chequeo con IA/ML sobre todos los tickets...", "");
      try {
        const result = await postJson("/api/check-geolocation-quality", {});
        setEditorStatus(`Chequeo terminado: ${result.para_chequear} tickets para revisar. Recargando...`, "ok");
        window.location.href = `${window.location.pathname}?v=${Date.now()}&ml_check=${result.para_chequear}`;
      } catch (error) {
        setEditorStatus(`No se pudo chequear con IA/ML: ${error.message}`, "error");
        button.disabled = false;
        button.textContent = "Chequear con IA/ML";
      }
    }

    function showMlReviewOnly() {
      document.getElementById("statusFilter").value = "ml_review";
      renderList();
    }

    document.getElementById("searchInput").addEventListener("input", renderList);
    document.getElementById("statusFilter").addEventListener("change", renderList);
    document.getElementById("showMlReviewOnly").addEventListener("click", showMlReviewOnly);
    if (!REVIEW_MODE) {
      document.getElementById("saveAll").addEventListener("click", () =>
        sendAllCorrections(ADDRESS_ENDPOINT, "saveAll", 30000, result => `guardadas=${result.saved}`)
      );
      document.getElementById("geocodeAll").addEventListener("click", () => {
        if (confirm("Guardar y geolocalizar las direcciones corregidas? Esto puede tardar si hay muchas.")) {
          sendAllCorrections(
            GEOCODE_ENDPOINT,
            "geocodeAll",
            15 * 60 * 1000,
            result => `geolocalizadas=${result.updated}&pendientes=${result.unresolved ?? ""}`
          );
        }
      });
    }
    if (REVIEW_MODE) {
      document.getElementById("mlQualityCheck").addEventListener("click", runMlQualityCheck);
    }

    configureReviewMode();
    if (REVIEW_MODE && currentKey && reviewedTickets[currentKey]) {
      const next = TICKETS.find(ticket => !reviewedTickets[ticketKey(ticket)]);
      currentKey = next ? ticketKey(next) : "";
    }
    renderList();
    renderEditor();
    if (discardedDrafts.length) {
      setEditorStatus(
        `Aviso: ${discardedDrafts.length} borrador(es) de este navegador eran distintos de lo guardado en el servidor ` +
        `y se reemplazaron por la version del servidor (tickets ${discardedDrafts.slice(0, 10).join(", ")}).`,
        "error"
      );
      persistLocal();
    }
  </script>
</body>
</html>
"""


def clean_value(value):
    value = "" if value is None else str(value).strip()
    return value[:-2] if value.endswith(".0") else value


def build_normalizer(
    input_csv,
    corrections_json,
    output_html,
    include_geolocated=False,
    include_precision=False,
    title=None,
    subtitle=None,
    apply_endpoint="/api/apply-corrections",
    address_endpoint="/api/address-corrections",
    geocode_endpoint="/api/geocode-corrected-addresses",
    storage_key="reclamos_hidricos_address_corrections_v1",
    reviewed_storage_key="reclamos_hidricos_geolocation_reviewed_v1",
):
    corrections = load_address_corrections(corrections_json)
    tickets = []
    with Path(input_csv).open("r", encoding="utf-8", newline="") as file:
        reader = csv.DictReader(file)
        for row in reader:
            if not include_geolocated and row.get("lat") and row.get("lng"):
                continue
            key = ticket_key(row)
            correction = corrections.get(key, {})
            if (
                not include_precision
                and (correction.get("needsPrecision") or clean_value(row.get("requiere_llamada_vecino")).upper() == "SI")
            ):
                continue
            tickets.append(
                {
                    "excel_row": clean_value(row.get("excel_row")),
                    "id": clean_value(row.get("id")),
                    "ticket": clean_value(row.get("ticket")),
                    "fecha": clean_value(row.get("fecha")),
                    "estado": clean_value(row.get("estado")),
                    "direccion": clean_value(row.get("direccion")),
                    "problema": clean_value(row.get("problema")),
                    "descripcion": clean_value(row.get("descripcion")),
                    "fuente": clean_value(row.get("fuente")),
                    "lat": clean_value(row.get("lat")),
                    "lng": clean_value(row.get("lng")),
                    "consulta_sugerida": clean_value(row.get("consulta_sugerida")),
                    "puntaje_chequeo": clean_value(row.get("puntaje_chequeo")),
                    "nivel_chequeo": clean_value(row.get("nivel_chequeo")),
                    "motivo_chequeo": clean_value(row.get("motivo_chequeo")),
                    "motivo_pendiente": clean_value(row.get("motivo_pendiente")),
                    "ticket_vecino_similar": clean_value(row.get("ticket_vecino_similar")),
                    "distancia_vecino_km": clean_value(row.get("distancia_vecino_km")),
                    "direccion_corregida": correction.get("correctedAddress", clean_value(row.get("direccion_corregida"))),
                    "nota_correccion": correction.get("note", clean_value(row.get("nota_correccion"))),
                    "requiere_llamada_vecino": "SI"
                    if correction.get("needsPrecision")
                    else clean_value(row.get("requiere_llamada_vecino")),
                }
            )

    if title is None:
        title = "Revisar geolocalizaciones" if include_geolocated else "Normalizar direcciones pendientes"
    if subtitle is None:
        subtitle = (
            "Tickets geolocalizados que el modelo marco para chequear. Revisa la ubicacion actual y prueba una direccion corregida si hace falta."
            if include_geolocated
            else "Tickets sin coordenadas. Edita la direccion, guarda y luego geolocaliza las corregidas."
        )
    html = fill_template(
        HTML_TEMPLATE,
        {
            "TICKETS": json_for_script(tickets),
            "CORRECTIONS": json_for_script(corrections),
            "REVIEW_MODE": "true" if include_geolocated else "false",
            "TITLE": html_text(title),
            "SUBTITLE": html_text(subtitle),
            "APPLY_ENDPOINT": json_for_script(apply_endpoint),
            "ADDRESS_ENDPOINT": json_for_script(address_endpoint),
            "GEOCODE_ENDPOINT": json_for_script(geocode_endpoint),
            "STORAGE_KEY": json_for_script(storage_key),
            "REVIEWED_STORAGE_KEY": json_for_script(reviewed_storage_key),
        },
    )
    output_path = Path(output_html)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(output_path, html)
    print(json.dumps({"tickets": len(tickets), "output": str(output_path)}, ensure_ascii=False, indent=2))


def build_parser():
    parser = argparse.ArgumentParser(description="Genera un normalizador HTML para tickets sin geolocalizar.")
    parser.add_argument("input_csv")
    parser.add_argument("corrections_json")
    parser.add_argument("output_html")
    parser.add_argument("--include-geolocated", action="store_true")
    parser.add_argument("--include-precision", action="store_true")
    parser.add_argument("--title", default=None)
    parser.add_argument("--subtitle", default=None)
    parser.add_argument("--apply-endpoint", default="/api/apply-corrections")
    parser.add_argument("--address-endpoint", default="/api/address-corrections")
    parser.add_argument("--geocode-endpoint", default="/api/geocode-corrected-addresses")
    parser.add_argument("--storage-key", default="reclamos_hidricos_address_corrections_v1")
    parser.add_argument("--reviewed-storage-key", default="reclamos_hidricos_geolocation_reviewed_v1")
    return parser


if __name__ == "__main__":
    args = build_parser().parse_args()
    build_normalizer(
        args.input_csv,
        args.corrections_json,
        args.output_html,
        include_geolocated=args.include_geolocated,
        include_precision=args.include_precision,
        title=args.title,
        subtitle=args.subtitle,
        apply_endpoint=args.apply_endpoint,
        address_endpoint=args.address_endpoint,
        geocode_endpoint=args.geocode_endpoint,
        storage_key=args.storage_key,
        reviewed_storage_key=args.reviewed_storage_key,
    )
