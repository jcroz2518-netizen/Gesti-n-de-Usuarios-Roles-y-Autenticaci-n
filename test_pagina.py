"""Pruebas automáticas. Ejecutar con:  pytest"""
import os
import tempfile

# La base de datos de pruebas va a una carpeta temporal, nunca a usuarios.db
os.environ["BASE_DATOS"] = os.path.join(tempfile.mkdtemp(), "importacion.db")

import pytest  # noqa: E402

import base_datos  # noqa: E402
import pagina  # noqa: E402

CONTRASENA = base_datos.CONTRASENA_PRUEBA


@pytest.fixture
def app(tmp_path):
    ruta = str(tmp_path / "pruebas.db")
    base_datos.inicializar(ruta, con_datos=True)
    pagina.app.config.update(BASE_DATOS=ruta, CSRF_ACTIVO=False, TESTING=True,
                           CARPETA_SUBIDAS=str(tmp_path / "subidas"))
    with pagina.app.app_context():
        yield pagina.app


@pytest.fixture
def cliente(app):
    return app.test_client()


@pytest.fixture
def entrar(cliente):
    def _entrar(correo, contrasena=CONTRASENA):
        return cliente.post("/login", data={"correo": correo, "contrasena": contrasena})

    return _entrar


def usuario(correo):
    return base_datos.buscar_usuario_por_correo(correo)


def id_rol(nombre):
    return next(r["id"] for r in base_datos.listar_roles() if r["nombre"] == nombre)


# --- Migraciones y datos de prueba ------------------------------------------
def test_migraciones_y_seeders_son_idempotentes(tmp_path):
    ruta = str(tmp_path / "doble.db")
    base_datos.inicializar(ruta, con_datos=True)
    base_datos.inicializar(ruta, con_datos=True)
    conexion = base_datos.abrir(ruta)
    assert conexion.execute("PRAGMA user_version").fetchone()[0] == len(base_datos.MIGRACIONES)
    assert conexion.execute("SELECT COUNT(*) FROM roles").fetchone()[0] == 3
    assert conexion.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0] == len(base_datos.USUARIOS_PRUEBA)
    conexion.close()


# --- Autenticación -----------------------------------------------------------
def test_registro_crea_cliente(cliente):
    datos = {"nombre": "Nuevo Cliente", "correo": "Nuevo@Demo.com", "contrasena": "Segura123!", "confirmacion": "Segura123!"}
    assert cliente.post("/registro", data=datos).status_code == 302
    assert usuario("nuevo@demo.com")["rol"] == "cliente"


def test_registro_rechaza_contrasena_debil(cliente):
    datos = {"nombre": "Débil", "correo": "debil@demo.com", "contrasena": "abc", "confirmacion": "abc"}
    respuesta = cliente.post("/registro", data=datos)
    assert "La contraseña debe tener".encode() in respuesta.data
    assert usuario("debil@demo.com") is None


def test_registro_rechaza_correo_repetido_sin_importar_mayusculas(cliente):
    datos = {"nombre": "Copia", "correo": "ADMIN@demo.com", "contrasena": "Segura123!", "confirmacion": "Segura123!"}
    assert "Ya existe un usuario con ese correo".encode() in cliente.post("/registro", data=datos).data


def test_registro_rechaza_confirmacion_distinta(cliente):
    datos = {"nombre": "Otro", "correo": "otro@demo.com", "contrasena": "Segura123!", "confirmacion": "Otra123!"}
    assert "no coinciden".encode() in cliente.post("/registro", data=datos).data


def test_login_y_logout(cliente, entrar):
    assert entrar("admin@demo.com").headers["Location"] == "/panel"
    assert cliente.get("/panel").status_code == 200
    cliente.post("/logout")
    assert cliente.get("/panel").status_code == 302


def test_login_contrasena_incorrecta(cliente, entrar):
    assert entrar("admin@demo.com", "Incorrecta1!").status_code == 200
    assert cliente.get("/panel").status_code == 302


def test_usuario_inactivo_no_entra(cliente, entrar):
    assert "inactiva".encode() in entrar("inactivo@demo.com").data
    assert cliente.get("/panel").status_code == 302


def test_login_ignora_next_externo(cliente):
    respuesta = cliente.post("/login?next=https://malo.com", data={"correo": "admin@demo.com", "contrasena": CONTRASENA})
    assert respuesta.headers["Location"] == "/panel"


def test_recuperar_contrasena(cliente, entrar):
    token = pagina.generar_token(usuario("dev@demo.com"))
    respuesta = cliente.post(f"/restablecer/{token}", data={"contrasena": "NuevaClave9$", "confirmacion": "NuevaClave9$"})
    assert respuesta.status_code == 302
    assert entrar("dev@demo.com", "NuevaClave9$").headers["Location"] == "/panel"
    # El enlace es de un solo uso
    assert cliente.get(f"/restablecer/{token}").headers["Location"].endswith("/recuperar")


def test_token_falso(cliente):
    assert cliente.get("/restablecer/token-falso").headers["Location"].endswith("/recuperar")


def test_recuperar_no_revela_cuentas(cliente):
    a = cliente.post("/recuperar", data={"correo": "admin@demo.com"}, follow_redirects=True)
    b = cliente.post("/recuperar", data={"correo": "noexiste@demo.com"}, follow_redirects=True)
    assert "Si el correo está registrado".encode() in a.data
    assert "Si el correo está registrado".encode() in b.data


def test_csrf_bloquea_post_sin_token(app, cliente):
    app.config["CSRF_ACTIVO"] = True
    respuesta = cliente.post("/login", data={"correo": "admin@demo.com", "contrasena": CONTRASENA})
    assert respuesta.status_code == 400


# --- Control de acceso por rol -----------------------------------------------
MATRIZ = [
    ("admin@demo.com", {"/proyectos": 200, "/tareas": 200, "/informes": 200, "/usuarios": 200}),
    ("dev@demo.com", {"/proyectos": 403, "/tareas": 200, "/informes": 200, "/usuarios": 403}),
    ("cliente@demo.com", {"/proyectos": 403, "/tareas": 403, "/informes": 200, "/usuarios": 403}),
]


