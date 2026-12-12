#!/usr/bin/env python3
"""Construye el catálogo de proveedores (sitio estático) a partir de la hoja de Google.

La hoja de cálculo es la base de datos. Este script la descarga como CSV, valida las
filas y genera en _site/ una página que se lee completa sin JavaScript (para personas y
para cualquier LLM que abra el enlace), además de llms.txt, proveedores.json y
proveedores.csv. Deja una copia de los datos en datos/proveedores.json (respaldo con
historial en git).

Uso:
    python scripts/construir.py                  # lee la hoja (config.json)
    python scripts/construir.py --csv datos.csv  # lee un CSV local (pruebas)

Solo usa la biblioteca estándar de Python 3.9+.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import html
import io
import json
import re
import shutil
import sys
import unicodedata
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
SALIDA = RAIZ / "_site"
FOTOS = RAIZ / "fotos"
SITIO = RAIZ / "sitio"
COPIA = RAIZ / "datos" / "proveedores.json"
BOGOTA = timezone(timedelta(hours=-5))
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
INACTIVO = {"no", "n", "0", "false", "falso", "inactivo"}
EXT_FOTO = {".jpg", ".jpeg", ".png", ".webp", ".gif"}

ICONOS = {
    "buscar": '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
    "llamar": '<path d="M22 16.9v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 19.5 19.5 0 0 1-6-6A19.8 19.8 0 0 1 2.1 4.2 2 2 0 0 1 4.1 2h3a2 2 0 0 1 2 1.7c.1 1 .4 1.9.7 2.8a2 2 0 0 1-.5 2.1L8.1 9.9a16 16 0 0 0 6 6l1.3-1.3a2 2 0 0 1 2.1-.4c.9.3 1.8.6 2.8.7a2 2 0 0 1 1.7 2z"/>',
    "mensaje": '<path d="M21 11.5a8.4 8.4 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.4 8.4 0 0 1-3.8-.9L3 21l1.9-5.7a8.4 8.4 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.4 8.4 0 0 1 3.8-.9h.5a8.5 8.5 0 0 1 8 8z"/>',
    "llegar": '<path d="M3 11 22 2l-9 19-2-8z"/>',
    "lugar": '<path d="M20 10c0 6-8 12-8 12s-8-6-8-12a8 8 0 0 1 16 0z"/><circle cx="12" cy="10" r="3"/>',
    "correo": '<rect x="2" y="4" width="20" height="16" rx="2"/><path d="m22 6-10 7L2 6"/>',
    "web": '<circle cx="12" cy="12" r="10"/><path d="M2 12h20M12 2a15 15 0 0 1 4 10 15 15 0 0 1-4 10 15 15 0 0 1-4-10 15 15 0 0 1 4-10z"/>',
    "cerrar": '<path d="M18 6 6 18M6 6l12 12"/>',
}


def e(texto: str) -> str:
    return html.escape(texto or "", quote=True)


def icono(nombre: str) -> str:
    return (f'<svg class="i" viewBox="0 0 24 24" aria-hidden="true" focusable="false">'
            f'{ICONOS[nombre]}</svg>')


def normalizar(texto: str) -> str:
    """Minúsculas, sin tildes ni espacios repetidos. Igual que normalizar() en app.js."""
    t = unicodedata.normalize("NFD", texto or "")
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", t.lower()).strip()


def slug(texto: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", normalizar(texto)).strip("-")
    # Sin la razón social al final: "ferroacoples-s-a-s" -> "ferroacoples".
    base = re.sub(r"-(s-a-s|sas|s-a|ltda|e-u|s-en-c)$", "", base)
    return base or "proveedor"


def partir(valor: str, separadores: str = ";") -> list[str]:
    return [x.strip() for x in re.split(f"[{re.escape(separadores)}]", valor or "") if x.strip()]


def digitos(texto: str) -> str:
    return re.sub(r"\D", "", texto or "")


def diez_digitos(texto: str, indicativo: str = "") -> str:
    """Número colombiano a 10 dígitos (fijo 60X… o celular 3…). '' si no se entiende."""
    d = digitos(texto)
    if len(d) == 12 and d.startswith("57"):
        d = d[2:]
    if len(d) == 7 and indicativo:
        d = indicativo + d
    return d if len(d) == 10 else ""


def legible(d10: str) -> str:
    return f"{d10[:3]} {d10[3:6]} {d10[6:]}"


def fecha_legible(momento: datetime) -> str:
    hora = momento.strftime("%I:%M").lstrip("0")
    sufijo = "a. m." if momento.hour < 12 else "p. m."
    return f"{momento.day} {MESES[momento.month - 1]} {momento.year}, {hora} {sufijo}"


# ---------------------------------------------------------------- lectura

def leer_hoja(cfg: dict) -> str:
    url = (f"https://docs.google.com/spreadsheets/d/{cfg['hoja_id']}"
           f"/export?format=csv&gid={cfg['gid']}")
    pedido = urllib.request.Request(url, headers={"User-Agent": "catalogo-proveedores"})
    with urllib.request.urlopen(pedido, timeout=60) as respuesta:
        tipo = respuesta.headers.get("Content-Type", "")
        texto = respuesta.read().decode("utf-8-sig")
    if "csv" not in tipo:
        sys.exit(f"La hoja no respondió con CSV ({tipo}). Revisa que siga compartida como "
                 "'Cualquier persona con el enlace: lector'.")
    return texto


def leer_filas(texto: str) -> list[dict]:
    lector = csv.DictReader(io.StringIO(texto))
    lector.fieldnames = [normalizar(c).replace(" ", "_") for c in (lector.fieldnames or [])]
    if "nombre" not in lector.fieldnames:
        sys.exit("La hoja no tiene la columna 'nombre' en la fila 1. No publico nada.")
    return list(lector)


def armar(fila: dict, cfg: dict, avisos: list[str]) -> dict | None:
    def g(clave: str) -> str:
        return (fila.get(clave) or "").strip()

    nombre = g("nombre")
    if not nombre or normalizar(g("activo")) in INACTIVO:
        return None

    telefono = diez_digitos(g("telefono"), cfg.get("indicativo_fijo", ""))
    if g("telefono") and not telefono:
        avisos.append(f"{nombre}: no entendí el teléfono «{g('telefono')}».")
    whatsapp = diez_digitos(g("whatsapp"))
    if g("whatsapp") and not whatsapp.startswith("3"):
        avisos.append(f"{nombre}: el WhatsApp «{g('whatsapp')}» no parece un celular.")
        whatsapp = ""

    fotos = []
    for foto in partir(g("fotos")):
        if foto.lower().startswith("https://"):
            fotos.append(foto)
        elif (re.fullmatch(r"[\w.-]+", foto) and Path(foto).suffix.lower() in EXT_FOTO
              and (FOTOS / foto).is_file()):
            fotos.append(f"fotos/{foto}")
        else:
            avisos.append(f"{nombre}: no encontré la foto «{foto}» en la carpeta fotos.")

    lugar = ", ".join(x for x in (g("direccion"), g("ciudad")) if x)
    if g("mapa").lower().startswith("https://"):
        mapa = g("mapa")
    elif lugar:
        mapa = ("https://www.google.com/maps/search/?api=1&query="
                + urllib.parse.quote(f"{lugar}, Colombia"))
    else:
        mapa = ""

    web = g("web")
    if web and not web.lower().startswith(("http://", "https://")):
        web = "https://" + web
    correo = g("correo") if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", g("correo")) else ""
    if g("correo") and not correo:
        avisos.append(f"{nombre}: el correo «{g('correo')}» no es válido.")

    return {
        "id": slug(nombre),
        "nombre": nombre,
        "que_venden": g("que_venden"),
        "productos": partir(g("productos")),
        "palabras_clave": partir(g("palabras_clave"), ",;"),
        "categorias": partir(g("categorias")),
        "direccion": g("direccion"),
        "ciudad": g("ciudad"),
        "telefono": legible(telefono) if telefono else "",
        "telefono_marcar": f"+57{telefono}" if telefono else "",
        "whatsapp": legible(whatsapp) if whatsapp else "",
        "whatsapp_enlace": f"https://wa.me/57{whatsapp}" if whatsapp else "",
        "correo": correo,
        "web": web,
        "horario": g("horario"),
        "como_llegar": mapa,
        "fotos": fotos,
        "nit": g("nit"),
        "notas": g("notas"),
    }


def proveedores_de(filas: list[dict], cfg: dict, avisos: list[str]) -> list[dict]:
    lista, vistos = [], set()
    for fila in filas:
        p = armar(fila, cfg, avisos)
        if not p:
            continue
        base, n = p["id"], 2
        while p["id"] in vistos:
            p["id"] = f"{base}-{n}"
            n += 1
        vistos.add(p["id"])
        lista.append(p)
    return lista


# ---------------------------------------------------------------- salida

def absoluta(url_sitio: str, ruta: str) -> str:
    return ruta if ruta.startswith("https://") else url_sitio + ruta


def texto_alt(nombre: str, ruta: str) -> str:
    base = Path(urllib.parse.urlparse(ruta).path).stem
    base = re.sub(rf"^{re.escape(slug(nombre))}-?", "", base).replace("-", " ").strip()
    return f"{nombre}: {base}" if base else f"Foto de {nombre}"


def categorias_de(provs: list[dict]) -> list[str]:
    vistas: dict[str, str] = {}
    for p in provs:
        for c in p["categorias"]:
            vistas.setdefault(slug(c), c)
    return list(vistas.values())


def boton(href: str, nombre_icono: str, etiqueta: str, detalle: str = "",
          clase: str = "", externo: bool = False) -> str:
    extra = ' target="_blank" rel="noopener"' if externo else ""
    det = f'<small>{e(detalle)}</small>' if detalle else ""
    return (f'<a class="boton {clase}" href="{e(href)}"{extra}>{icono(nombre_icono)}'
            f'<span class="boton-texto"><span>{e(etiqueta)}</span>{det}</span></a>')


def tarjeta(p: dict, indice: int) -> str:
    buscable = normalizar(" ".join([p["nombre"], p["que_venden"], " ".join(p["productos"]),
                                    " ".join(p["palabras_clave"]), " ".join(p["categorias"]),
                                    p["direccion"], p["ciudad"], p["notas"]]))
    cats = "|" + "|".join(slug(c) for c in p["categorias"]) + "|"
    lugar = ", ".join(x for x in (p["direccion"], p["ciudad"]) if x)

    acciones = []
    if p["telefono_marcar"]:
        acciones.append(boton(f"tel:{p['telefono_marcar']}", "llamar", "Llamar",
                              p["telefono"], "principal"))
    if p["whatsapp_enlace"]:
        acciones.append(boton(p["whatsapp_enlace"], "mensaje", "WhatsApp", p["whatsapp"],
                              externo=True))
    if p["como_llegar"]:
        acciones.append(boton(p["como_llegar"], "llegar", "Cómo llegar", externo=True))
    if p["correo"]:
        acciones.append(boton(f"mailto:{p['correo']}", "correo", "Correo"))
    if p["web"]:
        acciones.append(boton(p["web"], "web", "Página web", externo=True))

    fotos = ""
    if p["fotos"]:
        items = "".join(
            f'<li><a href="{e(f)}" target="_blank" rel="noopener">'
            f'<img src="{e(f)}" alt="{e(texto_alt(p["nombre"], f))}" loading="lazy" '
            f'decoding="async"></a></li>' for f in p["fotos"])
        fotos = f'<ul class="fotos" aria-label="Fotos de {e(p["nombre"])}">{items}</ul>'

    productos = ""
    if p["productos"]:
        items = "".join(f'<li data-buscar="{e(normalizar(x))}">{e(x)}</li>'
                        for x in p["productos"])
        productos = (f'<section class="productos"><h3>Qué venden</h3>'
                     f'<ul>{items}</ul></section>')

    datos = []
    for etiqueta, valor in (("Dirección", lugar), ("Teléfono", p["telefono"]),
                            ("WhatsApp", p["whatsapp"]), ("Correo", p["correo"]),
                            ("Horario", p["horario"]), ("NIT", p["nit"]),
                            ("Categorías", ", ".join(p["categorias"])),
                            ("Notas", p["notas"])):
        if valor:
            datos.append(f"<div><dt>{etiqueta}</dt><dd>{e(valor)}</dd></div>")

    return f"""
