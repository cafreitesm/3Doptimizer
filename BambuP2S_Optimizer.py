import json
import os
import tkinter as tk
import zipfile
from tkinter import filedialog, messagebox, scrolledtext, ttk

# Perfiles objetivo alineados con la habilidad bambu-p2s-print-advisor (Bambu Lab P2S, boquilla 0.4 mm)
PERFILES = {
    "PLA Estándar (Estético / Detalle)": {
        "spiral_mode": "0",
        "layer_height": "0.16",
        "wall_loops": "3",
        "outer_wall_speed": "80",
        "fan_min_speed": "80",
        "fan_max_speed": "100",
        "additional_cooling_fan_speed": "0",
        "seam_position": "aligned",
    },
    "PLA Mate (Acabado uniforme)": {
        "spiral_mode": "0",
        "layer_height": "0.16",
        "wall_loops": "3",
        "outer_wall_speed": "80",
        "fan_min_speed": "80",
        "fan_max_speed": "100",
        "additional_cooling_fan_speed": "0",
        "seam_position": "aligned",
    },
    "PLA Silk (Brillo / Seda)": {
        "spiral_mode": "0",
        "layer_height": "0.16",
        "wall_loops": "3",
        "outer_wall_speed": "50",
        "fan_min_speed": "60",
        "fan_max_speed": "80",
        "additional_cooling_fan_speed": "0",
        "seam_position": "back",
        "nozzle_temperature": "225",
    },
    "PLA Translucent (Modo jarrón)": {
        "spiral_mode": "1",
        "layer_height": "0.20",
        "outer_wall_line_width": "0.65",
        "wall_loops": "1",
        "outer_wall_speed": "40",
        "filament_flow_ratio": "1.03",
        "fan_min_speed": "40",
        "fan_max_speed": "60",
        "additional_cooling_fan_speed": "0",
    },
    "PETG (Pieza funcional)": {
        "spiral_mode": "0",
        "layer_height": "0.20",
        "wall_loops": "4",
        "outer_wall_speed": "55",
        "fan_min_speed": "20",
        "fan_max_speed": "40",
        "additional_cooling_fan_speed": "0",
    },
}

CONFIG_PATH = "Metadata/project_settings.config"


def obtener_valor(datos, clave):
    """Extrae un valor de project_settings.config aunque Bambu Studio lo guarde como lista."""
    if clave not in datos:
        return None
    val = datos[clave]
    if isinstance(val, list) and len(val) > 0:
        return str(val[0])
    return str(val)


def establecer_valor(datos, clave, nuevo_valor):
    """Actualiza el valor respetando el formato (lista o texto) original del .3mf."""
    if clave in datos and isinstance(datos[clave], list):
        datos[clave] = [str(nuevo_valor)] * len(datos[clave])
    else:
        datos[clave] = str(nuevo_valor)