@pytest.mark.parametrize("correo,esperado", MATRIZ)
def test_matriz_de_acceso(cliente, entrar, correo, esperado):
    entrar(correo)
    for ruta, codigo in esperado.items():
        assert cliente.get(ruta).status_code == codigo, f"{correo} -> {ruta}"


@pytest.mark.parametrize("ruta", ["/panel", "/proyectos", "/tareas", "/informes", "/usuarios"])
def test_anonimo_va_al_login(cliente, ruta):
    respuesta = cliente.get(ruta)
    assert respuesta.status_code == 302 and "/login" in respuesta.headers["Location"]


def test_usuario_desactivado_pierde_la_sesion(cliente, entrar):
    entrar("dev@demo.com")
    assert cliente.get("/tareas").status_code == 200
    base_datos.cambiar_estado(usuario("dev@demo.com")["id"])
    assert cliente.get("/tareas").status_code == 302


# --- CRUD de usuarios --------------------------------------------------------
@pytest.fixture
def admin(entrar):
    entrar("admin@demo.com")
    return usuario("admin@demo.com")


def test_listar_y_filtrar(cliente, admin):
    respuesta = cliente.get("/usuarios?estado=inactivo")
    assert b"inactivo@demo.com" in respuesta.data and b"cliente@demo.com" not in respuesta.data
    respuesta = cliente.get("/usuarios?q=Diego")
    assert b"dev@demo.com" in respuesta.data and b"dev2@demo.com" not in respuesta.data


def test_crear_usuario(cliente, admin):
    datos = {"nombre": "Marta Dev", "correo": "marta@demo.com", "rol_id": id_rol("desarrollador"),
             "activo": "1", "contrasena": "Marta123!", "confirmacion": "Marta123!"}
    assert cliente.post("/usuarios/nuevo", data=datos).status_code == 302
    marta = usuario("marta@demo.com")
    assert marta["rol"] == "desarrollador" and marta["activo"] == 1


def test_crear_valida_correo_unico_y_contrasena(cliente, admin):
    datos = {"nombre": "Repetido", "correo": "dev@demo.com", "rol_id": id_rol("cliente"), "contrasena": ""}
    respuesta = cliente.post("/usuarios/nuevo", data=datos)
    assert "Ya existe un usuario con ese correo".encode() in respuesta.data
    assert "La contraseña es obligatoria".encode() in respuesta.data


def test_editar_sin_cambiar_contrasena(cliente, admin):
    carla = usuario("cliente@demo.com")
    datos = {"nombre": "Carla Editada", "correo": "cliente@demo.com", "rol_id": id_rol("desarrollador"), "activo": "1"}
    assert cliente.post(f"/usuarios/{carla['id']}/editar", data=datos).status_code == 302
    editada = usuario("cliente@demo.com")
    assert editada["nombre"] == "Carla Editada" and editada["rol"] == "desarrollador"
    assert editada["contrasena"] == carla["contrasena"]


def test_activar_desactivar_y_eliminar(cliente, admin):
    lucia = usuario("dev2@demo.com")
    cliente.post(f"/usuarios/{lucia['id']}/estado")
    assert usuario("dev2@demo.com")["activo"] == 0
    cliente.post(f"/usuarios/{lucia['id']}/eliminar")
    assert usuario("dev2@demo.com") is None


def test_admin_no_puede_desactivarse_ni_eliminarse(cliente, admin):
    cliente.post(f"/usuarios/{admin['id']}/estado")
    cliente.post(f"/usuarios/{admin['id']}/eliminar")
    datos = {"nombre": admin["nombre"], "correo": admin["correo"], "rol_id": id_rol("cliente"), "activo": "1"}
    cliente.post(f"/usuarios/{admin['id']}/editar", data=datos)
    assert usuario("admin@demo.com")["activo"] == 1
    assert usuario("admin@demo.com")["rol"] == "admin"


def test_no_admin_no_modifica_usuarios(cliente, entrar):
    entrar("dev@demo.com")
    carla = usuario("cliente@demo.com")
    assert cliente.post(f"/usuarios/{carla['id']}/eliminar").status_code == 403
    assert usuario("cliente@demo.com") is not None


# --- Proyectos (Hito 2) ------------------------------------------------------
DATOS_PROYECTO = {"nombre": "ERP interno", "descripcion": "Sistema de gestión", "objetivos": "Unificar áreas",
                  "fecha_inicio": "2027-01-01", "fecha_fin": "2027-12-31", "presupuesto": "120000.50",
                  "estado": "planificacion"}


def proyecto(nombre):
    return next((p for p in base_datos.listar_proyectos(nombre) if p["nombre"] == nombre), None)


def test_seeders_crean_proyectos_con_equipo_y_fases(app):
    portal = proyecto("Portal de clientes")
    assert portal["estado"] == "activo"
    assert portal["num_miembros"] == 4 and portal["num_fases"] == 5 and portal["fases_completadas"] == 2


def test_detalle_muestra_equipo_y_fases(cliente, admin):
    portal = proyecto("Portal de clientes")
    respuesta = cliente.get(f"/proyectos/{portal['id']}")
    assert "Desarrollador backend".encode() in respuesta.data and b"Diego Desarrollador" in respuesta.data
    assert "Análisis de requisitos".encode() in respuesta.data and b"40 %" in respuesta.data
    assert "$ 85,000.00".encode() in respuesta.data


def test_crear_proyecto(cliente, admin):
    respuesta = cliente.post("/proyectos/nuevo", data=DATOS_PROYECTO)
    erp = proyecto("ERP interno")
    assert respuesta.headers["Location"] == f"/proyectos/{erp['id']}"
    assert erp["presupuesto"] == 120000.50 and erp["estado"] == "planificacion"
    assert b"ERP interno" in cliente.get("/proyectos").data


