"""Validaciones de los formularios. Cada función devuelve un diccionario
{campo: mensaje de error}; si está vacío, los datos son válidos."""
import math
import re
from datetime import date

import base_datos

PATRON_CORREO = re.compile(r"^[^@\s]+@[^@\s]+\.[a-zA-Z]{2,}$")

REGLAS_CONTRASENA = [
    (r".{8,}", "al menos 8 caracteres"),
    (r"[A-Z]", "una mayúscula"),
    (r"[a-z]", "una minúscula"),
    (r"\d", "un número"),
    (r"[^A-Za-z0-9]", "un carácter especial"),
]


def validar_nombre(nombre):
    nombre = nombre.strip()
    if not nombre:
        return "El nombre es obligatorio."
    if len(nombre) < 3 or len(nombre) > 120:
        return "El nombre debe tener entre 3 y 120 caracteres."
    return None


def validar_correo(correo, excluir_id=None):
    correo = correo.strip()
    if not correo:
        return "El correo es obligatorio."
    if len(correo) > 120 or not PATRON_CORREO.match(correo):
        return "El correo no es válido."
    if base_datos.correo_existe(correo, excluir_id):
        return "Ya existe un usuario con ese correo."
    return None


def validar_contrasena(contrasena, confirmacion):
    if not contrasena:
        return "La contraseña es obligatoria."
    faltan = [mensaje for patron, mensaje in REGLAS_CONTRASENA if not re.search(patron, contrasena)]
    if faltan:
        return "La contraseña debe tener " + ", ".join(faltan) + "."
    if contrasena != confirmacion:
        return "Las contraseñas no coinciden."
    return None


def validar_registro(datos):
    errores = {
        "nombre": validar_nombre(datos.get("nombre", "")),
        "correo": validar_correo(datos.get("correo", "")),
        "contrasena": validar_contrasena(datos.get("contrasena", ""), datos.get("confirmacion", "")),
    }
    return {campo: error for campo, error in errores.items() if error}


def validar_usuario(datos, usuario_id=None):
    """Alta (usuario_id=None, contraseña obligatoria) o edición (contraseña opcional)."""
    errores = {
        "nombre": validar_nombre(datos.get("nombre", "")),
        "correo": validar_correo(datos.get("correo", ""), usuario_id),
    }
    roles_validos = {str(rol["id"]) for rol in base_datos.listar_roles()}
    if datos.get("rol_id") not in roles_validos:
        errores["rol_id"] = "Selecciona un rol válido."
    if usuario_id is None or datos.get("contrasena"):
        errores["contrasena"] = validar_contrasena(datos.get("contrasena", ""), datos.get("confirmacion", ""))
    return {campo: error for campo, error in errores.items() if error}


# --- Proyectos y fases -------------------------------------------------------
def leer_fecha(valor):
    try:
        return date.fromisoformat((valor or "").strip())
    except ValueError:
        return None


def leer_numero(valor, maximo=None):
    """Número finito >= 0 (y <= maximo si se indica), o None si no es válido."""
    try:
        numero = float((valor or "").strip())
    except ValueError:
        return None
    if not math.isfinite(numero) or numero < 0 or (maximo is not None and numero > maximo):
        return None
    return numero


def validar_texto_largo(texto, maximo=2000):
    if len(texto.strip()) > maximo:
        return f"Máximo {maximo} caracteres."
    return None


def validar_fechas(datos, errores):
    """Comprueba fecha_inicio y fecha_fin; devuelve (inicio, fin) si ambas son válidas."""
    inicio, fin = leer_fecha(datos.get("fecha_inicio")), leer_fecha(datos.get("fecha_fin"))
    if inicio is None:
        errores["fecha_inicio"] = "Indica una fecha de inicio válida."
    if fin is None:
        errores["fecha_fin"] = "Indica una fecha de fin válida."
    elif inicio and fin < inicio:
        errores["fecha_fin"] = "La fecha de fin no puede ser anterior a la de inicio."
    if errores.get("fecha_inicio") or errores.get("fecha_fin"):
        return None, None
    return inicio, fin


def validar_proyecto(datos, proyecto_id=None):
    errores = {
        "nombre": validar_nombre(datos.get("nombre", "")),
        "descripcion": validar_texto_largo(datos.get("descripcion", "")),
        "objetivos": validar_texto_largo(datos.get("objetivos", "")),
    }
    inicio, fin = validar_fechas(datos, errores)
    if leer_numero(datos.get("presupuesto")) is None:
        errores["presupuesto"] = "El presupuesto debe ser un número mayor o igual a 0."
    if leer_numero(datos.get("tarifa_hora") or "0") is None:
        errores["tarifa_hora"] = "La tarifa por hora debe ser un número mayor o igual a 0."
    if datos.get("estado") not in base_datos.ESTADOS_PROYECTO:
        errores["estado"] = "Selecciona un estado válido."
    if proyecto_id and inicio:
        # Al editar, las fases existentes deben seguir dentro de las fechas del proyecto.
        primera, ultima = base_datos.rango_fases(proyecto_id)
        if primera and (primera < inicio.isoformat() or ultima > fin.isoformat()):
            errores["fecha_fin"] = f"Hay fases entre {primera} y {ultima}; ajústalas antes de cambiar estas fechas."
    return {campo: error for campo, error in errores.items() if error}