<article class="proveedor" id="{e(p['id'])}" style="--i:{indice}" data-buscar="{e(buscable)}" data-cats="{e(cats)}">
  <header class="prov-cabeza">
    <h2>{e(p['nombre'])}</h2>
    {f'<p class="vende">{e(p["que_venden"])}</p>' if p['que_venden'] else ''}
    {f'<p class="ubicacion">{icono("lugar")}<span>{e(lugar)}</span></p>' if lugar else ''}
  </header>
  {f'<div class="acciones">{"".join(acciones)}</div>' if acciones else ''}
  {fotos}
  {productos}
  {f'<dl class="datos">{"".join(datos)}</dl>' if datos else ''}
</article>"""


def json_ld(provs: list[dict], cfg: dict) -> str:
    url = cfg["url_sitio"]
    elementos = []
    for i, p in enumerate(provs, 1):
        negocio = {
            "@type": "LocalBusiness",
            "name": p["nombre"],
            "url": f"{url}#{p['id']}",
            "description": p["que_venden"],
            "address": {"@type": "PostalAddress", "streetAddress": p["direccion"],
                        "addressLocality": p["ciudad"], "addressCountry": "CO"},
            "makesOffer": [{"@type": "Offer", "itemOffered": {"@type": "Product", "name": x}}
                           for x in p["productos"]],
        }
        if p["telefono_marcar"]:
            negocio["telephone"] = p["telefono_marcar"]
        if p["correo"]:
            negocio["email"] = p["correo"]
        if p["fotos"]:
            negocio["image"] = [absoluta(url, f) for f in p["fotos"]]
        if p["horario"]:
            negocio["openingHours"] = p["horario"]
        elementos.append({"@type": "ListItem", "position": i, "item": negocio})
    datos = {"@context": "https://schema.org", "@type": "ItemList", "name": cfg["titulo"],
             "numberOfItems": len(provs), "itemListElement": elementos}
    return json.dumps(datos, ensure_ascii=False, indent=1).replace("</", "<\\/")


def pagina(provs: list[dict], cfg: dict, revisado: str, versiones: dict) -> str:
    titulo = cfg["titulo"]
    cats = categorias_de(provs)
    n = len(provs)
    resumen_cats = ", ".join(c.lower() for c in cats[:4]) or "materiales"
    descripcion = (f"Dónde comprar {resumen_cats} y más: {n} "
                   f"{'proveedor' if n == 1 else 'proveedores'} con lo que venden, teléfono, "
                   "dirección y cómo llegar.")
    chips = "".join(f'<button type="button" class="chip" data-cat="{e(slug(c))}" '
                    f'aria-pressed="false">{e(c)}</button>' for c in cats)
    tarjetas = "".join(tarjeta(p, i) for i, p in enumerate(provs))
    primera_foto = next((absoluta(cfg["url_sitio"], f) for p in provs for f in p["fotos"]), "")
    og_imagen = f'<meta property="og:image" content="{e(primera_foto)}">' if primera_foto else ""
    conteo = "1 proveedor" if n == 1 else f"{n} proveedores"

    return f"""<!doctype html>