def test_crear_proyecto_valida_campos(cliente, admin):
    datos = dict(DATOS_PROYECTO, nombre="", fecha_fin="2026-01-01", presupuesto="-5", estado="inventado")
    respuesta = cliente.post("/proyectos/nuevo", data=datos)
    assert "El nombre es obligatorio".encode() in respuesta.data
    assert "no puede ser anterior".encode() in respuesta.data
    assert "mayor o igual a 0".encode() in respuesta.data
    assert "Selecciona un estado válido".encode() in respuesta.data
    assert len(base_datos.listar_proyectos()) == len(base_datos.PROYECTOS_PRUEBA)


def test_filtrar_proyectos_por_estado(cliente, admin):
    respuesta = cliente.get("/proyectos?estado=planificacion")
    assert "App móvil de inventario".encode() in respuesta.data
    assert "Portal de clientes".encode() not in respuesta.data


def test_editar_proyecto(cliente, admin):
    portal = proyecto("Portal de clientes")
    datos = dict(DATOS_PROYECTO, nombre="Portal de clientes", fecha_inicio=portal["fecha_inicio"],
                 fecha_fin="2027-03-31", estado="pausado")
    assert cliente.post(f"/proyectos/{portal['id']}/editar", data=datos).status_code == 302
    editado = base_datos.obtener_proyecto(portal["id"])
    assert editado["estado"] == "pausado" and editado["fecha_fin"] == "2027-03-31"


def test_editar_proyecto_no_deja_fases_fuera_de_fechas(cliente, admin):
    portal = proyecto("Portal de clientes")
    datos = dict(DATOS_PROYECTO, nombre="Portal de clientes", fecha_inicio=portal["fecha_inicio"],
                 fecha_fin="2026-12-31")
    respuesta = cliente.post(f"/proyectos/{portal['id']}/editar", data=datos)
    assert "ajústalas antes".encode() in respuesta.data
    assert base_datos.obtener_proyecto(portal["id"])["fecha_fin"] == portal["fecha_fin"]


def test_eliminar_proyecto_borra_miembros_y_fases(cliente, admin):
    portal = proyecto("Portal de clientes")
    cliente.post(f"/proyectos/{portal['id']}/eliminar")
    assert base_datos.obtener_proyecto(portal["id"]) is None
    assert base_datos.listar_miembros(portal["id"]) == [] and base_datos.listar_fases(portal["id"]) == []


def test_asignar_cambiar_rol_y_quitar_miembro(cliente, admin):
    app_movil = proyecto("App móvil de inventario")
    lucia = usuario("dev2@demo.com")
    ruta = f"/proyectos/{app_movil['id']}/miembros"
    cliente.post(ruta, data={"usuario_id": lucia["id"], "rol_proyecto": "QA / Tester"})
    cliente.post(ruta, data={"usuario_id": lucia["id"], "rol_proyecto": "Diseñador UX/UI"})
    roles = {m["correo"]: m["rol_proyecto"] for m in base_datos.listar_miembros(app_movil["id"])}
    assert roles["dev2@demo.com"] == "Diseñador UX/UI"
    cliente.post(f"{ruta}/{lucia['id']}/quitar")
    assert not base_datos.es_miembro(app_movil["id"], lucia["id"])


def test_no_asigna_inactivos_ni_roles_invalidos(cliente, admin):
    app_movil = proyecto("App móvil de inventario")
    ruta = f"/proyectos/{app_movil['id']}/miembros"
    inactivo = usuario("inactivo@demo.com")
    respuesta = cliente.post(ruta, data={"usuario_id": inactivo["id"], "rol_proyecto": "Stakeholder"},
                             follow_redirects=True)
    assert "usuarios inactivos".encode() in respuesta.data
    lucia = usuario("dev2@demo.com")
    cliente.post(ruta, data={"usuario_id": lucia["id"], "rol_proyecto": "Jefe supremo"})
    assert not base_datos.es_miembro(app_movil["id"], lucia["id"])
    assert not base_datos.es_miembro(app_movil["id"], inactivo["id"])


def test_eliminar_usuario_lo_quita_de_los_equipos(cliente, admin):
    lucia = usuario("dev2@demo.com")
    portal = proyecto("Portal de clientes")
    cliente.post(f"/usuarios/{lucia['id']}/eliminar")
    assert not base_datos.es_miembro(portal["id"], lucia["id"])


def test_crud_de_fases(cliente, admin):
    app_movil = proyecto("App móvil de inventario")
    base = f"/proyectos/{app_movil['id']}/fases"
    assert b'value="2"' in cliente.get(f"{base}/nueva").data  # siguiente orden sugerido
    datos = {"nombre": "Desarrollo", "descripcion": "Sprints 1-6", "orden": "2",
             "fecha_inicio": "2027-02-08", "fecha_fin": "2027-05-28", "estado": "pendiente"}
    assert cliente.post(f"{base}/nueva", data=datos).status_code == 302
    fase = base_datos.listar_fases(app_movil["id"])[-1]
    assert fase["nombre"] == "Desarrollo" and fase["orden"] == 2

    cliente.post(f"{base}/{fase['id']}/editar", data=dict(datos, estado="en_curso"))
    assert base_datos.obtener_fase(app_movil["id"], fase["id"])["estado"] == "en_curso"

    cliente.post(f"{base}/{fase['id']}/eliminar")
    assert base_datos.obtener_fase(app_movil["id"], fase["id"]) is None


def test_fase_debe_estar_dentro_del_proyecto(cliente, admin):
    app_movil = proyecto("App móvil de inventario")
    datos = {"nombre": "Fuera de plazo", "orden": "2", "fecha_inicio": "2027-06-01",
             "fecha_fin": "2027-08-01", "estado": "pendiente"}
    respuesta = cliente.post(f"/proyectos/{app_movil['id']}/fases/nueva", data=datos)
    assert "dentro de las fechas del proyecto".encode() in respuesta.data
    assert len(base_datos.listar_fases(app_movil["id"])) == 1


def test_fase_de_otro_proyecto_da_404(cliente, admin):
    portal, app_movil = proyecto("Portal de clientes"), proyecto("App móvil de inventario")
    fase_portal = base_datos.listar_fases(portal["id"])[0]
    assert cliente.post(f"/proyectos/{app_movil['id']}/fases/{fase_portal['id']}/eliminar").status_code == 404
    assert cliente.get("/proyectos/9999").status_code == 404


