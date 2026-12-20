"use strict";

const $ = (id) => document.getElementById(id);
const estadoTxt = { ok: "Correcto", cambiar: "Cambiar", ausente: "Añadir", sugerido: "Configurar" };

let archivo = null;      // el archivo solo vive en el navegador
let analisis = null;
let config = null;

function el(tag, attrs = {}, ...hijos) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") n.className = v;
    else n.setAttribute(k, v);
  }
  for (const h of hijos.flat()) {
    if (h === null || h === undefined) continue;
    n.append(h instanceof Node ? h : document.createTextNode(String(h)));
  }
  return n;
}

function estado(id, texto, tipo = "") {
  const n = $(id);
  n.textContent = texto;
  n.className = "estado " + tipo;
}

async function errorDe(resp) {
  if (resp.status === 401) {          // sesión caducada: volver al login
    location.href = "/login";
    return "Sesión caducada.";
  }
  try {
    const j = await resp.json();
    if (typeof j.detail === "string") return j.detail;
    if (Array.isArray(j.detail)) return j.detail.map((d) => d.msg).join("; ");
  } catch (_) { /* sin cuerpo JSON */ }
  return `Error ${resp.status}`;
}

// ------------------------------------------------------------ inicio
async function init() {
  const r = await fetch("/api/config");
  if (r.status === 401) { location.href = "/login"; return; }
  config = await r.json();
  if (config.auth) {
    $("sesion").hidden = false;
    $("usuarioActual").textContent = "👤 " + config.usuario;
    $("btnSalir").addEventListener("click", async () => {
      await fetch("/api/logout", { method: "POST" });
      location.href = "/login";
    });
  }
  const sel = $("perfil");
  for (const p of config.perfiles) sel.append(el("option", { value: p }, p));
  sel.value = config.perfil_por_defecto;
  $("dropLimit").textContent = `Máximo ${config.max_upload_mb} MB`;
  if (!config.gemini_disponible) {
    $("autoIA").checked = false;
    $("autoIA").disabled = true;
    $("autoIA").parentElement.title = "GEMINI_API_KEY no configurada en el servidor";
  }
}

function elegirArchivo(f) {
  if (!f) return;
  if (!/\.(3mf|stl)$/i.test(f.name)) {
    estado("estado", "Formato no soportado. Usa .3mf o .stl.", "error");
    return;
  }
  archivo = f;
  $("dropText").textContent = `${f.name} (${(f.size / 1048576).toFixed(1)} MB)`;
  $("btnAnalizar").disabled = false;
  analizar();
}

const dz = $("dropzone");
$("file").addEventListener("change", (e) => elegirArchivo(e.target.files[0]));
dz.addEventListener("dragover", (e) => { e.preventDefault(); dz.classList.add("over"); });
dz.addEventListener("dragleave", () => dz.classList.remove("over"));
dz.addEventListener("drop", (e) => {
  e.preventDefault();
  dz.classList.remove("over");
  elegirArchivo(e.dataTransfer.files[0]);
});
dz.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") $("file").click(); });
$("perfil").addEventListener("change", () => { if (archivo) analizar(); });
$("btnAnalizar").addEventListener("click", analizar);
$("btnIA").addEventListener("click", consultarIA);
$("btnCopiar").addEventListener("click", async () => {
  if (!analisis) return;
  await navigator.clipboard.writeText(analisis.texto);
  $("btnCopiar").textContent = "¡Copiado!";
  setTimeout(() => ($("btnCopiar").textContent = "Copiar informe"), 1500);
});
$("btnDescargar").addEventListener("click", descargar);

// ------------------------------------------------------------ análisis
function url(ruta) {
  const q = new URLSearchParams({ filename: archivo.name, profile: $("perfil").value });
  return `${ruta}?${q}`;
}