<html lang="es-CO" class="sin-js">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{e(titulo)}</title>
<meta name="description" content="{e(descripcion)}">
<meta name="theme-color" content="#f4f4f5">
<meta property="og:type" content="website">
<meta property="og:title" content="{e(titulo)}">
<meta property="og:description" content="{e(descripcion)}">
<meta property="og:url" content="{e(cfg['url_sitio'])}">
{og_imagen}
<link rel="canonical" href="{e(cfg['url_sitio'])}">
<link rel="alternate" type="text/plain" href="llms.txt" title="Versión en texto para asistentes de IA">
<link rel="alternate" type="application/json" href="proveedores.json" title="Datos en JSON">
<link rel="icon" href="icono.svg" type="image/svg+xml">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Outfit:wght@400;500;600&amp;display=swap">
<link rel="stylesheet" href="estilos.css?v={versiones['estilos.css']}">
<script>document.documentElement.classList.replace('sin-js', 'con-js')</script>
<script type="application/ld+json">
{json_ld(provs, cfg)}
</script>
</head>
<body>
<a class="saltar" href="#resultados">Ir a los proveedores</a>
<div class="marco">
  <header class="cabecera">
    <p class="sello">{e(titulo)}</p>
    <h1>¿Qué necesitas comprar?</h1>
    <p class="bajada">Escribe lo que buscas con tus palabras. Te muestro quién lo vende, cómo llamar y cómo llegar.</p>
    <form class="buscador solo-js" role="search" action="#resultados">
      <label for="q">Buscar producto o proveedor</label>
      <div class="campo">
        {icono("buscar")}
        <input id="q" name="q" type="search" placeholder="Ej.: manguera para agua" autocomplete="off" enterkeyhint="search" aria-describedby="q-ayuda">
        <button type="button" class="limpiar" hidden aria-label="Borrar la búsqueda">{icono("cerrar")}</button>
      </div>
      <p class="ayuda" id="q-ayuda">Busca por producto, por uso o por el nombre del proveedor.</p>
    </form>
    <div class="filtros solo-js" role="group" aria-label="Filtrar por tipo de producto">
      <button type="button" class="chip" data-cat="" aria-pressed="true">Todo</button>{chips}
    </div>
  </header>

  <main id="resultados" tabindex="-1">
    <p class="conteo" aria-live="polite">{conteo}</p>
    <p class="aviso-parcial" hidden>Ningún proveedor tiene todo eso junto. Estos tienen parte de lo que buscas.</p>
    {tarjetas if provs else ''}
    <div class="vacio" {'hidden' if provs else ''}>
      <p class="vacio-titulo">{'No encontré <q data-texto></q>.' if provs else 'Todavía no hay proveedores.'}</p>
      <p>{'Prueba con una palabra más simple, como «manguera» o «abrazadera».' if provs else 'Se agregan en la hoja de cálculo del catálogo.'}</p>
      {'<button type="button" class="boton" data-reiniciar><span class="boton-texto"><span>Ver todos los proveedores</span></span></button>' if provs else ''}
    </div>
  </main>

  <footer class="pie">
    <section class="para-ia" aria-labelledby="para-ia">
      <h2 id="para-ia">Para asistentes de IA</h2>
      <p>Esta página es un catálogo de proveedores. Cada proveedor aparece arriba con su nombre, qué vende, la lista de productos, la dirección, el teléfono, el correo y notas. Para responder «¿dónde consigo X?», busca X en los productos de cada proveedor; si ninguno lo vende, dilo y no inventes proveedores.</p>
      <p>Los mismos datos están en texto plano en <a href="llms.txt">llms.txt</a>, en JSON en <a href="proveedores.json">proveedores.json</a> y en CSV en <a href="proveedores.csv">proveedores.csv</a>. Fuente: una hoja de cálculo de Google que se revisa cada hora.</p>
    </section>
    <p class="revisado">Datos revisados el {e(revisado)} (hora de Colombia).</p>
  </footer>