def test_no_admin_no_gestiona_proyectos(cliente, entrar):
    entrar("dev@demo.com")
    portal = proyecto("Portal de clientes")
    assert cliente.post("/proyectos/nuevo", data=DATOS_PROYECTO).status_code == 403
    assert cliente.post(f"/proyectos/{portal['id']}/eliminar").status_code == 403
    assert cliente.post(f"/proyectos/{portal['id']}/miembros",
                        data={"usuario_id": "1", "rol_proyecto": "Analista"}).status_code == 403
    assert base_datos.obtener_proyecto(portal["id"]) is not None


# --- Tareas y estimación de tiempos (Hito 3) ---------------------------------
def tarea(titulo):
    return next((t for t in base_datos.listar_tareas(titulo) if t["titulo"] == titulo), None)


def fase(nombre_proyecto, nombre_fase):
    return next(f for f in base_datos.listar_fases(proyecto(nombre_proyecto)["id"]) if f["nombre"] == nombre_fase)


def datos_tarea(**cambios):
    datos = {"titulo": "Exportar a PDF", "descripcion": "Facturas en PDF", "prioridad": "alta",
             "estado": "por_hacer", "horas_estimadas": "8",
             "fase_id": str(fase("Portal de clientes", "Desarrollo")["id"]),
             "responsable_id": str(usuario("dev2@demo.com")["id"])}
    datos.update(cambios)
    return datos


def test_seeders_crean_tareas_con_horas(app):
    assert len(base_datos.listar_tareas()) == len(base_datos.TAREAS_PRUEBA)
    api = tarea("API de autenticación")
    assert api["horas_estimadas"] == 24 and api["horas_reales"] == 18 and api["estado"] == "en_revision"
    assert tarea("Notificaciones por correo")["responsable_id"] is None


def test_lista_filtra_por_responsable_estado_y_prioridad(cliente, admin):
    lucia = usuario("dev2@demo.com")
    respuesta = cliente.get(f"/tareas?responsable={lucia['id']}")
    assert b"Pantalla de facturas" in respuesta.data and "Módulo de pedidos".encode() not in respuesta.data
    respuesta = cliente.get("/tareas?responsable=ninguno")
    assert b"Notificaciones por correo" in respuesta.data and b"Plan de pruebas" not in respuesta.data
    respuesta = cliente.get("/tareas?estado=en_revision")
    assert "API de autenticación".encode() in respuesta.data and b"Plan de pruebas" not in respuesta.data
    respuesta = cliente.get("/tareas?prioridad=critica")
    assert "API de autenticación".encode() in respuesta.data and "Módulo de pedidos".encode() not in respuesta.data


def test_tablero_kanban(cliente, admin):
    respuesta = cliente.get("/tareas?vista=kanban")
    texto = respuesta.data.decode()
    assert respuesta.status_code == 200
    assert all(columna in texto for columna in base_datos.ESTADOS_TAREA.values())
    assert 'draggable="true"' in texto and 'id="form-mover"' in texto


def test_desarrollador_solo_ve_tareas_de_sus_proyectos(cliente, entrar):
    entrar("dev2@demo.com")  # miembro del Portal, no de la App móvil
    respuesta = cliente.get("/tareas")
    assert b"Pantalla de facturas" in respuesta.data
    assert b"equipo de almac" not in respuesta.data
    ajena = tarea("Reunión con el equipo de almacén")
    assert cliente.get(f"/tareas/{ajena['id']}").status_code == 403


def test_desarrollador_no_crea_ni_edita_tareas(cliente, entrar):
    entrar("dev@demo.com")
    portal = proyecto("Portal de clientes")
    assert cliente.post(f"/tareas/nueva?proyecto={portal['id']}", data=datos_tarea()).status_code == 403
    api = tarea("API de autenticación")
    assert cliente.post(f"/tareas/{api['id']}/eliminar").status_code == 403
    assert tarea("Exportar a PDF") is None


def test_cliente_no_accede_a_tareas(cliente, entrar):
    entrar("cliente@demo.com")
    assert cliente.get(f"/tareas/{tarea('Plan de pruebas')['id']}").status_code == 403


def test_nueva_tarea_pide_primero_el_proyecto(cliente, admin):
    respuesta = cliente.get("/tareas/nueva")
    assert "¿A qué proyecto pertenece?".encode() in respuesta.data
    portal = proyecto("Portal de clientes")
    assert "Análisis de requisitos".encode() in cliente.get(f"/tareas/nueva?proyecto={portal['id']}").data


def test_crear_tarea(cliente, admin):
    portal = proyecto("Portal de clientes")
    respuesta = cliente.post(f"/tareas/nueva?proyecto={portal['id']}", data=datos_tarea())
    nueva = tarea("Exportar a PDF")
    assert respuesta.headers["Location"] == f"/tareas/{nueva['id']}"
    assert nueva["responsable_id"] == usuario("dev2@demo.com")["id"]
    assert nueva["prioridad"] == "alta" and nueva["horas_estimadas"] == 8 and nueva["fase"] == "Desarrollo"


def test_crear_tarea_valida_campos(cliente, admin):
    app_movil = proyecto("App móvil de inventario")
    datos = datos_tarea(titulo="", prioridad="urgentisima", estado="x", horas_estimadas="-1",
                        responsable_id=str(usuario("cliente@demo.com")["id"]))  # fase y cliente son de otro proyecto
    respuesta = cliente.post(f"/tareas/nueva?proyecto={app_movil['id']}", data=datos)
    texto = respuesta.data.decode()
    for mensaje in ("El título es obligatorio", "Selecciona una fase del proyecto", "Selecciona una prioridad",
                    "Selecciona un estado", "Las horas estimadas deben ser", "debe ser miembro del equipo"):
        assert mensaje in texto, mensaje
    assert tarea("") is None and len(base_datos.listar_tareas()) == len(base_datos.TAREAS_PRUEBA)


def test_no_asigna_tareas_a_inactivos(cliente, admin):
    portal = proyecto("Portal de clientes")
    base_datos.cambiar_estado(usuario("dev2@demo.com")["id"])
    respuesta = cliente.post(f"/tareas/nueva?proyecto={portal['id']}", data=datos_tarea())
    assert "usuarios inactivos".encode() in respuesta.data