async function analizar() {
  if (!archivo) return;
  $("btnAnalizar").disabled = true;
  estado("estado", "Analizando…", "cargando");
  try {
    const resp = await fetch(url("/api/analyze"), {
      method: "POST",
      headers: { "Content-Type": "application/octet-stream" },
      body: archivo,
    });
    if (!resp.ok) throw new Error(await errorDe(resp));
    analisis = await resp.json();
    pintarAnalisis(analisis);
    estado("estado", "Análisis completado. El archivo ya se ha descartado del servidor.", "ok");
    $("ia").hidden = false;
    $("respuestaIA").replaceChildren();
    estado("estadoIA", config.gemini_disponible ? "" : "La IA no está disponible: falta GEMINI_API_KEY en el servidor.", config.gemini_disponible ? "" : "error");
    $("btnIA").disabled = !config.gemini_disponible;
    if ($("autoIA").checked) consultarIA();
  } catch (e) {
    estado("estado", e.message, "error");
  } finally {
    $("btnAnalizar").disabled = false;
  }
}

function tablaParametros(filas, columnas) {
  // Agrupa por ubicación (Proceso > Global > Calidad, Filamento > Editar > Enfriando…)
  const grupos = new Map();
  for (const f of filas) {
    if (!grupos.has(f.ubicacion)) grupos.set(f.ubicacion, []);
    grupos.get(f.ubicacion).push(f);
  }
  const cont = el("div", { class: "grupos" });
  for (const [ubicacion, items] of grupos) {
    const tbody = el("tbody", {}, items.map((f) => el("tr", { class: f.estado ? "st-" + f.estado : "" },
      columnas.map((c) => c.render ? el("td", {}, c.render(f)) : el("td", {}, f[c.campo] ?? "—")))));
    cont.append(el("div", { class: "grupo" },
      el("div", { class: "ruta" }, ubicacion),
      el("table", {}, el("thead", {}, el("tr", {}, columnas.map((c) => el("th", {}, c.titulo)))), tbody)));
  }
  return cont;
}

function pintarAnalisis(a) {
  $("resultado").hidden = false;
  $("resumen").replaceChildren(
    ...[["Archivo", a.archivo], ["Perfil", a.perfil], ["Impresora", a.impresora], ["Filamento", a.filamento], ["Boquilla", a.boquilla + " mm"]]
      .map(([k, v]) => el("div", {}, el("span", { class: "k" }, k), el("span", { class: "v" }, v))));

  $("avisos").replaceChildren(...a.avisos.map((x) => el("li", { class: "nivel-" + x.nivel }, x.texto)));

  const conActual = a.tipo === "3mf" && a.parametros.some((p) => p.estado !== "sugerido");
  const cols = [{ titulo: "Parámetro", campo: "nombre" }];
  if (conActual) cols.push({ titulo: "Actual", campo: "actual" });
  cols.push({ titulo: "Valor recomendado", render: (f) => el("b", {}, f.recomendado) });
  cols.push({ titulo: "Estado", render: (f) => el("span", { class: "badge b-" + f.estado }, estadoTxt[f.estado]) });
  $("parametros").replaceChildren(tablaParametros(a.parametros, cols));

  const hayGeo = a.geometria.length > 0;
  $("bloqueGeo").hidden = !hayGeo;
  if (hayGeo) {
    $("sugerencias").replaceChildren(tablaParametros(a.sugerencias_geometria, [
      { titulo: "Parámetro", campo: "nombre" },
      { titulo: "Valor", render: (f) => el("b", {}, f.valor) },
      { titulo: "Motivo", campo: "motivo" },
    ]));
    $("geometria").replaceChildren(...a.geometria.map((o) => {
      const d = o.dimensiones_mm;
      return el("div", { class: "geo-item" },
        el("strong", {}, o.nombre),
        el("dl", {},
          el("dt", {}, "Dimensiones"), el("dd", {}, `${d.x} × ${d.y} × ${d.z} mm`),
          el("dt", {}, "Volumen"), el("dd", {}, `${o.volumen_cm3} cm³`),
          el("dt", {}, "Triángulos"), el("dd", {}, o.triangulos.toLocaleString("es")),
          el("dt", {}, "Voladizos >45°"), el("dd", {}, `${o.porcentaje_voladizos} %`),
          el("dt", {}, "Contacto con cama"), el("dd", {}, `${Math.round(o.ratio_contacto_huella * 100)} % de la huella`),
          el("dt", {}, "Malla cerrada"), el("dd", {}, o.malla_cerrada ? "Sí" : `No (${o.aristas_no_manifold} aristas)`)));
    }));
  }

  $("bloqueContexto").hidden = a.contexto.length === 0;
  $("contexto").replaceChildren(tablaParametros(a.contexto, [
    { titulo: "Parámetro", campo: "nombre" }, { titulo: "Valor actual", campo: "actual" }]));

  $("btnDescargar").hidden = !(a.tipo === "3mf" && conActual);
}