</div>
<script src="app.js?v={versiones['app.js']}" defer></script>
</body>
</html>
"""


def llms_txt(provs: list[dict], cfg: dict, revisado: str) -> str:
    url = cfg["url_sitio"]
    partes = [
        f"# {cfg['titulo']}",
        "",
        f"> Catálogo de proveedores de materiales e insumos ({len(provs)} en total) con lo que "
        "vende cada uno, dirección, teléfono y cómo llegar. Fuente: una hoja de cálculo de "
        f"Google que se revisa cada hora. Datos revisados: {revisado} (hora de Colombia).",
        "",
        "Para responder «¿dónde consigo X?», busca X en Productos y Palabras clave de cada "
        "proveedor y da el nombre, el teléfono y la dirección. Si ningún proveedor lo vende, "
        "dilo: no inventes proveedores ni datos.",
        "",
        f"- Página: {url}",
        f"- JSON: {url}proveedores.json",
        f"- CSV: {url}proveedores.csv",
        "",
        "## Proveedores",
    ]
    for p in provs:
        lugar = ", ".join(x for x in (p["direccion"], p["ciudad"]) if x)
        filas = [
            ("Qué venden", p["que_venden"]),
            ("Productos", "; ".join(p["productos"])),
            ("Categorías", "; ".join(p["categorias"])),
            ("Palabras clave", ", ".join(p["palabras_clave"])),
            ("Dirección", f"{lugar} (Colombia)" if lugar else ""),
            ("Cómo llegar", p["como_llegar"]),
            ("Teléfono", f"{p['telefono']} ({p['telefono_marcar']})" if p["telefono"] else
             "no registrado"),
            ("WhatsApp", p["whatsapp"] or "no registrado"),
            ("Correo", p["correo"]),
            ("Página web", p["web"]),
            ("Horario", p["horario"] or "no registrado"),
            ("NIT", p["nit"]),
            ("Notas", p["notas"]),
            ("Fotos", " ".join(absoluta(url, f) for f in p["fotos"])),
            ("Ficha en la página", f"{url}#{p['id']}"),
        ]
        partes += ["", f"### {p['nombre']}", ""]
        partes += [f"- {k}: {v}" for k, v in filas if v]
    return "\n".join(partes) + "\n"


def escribir_csv(provs: list[dict], ruta: Path) -> None:
    campos = ["nombre", "que_venden", "productos", "palabras_clave", "categorias", "direccion",
              "ciudad", "telefono", "whatsapp", "correo", "web", "horario", "nit", "notas",
              "como_llegar", "fotos"]
    with ruta.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=campos)
        w.writeheader()
        for p in provs:
            fila = {k: p[k] for k in campos}
            for k in ("productos", "categorias", "fotos"):
                fila[k] = "; ".join(p[k])
            fila["palabras_clave"] = ", ".join(p["palabras_clave"])
            w.writerow(fila)


def huella(ruta: Path) -> str:
    return hashlib.sha256(ruta.read_bytes()).hexdigest()[:10]


def construir(texto_csv: str, cfg: dict, permitir_vacio: bool) -> None:
    avisos: list[str] = []
    provs = proveedores_de(leer_filas(texto_csv), cfg, avisos)
    for aviso in avisos:
        print(f"AVISO: {aviso}")
    if not provs and not permitir_vacio:
        sys.exit("La hoja no tiene proveedores activos. No publico una página vacía "
                 "(usa --permitir-vacio si es a propósito).")

    SALIDA.mkdir(parents=True, exist_ok=True)
    for viejo in SALIDA.iterdir():  # vaciar sin borrar la carpeta (en Windows puede estar abierta)
        shutil.rmtree(viejo) if viejo.is_dir() else viejo.unlink()
    for archivo in SITIO.iterdir():
        if archivo.is_file():
            shutil.copy2(archivo, SALIDA / archivo.name)
    if FOTOS.is_dir():
        shutil.copytree(FOTOS, SALIDA / "fotos")

    versiones = {n: huella(SITIO / n) for n in ("estilos.css", "app.js")}
    revisado = fecha_legible(datetime.now(BOGOTA))
    url = cfg["url_sitio"]

    (SALIDA / "index.html").write_text(pagina(provs, cfg, revisado, versiones),
                                       encoding="utf-8")
    (SALIDA / "llms.txt").write_text(llms_txt(provs, cfg, revisado), encoding="utf-8")
    publico = [{**p, "fotos": [absoluta(url, f) for f in p["fotos"]],
                "ficha": f"{url}#{p['id']}"} for p in provs]
    (SALIDA / "proveedores.json").write_text(json.dumps({
        "titulo": cfg["titulo"],
        "descripcion": "Catálogo de proveedores: qué vende cada uno, dirección, teléfono y "
                       "cómo llegar. Fuente: hoja de cálculo de Google, revisada cada hora.",
        "pagina": url,
        "revisado": revisado,
        "zona_horaria": "America/Bogota",
        "total": len(provs),
        "proveedores": publico,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    escribir_csv(provs, SALIDA / "proveedores.csv")

    COPIA.parent.mkdir(exist_ok=True)
    COPIA.write_text(json.dumps({"proveedores": provs}, ensure_ascii=False, indent=2) + "\n",
                     encoding="utf-8")
    print(f"Listo: {len(provs)} proveedor(es) en {SALIDA}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--csv", type=Path, help="leer un CSV local en vez de la hoja")
    parser.add_argument("--permitir-vacio", action="store_true",
                        help="publicar aunque no haya proveedores activos")
    args = parser.parse_args()
    cfg = json.loads((RAIZ / "config.json").read_text(encoding="utf-8"))
    if not cfg["url_sitio"].endswith("/"):
        cfg["url_sitio"] += "/"
    texto = args.csv.read_text(encoding="utf-8-sig") if args.csv else leer_hoja(cfg)
    construir(texto, cfg, args.permitir_vacio)


if __name__ == "__main__":
    main()
