"""Regenera el perfil: secciones del README e imágenes, en modo oscuro y claro.

Fuentes:
- API GraphQL de GitHub (con GITHUB_TOKEN solo lo público; con el secreto
  ESTADISTICAS_TOKEN también los lenguajes de los repos privados).
- datos/local.json, que sube la tarea programada de la máquina de desarrollo
  (local/escanear_proyectos.py) con lo que pasa en C:\\Proyectos.

Los repos privados nunca se listan por nombre, salvo los de "privados" en proyectos.json.

Uso: python generar_perfil.py   (variables GITHUB_TOKEN o ESTADISTICAS_TOKEN y USUARIO)
"""

import datetime as dt
import html
import json
import math
import os
import re
import sys
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
README = RAIZ / "README.md"
CONFIG = RAIZ / "proyectos.json"
LOCAL = RAIZ / "datos" / "local.json"
ASSETS = RAIZ / "assets"

USUARIO = os.environ.get("USUARIO", "Chava-27")
TOKEN = os.environ.get("ESTADISTICAS_TOKEN") or os.environ.get("GITHUB_TOKEN")
ZONA = dt.timezone(dt.timedelta(hours=-6))  # centro de México
FUENTE = "'Segoe UI', Ubuntu, 'Helvetica Neue', Sans-Serif"

# Dos temas elegidos a mano (no invertidos): superficie, borde, tinta principal,
# tinta secundaria, acento del título, marca de serie y rampa secuencial (5 pasos,
# un solo tono, de "sin actividad" a "mucha").
TEMAS = {
    "oscuro": {
        "fondo": "#162a33", "fondo2": "#243f4a", "borde": "#36596a", "tinta": "#e6eef1", "tinta2": "#a5bcc5",
        "titulo": "#a9cbd8", "marca": "#6f9fb3", "punto": "#9ec3cf", "brillo": "#5f8ea1",
        "degradado": ["#8fb8c9", "#6f9fb3", "#4f7f93"],
        "ola": ["#36596a", "#5f8ea1"],
        "rampa": ["#223a44", "#2f5262", "#3f6d80", "#5b8ea3", "#8fbccc"],
    },
    "claro": {
        "fondo": "#ffffff", "fondo2": "#eef3f5", "borde": "#cbd9df", "tinta": "#14252c", "tinta2": "#4f646c",
        "titulo": "#2c5364", "marca": "#3d6b7e", "punto": "#4f7f93", "brillo": "#5f8ea1",
        "degradado": ["#2c5364", "#4f7f93", "#203a43"],
        "ola": ["#c7d7de", "#5f8ea1"],
        "rampa": ["#e7eef1", "#c3d6de", "#8fb2c1", "#55849a", "#2c5364"],
    },
}


# ----------------------------------------------------------------- GitHub

def consultar(query, variables):
    cuerpo = json.dumps({"query": query, "variables": variables}).encode()
    pet = urllib.request.Request(
        "https://api.github.com/graphql", data=cuerpo,
        headers={"Authorization": f"bearer {TOKEN}", "Content-Type": "application/json", "User-Agent": "perfil-generador"},
    )
    with urllib.request.urlopen(pet, timeout=60) as r:
        datos = json.load(r)
    if datos.get("errors"):
        raise RuntimeError(json.dumps(datos["errors"], ensure_ascii=False))
    return datos["data"]


Q_USUARIO = """
query($login: String!, $cursor: String) {
  user(login: $login) {
    createdAt
    followers { totalCount }
    repositories(ownerAffiliations: OWNER, isFork: false, first: 100, after: $cursor,
                 orderBy: {field: PUSHED_AT, direction: DESC}) {
      pageInfo { hasNextPage endCursor }
      nodes {
        name description url isPrivate isArchived stargazerCount pushedAt
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name color } }
        }
      }
    }
  }
}"""

Q_ANIO = """
query($login: String!, $desde: DateTime!, $hasta: DateTime!) {
  user(login: $login) {
    contributionsCollection(from: $desde, to: $hasta) {
      totalCommitContributions
      totalPullRequestContributions
      totalIssueContributions
      restrictedContributionsCount
      contributionCalendar { weeks { contributionDays { date contributionCount } } }
    }
  }
}"""


def leer_usuario():
    repos, cursor = [], None
    while True:
        u = consultar(Q_USUARIO, {"login": USUARIO, "cursor": cursor})["user"]
        repos += u["repositories"]["nodes"]
        info = u["repositories"]["pageInfo"]
        if not info["hasNextPage"]:
            return u, repos
        cursor = info["endCursor"]


def leer_contribuciones(creado):
    hoy = dt.datetime.now(dt.timezone.utc)
    desde = dt.datetime.fromisoformat(creado.replace("Z", "+00:00"))
    tot = {"commits": 0, "prs": 0, "issues": 0, "privadas": 0}
    dias = {}
    while desde < hoy:
        hasta = min(desde + dt.timedelta(days=365), hoy)
        c = consultar(Q_ANIO, {"login": USUARIO, "desde": desde.isoformat(), "hasta": hasta.isoformat()})["user"]["contributionsCollection"]
        tot["commits"] += c["totalCommitContributions"]
        tot["prs"] += c["totalPullRequestContributions"]
        tot["issues"] += c["totalIssueContributions"]
        tot["privadas"] += c["restrictedContributionsCount"]
        for semana in c["contributionCalendar"]["weeks"]:
            for d in semana["contributionDays"]:
                dias[d["date"]] = d["contributionCount"]
        desde = hasta
    return tot, dict(sorted(dias.items()))