class Optimizador3MFApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Bambu Lab P2S - Optimizador 3MF")
        self.root.geometry("820x640")
        self.root.minsize(720, 520)

        self.ruta_3mf = None
        self.datos_config = {}
        self.ultimo_analisis = ""

        self._construir_interfaz()

    def _construir_interfaz(self):
        # Fila superior: nombre de archivo y botón de selección
        top_frame = tk.Frame(self.root, padx=14, pady=10)
        top_frame.pack(fill=tk.X)

        self.lbl_archivo = tk.Label(
            top_frame,
            text="Archivo: (ninguno seleccionado)",
            font=("Segoe UI", 10, "bold"),
            anchor="w",
        )
        self.lbl_archivo.pack(side=tk.LEFT, fill=tk.X, expand=True)

        btn_seleccionar = tk.Button(
            top_frame,
            text="Seleccionar .3mf",
            command=self.seleccionar_archivo,
            padx=12,
            pady=4,
        )
        btn_seleccionar.pack(side=tk.RIGHT)

        # Fila de perfil objetivo y botón re-analizar
        ctrl_frame = tk.Frame(self.root, padx=14, pady=4)
        ctrl_frame.pack(fill=tk.X)

        tk.Label(ctrl_frame, text="Perfil objetivo:", font=("Segoe UI", 9)).pack(
            side=tk.LEFT, padx=(0, 8)
        )

        self.combo_perfil = ttk.Combobox(
            ctrl_frame,
            values=list(PERFILES.keys()),
            state="readonly",
            width=32,
        )
        self.combo_perfil.set("PLA Estándar (Estético / Detalle)")
        self.combo_perfil.pack(side=tk.LEFT, padx=(0, 10))
        self.combo_perfil.bind("<<ComboboxSelected>>", lambda e: self.analizar())

        btn_analizar = tk.Button(
            ctrl_frame,
            text="Analizar de nuevo",
            command=self.analizar,
            padx=10,
            pady=2,
        )
        btn_analizar.pack(side=tk.LEFT)

        # Área de texto con resultados
        text_frame = tk.Frame(self.root, padx=14, pady=10)
        text_frame.pack(fill=tk.BOTH, expand=True)

        self.txt_salida = scrolledtext.ScrolledText(
            text_frame,
            font=("Consolas", 10),
            wrap=tk.WORD,
            bg="#FFFFFF",
            fg="#111111",
        )
        self.txt_salida.pack(fill=tk.BOTH, expand=True)

        # Fila inferior: botones de acción
        bottom_frame = tk.Frame(self.root, padx=14, pady=12)
        bottom_frame.pack(fill=tk.X)

        btn_copiar = tk.Button(
            bottom_frame,
            text="Copiar prompt para Gemini",
            command=self.copiar_prompt,
            bg="#0078D4",
            fg="white",
            activebackground="#005A9E",
            activeforeground="white",
            font=("Segoe UI", 9, "bold"),
            relief=tk.FLAT,
            padx=14,
            pady=7,
            cursor="hand2",
        )
        btn_copiar.pack(side=tk.LEFT)

        btn_guardar = tk.Button(
            bottom_frame,
            text="Guardar .3mf optimizado",
            command=self.guardar_optimizado,
            bg="#1E7E34",
            fg="white",
            activebackground="#155724",
            activeforeground="white",
            font=("Segoe UI", 9, "bold"),
            relief=tk.FLAT,
            padx=14,
            pady=7,
            cursor="hand2",
        )
        btn_guardar.pack(side=tk.RIGHT)

    def seleccionar_archivo(self):
        ruta = filedialog.askopenfilename(
            title="Seleccionar archivo .3mf de Bambu Studio",
            filetypes=[("Archivos 3MF", "*.3mf"), ("Todos los archivos", "*.*")],
        )
        if not ruta:
            return
        self.ruta_3mf = ruta
        self.lbl_archivo.config(text=f"Archivo: {os.path.basename(ruta)}")
        self.analizar()

    def analizar(self):
        if not self.ruta_3mf:
            messagebox.showinfo(
                "Sin archivo", "Primero selecciona un archivo .3mf."
            )
            return

        try:
            with zipfile.ZipFile(self.ruta_3mf, "r") as z:
                if CONFIG_PATH not in z.namelist():
                    messagebox.showerror(
                        "Error",
                        f"No se encontró '{CONFIG_PATH}' dentro del archivo .3mf.\n"
                        "Asegúrate de que fue guardado desde Bambu Studio / OrcaSlicer.",
                    )
                    return
                contenido = z.read(CONFIG_PATH).decode("utf-8")
                self.datos_config = json.loads(contenido)
        except Exception as e:
            messagebox.showerror("Error al leer .3mf", str(e))
            return

        perfil_nombre = self.combo_perfil.get()
        objetivo = PERFILES[perfil_nombre]
        nombre_archivo = os.path.basename(self.ruta_3mf)

        impresora = obtener_valor(self.datos_config, "printer_settings_id") or "Desconocida"
        filamento = obtener_valor(self.datos_config, "filament_settings_id") or "Desconocido"
        boquilla = obtener_valor(self.datos_config, "nozzle_diameter") or "0.4"

        lineas = [
            f"=== ANÁLISIS: {nombre_archivo} ===",
            f"Perfil objetivo : {perfil_nombre}",
            f"Impresora en 3MF: {impresora}",
            f"Filamento en 3MF: {filamento}",
            f"Boquilla en 3MF : {boquilla} mm (tu P2S física: 0.4 mm)",
            "",
            "--- COMPARATIVA CON VALORES ÓPTIMOS ---",
        ]

        if str(boquilla) == "0.4":
            lineas.append("[OK] Boquilla coincide (0.4 mm).")
        else:
            lineas.append(
                f"[!] Boquilla en 3MF ({boquilla} mm) distinta de tu P2S física (0.4 mm)."
            )

        if "P2S" not in impresora.upper():
            lineas.append(
                f"[!] Impresora del perfil ({impresora}) no es Bambu Lab P2S. Cámbiala antes de laminar."
            )

        for clave, recomendado in objetivo.items():
            actual = obtener_valor(self.datos_config, clave)
            if actual is None:
                lineas.append(
                    f"[?] {clave}: no presente en el 3MF  -->  recomendado = {recomendado}"
                )
            elif str(actual) == str(recomendado):
                lineas.append(f"[OK] {clave}: {actual}")
            else:
                lineas.append(
                    f"[!] {clave}: actual = {actual}  -->  recomendado = {recomendado}"
                )

        self.ultimo_analisis = "\n".join(lineas)
        self.txt_salida.delete("1.0", tk.END)
        self.txt_salida.insert(tk.END, self.ultimo_analisis)

    def copiar_prompt(self):
        if not self.ultimo_analisis:
            messagebox.showinfo(
                "Sin análisis", "Analiza primero un archivo .3mf."
            )
            return

        prompt = (
            "Revisa este análisis de mi archivo .3mf para mi Bambu Lab P2S "
            "(boquilla 0.4 mm) en Bambu Studio en español y dime qué ajustar "
            "en Proceso > Global y Filamento > Editar explicando el porqué:\n\n"
            f"{self.ultimo_analisis}"
        )
        self.root.clipboard_clear()
        self.root.clipboard_append(prompt)
        messagebox.showinfo(
            "Copiado", "El prompt con el análisis se ha copiado al portapapeles."
        )

    def guardar_optimizado(self):
        if not self.ruta_3mf or not self.datos_config:
            messagebox.showinfo(
                "Sin archivo", "Primero selecciona y analiza un archivo .3mf."
            )
            return

        perfil_nombre = self.combo_perfil.get()
        objetivo = PERFILES[perfil_nombre]

        base, ext = os.path.splitext(self.ruta_3mf)
        sugerido = f"{os.path.basename(base)}_P2S_opt{ext}"
        destino = filedialog.asksaveasfilename(
            title="Guardar .3mf optimizado",
            initialdir=os.path.dirname(self.ruta_3mf),
            initialfile=sugerido,
            defaultextension=".3mf",
            filetypes=[("Archivos 3MF", "*.3mf")],
        )
        if not destino:
            return

        if os.path.abspath(destino) == os.path.abspath(self.ruta_3mf):
            messagebox.showwarning(
                "Mismo archivo",
                "Elige un nombre diferente para no sobrescribir el .3mf original.",
            )
            return

        nuevos_datos = dict(self.datos_config)
        for clave, recomendado in objetivo.items():
            establecer_valor(nuevos_datos, clave, recomendado)

        try:
            with zipfile.ZipFile(self.ruta_3mf, "r") as zin:
                with zipfile.ZipFile(
                    destino, "w", compression=zipfile.ZIP_DEFLATED
                ) as zout:
                    for item in zin.infolist():
                        if item.filename == CONFIG_PATH:
                            zout.writestr(
                                item,
                                json.dumps(nuevos_datos, indent=4).encode("utf-8"),
                            )
                        else:
                            zout.writestr(item, zin.read(item.filename))

            messagebox.showinfo(
                "Guardado",
                f"Archivo optimizado guardado en:\n{destino}\n\n"
                "Ábrelo en Bambu Studio, revisa la Vista previa y verifica que "
                "la impresora seleccionada sea tu Bambu Lab P2S.",
            )
        except Exception as e:
            messagebox.showerror("Error al guardar .3mf", str(e))


if __name__ == "__main__":
    root = tk.Tk()
    app = Optimizador3MFApp(root)
    root.mainloop()