def test_editar_tarea(cliente, admin):
    pedidos = tarea("Módulo de pedidos")
    datos = datos_tarea(titulo="Módulo de pedidos", estado="en_revision", horas_estimadas="48", responsable_id="")
    assert cliente.post(f"/tareas/{pedidos['id']}/editar", data=datos).status_code == 302
    editada = base_datos.obtener_tarea(pedidos["id"])
    assert editada["estado"] == "en_revision" and editada["horas_estimadas"] == 48
    assert editada["responsable_id"] is None and editada["horas_reales"] == 7  # las horas se conservan


def test_eliminar_tarea_borra_sus_horas(cliente, admin):
    api = tarea("API de autenticación")
    cliente.post(f"/tareas/{api['id']}/eliminar")
    assert base_datos.obtener_tarea(api["id"]) is None and base_datos.listar_registros(api["id"]) == []


def test_responsable_mueve_su_tarea_en_el_tablero(cliente, entrar):
    entrar("dev@demo.com")
    pedidos = tarea("Módulo de pedidos")
    respuesta = cliente.post(f"/tareas/{pedidos['id']}/estado",
                             data={"estado": "en_revision", "next": "/tareas?vista=kanban"})
    assert respuesta.headers["Location"] == "/tareas?vista=kanban"
    assert base_datos.obtener_tarea(pedidos["id"])["estado"] == "en_revision"
    # No puede mover la tarea de otra persona aunque sea del mismo proyecto
    facturas = tarea("Pantalla de facturas")
    assert cliente.post(f"/tareas/{facturas['id']}/estado", data={"estado": "concluida"}).status_code == 403
    assert base_datos.obtener_tarea(facturas["id"])["estado"] == "en_progreso"


def test_cambio_de_estado_ignora_next_externo_y_estados_invalidos(cliente, admin):
    pedidos = tarea("Módulo de pedidos")
    for externo in ("https://malo.com", "//malo.com", "/\\malo.com"):
        respuesta = cliente.post(f"/tareas/{pedidos['id']}/estado", data={"estado": "concluida", "next": externo})
        assert respuesta.headers["Location"] == f"/tareas/{pedidos['id']}"
    cliente.post(f"/tareas/{pedidos['id']}/estado", data={"estado": "inventado"})
    assert base_datos.obtener_tarea(pedidos["id"])["estado"] == "concluida"


def test_registrar_y_eliminar_horas(cliente, entrar):
    entrar("dev@demo.com")
    pedidos = tarea("Módulo de pedidos")
    respuesta = cliente.post(f"/tareas/{pedidos['id']}/horas", data={"fecha": "2026-11-12", "horas": "3.5", "nota": "CRUD"})
    assert respuesta.status_code == 302
    assert base_datos.obtener_tarea(pedidos["id"])["horas_reales"] == 10.5
    registro = base_datos.listar_registros(pedidos["id"])[0]
    assert registro["usuario_id"] == usuario("dev@demo.com")["id"] and registro["nota"] == "CRUD"
    cliente.post(f"/tareas/{pedidos['id']}/horas/{registro['id']}/eliminar")
    assert base_datos.obtener_tarea(pedidos["id"])["horas_reales"] == 7


def test_registro_de_horas_valida_datos(cliente, entrar):
    entrar("dev@demo.com")
    pedidos = tarea("Módulo de pedidos")
    for datos, mensaje in [({"fecha": "2099-01-01", "horas": "2"}, "fechas futuras"),
                           ({"fecha": "2026-11-12", "horas": "0"}, "mayor que 0"),
                           ({"fecha": "2026-11-12", "horas": "25"}, "mayor que 0"),
                           ({"fecha": "ayer", "horas": "2"}, "fecha válida")]:
        assert mensaje.encode() in cliente.post(f"/tareas/{pedidos['id']}/horas", data=datos).data, mensaje
    assert base_datos.obtener_tarea(pedidos["id"])["horas_reales"] == 7


def test_solo_el_responsable_registra_horas(cliente, entrar):
    entrar("dev@demo.com")
    facturas = tarea("Pantalla de facturas")  # de Lucía
    assert cliente.post(f"/tareas/{facturas['id']}/horas", data={"fecha": "2026-11-12", "horas": "1"}).status_code == 403
    # Tampoco puede borrar horas registradas por otra persona
    entrevistas = tarea("Entrevistas con el cliente")
    registro = base_datos.listar_registros(entrevistas["id"])[0]
    assert cliente.post(f"/tareas/{entrevistas['id']}/horas/{registro['id']}/eliminar").status_code == 403


def test_fase_con_tareas_no_se_elimina(cliente, admin):
    desarrollo = fase("Portal de clientes", "Desarrollo")
    respuesta = cliente.post(f"/proyectos/{desarrollo['proyecto_id']}/fases/{desarrollo['id']}/eliminar",
                             follow_redirects=True)
    assert "muévelas a otra fase".encode() in respuesta.data
    assert base_datos.obtener_fase(desarrollo["proyecto_id"], desarrollo["id"]) is not None


def test_quitar_miembro_deja_sus_tareas_sin_responsable(cliente, admin):
    portal, lucia = proyecto("Portal de clientes"), usuario("dev2@demo.com")
    cliente.post(f"/proyectos/{portal['id']}/miembros/{lucia['id']}/quitar")
    facturas = tarea("Pantalla de facturas")
    assert facturas["responsable_id"] is None and facturas["horas_reales"] == 6


def test_eliminar_proyecto_borra_sus_tareas(cliente, admin):
    portal = proyecto("Portal de clientes")
    cliente.post(f"/proyectos/{portal['id']}/eliminar")
    assert base_datos.listar_tareas(proyecto=portal["id"]) == []
    assert tarea("API de autenticación") is None


def test_detalle_de_proyecto_resume_horas_por_fase(cliente, admin):
    portal = proyecto("Portal de clientes")
    respuesta = cliente.get(f"/proyectos/{portal['id']}").data.decode()
    assert "118 h</span> / 208 h" in respuesta  # horas reales / estimadas del proyecto completo
    assert "Ver tablero de tareas" in respuesta


