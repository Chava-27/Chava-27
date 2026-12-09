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
import hashlib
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
PLANTILLAS = RAIZ / "plantillas"
NOMBRE_PLANTILLA = (os.environ.get("PLANTILLA")
                    or json.loads(CONFIG.read_text(encoding="utf-8")).get("plantilla") or "ondas")
PLANTILLA = PLANTILLAS / NOMBRE_PLANTILLA
TEMA = json.loads((PLANTILLA / "tema.json").read_text(encoding="utf-8"))
# Dos temas elegidos a mano (no invertidos): superficie, borde, tinta principal,
# tinta secundaria, acento del título, marca de serie y rampa secuencial (5 pasos,
# un solo tono, de "sin actividad" a "mucha"). Viven en plantillas/<nombre>/tema.json.
TEMAS = TEMA["temas"]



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
        f"<style>text{{font-family:{FUENTE}}}.t{{fill:{t['titulo']};font-size:24px;font-weight:700;letter-spacing:.2px}}"
        f".l{{fill:{t['tinta2']};font-size:18px}}.v{{fill:{t['tinta']};font-size:19px;font-weight:700}}"
        f".g{{fill:{t['tinta']};font-size:44px;font-weight:800}}.s{{fill:{t['tinta2']};font-size:15.5px}}</style>"
        f'<defs><linearGradient id="fondo" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{t["fondo"]}"/><stop offset="1" stop-color="{t["fondo2"]}"/></linearGradient>'
        f'<linearGradient id="acento" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{d0}"/><stop offset=".5" stop-color="{d1}"/><stop offset="1" stop-color="{d2}" stop-opacity="0"/></linearGradient>'
        f'<clipPath id="cm"><rect x="1" y="1" rx="13" width="{ancho - 2}" height="{alto - 2}"/></clipPath></defs>'
        f'<rect x=".5" y=".5" rx="14" width="{ancho - 1}" height="{alto - 1}" fill="url(#fondo)" stroke="{t["borde"]}"/>'
        f'<g clip-path="url(#cm)">{olas(ancho, alto, t, 15)}</g>'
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
    # Un rayo que recorre el año semana por semana. Para que parezca rayo de verdad:
    # - cada cuadro es un rayo nuevo, quebrado por desplazamiento de punto medio, con ramas;
    # - cae en golpes: destello fuerte, eco más débil y un instante apagado, a ritmo irregular;
    # - en cada golpe se ilumina la tarjeta un instante y saltan chispas donde pega;
    # - un halo alumbra las celdas que va pasando.
    import random
    azar = random.Random(27)  # fijo: la imagen sólo cambia cuando cambian los datos
    y0, y1 = arr - 14, arr + 7 * paso + 8

    def quebrar(xa, ya, xb, yb, desp, nivel):
        if nivel == 0:
            return [(xa, ya), (xb, yb)]
        xm = (xa + xb) / 2 + azar.uniform(-desp, desp)
        ym = (ya + yb) / 2 + azar.uniform(-desp, desp) * 0.25
        izq_ = quebrar(xa, ya, xm, ym, desp / 2, nivel - 1)
        return izq_[:-1] + quebrar(xm, ym, xb, yb, desp / 2, nivel - 1)

    def cuadro():
        tronco = quebrar(azar.uniform(-3, 3), y0, azar.uniform(-4, 4), y1, 15, 5)
        ramas = []
        for _ in range(azar.randint(2, 4)):
            xa, ya = tronco[azar.randint(4, len(tronco) - 8)]
            lado = azar.choice((-1, 1))
            largo = azar.uniform(14, 30)
            ramas.append(quebrar(xa, ya, xa + lado * largo * .8, ya + largo, 7, 3))
        return tronco, ramas

    def d(puntos):
        return "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in puntos)

    cuadros = [cuadro() for _ in range(9)]
    troncos = ";".join(d(tr) for tr, _ in cuadros)
    ramas = ";".join(" ".join(d(r) for r in rs) for _, rs in cuadros)
    dur_forma = f"{len(cuadros) * 0.09:.2f}s"

    def capa(dibujo, ancho_t, op, color, extra=""):
        return (f'<path d="{dibujo.split(";")[0]}" fill="none" stroke="{color}" stroke-width="{ancho_t}" stroke-linejoin="miter" '
                f'stroke-linecap="round" opacity="{op}"{extra}>'
                f'<animate attributeName="d" values="{dibujo}" dur="{dur_forma}" calcMode="discrete" repeatCount="indefinite"/></path>')

    claro = luminancia(t["fondo"]) < 0.5
    nucleo = "#f2fbff" if claro else t["titulo"]
    # Ritmo de golpes (2.6 s): destello, eco, apagado, destello doble, calma.
    golpes = 'values="1;.15;.85;0;0;1;.3;1;.1;.55;.2" keyTimes="0;.05;.09;.16;.38;.42;.46;.5;.56;.7;.85" dur="2.6s" calcMode="discrete" repeatCount="indefinite"'
    destello = 'values="0;.14;0;0;0;.1;0;.12;0;0;0" keyTimes="0;.05;.09;.16;.38;.42;.46;.5;.56;.7;.85" dur="2.6s" calcMode="discrete" repeatCount="indefinite"'
    chispas = "".join(
        f'<circle cx="{azar.uniform(-9, 9):.1f}" cy="{y1 - azar.uniform(0, 6):.1f}" r="{azar.uniform(.8, 1.8):.1f}" fill="{t["punto"]}" opacity="0">'
        f'<animate attributeName="opacity" values="0;1;0" dur=".5s" begin="{azar.uniform(0, 2.6):.2f}s" repeatCount="indefinite"/>'
        f'<animate attributeName="cy" values="{y1:.1f};{y1 - azar.uniform(6, 14):.1f}" dur=".5s" repeatCount="indefinite"/></circle>'
        for _ in range(7))
    inicio_x, fin_x = izq + paso / 2, izq + (semanas - 0.5) * paso
    leyenda += (
        f'<defs><filter id="brillo" x="-300%" y="-20%" width="700%" height="140%"><feGaussianBlur stdDeviation="3.6"/></filter>'
        f'<radialGradient id="halo"><stop offset="0" stop-color="{t["punto"]}" stop-opacity=".5"/>'
        f'<stop offset="1" stop-color="{t["punto"]}" stop-opacity="0"/></radialGradient></defs>'
        # Destello de toda la tarjeta en cada golpe.
        f'<rect x="0" y="0" width="{ANCHO}" height="{ley_y + celda + 26}" rx="14" fill="{t["punto"]}" opacity="0"><animate attributeName="opacity" {destello}/></rect>'
        f'<g transform="translate({fin_x:.1f} 0)">'
        f'<animateTransform attributeName="transform" type="translate" values="{inicio_x:.1f} 0;{fin_x:.1f} 0" dur="12s" repeatCount="indefinite"/>'
        f'<ellipse cx="0" cy="{(y0 + y1) / 2:.1f}" rx="{paso * 3:.1f}" ry="{(y1 - y0) * .65:.1f}" fill="url(#halo)" opacity=".6">'
        f'<animate attributeName="opacity" {golpes}/></ellipse>'
        f'<g><animate attributeName="opacity" {golpes}/>'
        f'{capa(troncos, 9, .55, t["ola"][1], " filter=\"url(#brillo)\"")}{capa(ramas, 5, .35, t["ola"][1], " filter=\"url(#brillo)\"")}'
        f'{capa(troncos, 3.4, .6, t["marca"])}{capa(ramas, 1.8, .55, t["marca"])}'
        f'{capa(troncos, 1.5, 1, nucleo)}{capa(ramas, .9, .9, nucleo)}{chispas}</g></g>')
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


