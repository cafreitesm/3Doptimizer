"""Perfiles objetivo y metadatos de parámetros de Bambu Studio (interfaz en español).

Los valores de PERFILES proceden de BambuP2S_Optimizer.py y están alineados con la
habilidad bambu-p2s-print-advisor (Bambu Lab P2S, boquilla 0.4 mm).
"""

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

PERFIL_POR_DEFECTO = "PLA Estándar (Estético / Detalle)"

# Densidad aproximada (g/cm³) para estimar el peso máximo (pieza maciza).
DENSIDADES = {
    "PLA Estándar (Estético / Detalle)": 1.24,
    "PLA Mate (Acabado uniforme)": 1.31,
    "PLA Silk (Brillo / Seda)": 1.24,
    "PLA Translucent (Modo jarrón)": 1.24,
    "PETG (Pieza funcional)": 1.27,
}

# Volumen de impresión de la Bambu Lab P2S (mm)
VOLUMEN_P2S = (256.0, 256.0, 256.0)
BOQUILLA_P2S = 0.4

# clave de project_settings.config -> (ubicación en Bambu Studio, nombre del parámetro, unidad)
PARAMETROS = {
    "layer_height": ("Proceso > Global > Calidad", "Altura de capa", "mm"),
    "outer_wall_line_width": ("Proceso > Global > Calidad", "Ancho de línea > Pared exterior", "mm"),
    "seam_position": ("Proceso > Global > Calidad", "Posición de la costura", ""),
    "wall_loops": ("Proceso > Global > Fuerza", "Bucles de pared", ""),
    "top_shell_layers": ("Proceso > Global > Fuerza", "Capas superiores", ""),
    "bottom_shell_layers": ("Proceso > Global > Fuerza", "Capas inferiores", ""),
    "sparse_infill_density": ("Proceso > Global > Fuerza", "Relleno poco denso > Densidad", ""),
    "sparse_infill_pattern": ("Proceso > Global > Fuerza", "Relleno poco denso > Patrón", ""),
    "outer_wall_speed": ("Proceso > Global > Velocidad", "Pared exterior", "mm/s"),
    "inner_wall_speed": ("Proceso > Global > Velocidad", "Pared interior", "mm/s"),
    "enable_support": ("Proceso > Global > Soporte", "Habilitar soporte", ""),
    "support_type": ("Proceso > Global > Soporte", "Tipo de soporte", ""),
    "support_on_build_plate_only": ("Proceso > Global > Soporte", "Solo en la placa de construcción", ""),
    "brim_type": ("Proceso > Global > Otros", "Borde (Brim) > Tipo", ""),
    "spiral_mode": ("Proceso > Global > Otros", "Modo jarrón en espiral", ""),
    "nozzle_temperature": ("Filamento > Editar > Filamento", "Temperatura de boquilla (Otras capas)", "°C"),
    "nozzle_temperature_initial_layer": ("Filamento > Editar > Filamento", "Temperatura de boquilla (Capa inicial)", "°C"),
    "filament_flow_ratio": ("Filamento > Editar > Filamento", "Relación de flujo", ""),
    "fan_min_speed": ("Filamento > Editar > Enfriando", "Ventilador de refrigeración de piezas > Velocidad mín.", "%"),
    "fan_max_speed": ("Filamento > Editar > Enfriando", "Ventilador de refrigeración de piezas > Velocidad máx.", "%"),
    "additional_cooling_fan_speed": ("Filamento > Editar > Enfriando", "Ventilador de la parte auxiliar", "%"),
}

# Parámetros que solo se leen para dar contexto (no forman parte del perfil objetivo).
PARAMETROS_CONTEXTO = [
    "top_shell_layers",
    "bottom_shell_layers",
    "sparse_infill_density",
    "sparse_infill_pattern",
    "inner_wall_speed",
    "enable_support",
    "support_type",
    "support_on_build_plate_only",
    "brim_type",
    "nozzle_temperature",
    "nozzle_temperature_initial_layer",
]

VALORES_LEGIBLES = {
    "seam_position": {
        "aligned": "Alineado",
        "back": "Atrás",
        "nearest": "Más cercano",
        "random": "Aleatorio",
    },
    "spiral_mode": {"0": "Desactivado", "1": "Activado"},
    "enable_support": {"0": "Desactivado", "1": "Activado"},
    "support_on_build_plate_only": {"0": "Desactivado", "1": "Activado"},
    "support_type": {
        "normal(auto)": "Normal (auto)",
        "tree(auto)": "Árbol (auto)",
        "normal(manual)": "Normal (manual)",
        "tree(manual)": "Árbol (manual)",
    },
    "brim_type": {
        "auto_brim": "Automático",
        "outer_only": "Solo exterior",
        "inner_only": "Solo interior",
        "outer_and_inner": "Exterior e interior",
        "no_brim": "Sin borde",
        "brim_ears": "Orejas",
    },
}


def legible(clave: str, valor):
    """Devuelve el valor como lo muestra Bambu Studio (con unidad si aplica)."""
    if valor is None:
        return None
    valor = str(valor)
    traducido = VALORES_LEGIBLES.get(clave, {}).get(valor)
    if traducido:
        return traducido
    unidad = PARAMETROS.get(clave, ("", "", ""))[2]
    if unidad and not valor.endswith(unidad) and not valor.endswith("%"):
        return f"{valor} {unidad}"
    return valor
