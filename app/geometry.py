"""Análisis geométrico de mallas (STL y 3MF) en memoria, sin escribir a disco."""

from __future__ import annotations

import io
import re
import struct
import zipfile

import numpy as np
from defusedxml import ElementTree as ET

MAX_TRIANGULOS = 5_000_000
NS_CORE = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
NS_PROD = "http://schemas.microsoft.com/3dmanufacturing/production/2015/06"
ATTR_PATH = f"{{{NS_PROD}}}path"
COS_VOLADIZO = np.cos(np.radians(45.0))  # caras con más de 45° respecto a la vertical
TOLERANCIA_CAMA = 0.3  # mm sobre la base que se consideran apoyadas en la placa


class ErrorGeometria(ValueError):
    pass


# ---------------------------------------------------------------- STL

def leer_stl(datos: bytes) -> np.ndarray:
    """Devuelve un array (n, 3, 3) de triángulos a partir de un STL binario o ASCII."""
    if len(datos) >= 84:
        (n,) = struct.unpack_from("<I", datos, 80)
        if 84 + n * 50 == len(datos):
            if n > MAX_TRIANGULOS:
                raise ErrorGeometria(f"El STL tiene {n} triángulos (máximo {MAX_TRIANGULOS}).")
            dtype = np.dtype([("normal", "<f4", 3), ("v", "<f4", (3, 3)), ("attr", "<u2")])
            registros = np.frombuffer(datos, dtype=dtype, count=n, offset=84)
            return registros["v"].astype(np.float64)

    texto = datos[:2048].lstrip().lower()
    if texto.startswith(b"solid"):
        numeros = re.findall(
            rb"vertex\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)", datos
        )
        if not numeros or len(numeros) % 3:
            raise ErrorGeometria("STL ASCII sin vértices válidos.")
        if len(numeros) // 3 > MAX_TRIANGULOS:
            raise ErrorGeometria(f"El STL supera {MAX_TRIANGULOS} triángulos.")
        return np.array(numeros, dtype=np.float64).reshape(-1, 3, 3)

    raise ErrorGeometria("No se reconoce el formato STL (ni binario ni ASCII).")


# ---------------------------------------------------------------- 3MF

def _matriz(transform: str | None) -> np.ndarray:
    """Convierte el atributo transform de 3MF en una matriz afín 4x4 (vector fila)."""
    m = np.eye(4)
    if transform:
        valores = [float(x) for x in transform.split()]
        if len(valores) == 12:
            m[:4, :3] = np.array(valores).reshape(4, 3)
    return m


class _Lector3MF:
    def __init__(self, z: zipfile.ZipFile):
        self.z = z
        self.cache: dict[str, dict[str, object]] = {}
        self.triangulos = 0

    def objetos(self, ruta: str) -> dict:
        ruta = ruta.lstrip("/")
        if ruta not in self.cache:
            raiz = ET.fromstring(self.z.read(ruta))
            self.cache[ruta] = {
                "raiz": raiz,
                "objetos": {o.get("id"): o for o in raiz.iter(f"{{{NS_CORE}}}object")},
            }
        return self.cache[ruta]

    def resolver(self, ruta: str, objeto_id: str, matriz: np.ndarray, profundidad=0):
        if profundidad > 10:
            return []
        obj = self.objetos(ruta)["objetos"].get(objeto_id)
        if obj is None:
            return []
        resultado = []
        malla = obj.find(f"{{{NS_CORE}}}mesh")
        if malla is not None:
            tris = self._malla(malla)
            if len(tris):
                plano = tris.reshape(-1, 3)
                hom = np.hstack([plano, np.ones((len(plano), 1))]) @ matriz
                resultado.append(hom[:, :3].reshape(-1, 3, 3))
        comps = obj.find(f"{{{NS_CORE}}}components")
        if comps is not None:
            for c in comps.findall(f"{{{NS_CORE}}}component"):
                sub_ruta = c.get(ATTR_PATH) or ruta
                m = _matriz(c.get("transform")) @ matriz
                resultado += self.resolver(sub_ruta, c.get("objectid"), m, profundidad + 1)
        return resultado

    def _malla(self, malla) -> np.ndarray:
        vs = malla.find(f"{{{NS_CORE}}}vertices")
        ts = malla.find(f"{{{NS_CORE}}}triangles")
        if vs is None or ts is None:
            return np.empty((0, 3, 3))
        vert = np.array(
            [(float(v.get("x")), float(v.get("y")), float(v.get("z"))) for v in vs],
            dtype=np.float64,
        )
        idx = np.array([(int(t.get("v1")), int(t.get("v2")), int(t.get("v3"))) for t in ts], dtype=np.int64)
        self.triangulos += len(idx)
        if self.triangulos > MAX_TRIANGULOS:
            raise ErrorGeometria(f"El 3MF supera {MAX_TRIANGULOS} triángulos.")
        if len(idx) == 0 or len(vert) == 0:
            return np.empty((0, 3, 3))
        return vert[idx]


