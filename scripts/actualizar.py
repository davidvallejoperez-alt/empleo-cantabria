#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Actualización diaria de ofertas de empleo en Cantabria.
Autor: David Vallejo Pérez (david.vallejoperez@emeal.nttdata.com)

Fuentes: InfoJobs (listados públicos), EMCAN (empleacantabria.es) y
BOE (API de datos abiertos, convocatorias de ayuntamientos de Cantabria).
Escribe docs/ofertas.json conservando las ofertas ya conocidas.
"""
import datetime as dt
import html
import json
import os
import re
import sys
import time
import unicodedata
from pathlib import Path

import requests

RUTA = Path(__file__).resolve().parent.parent / "docs" / "ofertas.json"
HOY = dt.date.today()
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
S = requests.Session()
S.headers.update({"User-Agent": UA, "Accept-Language": "es-ES,es;q=0.9"})

# Perfil: administrativo/auxiliar, salud ambiental, secretariado, recepción,
# reprografía, gestión documental, back office, grabación/digitalización de datos.
PERFIL = re.compile(
    r"administrativ|secretari|recepcion|reprograf|document|back ?office|backoffice|"
    r"grabad|digitaliz|introduc\w* de datos|datos|salud ambiental|medio ?ambiente|"
    r"prl|prevencion|archiv|ordenanza|conserje|oficina|atencion al cliente",
    re.I)
EXCLUIR = re.compile(r"comercial tasador|repartidor|conductor|mecanic|limpieza|"
                     r"camarer|cociner|peon|soldador|electricista|fontaner|"
                     r"promocion interna|enfermer|gerocultor", re.I)
KW_INFOJOBS = ["administrativo", "auxiliar-administrativo", "recepcionista",
               "secretaria", "back-office", "grabador-datos", "gestor-documental",
               "reprografia", "salud-ambiental"]


def norm(t):
    t = unicodedata.normalize("NFD", t or "")
    return "".join(c for c in t if unicodedata.category(c) != "Mn").lower()


def encaja(texto):
    n = norm(texto)
    return bool(PERFIL.search(n)) and not EXCLUIR.search(n)


def categoria(texto):
    n = norm(texto)
    if re.search(r"recepcion|secretari", n):
        return "Recepción / Secretaría"
    if re.search(r"salud ambiental|medio ?ambiente|prl|prevencion", n):
        return "Salud ambiental / PRL"
    if re.search(r"document|archiv|reprograf", n):
        return "Gestión documental"
    if re.search(r"back ?office|grabad|digitaliz|datos", n):
        return "Back office / Datos"
    return "Administrativo"


def corta(t, n=300):
    t = re.sub(r"\s+", " ", html.unescape(t or "")).strip()
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + "…"


# ---------------------------------------------------------------- InfoJobs
def objetos_code(texto):
    """Extrae los objetos {"code": ...} del estado JSON incrustado en la página."""
    u = texto.replace('\\\\"', "\x01").replace('\\"', '"').replace("\x01", '\\"')
    i = 0
    while True:
        i = u.find('{"code":"', i)
        if i < 0:
            return
        prof, j, en_cad = 0, i, False
        while j < len(u):
            c = u[j]
            if en_cad:
                if c == "\\":
                    j += 2
                    continue
                if c == '"':
                    en_cad = False
            elif c == '"':
                en_cad = True
            elif c == "{":
                prof += 1
            elif c == "}":
                prof -= 1
                if prof == 0:
                    break
            j += 1
        try:
            yield json.loads(u[i:j + 1])
        except Exception:
            pass
        i = j + 1


def salario_ij(s):
    r = (s or {}).get("range") or {}
    if not r.get("min"):
        return ""
    per = {"YEAR": "brutos/año", "MONTH": "brutos/mes", "HOUR": "€/hora"}.get(s.get("period"), "")
    a, b = int(r["min"]), int(r.get("max") or r["min"])
    f = lambda x: f"{x:,}".replace(",", ".")
    rango = f(a) if a == b else f"{f(a)}–{f(b)}"
    return f"{rango} {'€ ' if per != '€/hora' else ''}{per}".strip()


def infojobs_api(log):
    """API oficial de InfoJobs (developer.infojobs.net) si hay credenciales."""
    cid, sec = os.environ.get("INFOJOBS_CLIENT_ID"), os.environ.get("INFOJOBS_CLIENT_SECRET")
    if not cid or not sec:
        return None
    res = []
    for q in ["administrativo", "auxiliar administrativo", "recepcionista", "secretaria", "back office",
              "grabador de datos", "gestor documental", "reprografia", "salud ambiental"]:
        try:
            r = requests.get("https://api.infojobs.net/api/9/offer", auth=(cid, sec), timeout=30,
                             params={"province": "cantabria", "q": q, "maxResults": 50, "sinceDate": "_7_DAYS"})
            r.raise_for_status()
            ofertas = r.json().get("offers", [])
        except Exception as e:
            log.append(f"InfoJobs API {q}: error {e.__class__.__name__}")
            continue
        for o in ofertas:
            texto = f"{o.get('title', '')} {o.get('requirementMin', '')}"
            if not encaja(texto):
                continue
            res.append(dict(
                id="ij-" + str(o.get("id")), titulo=o.get("title", "").strip(),
                empresa=(o.get("author") or {}).get("name", ""), localidad=o.get("city", ""),
                url=(o.get("link") or "").split("?")[0], fecha=(o.get("published") or "")[:10],
                contrato=(o.get("contractType") or {}).get("value", ""), jornada=(o.get("workDay") or {}).get("value", ""),
                salario=o.get("salaryDescription", ""), descripcion=corta(o.get("requirementMin")),
                categoria=categoria(texto), fuente="InfoJobs", tipo="privada", email="", plazo=""))
        time.sleep(1)
    log.append(f"InfoJobs API: {len(res)}")
    return res


def infojobs(log):
    api = infojobs_api(log)
    if api is not None:
        return api
    res = []
    for kw in KW_INFOJOBS:
        url = f"https://www.infojobs.net/ofertas-trabajo/cantabria/{kw}"
        try:
            r = S.get(url, timeout=30)
        except requests.RequestException as e:
            log.append(f"InfoJobs {kw}: error {e.__class__.__name__}")
            continue
        if r.status_code != 200:
            log.append(f"InfoJobs {kw}: HTTP {r.status_code}")
            time.sleep(4)
            continue
        n = 0
        if '{\\"code\\":\\"' not in r.text and '{"code":"' not in r.text:
            log.append(f"InfoJobs {kw}: página sin ofertas (posible bloqueo)")
            time.sleep(4)
            continue
        for o in objetos_code(r.text):
            if not o.get("title") or not o.get("link"):
                continue
            link = "https:" + o["link"].split("?")[0] if o["link"].startswith("//") else o["link"].split("?")[0]
            texto = f"{o['title']} {o.get('description', '')}"
            if not encaja(texto):
                continue
            res.append(dict(
                id="ij-" + o["code"], titulo=o["title"].strip(), empresa=o.get("companyName") or "",
                localidad=o.get("city") or "", url=link, fecha=(o.get("publishedAt") or "")[:10],
                contrato=(o.get("contractType") or "").replace("Contrato ", "").capitalize(),
                jornada=(o.get("workday") or "").replace("Jornada ", "").capitalize(),
                salario=salario_ij(o.get("salary")), descripcion=corta(o.get("description")),
                categoria=categoria(texto), fuente="InfoJobs", tipo="privada", email="", plazo="",
                provincia=o.get("province") or o.get("provinceName") or ""))
            n += 1
        log.append(f"InfoJobs {kw}: {n}")
        time.sleep(5)
    # InfoJobs mezcla ofertas de otras provincias al final del listado.
    return [x for x in res if es_cantabria(x["localidad"], x.get("provincia", ""))]


MUNICIPIOS = None


def es_cantabria(loc, prov=""):
    if prov and "cantabria" in norm(prov):
        return True
    return norm(loc).split(" (")[0] in MUNICIPIOS


# ---------------------------------------------------------------- EMCAN
def emcan(log):
    global MUNICIPIOS
    res = []
    try:
        r = S.get("https://empleacantabria.es/ofertas-cantabria", timeout=40)
        r.raise_for_status()
    except requests.RequestException as e:
        log.append(f"EMCAN: error {e}")
        return res
    t = r.text
    # Lista de municipios del desplegable del buscador (sirve para filtrar InfoJobs).
    sel = re.search(r"municipio.*?</select>", t, re.S | re.I)
    if sel:
        for m in re.findall(r"<option[^>]*>([^<]+)</option>", sel.group(0)):
            nombre = norm(html.unescape(m)).strip()
            if ", " in nombre:  # "astillero, el" -> "el astillero"
                a, b = nombre.split(", ", 1)
                nombre = f"{b} {a}"
            MUNICIPIOS.add(nombre)
    filas = re.findall(r"<tr[^>]*>(.*?)</tr>", t, re.S | re.I)
    for f in filas:
        m = re.search(r'href="([^"]*/oferta/(\d+))"', f)
        if not m:
            continue
        celdas = [corta(re.sub(r"<[^>]+>", " ", c)) for c in re.findall(r"<td[^>]*>(.*?)</td>", f, re.S | re.I)]
        if len(celdas) < 4:
            continue
        codigo, titulo, municipio, fecha = celdas[0], celdas[1], celdas[2], celdas[3]
        if not encaja(titulo):
            continue
        url = m.group(1) if m.group(1).startswith("http") else "https://empleacantabria.es" + m.group(1)
        desc, email = detalle_emcan(url)
        try:
            fecha = dt.datetime.strptime(fecha, "%d/%m/%Y").date().isoformat()
        except ValueError:
            fecha = ""
        res.append(dict(
            id="emcan-" + m.group(2), titulo=titulo.capitalize() if titulo.isupper() else titulo,
            empresa="Oferta del Servicio Cántabro de Empleo", localidad=municipio.title(), url=url,
            fecha=fecha, contrato="", jornada="", salario="", descripcion=desc,
            categoria=categoria(titulo + " " + desc), fuente="EMCAN", tipo="privada",
            email=email, plazo=""))
        time.sleep(2)
    log.append(f"EMCAN: {len(res)}")
    return res


def detalle_emcan(url):
    try:
        t = S.get(url, timeout=30).text
    except requests.RequestException:
        return "", ""
    texto = re.sub(r"<[^>]+>", " ", re.sub(r"<script.*?</script>|<style.*?</style>", " ", t, flags=re.S))
    texto = html.unescape(re.sub(r"\s+", " ", texto))
    libre = re.search(r"Texto libre:?\s*(.*?)\s*Contacto:?\s*(.*?)\s*(INFORMACI[ÓO]N B[ÁA]SICA|$)", texto, re.I)
    if not libre:
        return "", ""
    desc = libre.group(1).capitalize()
    contacto = libre.group(2)
    # El texto del EMCAN viene cortado cada ~80 caracteres; al unirlo aparecen espacios dentro del correo.
    sin_esp = re.sub(r"\s+", "", contacto)
    em = re.search(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", sin_esp)
    email = em.group(0).lower().rstrip(".") if em else ""
    return corta(desc, 400), email


# ---------------------------------------------------------------- BOE
PUESTOS_PUBLICOS = re.compile(r"auxiliar administrativ|administrativ|ordenanza|conserje|"
                              r"salud ambiental|archiv|recepcion|subalterno", re.I)


def boe(log, dias=5):
    res = []
    for k in range(dias):
        d = HOY - dt.timedelta(days=k)
        url = f"https://www.boe.es/datosabiertos/api/boe/sumario/{d:%Y%m%d}"
        try:
            r = S.get(url, headers={"Accept": "application/json"}, timeout=30)
            if r.status_code != 200:
                continue
            data = r.json()
        except Exception:
            continue
        for it in recorrer_items(data):
            tit = it.get("titulo", "")
            n = norm(tit)
            if "(cantabria)" not in n or "convocatoria" not in n:
                continue
            ident = it.get("identificador", "")
            try:
                t = S.get(f"https://www.boe.es/diario_boe/txt.php?id={ident}", timeout=30).text
            except requests.RequestException:
                continue
            m = re.search(r'id="textoxslt"[^>]*>(.*?)</div>', t, re.S)
            texto = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", m.group(1) if m else t))).strip()
            nt = norm(texto)
            if not PUESTOS_PUBLICOS.search(nt) or "promocion interna" in nt:
                continue
            plaza = re.search(r"proveer:?\s*(.*?)(?:,\s*pertenecient|,\s*por el sistema|\.\s)", texto, re.I)
            plaza = plaza.group(1).strip() if plaza else "Convocatoria de empleo público"
            sistema = re.search(r"por el sistema de ([\w\-ó]+(?:-[\w]+)?)", texto, re.I)
            org = re.search(r"(Ayuntamiento de [^,(]+|Mancomunidad [^,(]+|Gobierno de Cantabria|Universidad de Cantabria|Junta Vecinal [^,(]+)", tit)
            pdf = it.get("url_pdf") or {}
            pdf = pdf.get("texto") if isinstance(pdf, dict) else pdf
            res.append(dict(
                id="boe-" + ident, titulo=corta(plaza[:1].upper() + plaza[1:] + (f" ({sistema.group(1)})" if sistema else ""), 200),
                empresa=org.group(1).strip() if org else "Administración pública",
                localidad=(org.group(1).replace("Ayuntamiento de ", "") if org else "Cantabria").strip(),
                url=pdf or it.get("url_html") or f"https://www.boe.es/diario_boe/txt.php?id={ident}", fecha=d.isoformat(),
                contrato="Empleo público", jornada="", salario="",
                descripcion=corta(texto, 400), categoria="Empleo público", fuente="BOE / BOC", tipo="publica", email="",
                plazo=(f"20 días hábiles desde el {(d + dt.timedelta(days=1)):%d/%m/%Y}" if "veinte dias habiles" in nt
                       else f"20 días naturales desde el {(d + dt.timedelta(days=1)):%d/%m/%Y}" if "veinte dias naturales" in nt
                       else "Ver anuncio")))
            time.sleep(1)
    log.append(f"BOE: {len(res)}")
    return res


def recorrer_items(nodo):
    if isinstance(nodo, dict):
        if "identificador" in nodo and "titulo" in nodo:
            yield nodo
        for v in nodo.values():
            yield from recorrer_items(v)
    elif isinstance(nodo, list):
        for v in nodo:
            yield from recorrer_items(v)


# ---------------------------------------------------------------- principal
def main():
    global MUNICIPIOS
    MUNICIPIOS = {"santander", "torrelavega", "camargo", "castro-urdiales", "el astillero",
                  "laredo", "pielagos", "santa cruz de bezana", "santona", "reinosa"}
    previo = json.loads(RUTA.read_text(encoding="utf-8")) if RUTA.exists() else {"ofertas": []}
    conocidas = {o["id"]: o for o in previo.get("ofertas", [])}
    log = []
    nuevas_fuente = emcan(log) + infojobs(log) + boe(log)
    vistas = set()
    nuevas = 0
    for o in nuevas_fuente:
        o.pop("provincia", None)
        vistas.add(o["id"])
        if o["id"] in conocidas:
            # Refresca datos sin perder la fecha en que se añadió.
            o["anadida"] = conocidas[o["id"]].get("anadida", HOY.isoformat())
            if not o.get("email"):
                o["email"] = conocidas[o["id"]].get("email", "")
        else:
            o["anadida"] = HOY.isoformat()
            nuevas += 1
        o["activa"] = True
        o["visto"] = HOY.isoformat()
        conocidas[o["id"]] = o
    # Retira las que llevan más de 30 días sin aparecer o publicadas hace más de 60.
    for o in conocidas.values():
        if o["id"] in vistas:
            continue
        ref = o.get("visto") or o.get("anadida") or HOY.isoformat()
        if (HOY - dt.date.fromisoformat(ref[:10])).days > 30:
            o["activa"] = False
        if o.get("tipo") == "publica" and o.get("fecha") and (HOY - dt.date.fromisoformat(o["fecha"])).days > 35:
            o["activa"] = False
    lista = sorted(conocidas.values(), key=lambda x: (x.get("anadida", ""), x.get("fecha", "")), reverse=True)
    activas = sum(1 for o in lista if o.get("activa"))
    salida = {"actualizado": HOY.isoformat(),
              "resumen": f"{nuevas} nuevas hoy · {activas} activas",
              "registro": log,
              "ofertas": lista}
    RUTA.write_text(json.dumps(salida, ensure_ascii=False, indent=1), encoding="utf-8")
    print(salida["resumen"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
