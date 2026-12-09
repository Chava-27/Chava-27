"""Cambia la barra de progreso de la serpiente (bloques de colores) por un degradado continuo.

Los bloques originales siguen animándose igual, pero ahora sirven de máscara: dejan ver
una sola barra con degradado, así que avanza al mismo ritmo y se ve de un solo trazo.
Uso: python barra_serpiente.py dist/github-snake.svg dist/github-snake-dark.svg
"""
import json
import os
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
_cfg = json.loads((RAIZ / "proyectos.json").read_text(encoding="utf-8"))
_tema = json.loads((RAIZ / "plantillas" / (os.environ.get("PLANTILLA") or _cfg.get("plantilla") or "ondas") / "tema.json")
                   .read_text(encoding="utf-8"))
DEGRADADOS = {modo: _tema["serpiente"][modo]["barra"] for modo in ("claro", "oscuro")}


def convertir(ruta):
    svg = ruta.read_text(encoding="utf-8")
    barras = re.findall(r'<rect class="u u\w+"[^>]*/>', svg)
    if not barras or 'id="barra"' in svg:
        return False
    fin = max(float(re.search(r'x="([\d.]+)"', b).group(1)) + float(re.search(r'width="([\d.]+)"', b).group(1)) for b in barras)
    y = re.search(r'y="([\d.]+)"', barras[0]).group(1)
    alto = re.search(r'height="([\d.]+)"', barras[0]).group(1)
    colores = DEGRADADOS["oscuro" if "dark" in ruta.name else "claro"]
    paradas = "".join(f'<stop offset="{i / (len(colores) - 1):.2f}" stop-color="{c}"/>' for i, c in enumerate(colores))

    for b in barras:
        svg = svg.replace(b, "", 1)
    nuevo = (f'<defs><linearGradient id="barra" x1="0" y1="0" x2="{fin:.1f}" y2="0" gradientUnits="userSpaceOnUse">{paradas}</linearGradient>'
             f'<mask id="mb" maskUnits="userSpaceOnUse">{"".join(barras)}</mask></defs>'
             f'<rect x="0" y="{y}" width="{fin:.1f}" height="{alto}" rx="{float(alto) / 2:.1f}" fill="url(#barra)" mask="url(#mb)"/>')
    # Dentro de la máscara los bloques deben ser blancos (visibles) y sin huecos entre ellos.
    svg = svg.replace("</style>", "#mb .u{fill:#fff}</style>", 1)
    svg = svg.replace("</svg>", nuevo + "</svg>", 1)
    ruta.write_text(svg, encoding="utf-8")
    return True


if __name__ == "__main__":
    for a in sys.argv[1:]:
        print(a, "convertida" if convertir(Path(a)) else "sin cambios")
