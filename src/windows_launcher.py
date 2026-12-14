import json
import logging
import os
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
import socket
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import messagebox
import webbrowser

from edit_server import EditHandler, prepare_server


APP_TITLE = "Reclamos Hidricos"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 18765


def application_dir():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def load_config(base_dir):
    config_path = Path(base_dir) / "config.json"
    config = {"data_dir": "datos", "host": DEFAULT_HOST, "port": DEFAULT_PORT}
    if config_path.exists():
        with config_path.open("r", encoding="utf-8-sig") as file:
            config.update(json.load(file))
    return config


def resolve_data_dir(base_dir, configured_data_dir):
    data_dir = Path(configured_data_dir or "datos").expanduser()
    if not data_dir.is_absolute():
        data_dir = Path(base_dir) / data_dir
    return data_dir.resolve()


def build_data_paths(data_dir):
    data_dir = Path(data_dir)
    ml_dir = data_dir / "ml_geolocalizacion_2026-06-06"
    return {
        "serve_dir": data_dir,
        "csv": data_dir / "reclamos_hidricos_geolocalizados.csv",
        "kmz": data_dir / "reclamos_hidricos_geolocalizados.kmz",
        "html": data_dir / "mapa_reclamos_interactivo.html",
        "copy_csv": data_dir / "reclamos_hidricos_geolocalizados_copia.csv",
        "copy_kmz": data_dir / "reclamos_hidricos_geolocalizados_copia.kmz",
        "copy_html": data_dir / "mapa_reclamos_interactivo_copia.html",
        "unresolved_csv": data_dir / "reclamos_faltantes_sin_ubicacion.csv",
        "call_csv": data_dir / "reclamos_para_llamar_vecino.csv",
        "address_corrections": data_dir / "direcciones_corregidas_no_geolocalizados.json",
        "normalizer_html": data_dir / "normalizador_direcciones.html",
        "geocode_cache": data_dir / "geocode_missing_copia_cache.json",
        "ml_predictions": ml_dir / "predicciones_ml_revision.csv",
        "ml_map_html": ml_dir / "mapa_revision_predicciones_ml.html",
        "control_map_html": ml_dir / "mapa_control_predicciones_ml.html",
        "neighbor_review_html": data_dir / "ml_reintento_llamar_vecino_2026-06-07" / "revision_llamar_vecino.html",
        "neighbor_predictions": data_dir / "ml_reintento_llamar_vecino_2026-06-07" / "reintento_llamar_vecino_ml.csv",
        "ml_approvals": ml_dir / "geolocalizaciones_ml_aprobadas.csv",
        "period_csv": data_dir / "reclamos_desde_2026-05-01.csv",
        "period_kmz": data_dir / "reclamos_desde_2026-05-01.kmz",
        "period_html": data_dir / "mapa_reclamos_desde_2026-05-01.html",
        "period_unresolved_csv": data_dir / "reclamos_desde_2026-05-01_sin_ubicacion.csv",
        "period_corrections": data_dir / "direcciones_corregidas_desde_2026-05-01.json",
        "period_normalizer_html": data_dir / "normalizador_desde_2026-05-01.html",
        "period_call_csv": data_dir / "reclamos_desde_2026-05-01_llamar_vecino.csv",
    }


def configure_handler(paths):
    EditHandler.csv_path = paths["csv"]
    EditHandler.kmz_path = paths["kmz"]
    EditHandler.html_path = paths["html"]
    EditHandler.copy_csv_path = paths["copy_csv"]
    EditHandler.copy_kmz_path = paths["copy_kmz"]
    EditHandler.copy_html_path = paths["copy_html"]
    EditHandler.unresolved_csv_path = paths["unresolved_csv"]
    EditHandler.call_csv_path = paths["call_csv"]
    EditHandler.address_corrections_path = paths["address_corrections"]
    EditHandler.normalizer_html_path = paths["normalizer_html"]
    EditHandler.geocode_cache_path = paths["geocode_cache"]
    EditHandler.ml_predictions_path = paths["ml_predictions"]
    EditHandler.ml_map_html_path = paths["ml_map_html"]
    EditHandler.ml_approvals_path = paths["ml_approvals"]
    EditHandler.control_map_html_path = paths["control_map_html"]
    EditHandler.neighbor_review_html_path = paths["neighbor_review_html"]
    EditHandler.neighbor_predictions_path = paths["neighbor_predictions"]
    EditHandler.ml_output_dir = paths["ml_predictions"].parent
    EditHandler.period_csv_path = paths["period_csv"]
    EditHandler.period_kmz_path = paths["period_kmz"]
    EditHandler.period_html_path = paths["period_html"]
    EditHandler.period_unresolved_csv_path = paths["period_unresolved_csv"]
    EditHandler.period_corrections_path = paths["period_corrections"]
    EditHandler.period_normalizer_html_path = paths["period_normalizer_html"]
    EditHandler.period_call_csv_path = paths["period_call_csv"]
    if EditHandler.period_csv_path.exists():
        EditHandler.refresh_period_outputs()
    if EditHandler.copy_csv_path.exists():
        EditHandler.refresh_pages()


def find_available_port(host, preferred_port, attempts=20):
    for port in range(int(preferred_port), int(preferred_port) + attempts):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            try:
                probe.bind((host, port))
                return port
            except OSError:
                continue
    raise OSError("No se encontro un puerto local disponible.")


def open_folder(path):
    if sys.platform == "win32":
        os.startfile(str(path))
    else:
        subprocess.Popen(["xdg-open", str(path)])