def validar_fase(datos, proyecto):
    errores = {
        "nombre": validar_nombre(datos.get("nombre", "")),
        "descripcion": validar_texto_largo(datos.get("descripcion", "")),
    }
    if not datos.get("orden", "").strip().isdigit() or int(datos["orden"]) < 1:
        errores["orden"] = "El orden debe ser un número entero mayor que 0."
    inicio, fin = validar_fechas(datos, errores)
    if inicio and (inicio.isoformat() < proyecto["fecha_inicio"] or fin.isoformat() > proyecto["fecha_fin"]):
        errores["fecha_fin"] = (
            f"La fase debe estar dentro de las fechas del proyecto "
            f"({proyecto['fecha_inicio']} a {proyecto['fecha_fin']})."
        )
    if datos.get("estado") not in base_datos.ESTADOS_FASE:
        errores["estado"] = "Selecciona un estado válido."
    return {campo: error for campo, error in errores.items() if error}


def validar_miembro(datos, proyecto_id):
    """Devuelve un mensaje de error o None. Solo se añaden usuarios activos;
    a quien ya es miembro se le puede cambiar el rol aunque esté inactivo."""
    usuario_id = datos.get("usuario_id", "")
    if not usuario_id.isdigit():
        return "Selecciona un usuario."
    usuario = base_datos.obtener_usuario(int(usuario_id))
    if usuario is None:
        return "El usuario no existe."
    if not usuario["activo"] and not base_datos.es_miembro(proyecto_id, usuario["id"]):
        return "No se pueden asignar usuarios inactivos."
    if datos.get("rol_proyecto") not in base_datos.ROLES_PROYECTO:
        return "Selecciona un rol válido para el proyecto."
    return None


# --- Tareas y registro de horas ----------------------------------------------
MAX_HORAS_ESTIMADAS = 10000
MAX_HORAS_DIA = 24


def validar_tarea(datos, proyecto_id, tarea=None):
    """tarea es la tarea actual al editar (None al crear)."""
    errores = {"descripcion": validar_texto_largo(datos.get("descripcion", ""))}
    titulo = datos.get("titulo", "").strip()
    if not titulo:
        errores["titulo"] = "El título es obligatorio."
    elif len(titulo) < 3 or len(titulo) > 150:
        errores["titulo"] = "El título debe tener entre 3 y 150 caracteres."

    fase_id = datos.get("fase_id", "")
    if not fase_id.isdigit() or base_datos.obtener_fase(proyecto_id, int(fase_id)) is None:
        errores["fase_id"] = "Selecciona una fase del proyecto."
    if datos.get("prioridad") not in base_datos.PRIORIDADES:
        errores["prioridad"] = "Selecciona una prioridad válida."
    if datos.get("estado") not in base_datos.ESTADOS_TAREA:
        errores["estado"] = "Selecciona un estado válido."
    if leer_numero(datos.get("horas_estimadas"), MAX_HORAS_ESTIMADAS) is None:
        errores["horas_estimadas"] = f"Las horas estimadas deben ser un número entre 0 y {MAX_HORAS_ESTIMADAS}."

    errores["responsable_id"] = validar_responsable(datos, proyecto_id, tarea)
    return {campo: error for campo, error in errores.items() if error}


def validar_responsable(datos, proyecto_id, actual=None):
    """El responsable (de una tarea o un riesgo) es opcional, pero debe ser un miembro activo
    del equipo del proyecto. Se permite conservar al actual aunque se haya desactivado."""
    responsable_id = datos.get("responsable_id", "")
    if not responsable_id:
        return None
    usuario = base_datos.obtener_usuario(int(responsable_id)) if responsable_id.isdigit() else None
    if usuario is None or not base_datos.es_miembro(proyecto_id, usuario["id"]):
        return "El responsable debe ser miembro del equipo del proyecto."
    sigue_igual = actual is not None and str(actual["responsable_id"]) == responsable_id
    if not usuario["activo"] and not sigue_igual:
        return "No se puede asignar a usuarios inactivos."
    return None


