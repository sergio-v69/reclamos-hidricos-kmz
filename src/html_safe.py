"""Ayudas para insertar datos en las páginas HTML generadas sin abrir huecos de XSS."""

import html
import json
import re

_SCRIPT_UNSAFE = {
    "<": "\\u003c",
    ">": "\\u003e",
    "&": "\\u0026",
    " ": "\\u2028",
    " ": "\\u2029",
}
_SCRIPT_UNSAFE_RE = re.compile("[<>&  ]")
_PLACEHOLDER_RE = re.compile(r"__([A-Z][A-Z0-9_]*)__")


def json_for_script(value):
    """JSON listo para ir dentro de <script>: un texto como </script> no puede cerrar la etiqueta."""
    text = json.dumps(value, ensure_ascii=False)
    return _SCRIPT_UNSAFE_RE.sub(lambda match: _SCRIPT_UNSAFE[match.group(0)], text)


def html_text(value):
    """Texto para el cuerpo HTML o un atributo entre comillas."""
    text = html.escape(str(value or ""), quote=True)
    return text.replace("\u2028", "&#8232;").replace("\u2029", "&#8233;")


def fill_template(template, values):
    """Reemplaza cada __MARCADOR__ una sola vez y en una sola pasada.

    Los valores ya insertados no se vuelven a revisar, así que un dato que contenga
    el nombre de otro marcador queda tal cual. Un marcador sin valor es un error.
    """

    def replace(match):
        name = match.group(1)
        if name not in values:
            return match.group(0)
        return str(values[name])

    missing = [name for name in values if f"__{name}__" not in template]
    if missing:
        raise KeyError(f"La plantilla no tiene los marcadores: {', '.join(missing)}")
    return _PLACEHOLDER_RE.sub(replace, template)
