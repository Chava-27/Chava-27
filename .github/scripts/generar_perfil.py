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
        "fondo": "#1a1b27", "borde": "#2a2e42", "tinta": "#c0caf5", "tinta2": "#8b93b8",
        "titulo": "#70a5fd", "marca": "#70a5fd", "punto": "#bf91f3",
        "rampa": ["#24283b", "#1f3b63", "#2a5a96", "#3f7fd0", "#7fb2ff"],
    },
    "claro": {
        "fondo": "#ffffff", "borde": "#d0d7de", "tinta": "#1f2328", "tinta2": "#59636e",
        "titulo": "#0b5cc4", "marca": "#0b5cc4", "punto": "#8250df",
        "rampa": ["#ebeef2", "#c3dafb", "#86b6f4", "#3f86e3", "#0b5cc4"],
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
ALTO_MEDIA = 250

e = html.escape


def marco(t, ancho, alto, titulo, cuerpo, subtitulo=""):
    sub = f'<text x="24" y="56" class="s">{e(subtitulo)}</text>' if subtitulo else ""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{ancho}" height="{alto}" viewBox="0 0 {ancho} {alto}" role="img" aria-label="{e(titulo)}">'
        f"<title>{e(titulo)}</title>"
        f"<style>text{{font-family:{FUENTE}}}.t{{fill:{t['titulo']};font-size:18px;font-weight:600}}"
        f".l{{fill:{t['tinta2']};font-size:14px}}.v{{fill:{t['tinta']};font-size:15px;font-weight:700}}"
        f".g{{fill:{t['tinta']};font-size:32px;font-weight:700}}.s{{fill:{t['tinta2']};font-size:12.5px}}</style>"
        f'<rect x=".5" y=".5" rx="12" width="{ancho - 1}" height="{alto - 1}" fill="{t["fondo"]}" stroke="{t["borde"]}"/>'
        f'<text x="24" y="36" class="t">{e(titulo)}</text>{sub}{cuerpo}</svg>'
    )


