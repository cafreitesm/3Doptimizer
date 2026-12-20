"""Lógica del optimizador (portada de BambuP2S_Optimizer.py) trabajando 100 % en memoria."""

from __future__ import annotations

import io
import json
import os
import zipfile

from . import geometry
from .profiles import (
    BOQUILLA_P2S,
    DENSIDADES,
    PARAMETROS,
    PARAMETROS_CONTEXTO,
    PERFILES,
    VOLUMEN_P2S,
    legible,
)

CONFIG_PATH = "Metadata/project_settings.config"
MAX_DESCOMPRIMIDO = int(os.getenv("MAX_UNCOMPRESSED_MB", "800")) * 1024 * 1024


class ErrorAnalisis(ValueError):
    pass


# ------------------------------------------------- utilidades del script original

def obtener_valor(datos, clave):
    """Extrae un valor de project_settings.config aunque Bambu Studio lo guarde como lista."""
    if clave not in datos:
        return None
    val = datos[clave]
    if isinstance(val, list):
        return str(val[0]) if val else None
    return str(val)


def establecer_valor(datos, clave, nuevo_valor):
    """Actualiza el valor respetando el formato (lista o texto) original del .3mf."""
    if clave in datos and isinstance(datos[clave], list):
        datos[clave] = [str(nuevo_valor)] * max(len(datos[clave]), 1)
    else:
        datos[clave] = str(nuevo_valor)


def _iguales(a, b) -> bool:
    try:
        return abs(float(str(a).rstrip("%")) - float(str(b).rstrip("%"))) < 1e-6
    except ValueError:
        return str(a).strip().lower() == str(b).strip().lower()


def _abrir_3mf(datos: bytes) -> zipfile.ZipFile:
    z = geometry.abrir_zip(datos)
    total = sum(i.file_size for i in z.infolist())
    if total > MAX_DESCOMPRIMIDO:
        raise ErrorAnalisis("El .3mf descomprimido es demasiado grande.")
    return z


