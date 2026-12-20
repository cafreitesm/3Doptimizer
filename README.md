# Optimizador Bambu Lab P2S (web + Gemini)

Versión web de `BambuP2S_Optimizer.py` que además consulta a **Gemini** usando `SKILL.md`
(bambu-p2s-print-advisor) como instrucción de sistema.

## Qué hace
1. Subes un **.3mf** (proyecto de Bambu Studio) o un **.stl** y eliges el perfil de material.
2. La app compara la configuración del 3MF con el perfil óptimo (misma lógica que el script)
   y muestra cada parámetro con su ruta exacta en Bambu Studio en español
   (`Proceso > Global > Calidad`, `Filamento > Editar > Enfriando`, …).
3. Analiza la geometría (dimensiones, volumen, voladizos >45°, contacto con la cama, malla
   cerrada, si cabe en 256×256×256 mm) y sugiere soporte, brim, altura de capa variable.
4. Envía el informe (y capturas opcionales de *Vista previa*) a Gemini, que devuelve los
   ajustes de Proceso y Filamento con su explicación, advertencias y qué revisar antes de imprimir.
5. Para 3MF permite descargar un `_P2S_opt.3mf` con el perfil aplicado.

## Acceso
Pantalla de login propia (usuario/contraseña desde variables de entorno). La sesión es una cookie
firmada `HttpOnly`, `SameSite=Strict` y `Secure` bajo HTTPS. Máximo 5 intentos de login por minuto e IP.

## Privacidad de los archivos
- El archivo se envía como cuerpo binario y se lee **directamente a memoria** (no se usa
  multipart, que puede volcar a disco). Se analiza y se descarta al terminar la petición.
- Nada se escribe en disco ni se registra. En `docker-compose.yml` el contenedor es
  `read_only` y `/tmp` es `tmpfs` (RAM).
- A Gemini solo se envía el **informe de texto** (valores y métricas), nunca el modelo 3D.
  Las capturas de Vista previa sí se envían si las adjuntas.

## Variables de entorno
| Variable | Por defecto | Descripción |
|---|---|---|
| `GEMINI_API_KEY` | — | Obligatoria para la IA ([aistudio.google.com/apikey](https://aistudio.google.com/apikey)) |
| `GEMINI_MODELS` | `gemini-flash-latest,gemini-2.5-flash,gemini-flash-lite-latest,gemini-2.5-flash-lite` | Modelos en orden de preferencia. Selección automática: si uno está saturado (503) se reintenta y luego se pasa al siguiente; si no tiene cupo (429) o no existe (404), se pasa al siguiente directamente |
| `MAX_UPLOAD_MB` | `100` | Tamaño máximo del archivo |
| `AI_RATE_LIMIT_PER_MINUTE` | `10` | Consultas a la IA por minuto e IP |
| `APP_USER` / `APP_PASSWORD` | vacío | Usuario y contraseña de la pantalla de login. Si ambas tienen valor, toda la app (y la API) exige iniciar sesión |
| `SECRET_KEY` | aleatoria | Firma la cookie de sesión. Defínela para que las sesiones sobrevivan a reinicios/redeploys |
| `SESSION_HOURS` | `12` | Duración de la sesión |
| `MAX_CONCURRENT_ANALYSES` | `2` | Análisis simultáneos (limita el uso de RAM) |

## Despliegue en Coolify
1. Sube esta carpeta a un repositorio Git (GitHub/GitLab/Gitea).
2. En Coolify: **+ New Resource → Public/Private Repository**, elige el repo y la rama.
3. **Build Pack**: `Dockerfile` (o `Docker Compose` para usar `docker-compose.yml` con
   sistema de archivos de solo lectura y `/tmp` en RAM).
4. **Ports Exposes**: `8000`.
5. En **Environment Variables** añade `GEMINI_API_KEY`, `APP_USER`, `APP_PASSWORD` y `SECRET_KEY`
   (márcalas como secretas).
6. Asigna el dominio y pulsa **Deploy**. Healthcheck: `GET /healthz`.

Si subes 3MF grandes y Coolify usa un proxy con límite de tamaño de cuerpo, ajústalo para que
sea ≥ `MAX_UPLOAD_MB`.

## Ejecución local
```bash
python -m venv .venv && .venv/Scripts/pip install -r requirements.txt   # Windows
GEMINI_API_KEY=tu_clave .venv/Scripts/uvicorn app.main:app --reload
# o con Docker
docker build -t p2s-optimizer . && docker run -p 8000:8000 -e GEMINI_API_KEY=tu_clave p2s-optimizer
```
Abre http://localhost:8000

## Estructura
```
app/main.py        API FastAPI (análisis, optimización, IA) – todo en memoria
app/analyzer.py    Lógica del optimizador original + informe + 3MF optimizado
app/geometry.py    Lectura de STL/3MF y métricas geométricas
app/profiles.py    Perfiles y nombres de parámetros de Bambu Studio en español
app/gemini.py      Cliente Gemini (SKILL.md como instrucción de sistema, salida JSON)
app/static/        Interfaz web
SKILL.md           Lógica experta que usa Gemini (edítala para cambiar su criterio)
```