def rachas(dias):
    fechas = list(dias)
    hoy = dt.datetime.now(ZONA).date().isoformat()
    i = len(fechas) - 1
    if i >= 0 and fechas[i] >= hoy and dias[fechas[i]] == 0:  # hoy todavía no cuenta en contra
        i -= 1
    actual = 0
    while i >= 0 and dias[fechas[i]] > 0:
        actual += 1
        i -= 1
    mayor = corrida = 0
    for f in fechas:
        corrida = corrida + 1 if dias[f] > 0 else 0
        mayor = max(mayor, corrida)
    return actual, mayor


# ----------------------------------------------------------------- SVG
# Rejilla común: tarjetas anchas de 880 px y medias de 435 px, todas de la misma
# altura dentro de su fila, para que el README las acomode sin deformarlas.
# Sin animaciones que oculten texto: lo que se ve en la imagen es lo que hay.

ANCHO = 880
MEDIA = 435
ALTO_MEDIA = 300

e = html.escape


def ola(ancho, base, amp, periodo, color, opacidad, dur, alto):
    """Una onda periódica que se desliza un periodo completo y vuelve a empezar sin salto."""
    x0 = -2 * periodo
    d = f"M{x0},{base} q{periodo / 4:.1f},{-2 * amp} {periodo / 2:.1f},0"
    for _ in range(int((ancho - x0 + periodo) / (periodo / 2)) + 1):
        d += f" t{periodo / 2:.1f},0"
    d += f" V{alto} H{x0} Z"
    return (f'<path d="{d}" fill="{color}" opacity="{opacidad}">'
            f'<animateTransform attributeName="transform" type="translate" values="0 0;{periodo} 0" dur="{dur}s" repeatCount="indefinite"/></path>')


def olas(ancho, alto, t, altura=26):
    """El pie de cada tarjeta: las mismas ondas del encabezado, tenues y lentas."""
    c0, c1 = t["ola"]
    return (ola(ancho, alto - altura * 0.55, altura * 0.22, 340, c0, .55, 14, alto)
            + ola(ancho, alto - altura * 0.35, altura * 0.18, 260, c1, .12, 9, alto))


def marco(t, ancho, alto, titulo, cuerpo, subtitulo=""):
    sub = f'<text x="26" y="64" class="s">{e(subtitulo)}</text>' if subtitulo else ""
    d0, d1, d2 = t["degradado"]
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{ancho}" height="{alto}" viewBox="0 0 {ancho} {alto}" role="img" aria-label="{e(titulo)}">'
        f"<title>{e(titulo)}</title>"
        f"<style>text{{font-family:{FUENTE}}}.t{{fill:{t['titulo']};font-size:21px;font-weight:700;letter-spacing:.2px}}"
        f".l{{fill:{t['tinta2']};font-size:16px}}.v{{fill:{t['tinta']};font-size:17px;font-weight:700}}"
        f".g{{fill:{t['tinta']};font-size:38px;font-weight:800}}.s{{fill:{t['tinta2']};font-size:14px}}</style>"
        f'<defs><linearGradient id="fondo" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{t["fondo"]}"/><stop offset="1" stop-color="{t["fondo2"]}"/></linearGradient>'
        f'<linearGradient id="acento" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{d0}"/><stop offset=".5" stop-color="{d1}"/><stop offset="1" stop-color="{d2}" stop-opacity="0"/></linearGradient>'
        f'<clipPath id="cm"><rect x="1" y="1" rx="13" width="{ancho - 2}" height="{alto - 2}"/></clipPath></defs>'
        f'<rect x=".5" y=".5" rx="14" width="{ancho - 1}" height="{alto - 1}" fill="url(#fondo)" stroke="{t["borde"]}"/>'
        f'<g clip-path="url(#cm)">{olas(ancho, alto, t, 15)}</g>'
        f'<rect x="26" y="0" width="{min(ancho - 52, 220)}" height="3" rx="1.5" fill="url(#acento)"/>'
        f'<text x="26" y="40" class="t">{e(titulo)}</text>{sub}{cuerpo}</svg>'
    )


def svg_estadisticas(t, tot, estrellas, seguidores, repos_publicos):
    filas = [("Commits", tot["commits"]), ("Pull requests", tot["prs"]), ("Issues", tot["issues"]),
             ("Contribuciones privadas", tot["privadas"]), ("Repos públicos", repos_publicos),
             ("Estrellas", estrellas), ("Seguidores", seguidores)]
    paso = (ALTO_MEDIA - 86) / len(filas)
    cuerpo = ""
    for n, (etq, val) in enumerate(filas):
        y = 80 + n * paso + paso / 2
        cuerpo += (f'<g><circle cx="32" cy="{y - 6:.1f}" r="4.5" fill="{t["punto"]}"/>'
                   f'<text x="48" y="{y:.1f}" class="l">{etq}</text>'
                   f'<text x="{MEDIA - 26}" y="{y:.1f}" class="v" text-anchor="end">{val:,}</text>{entrada(0.08 * n, 6)}</g>')
    return marco(t, MEDIA, ALTO_MEDIA, "En GitHub", cuerpo)


def luminancia(hexa):
    r, g, b = (int(hexa[i:i + 2], 16) / 255 for i in (1, 3, 5))
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def visible(color, fondo, minimo=2.0):
    """Aclara u oscurece un color de lenguaje hasta que se distinga del fondo (contraste ≥ 2:1)."""
    color = color or "#8b93b8"
    destino = (255, 255, 255) if luminancia(fondo) < 0.5 else (0, 0, 0)
    for k in range(11):
        rgb = [round(int(color[i:i + 2], 16) * (1 - k / 10) + destino[j] * k / 10) for j, i in enumerate((1, 3, 5))]
        prueba = "#{:02x}{:02x}{:02x}".format(*rgb)
        a, b = sorted((luminancia(prueba), luminancia(fondo)), reverse=True)
        if (a + 0.05) / (b + 0.05) >= minimo:
            return prueba
    return prueba