def _leer_config(z: zipfile.ZipFile) -> dict | None:
    if CONFIG_PATH not in z.namelist():
        return None
    try:
        return json.loads(z.read(CONFIG_PATH).decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise ErrorAnalisis(f"No se pudo leer {CONFIG_PATH}: {e}") from e


# ------------------------------------------------- análisis

def analizar(datos: bytes, nombre_archivo: str, perfil: str) -> dict:
    if perfil not in PERFILES:
        raise ErrorAnalisis(f"Perfil desconocido: {perfil}")
    ext = os.path.splitext(nombre_archivo.lower())[1]
    config = None
    avisos: list[dict] = []

    try:
        if ext == ".3mf":
            z = _abrir_3mf(datos)
            config = _leer_config(z)
            if config is None:
                avisos.append({
                    "nivel": "info",
                    "texto": f"El .3mf no incluye '{CONFIG_PATH}' (no se guardó desde Bambu Studio / "
                             "OrcaSlicer). Se muestran los valores recomendados sin comparar.",
                })
            try:
                objetos = geometry.analizar_3mf(z)
            except geometry.ErrorGeometria as e:
                objetos = []
                avisos.append({"nivel": "aviso", "texto": f"No se pudo analizar la geometría: {e}"})
        elif ext == ".stl":
            objetos = geometry.analizar_stl(datos)
            avisos.append({
                "nivel": "info",
                "texto": "Un STL solo contiene geometría: los parámetros se muestran como valores a "
                         "configurar en Bambu Studio tras importar el modelo.",
            })
        else:
            raise ErrorAnalisis("Formato no soportado. Sube un archivo .3mf o .stl.")
    except geometry.ErrorGeometria as e:
        raise ErrorAnalisis(str(e)) from e

    objetivo = PERFILES[perfil]
    config = config or {}
    tiene_config = bool(config)

    impresora = obtener_valor(config, "printer_settings_id") or ("Desconocida" if tiene_config else "No aplica (STL)" if ext == ".stl" else "Desconocida")
    filamento = obtener_valor(config, "filament_settings_id") or ("Desconocido" if tiene_config else "-")
    boquilla = obtener_valor(config, "nozzle_diameter") or str(BOQUILLA_P2S)

    if tiene_config:
        if _iguales(boquilla, BOQUILLA_P2S):
            avisos.append({"nivel": "ok", "texto": "Boquilla coincide (0.4 mm)."})
        else:
            avisos.append({"nivel": "aviso", "texto": f"Boquilla en 3MF ({boquilla} mm) distinta de tu P2S física (0.4 mm)."})
        if "P2S" not in impresora.upper():
            avisos.append({"nivel": "aviso", "texto": f"Impresora del perfil ({impresora}) no es Bambu Lab P2S. Cámbiala antes de laminar."})
        else:
            avisos.append({"nivel": "ok", "texto": f"Impresora: {impresora}."})

    parametros = []
    for clave, recomendado in objetivo.items():
        ubicacion, nombre, _ = PARAMETROS[clave]
        actual = obtener_valor(config, clave) if tiene_config else None
        if not tiene_config:
            estado = "sugerido"
        elif actual is None:
            estado = "ausente"
        elif _iguales(actual, recomendado):
            estado = "ok"
        else:
            estado = "cambiar"
        parametros.append({
            "clave": clave, "ubicacion": ubicacion, "nombre": nombre,
            "actual": legible(clave, actual), "recomendado": legible(clave, recomendado),
            "estado": estado,
        })

    contexto = []
    if tiene_config:
        for clave in PARAMETROS_CONTEXTO:
            if clave in objetivo:
                continue
            actual = obtener_valor(config, clave)
            if actual is not None:
                ubicacion, nombre, _ = PARAMETROS[clave]
                contexto.append({"clave": clave, "ubicacion": ubicacion, "nombre": nombre, "actual": legible(clave, actual)})

    sugerencias = _reglas_geometria(objetos, perfil, avisos)

    resultado = {
        "archivo": nombre_archivo,
        "tipo": ext.lstrip("."),
        "perfil": perfil,
        "impresora": impresora,
        "filamento": filamento,
        "boquilla": boquilla,
        "avisos": avisos,
        "parametros": parametros,
        "contexto": contexto,
        "geometria": objetos,
        "sugerencias_geometria": sugerencias,
    }
    resultado["texto"] = informe_texto(resultado)
    return resultado


def _reglas_geometria(objetos: list[dict], perfil: str, avisos: list[dict]) -> list[dict]:
    sugerencias = []
    if not objetos:
        return sugerencias
    densidad = DENSIDADES.get(perfil, 1.24)
    max_voladizo = max(o["porcentaje_voladizos"] for o in objetos)
    max_esbeltez = max(o["esbeltez_altura_base"] for o in objetos)
    min_contacto = min(o["ratio_contacto_huella"] for o in objetos)
    volumen = sum(o["volumen_cm3"] for o in objetos)

    for o in objetos:
        d = o["dimensiones_mm"]
        if d["x"] > VOLUMEN_P2S[0] or d["y"] > VOLUMEN_P2S[1] or d["z"] > VOLUMEN_P2S[2]:
            avisos.append({"nivel": "aviso", "texto": f"'{o['nombre']}' ({d['x']}×{d['y']}×{d['z']} mm) no cabe en el volumen de la P2S (256×256×256 mm): escálalo o divídelo."})
        if not o["malla_cerrada"]:
            avisos.append({"nivel": "aviso", "texto": f"'{o['nombre']}' tiene {o['aristas_no_manifold']} aristas no manifold: usa clic derecho > Arreglar modelo en Bambu Studio."})

    if max_voladizo > 8:
        sugerencias += [
            {"ubicacion": "Proceso > Global > Soporte", "nombre": "Habilitar soporte", "valor": "Activado",
             "motivo": f"≈{max_voladizo}% de la superficie son voladizos de más de 45°."},
            {"ubicacion": "Proceso > Global > Soporte", "nombre": "Tipo de soporte", "valor": "Árbol (auto)",
             "motivo": "Los soportes de árbol dejan menos marcas y se retiran mejor en piezas estéticas."},
        ]
    elif max_voladizo > 2:
        sugerencias.append({"ubicacion": "Proceso > Global > Soporte", "nombre": "Habilitar soporte", "valor": "Revisar en Vista previa",
                            "motivo": f"Voladizos moderados (≈{max_voladizo}%): pueden imprimirse sin soporte si son puentes cortos."})
    else:
        sugerencias.append({"ubicacion": "Proceso > Global > Soporte", "nombre": "Habilitar soporte", "valor": "Desactivado",
                            "motivo": "Prácticamente sin voladizos de más de 45°."})

    if max_esbeltez > 3 or min_contacto < 0.15:
        sugerencias.append({"ubicacion": "Proceso > Global > Otros", "nombre": "Borde (Brim) > Tipo", "valor": "Solo exterior (5 mm)",
                            "motivo": f"Pieza esbelta (altura/base {max_esbeltez}) o poca superficie apoyada en la placa ({round(min_contacto * 100)}% de la huella)."})

    if "Translucent" in perfil and len(objetos) > 1:
        avisos.append({"nivel": "aviso", "texto": "El Modo jarrón en espiral solo funciona con un único objeto en la placa."})

    if max(o["dimensiones_mm"]["z"] for o in objetos) > 40 and "Translucent" not in perfil and "PETG" not in perfil:
        sugerencias.append({"ubicacion": "Proceso > Objetos (clic derecho)", "nombre": "Altura de capa variable", "valor": "Suavizar en zonas de detalle",
                            "motivo": "Mejora curvas y rostros sin aumentar el tiempo en zonas rectas."})

    avisos.append({"nivel": "info", "texto": f"Volumen total del modelo: {round(volumen, 2)} cm³ (peso máximo si fuese macizo ≈ {round(volumen * densidad)} g; con relleno será bastante menor)."})
    return sugerencias


def informe_texto(r: dict) -> str:
    """Informe en texto plano equivalente al del script de escritorio (se envía a Gemini)."""
    marcas = {"ok": "[OK]", "aviso": "[!]", "info": "[i]"}
    lineas = [
        f"=== ANÁLISIS: {r['archivo']} ({r['tipo'].upper()}) ===",
        f"Perfil objetivo : {r['perfil']}",
        f"Impresora en archivo: {r['impresora']}",
        f"Filamento en archivo: {r['filamento']}",
        f"Boquilla en archivo : {r['boquilla']} mm (tu P2S física: 0.4 mm)",
        "",
        "--- AVISOS ---",
        *[f"{marcas.get(a['nivel'], '-')} {a['texto']}" for a in r["avisos"]],
        "",
        "--- COMPARATIVA CON VALORES ÓPTIMOS ---",
    ]
    for p in r["parametros"]:
        if p["estado"] == "ok":
            lineas.append(f"[OK] {p['ubicacion']} > {p['nombre']}: {p['actual']}")
        elif p["estado"] == "cambiar":
            lineas.append(f"[!] {p['ubicacion']} > {p['nombre']}: actual = {p['actual']}  -->  recomendado = {p['recomendado']}")
        elif p["estado"] == "ausente":
            lineas.append(f"[?] {p['ubicacion']} > {p['nombre']}: no presente  -->  recomendado = {p['recomendado']}")
        else:
            lineas.append(f"[->] {p['ubicacion']} > {p['nombre']}: recomendado = {p['recomendado']}")
    if r["contexto"]:
        lineas += ["", "--- OTROS VALORES ACTUALES DEL PROYECTO ---"]
        lineas += [f"{c['ubicacion']} > {c['nombre']}: {c['actual']}" for c in r["contexto"]]
    if r["geometria"]:
        lineas += ["", "--- GEOMETRÍA ---"]
        for o in r["geometria"]:
            d = o["dimensiones_mm"]
            lineas.append(
                f"{o['nombre']}: {d['x']}×{d['y']}×{d['z']} mm, {o['triangulos']} triángulos, "
                f"volumen {o['volumen_cm3']} cm³, voladizos >45° {o['porcentaje_voladizos']}% de la superficie, "
                f"contacto con cama {round(o['ratio_contacto_huella'] * 100)}% de la huella, "
                f"esbeltez altura/base {o['esbeltez_altura_base']}, malla cerrada: {'sí' if o['malla_cerrada'] else 'no'}"
            )
    if r["sugerencias_geometria"]:
        lineas += ["", "--- SUGERENCIAS POR GEOMETRÍA ---"]
        lineas += [f"{s['ubicacion']} > {s['nombre']}: {s['valor']} ({s['motivo']})" for s in r["sugerencias_geometria"]]
    return "\n".join(lineas)


# ------------------------------------------------- 3MF optimizado (en memoria)

def optimizar_3mf(datos: bytes, perfil: str) -> bytes:
    if perfil not in PERFILES:
        raise ErrorAnalisis(f"Perfil desconocido: {perfil}")
    zin = _abrir_3mf(datos)
    config = _leer_config(zin)
    if config is None:
        raise ErrorAnalisis(f"No se encontró '{CONFIG_PATH}': guarda el proyecto desde Bambu Studio primero.")
    for clave, recomendado in PERFILES[perfil].items():
        establecer_valor(config, clave, recomendado)

    salida = io.BytesIO()
    with zipfile.ZipFile(salida, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            if item.filename == CONFIG_PATH:
                zout.writestr(item, json.dumps(config, indent=4).encode("utf-8"))
            else:
                zout.writestr(item, zin.read(item.filename))
    return salida.getvalue()