def svg_estadisticas(t, tot, estrellas, seguidores, repos_publicos):
    filas = [("Commits", tot["commits"]), ("Pull requests", tot["prs"]), ("Issues", tot["issues"]),
             ("Contribuciones privadas", tot["privadas"]), ("Repos públicos", repos_publicos),
             ("Estrellas", estrellas), ("Seguidores", seguidores)]
    paso = (ALTO_MEDIA - 78) / len(filas)
    cuerpo = ""
    for n, (etq, val) in enumerate(filas):
        y = 74 + n * paso + paso / 2
        cuerpo += (f'<circle cx="30" cy="{y - 5:.1f}" r="4" fill="{t["punto"]}"/>'
                   f'<text x="44" y="{y:.1f}" class="l">{etq}</text>'
                   f'<text x="{MEDIA - 24}" y="{y:.1f}" class="v" text-anchor="end">{val:,}</text>')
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
    ancho, x, barra = MEDIA - 48, 24.0, ""
    for n, v in top:
        w = ancho * v / total
        # 2 px de superficie entre segmentos, para que no se fundan colores vecinos.
        barra += f'<rect x="{x:.2f}" y="72" width="{max(w - 2, 1):.2f}" height="10" fill="{colores.get(n, "#8b93b8")}"><title>{e(n)}: {100 * v / total:.1f}%</title></rect>'
        x += w
    barra = f'<clipPath id="c"><rect x="24" y="72" width="{ancho}" height="10" rx="4"/></clipPath><g clip-path="url(#c)">{barra}</g>'
    lista, col = "", (MEDIA - 48) / 2
    filas = (len(top) + 1) // 2
    paso = (ALTO_MEDIA - 100) / max(filas, 1)
    for i, (n, v) in enumerate(top):
        cx, cy = 24 + (i % 2) * col, 104 + (i // 2) * paso + paso / 2
        lista += (f'<circle cx="{cx + 5:.1f}" cy="{cy - 5:.1f}" r="5" fill="{colores.get(n, "#8b93b8")}"/>'
                  f'<text x="{cx + 17:.1f}" y="{cy:.1f}" class="l">{e(n)}</text>'
                  f'<text x="{cx + col - 14:.1f}" y="{cy:.1f}" class="v" text-anchor="end">{100 * v / total:.1f}%</text>')
    return marco(t, MEDIA, ALTO_MEDIA, "Lenguajes", barra + lista, fuente)


def svg_cifras(t, titulo, subtitulo, cifras):
    alto = 170
    col = (ANCHO - 48) / len(cifras)
    cuerpo = ""
    for i, (val, etq, sub) in enumerate(cifras):
        cx = 24 + col * i + col / 2
        cuerpo += (f'<text x="{cx:.1f}" y="112" class="g" text-anchor="middle">{e(val)}</text>'
                   f'<text x="{cx:.1f}" y="136" class="l" text-anchor="middle">{e(etq)}</text>'
                   f'<text x="{cx:.1f}" y="154" class="s" text-anchor="middle">{e(sub)}</text>')
        if i:
            x = 24 + col * i
            cuerpo += f'<line x1="{x:.1f}" y1="80" x2="{x:.1f}" y2="152" stroke="{t["borde"]}"/>'
    return marco(t, ANCHO, alto, titulo, cuerpo, subtitulo)


def tope_redondo(maximo):
    """Máximo del eje: 4 marcas con un paso 'redondo' (1, 1.5, 2, 2.5, 3, 4, 5, 6 u 8 × 10^k)."""
    bruto = max(maximo, 4) / 4
    base = 10 ** math.floor(math.log10(bruto))
    paso = next(m * base for m in (1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10) if m * base >= bruto)
    return int(math.ceil(paso)) * 4

def svg_actividad(t, dias, n=31):
    ultimos = list(dias.items())[-n:]
    alto, izq, der, arr, abj = 280, 52, 24, 76, 40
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
    puntos = "".join(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="{t["marca"]}" stroke="{t["fondo"]}" stroke-width="2"><title>{f[8:10]}/{f[5:7]}: {v}</title></circle>'
                     for (f, v), (x, y) in zip(ultimos, pts))
    total = sum(v for _, v in ultimos)
    cuerpo = (f'<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{t["marca"]}" stop-opacity=".30"/>'
              f'<stop offset="1" stop-color="{t["marca"]}" stop-opacity="0"/></linearGradient></defs>{rejilla}'
              f'<polygon points="{area}" fill="url(#g)"/><polyline points="{linea}" fill="none" stroke="{t["marca"]}" stroke-width="2" stroke-linejoin="round"/>{puntos}{etiquetas}')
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
    izq, der, arr = 56, 24, 84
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
            cuerpo += f'<text x="{izq + s * paso:.1f}" y="{arr - 10}" class="s">{meses[primero.month - 1]}</text>'
            mes_previo = primero.month
    for d, nombre in ((1, "lun"), (3, "mié"), (5, "vie")):
        cuerpo += f'<text x="{izq - 10:.1f}" y="{arr + d * paso + celda * 0.75:.1f}" class="s" text-anchor="end">{nombre}</text>'
    ley_y = arr + 7 * paso + 12
    ley_x = izq + semanas * paso - hueco - 5 * paso - 36
    leyenda = f'<text x="{ley_x - 8:.1f}" y="{ley_y + celda * 0.75:.1f}" class="s" text-anchor="end">Menos</text>'
    for i, c in enumerate(t["rampa"]):
        leyenda += f'<rect x="{ley_x + i * paso:.1f}" y="{ley_y}" width="{celda}" height="{celda}" rx="3" fill="{c}"/>'
    leyenda += f'<text x="{ley_x + 5 * paso + 4:.1f}" y="{ley_y + celda * 0.75:.1f}" class="s">Más</text>'
    total = sum(por_dia.values())
    activos = sum(1 for v in por_dia.values() if v)
    return marco(t, ANCHO, ley_y + celda + 24, "En mi máquina · commits locales del último año",
                 cuerpo + leyenda, f"{total:,} commits en {activos} días con actividad, de todos mis proyectos (públicos y privados)")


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
            lineas.append(f"Esta semana: {t['commits_7']} commits · {proy} proyecto{'s' if proy != 1 else ''} activo{'s' if proy != 1 else ''} este mes")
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


def url_animada(lineas):
    from urllib.parse import quote_plus
    return ("https://readme-typing-svg.demolab.com?font=Fira+Code&weight=600&size=22&duration=3000&pause=1000"
            "&color=2EA8D8&center=true&vCenter=true&width=760&lines=" + ";".join(quote_plus(l) for l in lineas))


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

    for modo, t in TEMAS.items():
        archivos = {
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

    readme = README.read_text(encoding="utf-8")
    readme = reemplazar(readme, "PROYECTOS", seccion_proyectos(repos, cfg))
    readme = reemplazar(readme, "TALLER", seccion_taller(local))
    anios = edad()
    if anios:
        readme = re.sub(r"Tengo \d+ años", f"Tengo {anios} años", readme)
    else:
        m = re.search(r"Tengo (\d+) años", readme)
        anios = int(m.group(1)) if m else None
    readme = reemplazar(readme, "ANIMADO", f'<p align="center">\n  <a href="https://github.com/{USUARIO}">\n    <img src="{url_animada(lineas_animadas(anios, local, repos, cfg))}" alt="Lo que hago" />\n  </a>\n</p>\n')
    README.write_text(readme, encoding="utf-8", newline="\n")
    print(f"Listo: {len(repos)} repos de GitHub, datos locales: {'sí' if local else 'no'}, racha {actual}/{mayor}.")


if __name__ == "__main__":
    main()