def validar_registro_horas(datos):
    errores = {"nota": validar_texto_largo(datos.get("nota", ""), 500)}
    fecha = leer_fecha(datos.get("fecha"))
    if fecha is None:
        errores["fecha"] = "Indica una fecha válida."
    elif fecha > date.today():
        errores["fecha"] = "No se pueden registrar horas en fechas futuras."
    horas = leer_numero(datos.get("horas"), MAX_HORAS_DIA)
    if horas is None or horas == 0:
        errores["horas"] = f"Las horas deben ser un número mayor que 0 y como máximo {MAX_HORAS_DIA}."
    return {campo: error for campo, error in errores.items() if error}


# --- Riesgos, documentos y cierre --------------------------------------------
EXTENSIONES_PERMITIDAS = {
    "pdf", "doc", "docx", "odt", "xls", "xlsx", "ods", "ppt", "pptx", "odp",
    "txt", "md", "csv", "png", "jpg", "jpeg", "gif", "zip",
}
PATRON_ENLACE = re.compile(r"^https?://[^\s/$.?#][^\s]*$", re.IGNORECASE)


def validar_titulo(titulo):
    titulo = titulo.strip()
    if not titulo:
        return "El título es obligatorio."
    if len(titulo) < 3 or len(titulo) > 150:
        return "El título debe tener entre 3 y 150 caracteres."
    return None


def validar_riesgo(datos, proyecto_id, riesgo=None):
    """La severidad (probabilidad x impacto) no se pide: se calcula.
    Salvo que se acepte el riesgo, hace falta un plan de mitigación; y los riesgos
    de nivel alto o crítico necesitan además un plan de contingencia."""
    errores = {
        "titulo": validar_titulo(datos.get("titulo", "")),
        "descripcion": validar_texto_largo(datos.get("descripcion", "")),
        "plan_mitigacion": validar_texto_largo(datos.get("plan_mitigacion", "")),
        "plan_contingencia": validar_texto_largo(datos.get("plan_contingencia", "")),
        "responsable_id": validar_responsable(datos, proyecto_id, riesgo),
    }
    if datos.get("categoria") not in base_datos.CATEGORIAS_RIESGO:
        errores["categoria"] = "Selecciona una clasificación válida."
    if datos.get("probabilidad") not in base_datos.PROBABILIDADES:
        errores["probabilidad"] = "La probabilidad debe ser un valor de 1 a 5."
    if datos.get("impacto") not in base_datos.IMPACTOS:
        errores["impacto"] = "El impacto debe ser un valor de 1 a 5."
    if datos.get("estrategia") not in base_datos.ESTRATEGIAS_RIESGO:
        errores["estrategia"] = "Selecciona una estrategia válida."
    if datos.get("estado") not in base_datos.ESTADOS_RIESGO:
        errores["estado"] = "Selecciona un estado válido."

    if datos.get("estrategia") != "aceptar" and not datos.get("plan_mitigacion", "").strip():
        errores["plan_mitigacion"] = errores["plan_mitigacion"] or "Describe cómo se va a tratar el riesgo."
    if not errores.get("probabilidad") and not errores.get("impacto"):
        severidad = int(datos["probabilidad"]) * int(datos["impacto"])
        if severidad >= 10 and not datos.get("plan_contingencia", "").strip():
            errores["plan_contingencia"] = (
                errores["plan_contingencia"] or "Los riesgos de nivel alto o crítico necesitan un plan de contingencia."
            )
    return {campo: error for campo, error in errores.items() if error}


def extension(nombre):
    return nombre.rsplit(".", 1)[-1].lower() if "." in nombre else ""


def validar_documento(datos, archivo):
    """archivo es el FileStorage del formulario (o None). Hay que dar un archivo o un enlace, no ambos."""
    errores = {
        "titulo": validar_titulo(datos.get("titulo", "")),
        "descripcion": validar_texto_largo(datos.get("descripcion", ""), 1000),
    }
    if datos.get("tipo") not in base_datos.TIPOS_DOCUMENTO:
        errores["tipo"] = "Selecciona un tipo de documento."
    if datos.get("fecha") and leer_fecha(datos["fecha"]) is None:
        errores["fecha"] = "Indica una fecha válida."

    enlace = datos.get("enlace", "").strip()
    tiene_archivo = archivo is not None and bool(archivo.filename)
    if enlace and tiene_archivo:
        errores["enlace"] = "Adjunta un archivo o indica un enlace, no las dos cosas."
    elif not enlace and not tiene_archivo:
        errores["archivo"] = "Adjunta un archivo o indica un enlace."
    elif enlace and (len(enlace) > 500 or not PATRON_ENLACE.match(enlace)):
        errores["enlace"] = "El enlace debe empezar por http:// o https://."
    elif tiene_archivo and extension(archivo.filename) not in EXTENSIONES_PERMITIDAS:
        errores["archivo"] = "Tipo de archivo no permitido. Usa: " + ", ".join(sorted(EXTENSIONES_PERMITIDAS)) + "."
    return {campo: error for campo, error in errores.items() if error}