def test_detalle_de_tarea_muestra_desviacion(cliente, admin):
    diseno = tarea("Prototipo de pantallas")  # 28 h reales de 30 estimadas
    respuesta = cliente.get(f"/tareas/{diseno['id']}").data.decode()
    assert "-2 h" in respuesta and "93 %" in respuesta


# --- Riesgos y documentación (Hito 4) ----------------------------------------
import io  # noqa: E402
from datetime import date  # noqa: E402

import informes  # noqa: E402


def riesgo(titulo):
    for p in base_datos.listar_proyectos():
        for r in base_datos.listar_riesgos(p["id"]):
            if r["titulo"] == titulo:
                return r
    return None


def datos_riesgo(**cambios):
    datos = {"titulo": "Falta de pruebas automáticas", "descripcion": "", "categoria": "tecnico",
             "probabilidad": "4", "impacto": "5", "estrategia": "mitigar",
             "plan_mitigacion": "Cobertura mínima del 80 %", "plan_contingencia": "Congelar el despliegue",
             "responsable_id": str(usuario("dev@demo.com")["id"]), "estado": "abierto"}
    datos.update(cambios)
    return datos


def test_seeders_crean_riesgos_documentos_y_tarifas(app):
    portal = proyecto("Portal de clientes")
    assert portal["tarifa_hora"] == 350
    assert len(base_datos.listar_riesgos(portal["id"])) == 5
    assert len(base_datos.listar_documentos(portal["id"])) == 3


@pytest.mark.parametrize("severidad,nivel", [(1, "bajo"), (4, "bajo"), (5, "medio"), (9, "medio"),
                                             (10, "alto"), (12, "alto"), (15, "critico"), (25, "critico")])
def test_niveles_de_severidad(severidad, nivel):
    assert base_datos.nivel_riesgo(severidad) == nivel


def test_crear_riesgo_calcula_la_severidad(cliente, admin):
    portal = proyecto("Portal de clientes")
    assert cliente.post(f"/proyectos/{portal['id']}/riesgos/nuevo", data=datos_riesgo()).status_code == 302
    nuevo = riesgo("Falta de pruebas automáticas")
    assert nuevo["severidad"] == 20
    respuesta = cliente.get(f"/proyectos/{portal['id']}/riesgos").data.decode()
    assert "20 · Crítico" in respuesta
    # Ordenados por severidad: el nuevo (20) va antes que el de 16
    assert respuesta.index("Falta de pruebas automáticas") < respuesta.index("Retraso en la integración")


def test_crear_riesgo_valida_campos(cliente, admin):
    portal = proyecto("Portal de clientes")
    datos = datos_riesgo(titulo="", categoria="magia", probabilidad="6", impacto="0", estrategia="rezar",
                         estado="x", responsable_id=str(usuario("admin@demo.com")["id"]))  # admin no es del Portal
    texto = cliente.post(f"/proyectos/{portal['id']}/riesgos/nuevo", data=datos).data.decode()
    for mensaje in ("El título es obligatorio", "clasificación válida", "probabilidad debe ser un valor de 1 a 5",
                    "impacto debe ser un valor de 1 a 5", "estrategia válida", "estado válido",
                    "debe ser miembro del equipo"):
        assert mensaje in texto, mensaje


def test_riesgo_exige_planes_segun_estrategia_y_nivel(cliente, admin):
    portal = proyecto("Portal de clientes")
    ruta = f"/proyectos/{portal['id']}/riesgos/nuevo"
    texto = cliente.post(ruta, data=datos_riesgo(plan_mitigacion="", plan_contingencia="")).data.decode()
    assert "Describe cómo se va a tratar el riesgo" in texto
    assert "necesitan un plan de contingencia" in texto
    # Un riesgo bajo que se acepta no necesita ningún plan
    datos = datos_riesgo(titulo="Riesgo menor aceptado", probabilidad="1", impacto="2", estrategia="aceptar",
                         plan_mitigacion="", plan_contingencia="")
    assert cliente.post(ruta, data=datos).status_code == 302


def test_editar_y_eliminar_riesgo(cliente, admin):
    portal = proyecto("Portal de clientes")
    sobrecosto = riesgo("Sobrecosto por cambios de alcance")
    base = f"/proyectos/{portal['id']}/riesgos/{sobrecosto['id']}"
    datos = datos_riesgo(titulo=sobrecosto["titulo"], categoria="financiero", probabilidad="2", impacto="2",
                         estado="cerrado", responsable_id="")
    assert cliente.post(f"{base}/editar", data=datos).status_code == 302
    editado = riesgo("Sobrecosto por cambios de alcance")
    assert editado["severidad"] == 4 and editado["estado"] == "cerrado" and editado["responsable_id"] is None
    cliente.post(f"{base}/eliminar")
    assert riesgo("Sobrecosto por cambios de alcance") is None


def test_matriz_filtra_por_celda(cliente, admin):
    portal = proyecto("Portal de clientes")
    respuesta = cliente.get(f"/proyectos/{portal['id']}/riesgos?probabilidad=4&impacto=4&estado=activos").data.decode()
    assert "Retraso en la integración" in respuesta and "Sobrecosto por cambios" not in respuesta
    # El riesgo cerrado no se cuenta en la matriz ni aparece entre los activos
    activos = base_datos.listar_riesgos(portal["id"], estado="activos")
    assert "Caída del proveedor de hosting" not in [r["titulo"] for r in activos]


def test_solo_el_admin_gestiona_riesgos(cliente, entrar):
    entrar("dev@demo.com")
    portal = proyecto("Portal de clientes")
    assert cliente.get(f"/proyectos/{portal['id']}/riesgos").status_code == 200  # puede consultarlos
    assert cliente.post(f"/proyectos/{portal['id']}/riesgos/nuevo", data=datos_riesgo()).status_code == 403
    sobrecosto = riesgo("Sobrecosto por cambios de alcance")
    assert cliente.post(f"/proyectos/{portal['id']}/riesgos/{sobrecosto['id']}/eliminar").status_code == 403