def svg_banner():
    """Encabezado de ondas (como el de capsule-render), con el texto un poco más arriba.
    Fondo transparente: sirve igual en modo claro y oscuro."""
    b = TEMA["banner"]
    w, h = ANCHO, b["alto"]
    def ola(bordes, fase, dur, relleno, op):
        # Cada forma cuelga desde arriba y termina en un borde ondulado; se anima entre varias formas.
        def forma(y0, y1, y2):
            return f"M0 0L0 {y0}Q{w / 4:.0f} {y1} {w / 2:.0f} {(y0 + y2) / 2:.0f}T{w} {y2}L{w} 0Z"
        valores = ";".join(forma(*v) for v in bordes + bordes[:1])
        return (f'<path d="{forma(*bordes[0])}" fill="{relleno}" opacity="{op}">'
                f'<animate attributeName="d" dur="{dur}s" begin="{fase}s" repeatCount="indefinite" calcMode="spline" '
                f'keyTimes="0;.333;.667;1" keySplines=".45 0 .55 1;.45 0 .55 1;.45 0 .55 1" values="{valores}"/></path>')
    c, m = b["colores"], b["mar"]
    paradas = lambda cs: "".join(f'<stop offset="{i / (len(cs) - 1):.2f}" stop-color="{x}"/>' for i, x in enumerate(cs))
    k = h / 240
    esc = lambda tri: [tuple(round(v * k) for v in t) for t in tri]
    cuerpo = (
        ola(esc([(160, 200, 195), (185, 200, 170), (205, 175, 170)]), 0, 20, "url(#g)", .4)
        + ola(esc([(175, 220, 200), (190, 160, 180), (185, 165, 205)]), -10, 20, "url(#g)", .4))
    texto = (f'<text x="50%" y="{b["titulo_y"] * 100:.0f}%" text-anchor="middle" dominant-baseline="middle" class="n">{e(b["titulo"])}</text>'
             f'<text x="50%" y="{b["frase_y"] * 100:.0f}%" text-anchor="middle" dominant-baseline="middle" class="f">{e(b["frase"])}</text>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="{e(b["titulo"])}">'
            f'<style>text{{font-family:-apple-system,BlinkMacSystemFont,{FUENTE};fill:{b["texto"]}}}'
            f'.n{{font-size:72px;font-weight:700}}.f{{font-size:19px;font-weight:500}}</style>'
            f'<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="0">{paradas(c)}</linearGradient>'
            f'<linearGradient id="mar" x1="0" y1="0" x2="1" y2="0">{paradas(m)}</linearGradient></defs>'
            f'{cuerpo}<g>{texto}{entrada(0.1, 0, 1.1)}</g></svg>')


