"""Cliente de la API de Gemini que usa SKILL.md como instrucción de sistema."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from pathlib import Path

import httpx

log = logging.getLogger("uvicorn.error")

API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
# Modelos en orden de preferencia. Si uno está saturado (503), sin cupo (429) o ya no existe
# (404), se prueba el siguiente. GEMINI_MODEL (antiguo, un solo modelo) se pone el primero.
_MODELOS_DEFECTO = "gemini-flash-latest,gemini-2.5-flash,gemini-flash-lite-latest,gemini-2.5-flash-lite"
GEMINI_MODELS = [
    m.strip()
    for m in dict.fromkeys(
        ([os.getenv("GEMINI_MODEL")] if os.getenv("GEMINI_MODEL") else [])
        + os.getenv("GEMINI_MODELS", _MODELOS_DEFECTO).split(",")
    )
    if m and m.strip()
]
GEMINI_MODEL = "automático (" + ", ".join(GEMINI_MODELS) + ")"
GEMINI_TIMEOUT = float(os.getenv("GEMINI_TIMEOUT", "120"))
TIEMPO_MAXIMO_TOTAL = float(os.getenv("GEMINI_TOTAL_TIMEOUT", "180"))
REINTENTOS_POR_MODELO = 2
ESTADOS_SIGUIENTE_MODELO = {404, 429, 500, 503, 504}
ESTADOS_REINTENTO = {500, 503, 504}
SKILL_PATH = Path(os.getenv("SKILL_PATH", Path(__file__).resolve().parent.parent / "SKILL.md"))


class ErrorGemini(RuntimeError):
    def __init__(self, mensaje: str, status: int = 502):
        super().__init__(mensaje)
        self.status = status


def _api_key() -> str | None:
    return os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")


def disponible() -> bool:
    return bool(_api_key())


def _cargar_skill() -> str:
    texto = SKILL_PATH.read_text(encoding="utf-8")
    # Quita el bloque YAML inicial (name/description) y deja solo las instrucciones.
    return re.sub(r"\A---\s*\n.*?\n---\s*\n", "", texto, flags=re.S).strip()


SKILL = _cargar_skill()

INSTRUCCION_FORMATO = """
## Formato de respuesta de esta aplicación
Respondes dentro de una aplicación web que muestra tu respuesta como tablas. Devuelve SOLO JSON con el esquema indicado:
- "veredicto": 1-3 frases con el diagnóstico general (¿está listo para imprimir? ¿qué es lo más importante?).
- "proceso": cambios en **Proceso > Global** (o **Proceso > Objetos**). Cada elemento con "pestana" (Calidad, Fuerza, Velocidad, Soporte u Otros), "parametro" (nombre exacto en Bambu Studio en español), "valor" (valor final a poner, con unidad) y "motivo" (por qué, según la física del material).
- "filamento": cambios en **Filamento > Editar** con "pestana" (Filamento o Enfriando), "parametro", "valor" y "motivo".
- "advertencias": problemas a corregir antes de laminar (impresora/boquilla incorrecta, malla dañada, tamaño, secado...).
- "vista_previa": qué revisar en **Vista previa > Resultado del corte** (Tipo de línea, Velocidad, Ancho de línea, Flujo, Velocidad del ventilador).
- "material": explicación breve de cómo se comporta el material elegido y por qué se ajusta así.
Incluye todos los parámetros que deban cambiarse o confirmarse, incluso si el análisis ya los marca como correctos cuando sean críticos para el material.
"""

_ITEM = {
    "type": "OBJECT",
    "properties": {
        "pestana": {"type": "STRING"},
        "parametro": {"type": "STRING"},
        "valor": {"type": "STRING"},
        "motivo": {"type": "STRING"},
    },
    "required": ["pestana", "parametro", "valor", "motivo"],
}

ESQUEMA = {
    "type": "OBJECT",
    "properties": {
        "veredicto": {"type": "STRING"},
        "proceso": {"type": "ARRAY", "items": _ITEM},
        "filamento": {"type": "ARRAY", "items": _ITEM},
        "advertencias": {"type": "ARRAY", "items": {"type": "STRING"}},
        "vista_previa": {"type": "ARRAY", "items": {"type": "STRING"}},
        "material": {"type": "STRING"},
    },
    "required": ["veredicto", "proceso", "filamento", "advertencias", "vista_previa", "material"],
}


def construir_prompt(analisis_texto: str, notas: str | None) -> str:
    prompt = (
        "Revisa este análisis de mi archivo para mi Bambu Lab P2S (boquilla 0.4 mm) en Bambu Studio "
        "en español y dime qué ajustar en Proceso > Global y Filamento > Editar explicando el porqué:\n\n"
        f"{analisis_texto}"
    )
    if notas:
        prompt += f"\n\nNotas del usuario sobre la pieza o el problema observado:\n{notas.strip()}"
    return prompt


async def consultar(analisis_texto: str, notas: str | None = None, imagenes: list[dict] | None = None) -> dict:
    clave = _api_key()
    if not clave:
        raise ErrorGemini("GEMINI_API_KEY no está configurada en el servidor.", 503)

    partes: list[dict] = [{"text": construir_prompt(analisis_texto, notas)}]
    for img in imagenes or []:
        partes.append({"inlineData": {"mimeType": img["mime"], "data": img["data"]}})
    if imagenes:
        partes.append({"text": "Las imágenes adjuntas son capturas de Vista previa > Resultado del corte: dales un veredicto claro antes de imprimir."})

    cuerpo = {
        "systemInstruction": {"parts": [{"text": SKILL + "\n\n" + INSTRUCCION_FORMATO}]},
        "contents": [{"role": "user", "parts": partes}],
        "generationConfig": {
            "temperature": 0.4,
            "responseMimeType": "application/json",
            "responseSchema": ESQUEMA,
        },
    }

    datos, modelo, intentos = await _llamar_con_respaldo(clave, cuerpo)
    respuesta = _interpretar(datos)
    respuesta["modelo"] = datos.get("modelVersion", modelo)
    respuesta["intentos"] = intentos
    return respuesta


def _detalle(resp: httpx.Response) -> str:
    try:
        return resp.json().get("error", {}).get("message", "")[:300]
    except ValueError:
        return resp.text[:300]


async def _llamar_con_respaldo(clave: str, cuerpo: dict) -> tuple[dict, str, list[str]]:
    """Prueba los modelos en orden hasta que uno responda; devuelve (datos, modelo, intentos)."""
    inicio = time.monotonic()
    intentos: list[str] = []
    ultimo_status, ultimo_detalle = 502, "sin respuesta"
    async with httpx.AsyncClient(timeout=GEMINI_TIMEOUT) as cliente:
        for modelo in GEMINI_MODELS:
            for intento in range(REINTENTOS_POR_MODELO):
                if time.monotonic() - inicio > TIEMPO_MAXIMO_TOTAL:
                    break
                try:
                    resp = await cliente.post(
                        API_URL.format(model=modelo),
                        headers={"x-goog-api-key": clave, "Content-Type": "application/json"},
                        json=cuerpo,
                    )
                except httpx.HTTPError as e:
                    ultimo_status, ultimo_detalle = 504, f"sin conexión ({e.__class__.__name__})"
                    intentos.append(f"{modelo}: {ultimo_detalle}")
                    break  # pasar al siguiente modelo
                if resp.status_code == 200:
                    return resp.json(), modelo, intentos
                ultimo_status, ultimo_detalle = resp.status_code, _detalle(resp)
                intentos.append(f"{modelo}: {resp.status_code}")
                log.warning("Gemini %s respondió %s: %s", modelo, resp.status_code, ultimo_detalle)
                if resp.status_code not in ESTADOS_SIGUIENTE_MODELO:
                    # 400/401/403: problema de la clave o de la petición, otro modelo no lo arregla
                    raise ErrorGemini(f"Gemini respondió {resp.status_code}: {ultimo_detalle}", 502)
                if resp.status_code in ESTADOS_REINTENTO and intento + 1 < REINTENTOS_POR_MODELO:
                    await asyncio.sleep(2)  # saturación puntual: reintentar el mismo modelo
                    continue
                break  # sin cupo o inexistente: siguiente modelo

    if ultimo_status == 429:
        raise ErrorGemini("Se ha agotado el cupo gratuito de todos los modelos de Gemini. Inténtalo más tarde.", 429)
    raise ErrorGemini(
        f"Todos los modelos de Gemini están saturados o no disponibles ahora mismo "
        f"({'; '.join(intentos) or ultimo_detalle}). Inténtalo de nuevo en unos minutos.",
        503,
    )


def _interpretar(datos: dict) -> dict:
    candidatos = datos.get("candidates") or []
    if not candidatos:
        motivo = datos.get("promptFeedback", {}).get("blockReason", "sin candidatos")
        raise ErrorGemini(f"Gemini no devolvió respuesta ({motivo}).")
    texto = "".join(p.get("text", "") for p in candidatos[0].get("content", {}).get("parts", []) if not p.get("thought"))
    try:
        return json.loads(texto)
    except ValueError:
        return {"veredicto": texto, "proceso": [], "filamento": [], "advertencias": [], "vista_previa": [], "material": ""}
