"""Cliente de la API de Gemini que usa SKILL.md como instrucción de sistema."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import httpx

API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-flash-latest")
GEMINI_TIMEOUT = float(os.getenv("GEMINI_TIMEOUT", "120"))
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

    try:
        async with httpx.AsyncClient(timeout=GEMINI_TIMEOUT) as cliente:
            resp = await cliente.post(
                API_URL.format(model=GEMINI_MODEL),
                headers={"x-goog-api-key": clave, "Content-Type": "application/json"},
                json=cuerpo,
            )
    except httpx.HTTPError as e:
        raise ErrorGemini(f"No se pudo contactar con Gemini: {e.__class__.__name__}") from e

    if resp.status_code != 200:
        try:
            detalle = resp.json().get("error", {}).get("message", "")
        except ValueError:
            detalle = resp.text[:300]
        status = 429 if resp.status_code == 429 else 502
        raise ErrorGemini(f"Gemini respondió {resp.status_code}: {detalle}", status)

    datos = resp.json()
    candidatos = datos.get("candidates") or []
    if not candidatos:
        motivo = datos.get("promptFeedback", {}).get("blockReason", "sin candidatos")
        raise ErrorGemini(f"Gemini no devolvió respuesta ({motivo}).")
    texto = "".join(p.get("text", "") for p in candidatos[0].get("content", {}).get("parts", []) if not p.get("thought"))
    try:
        respuesta = json.loads(texto)
    except ValueError:
        respuesta = {"veredicto": texto, "proceso": [], "filamento": [], "advertencias": [], "vista_previa": [], "material": ""}
    respuesta["modelo"] = datos.get("modelVersion", GEMINI_MODEL)
    return respuesta