def svg_lenguajes(t, lenguajes, colores, fuente):
    colores = {n: visible(c, t["fondo"]) for n, c in colores.items()}
    top = sorted(lenguajes.items(), key=lambda x: -x[1])[:8]
    total = sum(v for _, v in top) or 1
    ancho, x, barra = MEDIA - 52, 26.0, ""
    for n, v in top:
        w = ancho * v / total
        # 2 px de superficie entre segmentos, para que no se fundan colores vecinos.
        barra += f'<rect x="{x:.2f}" y="82" width="{max(w - 2, 1):.2f}" height="12" fill="{colores.get(n, "#8b93b8")}"><title>{e(n)}: {100 * v / total:.1f}%</title>{crecer('width', round(max(w - 2, 1), 2), 0.1, 1.1)}</rect>'
        x += w
    barra = f'<clipPath id="c"><rect x="26" y="82" width="{ancho}" height="12" rx="5"/></clipPath><g clip-path="url(#c)">{barra}</g>'
    lista, col = "", (MEDIA - 52) / 2
    filas = (len(top) + 1) // 2
    paso = (ALTO_MEDIA - 112) / max(filas, 1)
    for i, (n, v) in enumerate(top):
        cx, cy = 26 + (i % 2) * col, 112 + (i // 2) * paso + paso / 2
        lista += (f'<g><circle cx="{cx + 5:.1f}" cy="{cy - 6:.1f}" r="5.5" fill="{colores.get(n, "#8b93b8")}"/>'
                  f'<text x="{cx + 18:.1f}" y="{cy:.1f}" class="l">{e({'Visual Basic .NET': 'VB.NET'}.get(n, n))}</text>'
                  f'<text x="{cx + col - 12:.1f}" y="{cy:.1f}" class="v" text-anchor="end">{100 * v / total:.1f}%</text>{entrada(0.2 + 0.07 * i, 6)}</g>')
    return marco(t, MEDIA, ALTO_MEDIA, "Lenguajes", barra + lista, fuente)


def svg_cifras(t, titulo, subtitulo, cifras):
    alto = 196
    col = (ANCHO - 52) / len(cifras)
    cuerpo = ""
    for i, (val, etq, sub) in enumerate(cifras):
        cx = 26 + col * i + col / 2
        cuerpo += (f'<g><text x="{cx:.1f}" y="128" class="g" text-anchor="middle">{e(val)}</text>'
                   f'<text x="{cx:.1f}" y="156" class="l" text-anchor="middle">{e(etq)}</text>'
                   f'<text x="{cx:.1f}" y="176" class="s" text-anchor="middle">{e(sub)}</text>{entrada(0.12 * i, 12)}</g>')
        if i:
            x = 26 + col * i
            cuerpo += f'<line x1="{x:.1f}" y1="88" x2="{x:.1f}" y2="176" stroke="{t["borde"]}"/>'
    return marco(t, ANCHO, alto, titulo, cuerpo, subtitulo)


def tope_redondo(maximo):
    """Máximo del eje: 4 marcas con un paso 'redondo' (1, 1.5, 2, 2.5, 3, 4, 5, 6 u 8 × 10^k)."""
    bruto = max(maximo, 4) / 4
    base = 10 ** math.floor(math.log10(bruto))
    paso = next(m * base for m in (1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10) if m * base >= bruto)
    return int(math.ceil(paso)) * 4

def svg_actividad(t, dias, n=31):
    ultimos = list(dias.items())[-n:]
    alto, izq, der, arr, abj = 310, 56, 26, 88, 44
    maximo = tope_redondo(max([v for _, v in ultimos] + [4]))
    paso = (ANCHO - izq - der) / max(len(ultimos) - 1, 1)
    alto_util = alto - arr - abj
    pts = [(izq + i * paso, alto - abj - alto_util * v / maximo) for i, (_, v) in enumerate(ultimos)]
    linea = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    area = f"{izq},{alto - abj} {linea} {pts[-1][0]:.1f},{alto - abj}"
    rejilla = ""
    for k in range(5):
        y = arr + alto_util * k / 4
        rejilla += f'<line x1="{izq}" y1="{y:.1f}" x2="{ANCHO - der}" y2="{y:.1f}" stroke="{t["borde"]}"{"" if k == 4 else " stroke-dasharray=\"3 4\""}/>'
        rejilla += f'<text x="{izq - 10}" y="{y + 4:.1f}" class="s" text-anchor="end">{maximo * (4 - k) // 4}</text>'
    etiquetas = "".join(f'<text x="{x:.1f}" y="{alto - 14}" class="s" text-anchor="middle">{f[8:10]}/{f[5:7]}</text>'
                        for i, ((f, _), (x, _)) in enumerate(zip(ultimos, pts)) if i % 5 == 0 or i == len(ultimos) - 1)
    puntos = "".join(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4.5" fill="{t["punto"]}" stroke="{t["fondo"]}" stroke-width="2"><title>{f[8:10]}/{f[5:7]}: {v}</title>{crecer('r', 4.5, 0.6 + i * 0.03, 0.4)}</circle>'
                     for i, ((f, v), (x, y)) in enumerate(zip(ultimos, pts)))
    total = sum(v for _, v in ultimos)
    largo = sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))
    cuerpo = (f'<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{t["marca"]}" stop-opacity=".30"/>'
              f'<stop offset="1" stop-color="{t["marca"]}" stop-opacity="0"/></linearGradient></defs>{rejilla}'
              f'<g><polygon points="{area}" fill="url(#g)"/>{entrada(0.5, 0, 0.9)}</g>'
              f'<polyline points="{linea}" fill="none" stroke="{t["marca"]}" stroke-width="2.5" stroke-linejoin="round" stroke-dasharray="{largo:.0f}" stroke-dashoffset="0">'
              f'<animate attributeName="stroke-dashoffset" values="{largo:.0f};0" dur="1.6s" fill="freeze" {SALIDA}/></polyline>{puntos}{etiquetas}')
    return marco(t, ANCHO, alto, f"Contribuciones en GitHub · últimos {n} días", cuerpo, f"{total:,} en total")