def test_quitar_miembro_deja_sus_riesgos_sin_responsable(cliente, admin):
    portal, diego = proyecto("Portal de clientes"), usuario("dev@demo.com")
    cliente.post(f"/proyectos/{portal['id']}/miembros/{diego['id']}/quitar")
    assert riesgo("Retraso en la integración con el ERP del cliente")["responsable_id"] is None


def test_desarrollador_adjunta_un_enlace(cliente, entrar):
    entrar("dev@demo.com")
    portal = proyecto("Portal de clientes")
    datos = {"titulo": "Repositorio del backend", "tipo": "arquitectura", "enlace": "https://git.example.com/portal"}
    assert cliente.post(f"/proyectos/{portal['id']}/documentos", data=datos).status_code == 302
    documento = base_datos.listar_documentos(portal["id"], "arquitectura")[0]
    assert documento["enlace"] == "https://git.example.com/portal" and documento["archivo"] is None
    assert documento["subido_por"] == usuario("dev@demo.com")["id"]


def test_subir_descargar_y_eliminar_archivo(app, cliente, admin):
    portal = proyecto("Portal de clientes")
    ruta = f"/proyectos/{portal['id']}/documentos"
    datos = {"titulo": "Minuta del sprint 3", "tipo": "minuta", "fecha": "2026-11-20",
             "archivo": (io.BytesIO(b"Acuerdos del sprint"), "minuta sprint 3.txt")}
    assert cliente.post(ruta, data=datos, content_type="multipart/form-data").status_code == 302
    documento = base_datos.listar_documentos(portal["id"], "minuta")[0]
    assert documento["nombre_archivo"] == "minuta sprint 3.txt" and documento["tamano"] == 19
    # Se guarda con un nombre aleatorio, no con el que envía el usuario
    en_disco = os.path.join(app.config["CARPETA_SUBIDAS"], documento["archivo"])
    assert documento["archivo"].endswith(".txt") and os.path.exists(en_disco)

    descarga = cliente.get(f"{ruta}/{documento['id']}/descargar")
    assert descarga.data == b"Acuerdos del sprint" and "attachment" in descarga.headers["Content-Disposition"]
    descarga.close()

    cliente.post(f"{ruta}/{documento['id']}/eliminar")
    assert base_datos.obtener_documento(portal["id"], documento["id"]) is None and not os.path.exists(en_disco)


def test_documento_valida_archivo_y_enlace(cliente, admin):
    portal = proyecto("Portal de clientes")
    ruta = f"/proyectos/{portal['id']}/documentos"
    base = {"titulo": "Documento", "tipo": "otro"}
    casos = [
        ({}, "Adjunta un archivo o indica un enlace."),
        ({"enlace": "javascript:alert(1)"}, "debe empezar por http"),
        ({"enlace": "https://ok.com", "archivo": (io.BytesIO(b"x"), "a.pdf")}, "no las dos cosas"),
        ({"archivo": (io.BytesIO(b"MZ"), "virus.exe")}, "Tipo de archivo no permitido"),
        ({"tipo": "secreto", "enlace": "https://ok.com"}, "Selecciona un tipo de documento"),
    ]
    for cambios, mensaje in casos:
        respuesta = cliente.post(ruta, data=dict(base, **cambios), content_type="multipart/form-data")
        assert mensaje.encode() in respuesta.data, mensaje
    assert len(base_datos.listar_documentos(portal["id"])) == 3


def test_archivo_demasiado_grande(app, cliente, admin):
    portal = proyecto("Portal de clientes")
    maximo = app.config["MAX_CONTENT_LENGTH"]
    app.config["MAX_CONTENT_LENGTH"] = 1024
    try:
        datos = {"titulo": "Enorme", "tipo": "otro", "archivo": (io.BytesIO(b"x" * 4096), "enorme.txt")}
        respuesta = cliente.post(f"/proyectos/{portal['id']}/documentos", data=datos, content_type="multipart/form-data")
        assert respuesta.status_code == 413 and "tamaño máximo".encode() in respuesta.data
    finally:
        app.config["MAX_CONTENT_LENGTH"] = maximo


def test_permisos_de_documentos(cliente, entrar):
    portal = proyecto("Portal de clientes")
    acta = next(d for d in base_datos.listar_documentos(portal["id"]) if d["tipo"] == "acta")  # subida por Pedro
    entrar("cliente@demo.com")
    assert cliente.get(f"/proyectos/{portal['id']}/documentos").status_code == 200  # el cliente consulta
    datos = {"titulo": "Del cliente", "tipo": "otro", "enlace": "https://ok.com"}
    assert cliente.post(f"/proyectos/{portal['id']}/documentos", data=datos).status_code == 403
    cliente.post("/logout")
    entrar("dev@demo.com")
    assert cliente.post(f"/proyectos/{portal['id']}/documentos/{acta['id']}/eliminar").status_code == 403


def test_eliminar_proyecto_borra_sus_archivos(app, cliente, admin):
    portal = proyecto("Portal de clientes")
    datos = {"titulo": "Diagrama", "tipo": "arquitectura", "archivo": (io.BytesIO(b"png"), "diagrama.png")}
    cliente.post(f"/proyectos/{portal['id']}/documentos", data=datos, content_type="multipart/form-data")
    guardado = base_datos.listar_documentos(portal["id"], "arquitectura")[0]["archivo"]
    cliente.post(f"/proyectos/{portal['id']}/eliminar")
    assert not os.path.exists(os.path.join(app.config["CARPETA_SUBIDAS"], guardado))


# --- Dashboard, informe PDF y cierre (Hito 5) --------------------------------
def test_metricas_del_proyecto(app):
    portal = proyecto("Portal de clientes")
    m = informes.metricas_proyecto(portal, hoy=date(2026, 12, 10))
    assert m["tareas"]["total"] == 9 and m["tareas"]["concluidas"] == 4 and m["tareas"]["avance"] == 44
    assert m["horas"]["estimadas"] == 208 and m["horas"]["reales"] == 118 and m["horas"]["pendientes"] == 87
    p = m["presupuesto"]
    assert p["ejecutado"] == 118 * 350 and p["saldo"] == 85000 - 118 * 350
    assert p["previsto"] == (118 + 87) * 350 and p["balance_previsto"] == 85000 - 205 * 350
    assert m["cronograma"]["duracion"] == 179 and m["cronograma"]["transcurridos"] == 101
    assert m["riesgos"]["activos"] == 4 and m["riesgos"]["por_nivel"]["critico"] == 1
    assert ("danger", "Hay 1 riesgo(s) crítico(s) sin cerrar.") in m["alertas"]