GITHUB_MARCA = ("M8 0c4.42 0 8 3.58 8 8a8.013 8.013 0 0 1-5.45 7.59c-.4.08-.55-.17-.55-.38 0-.27.01-1.13.01-2.2 "
                "0-.75-.25-1.23-.54-1.48 1.78-.2 3.65-.88 3.65-3.95 0-.88-.31-1.59-.82-2.15.08-.2.36-1.02-.08-2.12 0 0-.67-.22-2.2.82"
                "-.64-.18-1.32-.27-2-.27-.68 0-1.36.09-2 .27-1.53-1.03-2.2-.82-2.2-.82-.44 1.1-.16 1.92-.08 2.12-.51.56-.82 1.28-.82 2.15 "
                "0 3.06 1.86 3.75 3.64 3.95-.23.2-.44.55-.51 1.07-.46.21-1.61.55-2.33-.66-.15-.24-.6-.83-1.23-.82-.67.01-.27.38.01.53"
                ".34.19.73.9.82 1.13.16.45.68 1.31 2.69.94 0 .67.01 1.3.01 1.49 0 .21-.15.45-.55.38A7.995 7.995 0 0 1 0 8c0-4.42 3.58-8 8-8Z")


def svg_contacto(t, tipo):
    """Ícono de una sola línea (sin relleno) con su texto pequeño en cursiva, centrado debajo."""
    ancho, alto, cx = 240, 64, 120
    color = t["titulo"]
    if tipo == "correo":
        icono = (f'<g fill="none" stroke="{color}" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round">'
                 f'<rect x="{cx - 14}" y="6" width="28" height="20" rx="3"/><path d="M{cx - 13} 8 L{cx} 18 L{cx + 13} 8"/></g>')
    else:
        icono = (f'<path d="{GITHUB_MARCA}" transform="translate({cx - 13} 3) scale(1.625)" fill="none" '
                 f'stroke="{color}" stroke-width=".95" stroke-linejoin="round"/>')
    texto = TEMA["contacto"][tipo]
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{ancho}" height="{alto}" viewBox="0 0 {ancho} {alto}" role="img" aria-label="{e(texto)}">'
            f'<style>text{{font-family:{FUENTE};font-style:italic;font-size:13px;fill:{t["tinta2"]}}}</style>'
            f'{icono}<text x="{cx}" y="52" text-anchor="middle">{e(texto)}</text></svg>')


