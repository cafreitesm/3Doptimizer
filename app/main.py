"""API web del optimizador Bambu Lab P2S + asesor Gemini.

Privacidad: los archivos subidos se leen del cuerpo de la petición directamente a memoria
(sin multipart, que podría volcarse a disco), se analizan y se descartan al terminar la
petición. Nada se escribe en disco ni se registra su contenido.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import hmac
import os
import re
import secrets
import time
from collections import defaultdict, deque
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from . import analyzer, gemini
from .profiles import PERFIL_POR_DEFECTO, PERFILES

MAX_UPLOAD = int(os.getenv("MAX_UPLOAD_MB", "100")) * 1024 * 1024
MAX_CONCURRENTES = int(os.getenv("MAX_CONCURRENT_ANALYSES", "2"))
LIMITE_IA_MIN = int(os.getenv("AI_RATE_LIMIT_PER_MINUTE", "10"))
AUTH_USER = os.getenv("APP_USER") or os.getenv("BASIC_AUTH_USER", "")
AUTH_PASS = os.getenv("APP_PASSWORD") or os.getenv("BASIC_AUTH_PASSWORD", "")
AUTH_ACTIVA = bool(AUTH_USER and AUTH_PASS)
# Si no se define SECRET_KEY se genera una al arrancar (las sesiones caducan al reiniciar).
SECRET_KEY = (os.getenv("SECRET_KEY") or secrets.token_hex(32)).encode()
SESION_HORAS = int(os.getenv("SESSION_HOURS", "12"))
LIMITE_LOGIN_MIN = 5
COOKIE = "p2s_session"
RUTAS_PUBLICAS = {"/healthz", "/login", "/api/login", "/static/styles.css", "/static/login.js", "/static/logo.png"}
STATIC = Path(__file__).resolve().parent / "static"

app = FastAPI(title="Bambu P2S Optimizer", docs_url=None, redoc_url=None, openapi_url=None)
semaforo = asyncio.Semaphore(MAX_CONCURRENTES)
_peticiones_ia: dict[str, deque] = defaultdict(deque)
_intentos_login: dict[str, deque] = defaultdict(deque)


# ---------------------------------------------------------------- middleware

def _firmar(texto: str) -> str:
    return hmac.new(SECRET_KEY, texto.encode(), hashlib.sha256).hexdigest()


def crear_sesion(usuario: str) -> str:
    expira = int(time.time()) + SESION_HORAS * 3600
    datos = f"{base64.urlsafe_b64encode(usuario.encode()).decode()}.{expira}"
    return f"{datos}.{_firmar(datos)}"


def sesion_valida(token: str | None) -> bool:
    if not token or token.count(".") != 2:
        return False
    usuario_b64, expira, firma = token.split(".")
    datos = f"{usuario_b64}.{expira}"
    if not secrets.compare_digest(firma, _firmar(datos)):
        return False
    try:
        return int(expira) > time.time() and base64.urlsafe_b64decode(usuario_b64).decode() == AUTH_USER
    except (ValueError, binascii.Error, UnicodeDecodeError):
        return False


@app.middleware("http")
async def seguridad(request: Request, call_next):
    ruta = request.url.path
    if AUTH_ACTIVA and ruta not in RUTAS_PUBLICAS and not sesion_valida(request.cookies.get(COOKIE)):
        if ruta.startswith("/api/"):
            return JSONResponse({"detail": "Sesión no iniciada o caducada."}, status_code=401)
        return RedirectResponse("/login", status_code=303)
    resp = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["X-Frame-Options"] = "DENY"
    if request.url.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-store"
    return resp


# ---------------------------------------------------------------- utilidades

async def leer_cuerpo(request: Request) -> bytes:
    """Lee el archivo subido a memoria con límite de tamaño."""
    declarado = request.headers.get("content-length")
    if declarado and declarado.isdigit() and int(declarado) > MAX_UPLOAD:
        raise HTTPException(413, f"El archivo supera {MAX_UPLOAD // (1024 * 1024)} MB.")
    buffer = bytearray()
    async for trozo in request.stream():
        buffer += trozo
        if len(buffer) > MAX_UPLOAD:
            raise HTTPException(413, f"El archivo supera {MAX_UPLOAD // (1024 * 1024)} MB.")
    if not buffer:
        raise HTTPException(400, "No se recibió ningún archivo.")
    return bytes(buffer)


def validar(nombre: str, perfil: str) -> str:
    nombre = os.path.basename(nombre or "").strip() or "modelo"
    if not nombre.lower().endswith((".3mf", ".stl")):
        raise HTTPException(400, "Formato no soportado. Sube un archivo .3mf o .stl.")
    if perfil not in PERFILES:
        raise HTTPException(400, "Perfil desconocido.")
    return nombre


def ip_cliente(request: Request) -> str:
    return request.client.host if request.client else "desconocida"


def _limitar(registro: dict, ip: str, maximo: int, mensaje: str):
    ahora = time.monotonic()
    cola = registro[ip]
    while cola and ahora - cola[0] > 60:
        cola.popleft()
    if len(cola) >= maximo:
        raise HTTPException(429, mensaje)
    cola.append(ahora)


def limitar_ia(ip: str):
    _limitar(_peticiones_ia, ip, LIMITE_IA_MIN, "Demasiadas consultas a la IA. Espera un minuto.")


# ---------------------------------------------------------------- rutas

@app.get("/healthz")
async def healthz():
    return {"status": "ok"}


class PeticionLogin(BaseModel):
    usuario: str = Field(max_length=200)
    clave: str = Field(max_length=200)


@app.get("/login")
async def pagina_login():
    if not AUTH_ACTIVA:
        return RedirectResponse("/", status_code=303)
    return FileResponse(STATIC / "login.html")


@app.post("/api/login")
async def login(request: Request, peticion: PeticionLogin):
    if not AUTH_ACTIVA:
        return {"ok": True}
    _limitar(_intentos_login, ip_cliente(request), LIMITE_LOGIN_MIN, "Demasiados intentos. Espera un minuto.")
    ok_usuario = secrets.compare_digest(peticion.usuario.encode(), AUTH_USER.encode())
    ok_clave = secrets.compare_digest(peticion.clave.encode(), AUTH_PASS.encode())
    if not (ok_usuario and ok_clave):
        await asyncio.sleep(1)
        raise HTTPException(401, "Usuario o contraseña incorrectos.")
    _intentos_login.pop(ip_cliente(request), None)
    resp = JSONResponse({"ok": True})
    https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    resp.set_cookie(COOKIE, crear_sesion(AUTH_USER), max_age=SESION_HORAS * 3600,
                    httponly=True, secure=https, samesite="strict", path="/")
    return resp


@app.post("/api/logout")
async def logout():
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(COOKIE, path="/")
    return resp


@app.get("/api/config")
async def config():
    return {
        "auth": AUTH_ACTIVA,
        "usuario": AUTH_USER if AUTH_ACTIVA else None,
        "perfiles": list(PERFILES.keys()),
        "perfil_por_defecto": PERFIL_POR_DEFECTO,
        "gemini_disponible": gemini.disponible(),
        "modelo": gemini.GEMINI_MODEL,
        "max_upload_mb": MAX_UPLOAD // (1024 * 1024),
    }


@app.post("/api/analyze")
async def analizar(request: Request, filename: str = Query(...), profile: str = Query(PERFIL_POR_DEFECTO)):
    nombre = validar(filename, profile)
    datos = await leer_cuerpo(request)
    try:
        async with semaforo:
            return await run_in_threadpool(analyzer.analizar, datos, nombre, profile)
    except analyzer.ErrorAnalisis as e:
        raise HTTPException(422, str(e)) from e
    finally:
        del datos  # el archivo solo existe durante la petición


@app.post("/api/optimize")
async def optimizar(request: Request, filename: str = Query(...), profile: str = Query(PERFIL_POR_DEFECTO)):
    nombre = validar(filename, profile)
    if not nombre.lower().endswith(".3mf"):
        raise HTTPException(400, "Solo se puede generar un .3mf optimizado a partir de un .3mf.")
    datos = await leer_cuerpo(request)
    try:
        async with semaforo:
            salida = await run_in_threadpool(analyzer.optimizar_3mf, datos, profile)
    except analyzer.ErrorAnalisis as e:
        raise HTTPException(422, str(e)) from e
    finally:
        del datos
    base = re.sub(r"\.3mf$", "", nombre, flags=re.I)
    destino = f"{base}_P2S_opt.3mf"
    return Response(
        content=salida,
        media_type="model/3mf",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(destino)}"},
    )


class Imagen(BaseModel):
    mime: str = Field(pattern=r"^image/(png|jpeg|webp)$")
    data: str = Field(max_length=8 * 1024 * 1024)


class PeticionConsejo(BaseModel):
    texto: str = Field(min_length=10, max_length=30_000)
    notas: str | None = Field(default=None, max_length=2_000)
    imagenes: list[Imagen] = Field(default_factory=list, max_length=4)


@app.post("/api/advice")
async def consejo(request: Request, peticion: PeticionConsejo):
    limitar_ia(ip_cliente(request))
    try:
        return await gemini.consultar(
            peticion.texto,
            peticion.notas,
            [i.model_dump() for i in peticion.imagenes],
        )
    except gemini.ErrorGemini as e:
        return JSONResponse({"detail": str(e)}, status_code=e.status)


@app.get("/")
async def index():
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