def test_alertas_de_sobrecosto_y_retraso(app):
    app_movil = proyecto("App móvil de inventario")
    datos = dict(app_movil, presupuesto="100", fecha_inicio="2026-01-01", fecha_fin="2026-12-31")
    base_datos.actualizar_proyecto(app_movil["id"], datos)
    m = informes.metricas_proyecto(base_datos.obtener_proyecto(app_movil["id"]), hoy=date(2026, 11, 1))
    assert any("supera el presupuesto" in mensaje for _, mensaje in m["alertas"])
    assert any("va por detrás del tiempo" in mensaje for _, mensaje in m["alertas"])


def test_dashboard_muestra_las_metricas(cliente, admin):
    portal = proyecto("Portal de clientes")
    texto = cliente.get(f"/proyectos/{portal['id']}/dashboard").data.decode()
    for esperado in ("Balance presupuestal", "$ 43,700.00", "44 %", "Avance por fase", "Riesgos activos",
                     "Hay 1 riesgo(s) crítico(s) sin cerrar.", "Cierre del proyecto"):
        assert esperado in texto, esperado


def test_descargar_informe_pdf(cliente, admin):
    portal = proyecto("Portal de clientes")
    respuesta = cliente.get(f"/proyectos/{portal['id']}/informe.pdf")
    assert respuesta.status_code == 200 and respuesta.mimetype == "application/pdf"
    assert respuesta.data.startswith(b"%PDF")
    assert 'filename="informe-Portal_de_clientes.pdf"' in respuesta.headers["Content-Disposition"]


def test_informe_pdf_admite_cualquier_texto(app):
    # Caracteres fuera de latin-1 (guiones largos, comillas tipográficas, emoji) no rompen el PDF
    app_movil = proyecto("App móvil de inventario")
    datos = dict(app_movil, descripcion="Fase “uno” — con emoji 🚀 y acentos: ñ, ü", estado="finalizado")
    base_datos.actualizar_proyecto(app_movil["id"], datos)
    base_datos.cerrar_proyecto(app_movil["id"], "2026-12-10", "Lecciones — aprendidas")
    proyecto_cerrado = base_datos.obtener_proyecto(app_movil["id"])
    pdf = informes.generar_pdf(proyecto_cerrado, informes.metricas_proyecto(proyecto_cerrado), [], [], [])
    assert pdf.startswith(b"%PDF")


def test_cerrar_proyecto(cliente, admin):
    portal = proyecto("Portal de clientes")
    respuesta = cliente.post(f"/proyectos/{portal['id']}/cerrar", data={"notas_cierre": "Entregado al cliente."})
    assert respuesta.headers["Location"].endswith(f"/proyectos/{portal['id']}/dashboard#cierre")
    cerrado = base_datos.obtener_proyecto(portal["id"])
    assert cerrado["estado"] == "finalizado" and cerrado["fecha_cierre"] == date.today().isoformat()
    assert cerrado["notas_cierre"] == "Entregado al cliente."
    assert f"Proyecto cerrado el {date.today().isoformat()}" in cliente.get(f"/proyectos/{portal['id']}/dashboard").data.decode()
    # Si se reabre el proyecto, se borra la fecha de cierre
    datos = dict(DATOS_PROYECTO, nombre="Portal de clientes", fecha_inicio=portal["fecha_inicio"],
                 fecha_fin=portal["fecha_fin"], estado="activo")
    cliente.post(f"/proyectos/{portal['id']}/editar", data=datos)
    assert base_datos.obtener_proyecto(portal["id"])["fecha_cierre"] is None


def test_tarifa_por_hora_se_valida(cliente, admin):
    respuesta = cliente.post("/proyectos/nuevo", data=dict(DATOS_PROYECTO, tarifa_hora="-3"))
    assert "La tarifa por hora debe ser".encode() in respuesta.data
    cliente.post("/proyectos/nuevo", data=dict(DATOS_PROYECTO, tarifa_hora="410.5"))
    assert proyecto("ERP interno")["tarifa_hora"] == 410.5


ACCESO_PROYECTOS = [
    # (usuario, proyecto, código esperado en dashboard / riesgos / documentos / PDF)
    ("admin@demo.com", "App móvil de inventario", 200),
    ("dev2@demo.com", "Portal de clientes", 200),       # miembro
    ("dev2@demo.com", "App móvil de inventario", 403),  # no es miembro
    ("cliente@demo.com", "Portal de clientes", 200),    # stakeholder del Portal
    ("cliente@demo.com", "App móvil de inventario", 403),
]


@pytest.mark.parametrize("correo,nombre,codigo", ACCESO_PROYECTOS)
def test_acceso_a_seguimiento_segun_equipo(cliente, entrar, correo, nombre, codigo):
    entrar(correo)
    proyecto_id = proyecto(nombre)["id"]
    for pagina_proyecto in ("dashboard", "riesgos", "documentos", "informe.pdf"):
        assert cliente.get(f"/proyectos/{proyecto_id}/{pagina_proyecto}").status_code == codigo, pagina_proyecto


def test_informes_lista_solo_proyectos_visibles(cliente, entrar):
    entrar("cliente@demo.com")
    texto = cliente.get("/informes").data.decode()
    assert "Portal de clientes" in texto and "App móvil de inventario" not in texto


def test_solo_el_admin_cierra_proyectos(cliente, entrar):
    entrar("dev@demo.com")
    portal = proyecto("Portal de clientes")
    assert cliente.post(f"/proyectos/{portal['id']}/cerrar").status_code == 403
    assert "Cierre del proyecto" not in cliente.get(f"/proyectos/{portal['id']}/dashboard").data.decode()