def svg_separador(t):
    """Línea vertical que se desvanece arriba y abajo, para separar los íconos de contacto."""
    c = t["marca"]
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="64" viewBox="0 0 24 64" role="presentation">'
            f'<defs><linearGradient id="v" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c}" stop-opacity="0"/>'
            f'<stop offset=".5" stop-color="{c}"/><stop offset="1" stop-color="{c}" stop-opacity="0"/></linearGradient></defs>'
            f'<rect x="11" y="4" width="1.6" height="56" rx=".8" fill="url(#v)"/></svg>')


def color_de(t, clave):
    """'marca' → t['marca']; 'ola.1' → t['ola'][1]; '#abc' se usa tal cual."""
    if clave.startswith("#"):
        return clave
    nombre, _, i = clave.partition(".")
    return t[nombre][int(i)] if i else t[nombre]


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
            f'<g mask="url(#k)">{"".join(linea(l["amplitud"], l["periodo"], color_de(t, l["color"]), l["grosor"], l["opacidad"], l["duracion"]) for l in TEMA["divisor"])}</g></svg>')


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


MAX_LINEA = TEMA["texto_animado"]["max_letras"]  # Fira Code a 24 px mide ~14.4 px por letra: 52 caben en 860 px


def ajustar(linea):
    """Acorta lo que se saldría por los lados: primero nombres largos, al final corta con '…'."""
    for largo, corto in (("Visual Basic .NET", "VB.NET"), ("Último proyecto público", "Último público"),
                         ("Mi lenguaje principal", "Lenguaje principal"), ("un proyecto privado", "algo privado")):
        if len(linea) <= MAX_LINEA:
            break
        linea = linea.replace(largo, corto)
    return linea if len(linea) <= MAX_LINEA else linea[:MAX_LINEA - 1].rstrip() + "…"


def insignias(anios, estrellas, local):
    """Las cifras bajo el encabezado: seguidores y estado del flujo en vivo; el resto, del generador."""
    from urllib.parse import quote
    tot = (local or {}).get("totales", {})
    ins = TEMA["insignias"]
    c, fe, lc, estilo = ins["color"], ins["fondo_etiqueta"], ins["logo"], ins["estilo"]
    def fija(etq, valor, logo):
        return (f'  <img src="https://img.shields.io/badge/{quote(etq)}-{quote(str(valor))}-{c}?style={estilo}'
                f'&labelColor={fe}{"&logo=" + logo + "&logoColor=" + lc if logo else ""}" alt="{e(etq)}: {e(str(valor))}" />\n')
    texto = ('<p align="center">\n'
             f'  <img src="https://img.shields.io/github/followers/{USUARIO}?label=seguidores&style={estilo}&color={c}&labelColor={fe}&logo=github&logoColor={lc}" alt="Seguidores" />\n'
             + fija("★ estrellas", estrellas, ""))
    texto += (f'  <img src="https://img.shields.io/github/actions/workflow/status/{USUARIO}/{USUARIO}/perfil.yml?label=perfil%20autom%C3%A1tico'
              f'&style={estilo}&color={c}&labelColor={fe}&logo=githubactions&logoColor={lc}" alt="Perfil automático" />\n')
    if tot.get("proyectos_activos_30") is not None:
        texto += fija("proyectos activos", tot["proyectos_activos_30"], "files")
    if anios:
        texto += fija("edad", f"{anios} años", "cakedotjs")
    if tot.get("commits_7") is not None:
        texto += fija("commits esta semana", tot["commits_7"], "git")
    return texto + "</p>\n"


