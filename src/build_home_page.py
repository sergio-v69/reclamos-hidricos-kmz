import argparse
from pathlib import Path


HTML = """<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Reclamos Hidricos - Panel principal</title>
  <style>
    :root {
      color-scheme: light;
      --nav: #16324f;
      --nav-active: #24678d;
      --ink: #17212b;
      --muted: #607080;
      --line: #d8e0e7;
      --surface: #ffffff;
      --canvas: #f3f6f8;
      --accent: #087e8b;
      --warning: #a85d00;
      --success: #287447;
    }
    * { box-sizing: border-box; }
    html, body { min-height: 100%; margin: 0; }
    body {
      font-family: Arial, Helvetica, sans-serif;
      color: var(--ink);
      background: var(--canvas);
    }
    a { color: inherit; }
    .app {
      min-height: 100vh;
      display: grid;
      grid-template-columns: 250px minmax(0, 1fr);
    }
    .sidebar {
      position: sticky;
      top: 0;
      height: 100vh;
      display: flex;
      flex-direction: column;
      padding: 20px 14px;
      background: var(--nav);
      color: #fff;
    }
    .brand {
      padding: 4px 10px 20px;
      border-bottom: 1px solid rgba(255, 255, 255, .16);
    }
    .brand strong { display: block; font-size: 18px; }
    .brand span { display: block; margin-top: 5px; color: #c8d9e7; font-size: 12px; }
    nav { display: grid; gap: 5px; margin-top: 18px; }
    nav a {
      display: flex;
      min-height: 42px;
      align-items: center;
      gap: 10px;
      padding: 9px 10px;
      border-radius: 6px;
      color: #e8f0f6;
      text-decoration: none;
      font-size: 13px;
    }
    nav a:hover, nav a.active { background: var(--nav-active); color: #fff; }
    .nav-mark {
      width: 25px;
      height: 25px;
      display: grid;
      place-items: center;
      flex: 0 0 25px;
      border: 1px solid rgba(255, 255, 255, .35);
      border-radius: 5px;
      font-size: 11px;
      font-weight: 700;
    }
    .sidebar-footer {
      margin-top: auto;
      padding: 14px 10px 2px;
      color: #b8ccdb;
      font-size: 11px;
      line-height: 1.45;
    }
    main { min-width: 0; padding: 28px clamp(18px, 4vw, 54px) 48px; }
    .topbar {
      display: flex;
      align-items: flex-start;
      justify-content: space-between;
      gap: 20px;
      padding-bottom: 22px;
      border-bottom: 1px solid var(--line);
    }
    h1 { margin: 0; font-size: 25px; letter-spacing: 0; }
    .intro { max-width: 720px; margin: 7px 0 0; color: var(--muted); font-size: 14px; line-height: 1.5; }
    .server-state {
      display: inline-flex;
      align-items: center;
      gap: 7px;
      flex: 0 0 auto;
      padding: 7px 10px;
      border: 1px solid #b9d7c6;
      border-radius: 5px;
      background: #eef8f2;
      color: var(--success);
      font-size: 12px;
      font-weight: 700;
    }
    .server-dot { width: 8px; height: 8px; border-radius: 50%; background: var(--success); }
    section { padding-top: 28px; }
    .section-heading {
      display: flex;
      align-items: baseline;
      justify-content: space-between;
      gap: 16px;
      margin-bottom: 12px;
    }
    h2 { margin: 0; font-size: 16px; }
    .section-heading span { color: var(--muted); font-size: 12px; }
    .tool-list {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 12px;
    }
    .tool {
      min-height: 132px;
      display: grid;
      grid-template-columns: 42px minmax(0, 1fr) auto;
      align-items: start;
      gap: 13px;
      padding: 17px;
      border: 1px solid var(--line);
      border-radius: 7px;
      background: var(--surface);
      color: inherit;
      text-decoration: none;
      box-shadow: 0 1px 2px rgba(25, 44, 62, .04);
    }
    .tool:hover { border-color: #88aabd; box-shadow: 0 3px 12px rgba(25, 44, 62, .08); }
    .tool-icon {
      width: 42px;
      height: 42px;
      display: grid;
      place-items: center;
      border-radius: 6px;
      background: #e8f4f5;
      color: var(--accent);
      font-size: 13px;
      font-weight: 700;
    }
    .tool.warning .tool-icon { background: #fff3e3; color: var(--warning); }
    .tool.ml .tool-icon { background: #edf0fa; color: #4c5ba6; }
    .tool h3 { margin: 1px 0 6px; font-size: 15px; }
    .tool p { margin: 0; color: var(--muted); font-size: 12px; line-height: 1.45; }
    .tool .meta { display: block; margin-top: 9px; color: #455766; font-size: 11px; font-weight: 700; }
    .arrow { padding-top: 9px; color: #6c7c89; font-size: 18px; }
    .compact-list {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      border: 1px solid var(--line);
      border-radius: 7px;
      overflow: hidden;
      background: var(--surface);
    }
    .compact-list a {
      min-height: 66px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      padding: 13px 16px;
      text-decoration: none;
      border-bottom: 1px solid var(--line);
    }
    .compact-list a:nth-child(odd) { border-right: 1px solid var(--line); }
    .compact-list a:nth-last-child(-n+2) { border-bottom: 0; }
    .compact-list a:hover { background: #f6fafb; }
    .compact-list strong { display: block; font-size: 13px; }
    .compact-list small { display: block; margin-top: 4px; color: var(--muted); font-size: 11px; }
    @media (max-width: 900px) {
      .app { grid-template-columns: 1fr; }
      .sidebar { position: static; height: auto; padding: 12px; }
      .brand { padding: 4px 6px 12px; }
      nav { grid-template-columns: repeat(2, minmax(0, 1fr)); margin-top: 12px; }
      .sidebar-footer { display: none; }
      main { padding: 22px 14px 36px; }
    }
    @media (max-width: 650px) {
      .topbar { display: block; }
      .server-state { margin-top: 14px; }
      .tool-list, .compact-list { grid-template-columns: 1fr; }
      .compact-list a, .compact-list a:nth-child(odd), .compact-list a:nth-last-child(-n+2) {
        border-right: 0;
        border-bottom: 1px solid var(--line);
      }
      .compact-list a:last-child { border-bottom: 0; }
      nav { grid-template-columns: 1fr; }
    }
  </style>
</head>
<body>
  <div class="app">
    <aside class="sidebar">
      <div class="brand">
        <strong>Reclamos Hidricos</strong>
        <span>Geolocalizacion y control</span>
      </div>
      <nav aria-label="Menu principal">
        <a class="active" href="./index.html"><span class="nav-mark">IN</span><span>Inicio</span></a>
        <a href="./mapa_reclamos_interactivo_copia.html"><span class="nav-mark">MP</span><span>Mapa actualizado</span></a>
        <a href="./normalizador_direcciones.html"><span class="nav-mark">ED</span><span>Editar ubicaciones</span></a>
        <a href="./mapa_reclamos_desde_2026-05-01.html"><span class="nav-mark">MY</span><span>Desde mayo</span></a>
        <a href="./normalizador_desde_2026-05-01.html"><span class="nav-mark">NM</span><span>Revisar mayo</span></a>
        <a href="./ml_geolocalizacion_2026-06-06/mapa_control_predicciones_ml.html"><span class="nav-mark">ML</span><span>Control IA/ML</span></a>
        <a href="./ml_reintento_llamar_vecino_2026-06-07/revision_llamar_vecino.html"><span class="nav-mark">LV</span><span>Llamar al vecino</span></a>
      </nav>
      <div class="sidebar-footer">
        Los cambios se guardan mediante el servidor editable local.
      </div>
    </aside>

    <main>
      <div class="topbar">
        <div>
          <h1>Panel principal</h1>
          <p class="intro">Acceso unificado a los mapas, la correccion manual de direcciones y las herramientas de revision asistida.</p>
        </div>
        <div class="server-state"><span class="server-dot"></span>Servidor editable activo</div>
      </div>

      <section>
        <div class="section-heading">
          <h2>Trabajo diario</h2>
          <span>Herramientas principales</span>
        </div>
        <div class="tool-list">
          <a class="tool" href="./mapa_reclamos_interactivo_copia.html">
            <span class="tool-icon">MAP</span>
            <span>
              <h3>Mapa general actualizado</h3>
              <p>Visualiza todos los tickets geolocalizados, filtra reclamos y corrige puntos directamente en el mapa.</p>
              <span class="meta">Base de trabajo principal</span>
            </span>
            <span class="arrow">&gt;</span>
          </a>

          <a class="tool" href="./normalizador_direcciones.html">
            <span class="tool-icon">EDIT</span>
            <span>
              <h3>Corregir y verificar ubicaciones</h3>
              <p>Edita direcciones, prueba la geolocalizacion, mueve puntos y revisa los casos marcados por IA/ML.</p>
              <span class="meta">Incluye filtro de verificacion</span>
            </span>
            <span class="arrow">&gt;</span>
          </a>

          <a class="tool ml" href="./ml_geolocalizacion_2026-06-06/mapa_control_predicciones_ml.html">
            <span class="tool-icon">ML</span>
            <span>
              <h3>Control de tickets geolocalizados</h3>
              <p>Revisa las ubicaciones reconocidas, modifica referencias y aprueba correcciones para alimentar el modelo.</p>
              <span class="meta">Control y aprendizaje asistido</span>
            </span>
            <span class="arrow">&gt;</span>
          </a>

          <a class="tool ml" href="./ml_geolocalizacion_2026-06-06/mapa_revision_predicciones_ml.html">
            <span class="tool-icon">IA</span>
            <span>
              <h3>Revisar sugerencias del modelo</h3>
              <p>Aprueba o mueve las ubicaciones que sugiere el modelo para tickets sin coordenadas, o envialos a llamar al vecino.</p>
              <span class="meta">Sugerencias ML pendientes</span>
            </span>
            <span class="arrow">&gt;</span>
          </a>

          <a class="tool" href="./mapa_reclamos_desde_2026-05-01.html">
            <span class="tool-icon">MAY</span>
            <span>
              <h3>Mapa desde el 1 de mayo</h3>
              <p>Visualiza solo los tickets del periodo reciente, corrige puntos y abre el normalizador especifico.</p>
              <span class="meta">Periodo 2026-05-01 en adelante</span>
            </span>
            <span class="arrow">&gt;</span>
          </a>

          <a class="tool" href="./normalizador_desde_2026-05-01.html">
            <span class="tool-icon">REV</span>
            <span>
              <h3>Revisar direcciones desde mayo</h3>
              <p>Controla los tickets del periodo, prueba direcciones y guarda ubicaciones validadas.</p>
              <span class="meta">Revision del periodo reciente</span>
            </span>
            <span class="arrow">&gt;</span>
          </a>

          <a class="tool warning" href="./ml_reintento_llamar_vecino_2026-06-07/revision_llamar_vecino.html">
            <span class="tool-icon">CALL</span>
            <span>
              <h3>Revision para llamar al vecino</h3>
              <p>Trabaja sobre los casos sin precision suficiente, prueba nuevas referencias y aprueba los que se resuelvan.</p>
              <span class="meta">Casos que requieren mas datos</span>
            </span>
            <span class="arrow">&gt;</span>
          </a>
        </div>
      </section>

      <section>
        <div class="section-heading">
          <h2>Otras vistas</h2>
          <span>Mapas y controles auxiliares</span>
        </div>
        <div class="compact-list">
          <a href="./mapa_reclamos_interactivo.html">
            <span><strong>Mapa original</strong><small>Vista de la base geolocalizada original</small></span>
            <span class="arrow">&gt;</span>
          </a>
          <a href="./ml_reintento_llamar_vecino_2026-06-07/mapa_reintento_llamar_vecino_ml.html">
            <span><strong>Mapa de reintento ML</strong><small>Predicciones generadas para casos de llamada</small></span>
            <span class="arrow">&gt;</span>
          </a>
        </div>
      </section>
    </main>
  </div>
</body>
</html>
"""


def build_home_page(output_html):
    output_path = Path(output_html)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(HTML, encoding="utf-8")
    print(f"Pagina principal: {output_path}")


def build_parser():
    parser = argparse.ArgumentParser(description="Genera la pagina principal de las herramientas de reclamos.")
    parser.add_argument("output_html", nargs="?", default="../outputs/index.html")
    return parser


if __name__ == "__main__":
    args = build_parser().parse_args()
    build_home_page(args.output_html)
