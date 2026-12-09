"""Regenera el perfil: la sección de proyectos del README y las imágenes de estadísticas.

Lee todo con la API GraphQL de GitHub. Con GITHUB_TOKEN solo ve lo público; con un
token personal (secreto ESTADISTICAS_TOKEN) también cuenta los lenguajes de los repos
privados. Los repos privados nunca se listan: solo los que estén en proyectos.json.

Uso: python generar_perfil.py   (variables GITHUB_TOKEN o ESTADISTICAS_TOKEN y USUARIO)
"""

import datetime as dt
import html
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
README = RAIZ / "README.md"
CONFIG = RAIZ / "proyectos.json"
ASSETS = RAIZ / "assets"

USUARIO = os.environ.get("USUARIO", "Chava-27")
TOKEN = os.environ.get("ESTADISTICAS_TOKEN") or os.environ.get("GITHUB_TOKEN")

# Paleta "tokyonight", la misma del resto del perfil.
FONDO, BORDE, TITULO, TEXTO, ACENTO, ICONO = "#1a1b27", "#2a2e42", "#70a5fd", "#38bdae", "#bf91f3", "#e0af68"
FUENTE = "'Segoe UI', Ubuntu, 'Helvetica Neue', Sans-Serif"


def consultar(query, variables):
    cuerpo = json.dumps({"query": query, "variables": variables}).encode()
    pet = urllib.request.Request(
        "https://api.github.com/graphql",
        data=cuerpo,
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
        primaryLanguage { name color }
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
    """Suma por año desde que se creó la cuenta (la API da como máximo un año por consulta)."""
    hoy = dt.datetime.now(dt.timezone.utc)
    inicio = dt.datetime.fromisoformat(creado.replace("Z", "+00:00"))
    tot = {"commits": 0, "prs": 0, "issues": 0, "privadas": 0}
    dias = {}
    desde = inicio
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
    hoy = dt.date.today().isoformat()
    # La racha actual no se rompe si hoy todavía no hay contribuciones.
    i = len(fechas) - 1
    if i >= 0 and fechas[i] == hoy and dias[fechas[i]] == 0:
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

def marco(ancho, alto, titulo, cuerpo):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{ancho}" height="{alto}" viewBox="0 0 {ancho} {alto}" role="img" aria-label="{html.escape(titulo)}">'
        f"<style>text{{font-family:{FUENTE}}}.t{{fill:{TITULO};font-size:18px;font-weight:600}}"
        f".l{{fill:{TEXTO};font-size:14px}}.v{{fill:{ACENTO};font-size:14px;font-weight:700}}"
        f".g{{fill:{ACENTO};font-size:28px;font-weight:700}}.s{{fill:{TEXTO};font-size:12px}}"
        "@keyframes a{from{opacity:0}to{opacity:1}}.f{animation:a .8s ease-in forwards;opacity:0}</style>"
        f'<rect x=".5" y=".5" rx="10" width="{ancho - 1}" height="{alto - 1}" fill="{FONDO}" stroke="{BORDE}"/>'
        f'<text x="25" y="35" class="t">{html.escape(titulo)}</text>{cuerpo}</svg>'
    )


def svg_estadisticas(tot, estrellas, seguidores, repos_publicos):
    filas = [
        ("Commits", tot["commits"]),
        ("Pull requests", tot["prs"]),
        ("Issues", tot["issues"]),
        ("Contribuciones privadas", tot["privadas"]),
        ("Repos públicos", repos_publicos),
        ("Estrellas", estrellas),
        ("Seguidores", seguidores),
    ]
    cuerpo = ""
    for n, (etq, val) in enumerate(filas):
        y = 70 + n * 25
        cuerpo += (
            f'<g class="f" style="animation-delay:{150 * n}ms">'
            f'<circle cx="32" cy="{y - 5}" r="4" fill="{ICONO}"/>'
            f'<text x="45" y="{y}" class="l">{etq}:</text>'
            f'<text x="300" y="{y}" class="v" text-anchor="end">{val:,}</text></g>'
        )
    return marco(330, 70 + len(filas) * 25, "Estadísticas de GitHub", cuerpo)


