"""Escanea C:\\Proyectos en esta máquina y publica un resumen en el repo del perfil.

Qué sube (datos/local.json), y nada más:
- Commits por día de los últimos 364 días, de todos los repos locales, solo los tuyos
  (autor = tu git config global; el correo nunca se escribe).
- Totales: commits de 7 y 30 días, líneas agregadas y quitadas en 30 días, proyectos
  activos, repos y carpetas sin git.
- Lenguajes por tamaño de los archivos fuente (todas las carpetas, con o sin git).
- Los proyectos con actividad más reciente. El nombre solo aparece si el repo es
  público en GitHub o si está en "privados" de proyectos.json; los demás salen como
  "Proyecto privado". Nunca se suben rutas, mensajes de commit ni nombres de carpetas.

Uso: python escanear_proyectos.py [--sin-subir]
"""

import datetime as dt
import json
import os
import re
import subprocess
import sys
import urllib.request
from collections import Counter
from pathlib import Path

PERFIL = Path(__file__).resolve().parents[1]
RAIZ = Path(os.environ.get("PROYECTOS", r"C:\Proyectos"))
SALIDA = PERFIL / "datos" / "local.json"
USUARIO_GH = "Chava-27"
DIAS_MAPA = 364

OMITIR = {
    ".git", ".venv", "venv", "env", "node_modules", "bin", "obj", "build", "dist", "out",
    "packages", ".vs", ".idea", ".gradle", "__pycache__", "Dependencias", "target",
    ".pnotes", "site-packages", "Debug", "Release", "x64", "x86",
}
EXTENSIONES = {
    ".vb": "Visual Basic .NET", ".py": "Python", ".java": "Java", ".kt": "Kotlin",
    ".cpp": "C++", ".cc": "C++", ".hpp": "C++", ".h": "C/C++", ".c": "C", ".ino": "Arduino",
    ".cs": "C#", ".js": "JavaScript", ".jsx": "JavaScript", ".ts": "TypeScript", ".tsx": "TypeScript",
    ".html": "HTML", ".css": "CSS", ".scss": "CSS", ".sql": "SQL", ".ps1": "PowerShell",
    ".sh": "Shell", ".bat": "Batch", ".asm": "Ensamblador", ".rs": "Rust", ".go": "Go",
    ".php": "PHP", ".dart": "Dart", ".lua": "Lua", ".gd": "GDScript", ".swift": "Swift",
}
GENERADOS = re.compile(r"\.(designer|g|g\.i)\.(vb|cs)$|\.min\.(js|css)$", re.I)
TOPE_ARCHIVO = 2_000_000  # archivos más grandes se consideran generados o datos


def git(repo, *args):
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return r.stdout if r.returncode == 0 else ""


def buscar_repos(raiz, profundidad=4):
    repos, sueltas = [], []
    for hijo in sorted(raiz.iterdir()):
        if not hijo.is_dir() or hijo.name in OMITIR or hijo.name.startswith("."):
            continue
        encontrados = []
        pila = [(hijo, 0)]
        while pila:
            carpeta, nivel = pila.pop()
            if (carpeta / ".git").exists():
                encontrados.append(carpeta)
                continue
            if nivel >= profundidad:
                continue
            try:
                pila += [(c, nivel + 1) for c in carpeta.iterdir()
                         if c.is_dir() and c.name not in OMITIR and not c.name.startswith(".")]
            except OSError:
                pass
        repos += encontrados
        if not encontrados:
            sueltas.append(hijo)
    return repos, sueltas


def publicos_en_github():
    try:
        pet = urllib.request.Request(f"https://api.github.com/users/{USUARIO_GH}/repos?per_page=100",
                                     headers={"User-Agent": "perfil-escaner"})
        with urllib.request.urlopen(pet, timeout=30) as r:
            return {x["name"].lower() for x in json.load(r)}
    except OSError:
        return set()


def nombre_remoto(repo):
    url = git(repo, "remote", "get-url", "origin").strip()
    m = re.search(r"github\.com[:/]([^/]+)/([^/]+?)(\.git)?$", url)
    return (m.group(1).lower(), m.group(2)) if m else (None, None)


def lenguajes_de(archivos):
    tam = Counter()
    for f in archivos:
        lang = EXTENSIONES.get(f.suffix.lower())
        if not lang or GENERADOS.search(f.name):
            continue
        try:
            s = f.stat().st_size
        except OSError:
            continue
        if s <= TOPE_ARCHIVO:
            tam[lang] += s
    return tam


def archivos_sueltos(carpeta):
    for raiz, dirs, nombres in os.walk(carpeta):
        dirs[:] = [d for d in dirs if d not in OMITIR and not d.startswith(".")]
        for n in nombres:
            yield Path(raiz) / n