def url_animada(lineas):
    from urllib.parse import quote_plus
    lineas = [ajustar(l) for l in lineas]
    ta = TEMA["texto_animado"]
    return (f"https://readme-typing-svg.demolab.com?font={quote_plus(ta['fuente'])}&weight=600&size={ta['tamano']}&duration=2800&pause=1100"
            f"&color={ta['color']}&center=true&vCenter=true&width={ta['ancho']}&height={ta['alto']}&lines=" + ";".join(quote_plus(l) for l in lineas))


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
    # En Actions el token solo ve repos públicos; el total con privados lo manda mi equipo.
    estrellas = max(estrellas, ((local or {}).get("github") or {}).get("estrellas") or 0)
    publicos = sum(1 for r in repos if not r["isPrivate"] and r["name"] != USUARIO)
    ASSETS.mkdir(exist_ok=True)
    for viejo in ("estadisticas.svg", "lenguajes.svg", "racha.svg", "actividad.svg"):
        (ASSETS / viejo).unlink(missing_ok=True)

    readme = (PLANTILLA / "README.md").read_text(encoding="utf-8")
    anios = edad()
    if anios is None and README.exists():
        m = re.search(r"Tengo (\d+) años", README.read_text(encoding="utf-8"))
        anios = int(m.group(1)) if m else None
    lenguaje_top = max(lenguajes.items(), key=lambda x: x[1])[0] if lenguajes else None

    if "banner" in TEMA:
        (ASSETS / "banner.svg").write_text(svg_banner(), encoding="utf-8")
    for modo, t in TEMAS.items():
        archivos = {
            "divisor": svg_divisor(t),
            "contacto-correo": svg_contacto(t, "correo"),
            "contacto-github": svg_contacto(t, "github"),
            "separador": svg_separador(t),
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

    readme = reemplazar(readme, "INSIGNIAS", insignias(anios, estrellas, local))
    readme = reemplazar(readme, "PROYECTOS", seccion_proyectos(repos, cfg))
    readme = reemplazar(readme, "TALLER", seccion_taller(local))
    if anios:
        readme = re.sub(r"Tengo \d+ años", f"Tengo {anios} años", readme)
    readme = reemplazar(readme, "ANIMADO", f'<p align="center">\n  <a href="https://github.com/{USUARIO}">\n    <img src="{url_animada(lineas_animadas(anios, local, repos, cfg))}" alt="Lo que hago" />\n  </a>\n</p>\n')
    # GitHub y los navegadores guardan las imágenes en caché: cada enlace lleva una huella
    # del contenido, así un cambio de diseño se ve en cuanto se publica.
    def huella(m):
        archivo = ASSETS / m.group(1)
        if not archivo.exists():
            return m.group(0)
        return f"assets/{m.group(1)}?v={hashlib.sha1(archivo.read_bytes()).hexdigest()[:8]}"
    readme = re.sub(r"assets/([\w-]+\.svg)(?:\?v=\w+)?", huella, readme)
    README.write_text(readme, encoding="utf-8", newline="\n")
    print(f"Listo: {len(repos)} repos de GitHub, datos locales: {'sí' if local else 'no'}, racha {actual}/{mayor}.")


if __name__ == "__main__":
    main()