class Launcher:
    def __init__(self):
        self.base_dir = application_dir()
        self.config = load_config(self.base_dir)
        self.data_dir = resolve_data_dir(self.base_dir, self.config.get("data_dir"))
        self.host = str(self.config.get("host") or DEFAULT_HOST)
        self.port = find_available_port(self.host, int(self.config.get("port") or DEFAULT_PORT))
        self.url = f"http://{self.host}:{self.port}/"
        self.server = None
        self.server_thread = None

        self.setup_logging()
        self.validate_files()
        self.start_server()
        self.build_window()
        self.root.after(500, self.open_home)

    def setup_logging(self):
        log_dir = self.base_dir / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        logging.basicConfig(
            filename=log_dir / "reclamos_hidricos.log",
            level=logging.INFO,
            format="%(asctime)s %(levelname)s %(message)s",
            encoding="utf-8",
        )

    def validate_files(self):
        self.data_dir.mkdir(parents=True, exist_ok=True)
        required = [
            self.data_dir / "index.html",
            self.data_dir / "normalizador_direcciones.html",
            self.data_dir / "reclamos_hidricos_geolocalizados_copia.csv",
        ]
        missing = [str(path.name) for path in required if not path.exists()]
        if missing:
            raise FileNotFoundError(
                "Faltan archivos en la carpeta de datos: " + ", ".join(missing)
            )

    def start_server(self):
        paths = build_data_paths(self.data_dir)
        configure_handler(paths)
        handler = partial(EditHandler, directory=str(paths["serve_dir"]))
        self.server = ThreadingHTTPServer((self.host, self.port), handler)
        prepare_server(self.server, backup_root=self.data_dir / "respaldos", log_dir=self.base_dir / "logs")
        self.server_thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.server_thread.start()
        logging.info("Servidor iniciado en %s con datos en %s", self.url, self.data_dir)

    def build_window(self):
        self.root = tk.Tk()
        self.root.title(APP_TITLE)
        self.root.geometry("510x290")
        self.root.resizable(False, False)
        self.root.configure(bg="#f3f6f8")
        self.root.protocol("WM_DELETE_WINDOW", self.close)

        header = tk.Frame(self.root, bg="#16324f", height=78)
        header.pack(fill="x")
        header.pack_propagate(False)
        tk.Label(
            header,
            text="Reclamos Hidricos",
            bg="#16324f",
            fg="white",
            font=("Segoe UI", 17, "bold"),
        ).pack(anchor="w", padx=22, pady=(15, 0))
        tk.Label(
            header,
            text="Servidor local y herramientas de geolocalizacion",
            bg="#16324f",
            fg="#c8d9e7",
            font=("Segoe UI", 9),
        ).pack(anchor="w", padx=22, pady=(2, 0))

        content = tk.Frame(self.root, bg="#f3f6f8")
        content.pack(fill="both", expand=True, padx=22, pady=18)

        tk.Label(
            content,
            text=f"Aplicacion activa en {self.url}",
            bg="#f3f6f8",
            fg="#287447",
            font=("Segoe UI", 10, "bold"),
        ).pack(anchor="w")
        tk.Label(
            content,
            text=f"Datos: {self.data_dir}",
            bg="#f3f6f8",
            fg="#607080",
            font=("Segoe UI", 9),
            wraplength=460,
            justify="left",
        ).pack(anchor="w", pady=(4, 16))

        buttons = tk.Frame(content, bg="#f3f6f8")
        buttons.pack(fill="x")
        self.make_button(buttons, "Abrir pagina principal", self.open_home, True).pack(
            side="left", fill="x", expand=True, padx=(0, 6)
        )
        self.make_button(buttons, "Abrir carpeta de datos", self.open_data_folder).pack(
            side="left", fill="x", expand=True, padx=(6, 0)
        )

        tk.Button(
            content,
            text="Cerrar aplicacion",
            command=self.close,
            relief="flat",
            bd=0,
            bg="#f3f6f8",
            fg="#9b2c2c",
            activebackground="#f3f6f8",
            activeforeground="#7f1d1d",
            font=("Segoe UI", 9, "underline"),
            cursor="hand2",
        ).pack(anchor="e", pady=(22, 0))

    def make_button(self, parent, text, command, primary=False):
        return tk.Button(
            parent,
            text=text,
            command=command,
            height=2,
            relief="flat",
            bd=0,
            bg="#24678d" if primary else "#e1e8ed",
            fg="white" if primary else "#16324f",
            activebackground="#1e5879" if primary else "#d3dde4",
            activeforeground="white" if primary else "#16324f",
            font=("Segoe UI", 10, "bold"),
            cursor="hand2",
        )

    def open_home(self):
        webbrowser.open(self.url)

    def open_data_folder(self):
        open_folder(self.data_dir)

    def close(self):
        if self.server:
            logging.info("Cerrando servidor")
            self.server.shutdown()
            self.server.server_close()
        if getattr(self, "root", None):
            self.root.destroy()

    def run(self):
        self.root.mainloop()


def main():
    try:
        Launcher().run()
    except Exception as exc:
        logging.exception("No se pudo iniciar la aplicacion")
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(
            APP_TITLE,
            f"No se pudo iniciar la aplicacion.\n\n{exc}\n\n"
            "Verifica que la carpeta datos este junto al ejecutable.",
        )
        root.destroy()
        raise


if __name__ == "__main__":
    main()