def estrellas_totales():
    """Estrellas de todos mis repos, privados incluidos. GitHub Actions solo ve los públicos,
    así que este total sale de aquí, con la sesión de gh de este equipo. Sin gh, no se manda."""
    try:
        r = subprocess.run(["gh", "api", "user/repos?per_page=100&affiliation=owner", "--paginate",
                            "--jq", ".[].stargazers_count"], capture_output=True, text=True, timeout=60,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode != 0:
            return None
        return sum(int(x) for x in r.stdout.split())
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def main():
    if "--sin-subir" not in sys.argv:
        git(PERFIL, "pull", "--rebase", "--autostash")
    autor_correo = subprocess.run(["git", "config", "--global", "user.email"], capture_output=True, text=True).stdout.strip()
    autor_nombre = subprocess.run(["git", "config", "--global", "user.name"], capture_output=True, text=True).stdout.strip()
    autores = [a for a in (autor_correo, autor_nombre) if a]

    cfg = json.loads((PERFIL / "proyectos.json").read_text(encoding="utf-8"))
    permitidos = {p["repo"].lower(): p["nombre"] for p in cfg.get("privados", []) if p.get("repo")}
    publicos = publicos_en_github()

    hoy = dt.date.today()
    desde_mapa = hoy - dt.timedelta(days=DIAS_MAPA - 1)
    por_dia = Counter()
    lenguajes = Counter()
    proyectos = []
    agregadas = quitadas = 0

    repos, sueltas = buscar_repos(RAIZ)
    for repo in repos:
        rutas = [repo / p for p in git(repo, "ls-files").splitlines()]
        tam = lenguajes_de(rutas)
        lenguajes.update(tam)

        filtro = [f"--author={a}" for a in autores]
        fechas = git(repo, "log", "--all", f"--since={desde_mapa.isoformat()}", "--format=%cs", *filtro).split()
        por_dia.update(fechas)

        hace30 = (hoy - dt.timedelta(days=30)).isoformat()
        for linea in git(repo, "log", "--all", f"--since={hace30}", "--numstat", "--format=", *filtro).splitlines():
            partes = linea.split("\t")
            if len(partes) == 3 and partes[0].isdigit() and not GENERADOS.search(partes[2]):
                agregadas += int(partes[0])
                quitadas += int(partes[1])

        ultimo = git(repo, "log", "--all", "-1", "--format=%cI", *filtro).strip()
        if not ultimo:
            continue
        duenio, remoto = nombre_remoto(repo)
        clave = (remoto or "").lower()
        if duenio == USUARIO_GH.lower() and clave in publicos:
            nombre, url = remoto, f"https://github.com/{USUARIO_GH}/{remoto}"
        elif clave in permitidos:
            nombre, url = permitidos[clave], None
        else:
            nombre, url = "Proyecto privado", None
        principal = tam.most_common(1)[0][0] if tam else None
        commits30 = int(git(repo, "rev-list", "--all", "--count", f"--since={hace30}", *filtro).strip() or 0)
        proyectos.append({"nombre": nombre, "url": url, "lenguaje": principal, "ultimo": ultimo, "commits_30": commits30})

    for carpeta in sueltas:
        lenguajes.update(lenguajes_de(archivos_sueltos(carpeta)))

    proyectos = [p for p in proyectos if p["nombre"] != USUARIO_GH]  # el propio perfil no cuenta
    proyectos.sort(key=lambda p: p["ultimo"], reverse=True)
    activos = sum(1 for p in proyectos if p["commits_30"] > 0)
    dias = [(desde_mapa + dt.timedelta(days=i)).isoformat() for i in range(DIAS_MAPA)]
    semana = (hoy - dt.timedelta(days=6)).isoformat()

    datos = {
        "generado": dt.datetime.now().astimezone().isoformat(timespec="minutes"),
        "commits_por_dia": {d: por_dia.get(d, 0) for d in dias},
        "totales": {
            "commits_7": sum(v for d, v in por_dia.items() if d >= semana),
            "commits_30": sum(v for d, v in por_dia.items() if d >= (hoy - dt.timedelta(days=29)).isoformat()),
            "lineas_agregadas_30": agregadas,
            "lineas_quitadas_30": quitadas,
            "proyectos_activos_30": activos,
            "repos": len(repos),
            "carpetas_sin_git": len(sueltas),
        },
        "lenguajes": dict(lenguajes.most_common(12)),
        "recientes": proyectos[:6],
    }
    estrellas = estrellas_totales()
    if estrellas is not None:
        datos["github"] = {"estrellas": estrellas}

    SALIDA.parent.mkdir(exist_ok=True)
    anterior = SALIDA.read_text(encoding="utf-8") if SALIDA.exists() else ""
    nuevo = json.dumps(datos, ensure_ascii=False, indent=2) + "\n"
    # "generado" cambia siempre; solo se sube si cambió algo más.
    sin_fecha = lambda t: re.sub(r'"generado": "[^"]*"', "", t)
    if sin_fecha(anterior) == sin_fecha(nuevo):
        print("Sin cambios en los datos locales.")
        return
    SALIDA.write_text(nuevo, encoding="utf-8", newline="\n")
    print(f"{len(repos)} repos, {len(sueltas)} carpetas sin git, {datos['totales']['commits_30']} commits en 30 días.")

    if "--sin-subir" in sys.argv:
        return
    git(PERFIL, "add", "datos/local.json")
    git(PERFIL, "commit", "-m", "Taller local: datos al día")
    subprocess.run(["git", "-C", str(PERFIL), "push"], check=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


if __name__ == "__main__":
    main()