def svg_mapa_calor(t, por_dia):
    fechas = sorted(por_dia)
    if not fechas:
        return None
    inicio = dt.date.fromisoformat(fechas[0])
    inicio -= dt.timedelta(days=(inicio.weekday() + 1) % 7)  # semanas de domingo a sábado
    fin = dt.date.fromisoformat(fechas[-1])
    semanas = (fin - inicio).days // 7 + 1
    q = sorted(v for v in por_dia.values() if v > 0)
    cortes = [q[len(q) * k // 4] for k in (1, 2, 3)] if q else []  # cuartiles de los días con actividad
    izq, der, arr = 60, 26, 100
    hueco = 3
    celda = min(20, int((ANCHO - izq - der) / semanas) - hueco)  # llena el ancho de la tarjeta
    paso = celda + hueco
    izq = (ANCHO - semanas * paso + hueco) / 2 + 16  # centrado, con espacio para los días

    def nivel(v):
        return 0 if v == 0 else 1 + sum(v > c for c in cortes)

    cuerpo, mes_previo = "", None
    meses = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
    for s in range(semanas):
        for d in range(7):
            dia = inicio + dt.timedelta(days=s * 7 + d)
            iso = dia.isoformat()
            if iso not in por_dia:
                continue
            v = por_dia[iso]
            x, y = izq + s * paso, arr + d * paso
            cuerpo += f'<rect x="{x:.1f}" y="{y}" width="{celda}" height="{celda}" rx="3" fill="{t["rampa"][nivel(v)]}"><title>{dia:%d/%m/%Y}: {v} commits</title></rect>'
        primero = inicio + dt.timedelta(days=s * 7)
        if primero.month != mes_previo and s < semanas - 1:
            cuerpo += f'<text x="{izq + s * paso:.1f}" y="{arr - 12}" class="s">{meses[primero.month - 1]}</text>'
            mes_previo = primero.month
    for d, nombre in ((1, "lun"), (3, "mié"), (5, "vie")):
        cuerpo += f'<text x="{izq - 10:.1f}" y="{arr + d * paso + celda * 0.75:.1f}" class="s" text-anchor="end">{nombre}</text>'
    ley_y = arr + 7 * paso + 14
    ley_x = izq + semanas * paso - hueco - 5 * paso - 36
    leyenda = f'<text x="{ley_x - 8:.1f}" y="{ley_y + celda * 0.75:.1f}" class="s" text-anchor="end">Menos</text>'
    for i, c in enumerate(t["rampa"]):
        leyenda += f'<rect x="{ley_x + i * paso:.1f}" y="{ley_y}" width="{celda}" height="{celda}" rx="3" fill="{c}"/>'
    leyenda += f'<text x="{ley_x + 5 * paso + 4:.1f}" y="{ley_y + celda * 0.75:.1f}" class="s">Más</text>'
    total = sum(por_dia.values())
    activos = sum(1 for v in por_dia.values() if v)
    # Un barrido de luz que recorre el año, semana por semana.
    leyenda += (f'<rect y="{arr - 4}" width="{paso + 4}" height="{7 * paso + 4}" rx="5" fill="none" stroke="{t["punto"]}" stroke-opacity=".55" x="{izq - 2:.1f}">'
                f'<animate attributeName="x" values="{izq - 2:.1f};{izq + (semanas - 1) * paso - 2:.1f}" dur="9s" repeatCount="indefinite"/></rect>')
    return marco(t, ANCHO, ley_y + celda + 26, "En mi máquina · commits locales del último año",
                 cuerpo + leyenda, f"{total:,} commits en {activos} días con actividad, de todos mis proyectos (públicos y privados)")


# ----------------------------------------------------------------- Encabezado y divisores
# Animaciones con SMIL: el valor base del atributo es el estado final, así que si un
# visor no anima (apps móviles, vistas previas) todo se ve igual, solo quieto.
# Curva de salida suave para las entradas y movimientos lentos para lo decorativo.

CORTOS = {"Visual Basic .NET": "VB.NET", "JavaScript": "JS", "TypeScript": "TS", "PowerShell": "PS"}
MONO = "'Fira Code', 'JetBrains Mono', Consolas, monospace"
SALIDA = 'calcMode="spline" keyTimes="0;1" keySplines="0.22 1 0.36 1"'


def entrada(retraso, dy=10, dur=0.7):
    """Sube y aparece al cargar (transform + opacity); sin animación queda en su lugar.
    El retraso va dentro de la animación (empieza oculto desde el cuadro 0, sin parpadeo)."""
    total = retraso + dur
    k = retraso / total
    tiempos = f'keyTimes="0;{k:.3f};1" keySplines="0 0 1 1;0.22 1 0.36 1" calcMode="spline"'
    return (f'<animateTransform attributeName="transform" type="translate" values="0 {dy};0 {dy};0 0" dur="{total:.2f}s" fill="freeze" {tiempos}/>'
            f'<animate attributeName="opacity" values="0;0;1" dur="{total:.2f}s" fill="freeze" {tiempos}/>')


def crecer(atributo, final, retraso=0.0, dur=0.9):
    """Un atributo crece de 0 a su valor (barras, radios); el valor base ya es el final."""
    total = retraso + dur
    k = retraso / total
    return (f'<animate attributeName="{atributo}" values="0;0;{final}" dur="{total:.2f}s" fill="freeze" '
            f'keyTimes="0;{k:.3f};1" keySplines="0 0 1 1;0.22 1 0.36 1" calcMode="spline"/>')


def chip(x, y, texto, t, acento, retraso):
    ancho = 24 + len(texto) * 9.3
    borde = t["marca"] if acento else t["borde"]
    return (f'<g><rect x="{x:.1f}" y="{y}" width="{ancho:.1f}" height="36" rx="18" fill="{t["fondo2"]}" stroke="{borde}" stroke-width="1.5"/>'
            f'<text x="{x + ancho / 2:.1f}" y="{y + 23}" text-anchor="middle" class="chip">{e(texto)}</text>{entrada(retraso, 8)}</g>'), ancho


def svg_hero(t, anios, local, lenguaje_top, estrellas=None):
    """Encabezado: nombre, estado de hoy y un grafo vivo de los proyectos recientes."""
    ancho, alto = ANCHO, 340
    d0, d1, d2 = t["degradado"]
    tot = (local or {}).get("totales", {})
    recientes = (local or {}).get("recientes", [])[:6]
    ultimo = dt.datetime.fromisoformat(recientes[0]["ultimo"]).astimezone(ZONA) if recientes else None

    defs = (
        f'<defs><linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{t["fondo"]}"/><stop offset="1" stop-color="{t["fondo2"]}"/></linearGradient>'
        f'<pattern id="pt" width="24" height="24" patternUnits="userSpaceOnUse"><circle cx="2" cy="2" r="1.1" fill="{t["marca"]}" opacity=".16"/></pattern>'
        f'<radialGradient id="glow" cx="0.8" cy="0.5" r="0.45"><stop offset="0" stop-color="{t["brillo"]}" stop-opacity=".30"/><stop offset="1" stop-color="{t["brillo"]}" stop-opacity="0"/></radialGradient>'
        f'<linearGradient id="nombre" x1="0" y1="0" x2="1" y2="0" gradientUnits="objectBoundingBox"><stop offset="0" stop-color="{d0}"/><stop offset=".5" stop-color="{d1}"/><stop offset="1" stop-color="{d2}"/>'
        f'<animateTransform attributeName="gradientTransform" type="translate" values="-0.4 0;0.4 0;-0.4 0" dur="8s" repeatCount="indefinite"/></linearGradient>'
        f'<linearGradient id="arista" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{d0}" stop-opacity=".95"/><stop offset="1" stop-color="{d1}" stop-opacity=".4"/></linearGradient>'
        f'<linearGradient id="barrido" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{t["marca"]}" stop-opacity="0"/>'
        f'<stop offset=".5" stop-color="{t["marca"]}" stop-opacity=".10"/><stop offset="1" stop-color="{t["marca"]}" stop-opacity="0"/></linearGradient>'
        f'<clipPath id="caja"><rect x="1" y="1" rx="18" width="{ancho - 2}" height="{alto - 2}"/></clipPath></defs>'
    )
    estilo = (f"<style>text{{font-family:{FUENTE}}}.n{{font-size:72px;font-weight:800;letter-spacing:-1.5px}}"
              f".tag{{fill:{t['tinta2']};font-size:21px}}.est{{fill:{t['tinta']};font-size:15.5px;font-family:{MONO}}}"
              f".chip{{fill:{t['tinta']};font-size:15.5px;font-family:{MONO}}}.nl{{fill:{t['tinta2']};font-size:13.5px;font-family:{MONO}}}"
              f".nc{{fill:{t['fondo']};font-size:16px;font-weight:800;font-family:{MONO}}}</style>")

    cuerpo = (f'<rect x=".5" y=".5" rx="18" width="{ancho - 1}" height="{alto - 1}" fill="url(#bg)" stroke="{t["borde"]}"/>'
              f'<g clip-path="url(#caja)"><rect width="{ancho}" height="{alto}" fill="url(#pt)"/>'
              f'<rect width="{ancho}" height="{alto}" fill="url(#glow)"><animate attributeName="opacity" values="1;.5;1" dur="6s" repeatCount="indefinite"/></rect>'
              # Un barrido de luz que cruza la tarjeta cada tanto, como un escáner.
              f'<rect y="0" width="220" height="{alto}" fill="url(#barrido)" x="-240"><animate attributeName="x" values="-240;{ancho + 20}" dur="7s" repeatCount="indefinite"/></rect>'
              f'{olas(ancho, alto, t, 22)}</g>')

    # Estado de hoy, con un pulso como de "en línea".
    estado = f"activo · último commit {ultimo:%d/%m/%Y}" if ultimo else "construyendo cosas"
    cuerpo += (f'<g><circle cx="48" cy="58" r="6" fill="{t["marca"]}"><animate attributeName="r" values="6;11;6" dur="2.4s" repeatCount="indefinite"/>'
               f'<animate attributeName="opacity" values=".8;0;.8" dur="2.4s" repeatCount="indefinite"/></circle>'
               f'<circle cx="48" cy="58" r="5.5" fill="{t["marca"]}"/><text x="66" y="63" class="est">{e(estado)}</text>{entrada(0, 6)}</g>')
    cuerpo += (f'<g><text x="40" y="146" class="n" fill="url(#nombre)">Chava_27</text>'
               f'<rect x="378" y="96" width="5" height="54" rx="2" fill="{t["marca"]}"><animate attributeName="opacity" values="1;1;0;0" keyTimes="0;.5;.5;1" dur="1.1s" repeatCount="indefinite"/></rect>'
               f'{entrada(0.15, 14)}</g>')
    cuerpo += f'<g><text x="42" y="184" class="tag">Automatizo lo que no quiero hacer dos veces.</text>{entrada(0.3, 10)}</g>'

    chips = []
    if anios:
        chips.append((f"{anios} años", False))
    if estrellas is not None:
        chips.append((f"★ {estrellas} estrella{'s' if estrellas != 1 else ''}", False))
    if lenguaje_top:
        chips.append((CORTOS.get(lenguaje_top, lenguaje_top) + " · Python · SQL", True))
    if tot.get("commits_7") is not None:
        chips.append((f"{tot['commits_7']} commits esta semana", False))
    if tot.get("proyectos_activos_30"):
        chips.append((f"{tot['proyectos_activos_30']} proyectos activos", False))
    x, y = 42, 212
    for i, (texto, acento) in enumerate(chips):
        w = 24 + len(texto) * 9.3
        if x + w > 560:
            x, y = 42, y + 48
        pieza, w = chip(x, y, texto, t, acento, 0.45 + i * 0.1)
        cuerpo += pieza
        x += w + 10

    # Grafo: el centro soy yo; cada nodo, un proyecto reciente (tamaño = commits en 30 días).
    cx, cy, radio = 700, 166, 106
    grafo = ""
    for i, p in enumerate(recientes):
        ang = -math.pi / 2 + 2 * math.pi * i / max(len(recientes), 1)
        nx, ny = cx + radio * math.cos(ang), cy + radio * math.sin(ang)
        r = min(8 + math.sqrt(p.get("commits_30", 0)) * 1.6, 22)
        nombre = p["nombre"] if p["nombre"] != "Proyecto privado" else CORTOS.get(p.get("lenguaje") or "", p.get("lenguaje") or "privado")
        nombre = nombre.split(" · ")[0]
        nombre = nombre if len(nombre) <= 12 else nombre[:11] + "…"
        ret = 0.6 + i * 0.12
        # Un "paquete" de luz viaja del centro a cada proyecto, como datos fluyendo.
        grafo += (f'<line x1="{cx}" y1="{cy}" x2="{nx:.1f}" y2="{ny:.1f}" stroke="url(#arista)" stroke-width="2" stroke-dasharray="5 7">'
                  f'<animate attributeName="stroke-dashoffset" values="0;-24" dur="1.4s" repeatCount="indefinite"/></line>'
                  f'<circle r="3.5" fill="{t["punto"]}" opacity="0"><animateMotion path="M{cx},{cy} L{nx:.1f},{ny:.1f}" dur="2.6s" begin="{i * 0.43:.2f}s" repeatCount="indefinite"/>'
                  f'<animate attributeName="opacity" values="0;1;1;0" keyTimes="0;.15;.8;1" dur="2.6s" begin="{i * 0.43:.2f}s" repeatCount="indefinite"/></circle>'
                  f'<g><circle cx="{nx:.1f}" cy="{ny:.1f}" r="{r + 8:.1f}" fill="{t["marca"]}" opacity=".16">'
                  f'<animate attributeName="opacity" values=".16;.42;.16" dur="3.2s" begin="{i * 0.5:.1f}s" repeatCount="indefinite"/></circle>'
                  f'<circle cx="{nx:.1f}" cy="{ny:.1f}" r="{r:.1f}" fill="{t["fondo2"]}" stroke="{t["marca"]}" stroke-width="2.5"/>'
                  f'<text x="{nx:.1f}" y="{ny + r + 21:.1f}" text-anchor="middle" class="nl">{e(nombre)}</text>{entrada(ret, 6)}</g>')
    # Una órbita lenta alrededor del grafo y el nodo central.
    grafo += (f'<circle cx="{cx}" cy="{cy}" r="{radio + 34}" fill="none" stroke="{t["borde"]}" stroke-dasharray="2 8"/>'
              f'<circle r="4" fill="{t["marca"]}" opacity="0"><animate attributeName="opacity" values="1;1" dur="16s" repeatCount="indefinite"/><animateMotion dur="16s" repeatCount="indefinite" '
              f'path="M{cx},{cy - radio - 34} a{radio + 34},{radio + 34} 0 1,1 -0.1,0"/></circle>'
              f'<circle cx="{cx}" cy="{cy}" r="34" fill="{t["marca"]}" opacity=".25"><animate attributeName="r" values="32;44;32" dur="3s" repeatCount="indefinite"/>'
              f'<animate attributeName="opacity" values=".3;.05;.3" dur="3s" repeatCount="indefinite"/></circle>'
              f'<circle cx="{cx}" cy="{cy}" r="30" fill="{t["marca"]}"/><text x="{cx}" y="{cy + 6}" text-anchor="middle" class="nc">&lt;/&gt;</text>')

    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{ancho}" height="{alto}" viewBox="0 0 {ancho} {alto}" role="img" aria-label="Chava_27">'
            f"<title>Chava_27 · desarrollador de software</title>{defs}{estilo}{cuerpo}{grafo}</svg>")


def svg_divisor(t):
    d0, d1, _ = t["degradado"]
    alto, base = 34, 17
    def linea(amp, periodo, color, ancho_trazo, op, dur):
        x0 = -2 * periodo
        d = f"M{x0},{base} q{periodo / 4},{-2 * amp} {periodo / 2},0"
        for _ in range(int((ANCHO - x0 + periodo) / (periodo / 2)) + 1):
            d += f" t{periodo / 2},0"
        return (f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{ancho_trazo}" stroke-linecap="round" opacity="{op}">'
                f'<animateTransform attributeName="transform" type="translate" values="0 0;{periodo} 0" dur="{dur}s" repeatCount="indefinite"/></path>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{ANCHO}" height="{alto}" viewBox="0 0 {ANCHO} {alto}" role="presentation">'
            f'<defs><linearGradient id="m" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
            f'<stop offset=".25" stop-color="#fff"/><stop offset=".75" stop-color="#fff"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>'
            f'<mask id="k"><rect width="{ANCHO}" height="{alto}" fill="url(#m)"/></mask></defs>'
            f'<g mask="url(#k)">{linea(6, 220, t["ola"][0], 2.5, .9, 11)}{linea(4, 160, d0, 2, .85, 7)}{linea(3, 300, d1, 1.5, .6, 15)}</g></svg>')


# ----------------------------------------------------------------- README

def celda(texto):
    return (texto or "").replace("|", "\\|").replace("\n", " ").strip()


def hace(iso):
    delta = dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(iso)
    horas = delta.total_seconds() / 3600
    if horas < 1:
        return "hace un momento"
    if horas < 24:
        return f"hace {int(horas)} h"
    dias = int(horas // 24)
    return "ayer" if dias == 1 else f"hace {dias} días"


def seccion_proyectos(repos, cfg):
    detalles, ocultar, orden = cfg.get("detalles", {}), set(cfg.get("ocultar", [])), cfg.get("orden", [])
    publicos = [r for r in repos if not r["isPrivate"] and not r["isArchived"] and r["name"] not in ocultar and r["name"] != USUARIO]

    def clave(r):
        fijo = orden.index(r["name"]) if r["name"] in orden else len(orden)
        reciente = -dt.datetime.fromisoformat(r["pushedAt"].replace("Z", "+00:00")).timestamp() if r["pushedAt"] else 0
        return fijo, reciente

    filas = []
    for r in sorted(publicos, key=clave):
        d = detalles.get(r["name"], {})
        descripcion = d.get("descripcion") or r["description"]
        if not descripcion:
            print(f"Aviso: {r['name']} no tiene descripción; no se lista (agrégala en GitHub o en proyectos.json).")
            continue
        tecnologia = d.get("tecnologia") or ", ".join(x["node"]["name"] for x in r["languages"]["edges"][:2]) or "—"
        estrellas = f" ⭐ {r['stargazerCount']}" if r["stargazerCount"] else ""
        filas.append(f"| {d.get('emoji', '📁')} [{r['name']}]({r['url']}){estrellas} | {celda(descripcion)} | {celda(tecnologia)} |")

    texto = "### Públicos\n\n| Proyecto | Qué hace | Tecnología |\n|---|---|---|\n" + "\n".join(filas) + "\n"
    privados = cfg.get("privados", [])
    if privados:
        texto += "\n### Código privado\n\n| Proyecto | Qué hace | Tecnología |\n|---|---|---|\n"
        texto += "\n".join(f"| {p.get('emoji', '🔒')} **{celda(p['nombre'])}** | {celda(p['descripcion'])} | {celda(p['tecnologia'])} |" for p in privados) + "\n"
    return texto


def picture(nombre, alt, extra='width="100%" '):
    return (f'<picture><source media="(prefers-color-scheme: dark)" srcset="assets/{nombre}-oscuro.svg" />'
            f'<img {extra}src="assets/{nombre}-claro.svg" alt="{e(alt)}" /></picture>')


def seccion_taller(local):
    if not local:
        return "<sub>Todavía no hay datos de la máquina de desarrollo.</sub>\n"
    t = local["totales"]
    texto = (f'<p align="center">\n  {picture("taller", "Resumen del taller local")}\n</p>\n\n'
             f'<p align="center">\n  {picture("mapa-local", "Commits locales por día")}\n</p>\n\n')
    if local.get("recientes"):
        texto += "**Lo último que toqué**\n\n| Proyecto | Lenguaje | Commits en 30 días | Última actividad |\n|---|---|---:|---|\n"
        for p in local["recientes"]:
            nombre = f"[{p['nombre']}]({p['url']})" if p.get("url") else (f"**{p['nombre']}**" if p["nombre"] != "Proyecto privado" else "🔒 Proyecto privado")
            texto += f"| {nombre} | {celda(p.get('lenguaje') or '—')} | {p['commits_30']} | {dt.datetime.fromisoformat(p['ultimo']).astimezone(ZONA):%d/%m/%Y} |\n"
    generado = dt.datetime.fromisoformat(local["generado"]).astimezone(ZONA)
    texto += (f"\n<sub>{t['repos']} repos y {t['carpetas_sin_git']} carpetas escaneadas en mi equipo · "
              f"datos del {generado:%d/%m/%Y %H:%M} (hora del centro de México)</sub>\n")
    return texto


def reemplazar(readme, nombre, contenido):
    patron = re.compile(rf"(<!-- {nombre}:INICIO -->\n).*?(<!-- {nombre}:FIN -->)", re.S)
    if not patron.search(readme):
        raise RuntimeError(f"No están las marcas {nombre}:INICIO / {nombre}:FIN en el README")
    return patron.sub(lambda m: m.group(1) + contenido.rstrip("\n") + "\n" + m.group(2), readme)


def edad():
    """Años cumplidos, desde el secreto NACIMIENTO (AAAA-MM-DD). Sin él, no se toca el README."""
    valor = os.environ.get("NACIMIENTO", "").strip()
    if not valor:
        return None
    n = dt.date.fromisoformat(valor)
    hoy = dt.datetime.now(ZONA).date()
    return hoy.year - n.year - ((hoy.month, hoy.day) < (n.month, n.day))


def lineas_animadas(anios, local, repos, cfg):
    """El texto que se escribe solo, armado con lo que de verdad está pasando en los proyectos."""
    lineas = [f"Desarrollador de software · {anios} años" if anios else "Desarrollador de software"]
    if local:
        t = local["totales"]
        if t["commits_7"]:
            proy = t["proyectos_activos_30"]
            lineas.append(f"{t['commits_7']} commits esta semana · {proy} proyecto{'s' if proy != 1 else ''} en marcha")
        reciente = next((p for p in local.get("recientes", []) if p.get("lenguaje")), None)
        if reciente:
            donde = reciente["nombre"] if reciente["nombre"] != "Proyecto privado" else "un proyecto privado"
            lineas.append(f"Ahora mismo: {reciente['lenguaje']} en {donde}")
        if local.get("lenguajes"):
            total = sum(local["lenguajes"].values())
            n, v = max(local["lenguajes"].items(), key=lambda x: x[1])
            lineas.append(f"Mi lenguaje principal: {n} ({100 * v / total:.0f}%)")
        if t["lineas_agregadas_30"] >= 1000:
            lineas.append(f"+{t['lineas_agregadas_30']:,} líneas escritas en 30 días")
    ocultar = set(cfg.get("ocultar", [])) | {USUARIO}
    publico = next((r for r in repos if not r["isPrivate"] and r["name"] not in ocultar
                    and (r["description"] or r["name"] in cfg.get("detalles", {}))), None)
    if publico:
        lineas.append(f"Último proyecto público: {publico['name']}")
    lineas.append("Si me da flojera hacerlo dos veces, lo automatizo")
    # El servicio separa las líneas con ';': que no aparezca dentro de ninguna.
    return [l.replace(";", ",") for l in lineas]


MAX_LINEA = 52  # Fira Code a 24 px mide ~14.4 px por letra: 52 caben holgadas en 860 px


def ajustar(linea):
    """Acorta lo que se saldría por los lados: primero nombres largos, al final corta con '…'."""
    for largo, corto in (("Visual Basic .NET", "VB.NET"), ("Último proyecto público", "Último público"),
                         ("Mi lenguaje principal", "Lenguaje principal"), ("un proyecto privado", "algo privado")):
        if len(linea) <= MAX_LINEA:
            break
        linea = linea.replace(largo, corto)
    return linea if len(linea) <= MAX_LINEA else linea[:MAX_LINEA - 1].rstrip() + "…"


def url_animada(lineas):
    from urllib.parse import quote_plus
    lineas = [ajustar(l) for l in lineas]
    return ("https://readme-typing-svg.demolab.com?font=Fira+Code&weight=600&size=24&duration=2800&pause=1100"
            "&color=8FB8C9&center=true&vCenter=true&width=860&height=56&lines=" + ";".join(quote_plus(l) for l in lineas))


def main():
    if not TOKEN:
        sys.exit("Falta GITHUB_TOKEN o ESTADISTICAS_TOKEN")
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    local = json.loads(LOCAL.read_text(encoding="utf-8")) if LOCAL.exists() else None
    usuario, repos = leer_usuario()
    tot, dias = leer_contribuciones(usuario["createdAt"])
    actual, mayor = rachas(dias)

    colores = {}
    lenguajes_gh = {}
    for r in repos:
        for x in r["languages"]["edges"]:
            n = x["node"]["name"]
            lenguajes_gh[n] = lenguajes_gh.get(n, 0) + x["size"]
            colores[n] = x["node"]["color"] or colores.get(n)
    colores.update({"SQL": colores.get("TSQL", "#e38c00"), "Arduino": "#00979d", "C/C++": "#555555",
                    "Batch": "#c1f12e", "Ensamblador": "#6e4c13", "Shell": colores.get("Shell", "#89e051")})
    if local and local.get("lenguajes"):
        lenguajes, fuente = local["lenguajes"], "Todo el código de mi equipo, con y sin git"
    else:
        lenguajes, fuente = lenguajes_gh, "Repos en GitHub"

    estrellas = sum(r["stargazerCount"] for r in repos)
    publicos = sum(1 for r in repos if not r["isPrivate"] and r["name"] != USUARIO)
    ASSETS.mkdir(exist_ok=True)
    for viejo in ("estadisticas.svg", "lenguajes.svg", "racha.svg", "actividad.svg"):
        (ASSETS / viejo).unlink(missing_ok=True)

    readme = README.read_text(encoding="utf-8")
    anios = edad()
    if anios is None:
        m = re.search(r"Tengo (\d+) años", readme)
        anios = int(m.group(1)) if m else None
    lenguaje_top = max(lenguajes.items(), key=lambda x: x[1])[0] if lenguajes else None

    for modo, t in TEMAS.items():
        archivos = {
            "hero": svg_hero(t, anios, local, lenguaje_top, estrellas),
            "divisor": svg_divisor(t),
            "estadisticas": svg_estadisticas(t, tot, estrellas, usuario["followers"]["totalCount"], publicos),
            "lenguajes": svg_lenguajes(t, lenguajes, colores, fuente),
            "racha": svg_cifras(t, "Racha en GitHub", "Días seguidos con al menos una contribución",
                                [(f"{sum(dias.values()):,}", "Contribuciones", "en total"),
                                 (str(actual), "Racha actual", "días"), (str(mayor), "Racha más larga", "días")]),
            "actividad": svg_actividad(t, dias),
        }
        if local:
            lt = local["totales"]
            archivos["taller"] = svg_cifras(t, "En mi máquina", "Todo lo que pasa en mi carpeta de proyectos",
                                            [(str(lt["commits_7"]), "Commits", "últimos 7 días"),
                                             (str(lt["commits_30"]), "Commits", "últimos 30 días"),
                                             (f"+{lt['lineas_agregadas_30']:,}", "Líneas escritas", "últimos 30 días"),
                                             (str(lt["proyectos_activos_30"]), "Proyectos activos", "últimos 30 días")])
            mapa = svg_mapa_calor(t, local["commits_por_dia"])
            if mapa:
                archivos["mapa-local"] = mapa
        for nombre, svg in archivos.items():
            (ASSETS / f"{nombre}-{modo}.svg").write_text(svg, encoding="utf-8")

    readme = reemplazar(readme, "PROYECTOS", seccion_proyectos(repos, cfg))
    readme = reemplazar(readme, "TALLER", seccion_taller(local))
    if anios:
        readme = re.sub(r"Tengo \d+ años", f"Tengo {anios} años", readme)
    readme = reemplazar(readme, "ANIMADO", f'<p align="center">\n  <a href="https://github.com/{USUARIO}">\n    <img src="{url_animada(lineas_animadas(anios, local, repos, cfg))}" alt="Lo que hago" />\n  </a>\n</p>\n')
    README.write_text(readme, encoding="utf-8", newline="\n")
    print(f"Listo: {len(repos)} repos de GitHub, datos locales: {'sí' if local else 'no'}, racha {actual}/{mayor}.")


if __name__ == "__main__":
    main()