def leer_3mf_mallas(z: zipfile.ZipFile) -> list[dict]:
    """Devuelve una lista de objetos {nombre, triangulos} de la sección <build> del 3MF."""
    principal = "3D/3dmodel.model"
    if principal not in z.namelist():
        raise ErrorGeometria("El 3MF no contiene 3D/3dmodel.model.")
    lector = _Lector3MF(z)
    info = lector.objetos(principal)
    build = info["raiz"].find(f"{{{NS_CORE}}}build")
    items = build.findall(f"{{{NS_CORE}}}item") if build is not None else []
    resultado = []
    for i, item in enumerate(items, 1):
        oid = item.get("objectid")
        obj = info["objetos"].get(oid)
        nombre = (obj.get("name") if obj is not None else None) or f"Objeto {i}"
        partes = lector.resolver(principal, oid, _matriz(item.get("transform")))
        if partes:
            resultado.append({"nombre": nombre, "triangulos": np.concatenate(partes)})
    return resultado


# ---------------------------------------------------------------- Métricas

def _malla_cerrada(tris: np.ndarray) -> tuple[bool, int]:
    """Comprueba que cada arista esté compartida exactamente por 2 triángulos."""
    if len(tris) > 2_000_000:
        return True, -1  # demasiado grande para comprobarlo rápido; se omite
    puntos = np.round(tris.reshape(-1, 3), 4)
    _, inv = np.unique(puntos, axis=0, return_inverse=True)
    inv = inv.reshape(-1, 3)
    aristas = np.concatenate([inv[:, [0, 1]], inv[:, [1, 2]], inv[:, [2, 0]]])
    aristas.sort(axis=1)
    _, cuentas = np.unique(aristas, axis=0, return_counts=True)
    malas = int(np.count_nonzero(cuentas != 2))
    return malas == 0, malas


def metricas(tris: np.ndarray) -> dict:
    if len(tris) == 0:
        raise ErrorGeometria("La malla no contiene triángulos.")
    v0, v1, v2 = tris[:, 0], tris[:, 1], tris[:, 2]
    cruz = np.cross(v1 - v0, v2 - v0)
    norma = np.linalg.norm(cruz, axis=1)
    area = norma / 2.0
    valido = norma > 1e-12
    nz = np.zeros(len(tris))
    nz[valido] = cruz[valido, 2] / norma[valido]

    volumen = abs(float(np.einsum("ij,ij->i", v0, cruz).sum()) / 6.0)
    minimo = tris.reshape(-1, 3).min(axis=0)
    maximo = tris.reshape(-1, 3).max(axis=0)
    dims = maximo - minimo
    zmin = minimo[2]

    z_cara_min = tris[:, :, 2].min(axis=1)
    centro_z = tris[:, :, 2].mean(axis=1)
    en_cama = centro_z < zmin + TOLERANCIA_CAMA
    voladizo = (nz < -COS_VOLADIZO) & ~en_cama & (z_cara_min > zmin + TOLERANCIA_CAMA)
    contacto = (nz < -0.95) & en_cama

    area_total = float(area.sum())
    area_voladizo = float(area[voladizo].sum())
    area_contacto = float(area[contacto].sum())
    huella = float(dims[0] * dims[1]) or 1.0
    cerrada, aristas_malas = _malla_cerrada(tris)
    base_menor = float(min(dims[0], dims[1])) or 1.0

    return {
        "triangulos": int(len(tris)),
        "dimensiones_mm": {"x": round(float(dims[0]), 2), "y": round(float(dims[1]), 2), "z": round(float(dims[2]), 2)},
        "volumen_cm3": round(volumen / 1000.0, 2),
        "area_superficie_cm2": round(area_total / 100.0, 2),
        "area_voladizos_cm2": round(area_voladizo / 100.0, 2),
        "porcentaje_voladizos": round(100.0 * area_voladizo / area_total, 1) if area_total else 0.0,
        "area_contacto_cama_cm2": round(area_contacto / 100.0, 2),
        "ratio_contacto_huella": round(area_contacto / huella, 3),
        "esbeltez_altura_base": round(float(dims[2]) / base_menor, 2),
        "malla_cerrada": cerrada,
        "aristas_no_manifold": aristas_malas,
    }


def analizar_stl(datos: bytes) -> list[dict]:
    return [{"nombre": "Modelo STL", **metricas(leer_stl(datos))}]


def analizar_3mf(z: zipfile.ZipFile) -> list[dict]:
    return [{"nombre": o["nombre"], **metricas(o["triangulos"])} for o in leer_3mf_mallas(z)]


def abrir_zip(datos: bytes) -> zipfile.ZipFile:
    try:
        return zipfile.ZipFile(io.BytesIO(datos))
    except zipfile.BadZipFile as e:
        raise ErrorGeometria("El archivo .3mf no es un ZIP válido.") from e
