"use strict";
document.getElementById("form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const btn = document.getElementById("btn");
  const err = document.getElementById("error");
  btn.disabled = true;
  err.textContent = "";
  try {
    const resp = await fetch("/api/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        usuario: document.getElementById("usuario").value,
        clave: document.getElementById("clave").value,
      }),
    });
    if (resp.ok) { location.href = "/"; return; }
    const j = await resp.json().catch(() => ({}));
    err.textContent = typeof j.detail === "string" ? j.detail : "No se pudo iniciar sesión.";
  } catch (_) {
    err.textContent = "No se pudo conectar con el servidor.";
  } finally {
    btn.disabled = false;
  }
});