// ------------------------------------------------------------ IA
function leerImagen(f) {
  return new Promise((ok, ko) => {
    if (f.size > 5 * 1048576) return ko(new Error(`${f.name} supera 5 MB.`));
    const r = new FileReader();
    r.onload = () => ok({ mime: f.type, data: String(r.result).split(",")[1] });
    r.onerror = () => ko(new Error(`No se pudo leer ${f.name}.`));
    r.readAsDataURL(f);
  });
}

async function consultarIA() {
  if (!analisis) return;
  $("btnIA").disabled = true;
  estado("estadoIA", "Consultando a Gemini (modelo automático: si uno está saturado se prueba el siguiente)…", "cargando");
  $("respuestaIA").replaceChildren();
  try {
    const imgs = await Promise.all([...$("imagenes").files].slice(0, 4).map(leerImagen));
    const resp = await fetch("/api/advice", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ texto: analisis.texto, notas: $("notas").value || null, imagenes: imgs }),
    });
    if (!resp.ok) throw new Error(await errorDe(resp));
    const r = await resp.json();
    pintarIA(r);
    const cambios = (r.intentos || []).length;
    estado("estadoIA", cambios
      ? `Modelo elegido automáticamente: ${cambios} intento(s) fallido(s) por saturación o cupo antes de responder ${r.modelo}.`
      : "", cambios ? "info" : "");
    $("modelo").textContent = r.modelo ? `(${r.modelo})` : "";
  } catch (e) {
    estado("estadoIA", e.message, "error");
  } finally {
    $("btnIA").disabled = false;
  }
}

function tablaIA(titulo, raiz, filas) {
  if (!filas || !filas.length) return null;
  const items = filas.map((f) => ({ ...f, ubicacion: `${raiz} > ${f.pestana}` }));
  return el("div", {}, el("h3", {}, titulo), tablaParametros(items, [
    { titulo: "Parámetro", campo: "parametro" },
    { titulo: "Valor", render: (f) => el("b", {}, f.valor) },
    { titulo: "Por qué", campo: "motivo" },
  ]));
}

function lista(titulo, items, clase) {
  if (!items || !items.length) return null;
  return el("div", {}, el("h3", {}, titulo), el("ul", { class: clase }, items.map((t) => el("li", {}, t))));
}

function pintarIA(r) {
  $("respuestaIA").replaceChildren(...[
    el("div", { class: "veredicto" }, r.veredicto),
    lista("Advertencias antes de laminar", r.advertencias, "avisos warn"),
    tablaIA("Proceso > Global", "Proceso > Global", r.proceso),
    tablaIA("Filamento > Editar", "Filamento > Editar", r.filamento),
    lista("Qué revisar en Vista previa > Resultado del corte", r.vista_previa, "checks"),
    r.material ? el("div", {}, el("h3", {}, "Sobre el material"), el("p", { class: "material" }, r.material)) : null,
  ].filter(Boolean));
}

// ------------------------------------------------------------ 3MF optimizado
async function descargar() {
  if (!archivo) return;
  const b = $("btnDescargar");
  b.disabled = true;
  try {
    const resp = await fetch(url("/api/optimize"), {
      method: "POST",
      headers: { "Content-Type": "application/octet-stream" },
      body: archivo,
    });
    if (!resp.ok) throw new Error(await errorDe(resp));
    const blob = await resp.blob();
    const a = el("a", { href: URL.createObjectURL(blob), download: archivo.name.replace(/\.3mf$/i, "") + "_P2S_opt.3mf" });
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    estado("estado", "3MF optimizado descargado. Ábrelo en Bambu Studio y revisa la Vista previa.", "ok");
  } catch (e) {
    estado("estado", e.message, "error");
  } finally {
    b.disabled = false;
  }
}

init();