def svg_lenguajes(repos):
    suma, color = {}, {}
    for r in repos:
        for e in r["languages"]["edges"]:
            n = e["node"]["name"]
            suma[n] = suma.get(n, 0) + e["size"]
            color[n] = e["node"]["color"] or "#888888"
    top = sorted(suma.items(), key=lambda x: -x[1])[:8]
    total = sum(v for _, v in top) or 1
    ancho_barra, x, barra = 280, 25, ""
    for n, v in top:
        w = ancho_barra * v / total
        barra += f'<rect x="{x:.2f}" y="55" width="{w:.2f}" height="10" fill="{color[n]}"/>'
        x += w
    barra = f'<clipPath id="c"><rect x="25" y="55" width="{ancho_barra}" height="10" rx="5"/></clipPath><g clip-path="url(#c)">{barra}</g>'
    lista = ""
    for i, (n, v) in enumerate(top):
        cx = 25 + (i % 2) * 150
        cy = 92 + (i // 2) * 24
        lista += (
            f'<g class="f" style="animation-delay:{120 * i}ms"><circle cx="{cx + 5}" cy="{cy - 4}" r="5" fill="{color[n]}"/>'
            f'<text x="{cx + 16}" y="{cy}" class="s">{html.escape(n)} {100 * v / total:.1f}%</text></g>'
        )
    return marco(330, 92 + ((len(top) + 1) // 2) * 24, "Lenguajes más usados", barra + lista)


def svg_racha(dias, actual, mayor):
    total = sum(dias.values())
    cols = [("Contribuciones", total, "en total"), ("Racha actual", actual, "días"), ("Racha más larga", mayor, "días")]
    cuerpo = ""
    for i, (etq, val, sub) in enumerate(cols):
        cx = 95 + i * 165
        cuerpo += (
            f'<g class="f" style="animation-delay:{200 * i}ms">'
            f'<text x="{cx}" y="85" class="g" text-anchor="middle">{val:,}</text>'
            f'<text x="{cx}" y="110" class="l" text-anchor="middle">{etq}</text>'
            f'<text x="{cx}" y="128" class="s" text-anchor="middle">{sub}</text></g>'
        )
        if i:
            cuerpo += f'<line x1="{cx - 82}" y1="55" x2="{cx - 82}" y2="130" stroke="{BORDE}"/>'
    return marco(495, 150, "Racha de contribuciones", cuerpo)


def svg_actividad(dias, n=31):
    ultimos = list(dias.items())[-n:]
    ancho, alto, izq, arr, abj = 900, 260, 45, 55, 40
    maximo = max([v for _, v in ultimos] + [1])
    paso = (ancho - izq - 25) / max(len(ultimos) - 1, 1)
    pts = [(izq + i * paso, alto - abj - (alto - arr - abj) * v / maximo) for i, (_, v) in enumerate(ultimos)]
    linea = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    area = f"{izq},{alto - abj} {linea} {pts[-1][0]:.1f},{alto - abj}"
    rejilla = ""
    for k in range(5):
        y = arr + (alto - arr - abj) * k / 4
        rejilla += f'<line x1="{izq}" y1="{y:.1f}" x2="{ancho - 25}" y2="{y:.1f}" stroke="{BORDE}"/>'
        rejilla += f'<text x="{izq - 8}" y="{y + 4:.1f}" class="s" text-anchor="end">{round(maximo * (4 - k) / 4)}</text>'
    etiquetas = "".join(
        f'<text x="{x:.1f}" y="{alto - 15}" class="s" text-anchor="middle">{f[8:10]}/{f[5:7]}</text>'
        for i, ((f, _), (x, _)) in enumerate(zip(ultimos, pts)) if i % 5 == 0
    )
    puntos = "".join(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3" fill="{ICONO}"/>' for x, y in pts)
    cuerpo = (
        f'<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{TITULO}" stop-opacity=".45"/>'
        f'<stop offset="1" stop-color="{TITULO}" stop-opacity="0"/></linearGradient></defs>{rejilla}'
        f'<g class="f"><polygon points="{area}" fill="url(#g)"/><polyline points="{linea}" fill="none" stroke="{TITULO}" stroke-width="2.5"/>{puntos}</g>{etiquetas}'
    )
    return marco(ancho, alto, f"Contribuciones de los últimos {n} días", cuerpo)


# ----------------------------------------------------------------- README

def celda(texto):
    return (texto or "").replace("|", "\\|").replace("\n", " ").strip()


def seccion_proyectos(repos, cfg):
    detalles, ocultar, orden = cfg.get("detalles", {}), set(cfg.get("ocultar", [])), cfg.get("orden", [])
    publicos = [r for r in repos if not r["isPrivate"] and not r["isArchived"] and r["name"] not in ocultar and r["name"] != USUARIO]
    def clave(r):
        fijo = orden.index(r["name"]) if r["name"] in orden else len(orden)
        reciente = -dt.datetime.fromisoformat(r["pushedAt"].replace("Z", "+00:00")).timestamp() if r["pushedAt"] else 0
        return fijo, reciente

    publicos.sort(key=clave)

    filas = []
    for r in publicos:
        d = detalles.get(r["name"], {})
        descripcion = d.get("descripcion") or r["description"]
        if not descripcion:
            print(f"Aviso: {r['name']} no tiene descripción; no se lista (agrégala en GitHub o en proyectos.json).")
            continue
        tecnologia = d.get("tecnologia") or ", ".join(e["node"]["name"] for e in r["languages"]["edges"][:2]) or "—"
        estrellas = f" ⭐ {r['stargazerCount']}" if r["stargazerCount"] else ""
        filas.append(f"| {d.get('emoji', '📁')} [{r['name']}]({r['url']}){estrellas} | {celda(descripcion)} | {celda(tecnologia)} |")

    texto = "### Públicos\n\n| Proyecto | Qué hace | Tecnología |\n|---|---|---|\n" + "\n".join(filas) + "\n"
    privados = cfg.get("privados", [])
    if privados:
        texto += "\n### Código privado\n\n| Proyecto | Qué hace | Tecnología |\n|---|---|---|\n"
        texto += "\n".join(f"| {p.get('emoji', '🔒')} **{celda(p['nombre'])}** | {celda(p['descripcion'])} | {celda(p['tecnologia'])} |" for p in privados) + "\n"
    texto += f"\n<sub>Se actualiza solo cada día · última vez: {dt.date.today():%d/%m/%Y}</sub>\n"
    return texto


def reemplazar(readme, nombre, contenido):
    patron = re.compile(rf"(<!-- {nombre}:INICIO -->\n).*?(<!-- {nombre}:FIN -->)", re.S)
    if not patron.search(readme):
        raise RuntimeError(f"No están las marcas {nombre}:INICIO / {nombre}:FIN en el README")
    return patron.sub(lambda m: m.group(1) + contenido.rstrip("\n") + "\n" + m.group(2), readme)


def main():
    if not TOKEN:
        sys.exit("Falta GITHUB_TOKEN o ESTADISTICAS_TOKEN")
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    usuario, repos = leer_usuario()
    tot, dias = leer_contribuciones(usuario["createdAt"])
    actual, mayor = rachas(dias)

    ASSETS.mkdir(exist_ok=True)
    estrellas = sum(r["stargazerCount"] for r in repos)
    publicos = sum(1 for r in repos if not r["isPrivate"])
    archivos = {
        "estadisticas.svg": svg_estadisticas(tot, estrellas, usuario["followers"]["totalCount"], publicos),
        "lenguajes.svg": svg_lenguajes(repos),
        "racha.svg": svg_racha(dias, actual, mayor),
        "actividad.svg": svg_actividad(dias),
    }
    for nombre, svg in archivos.items():
        (ASSETS / nombre).write_text(svg, encoding="utf-8")

    readme = README.read_text(encoding="utf-8")
    readme = reemplazar(readme, "PROYECTOS", seccion_proyectos(repos, cfg))
    README.write_text(readme, encoding="utf-8", newline="\n")
    print(f"Listo: {len(repos)} repos leídos, racha actual {actual}, más larga {mayor}.")


if __name__ == "__main__":
    main()
