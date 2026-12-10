# Gestión de Usuarios, Roles y Autenticación (Flask)

Plataforma de gestión de proyectos de software.

- **Hito 1** — autenticación completa, control de acceso basado en roles (RBAC) y CRUD de usuarios.
- **Hito 2** — CRUD de proyectos, asignación de miembros con su rol en el proyecto y
  Estructura de Desglose de Trabajo (EDT/WBS) básica por fases o hitos.
- **Hito 3** — CRUD de tareas por proyecto y fase, horas estimadas frente a horas reales
  registradas, y seguimiento en lista con filtros o en tablero Kanban.
- **Hito 4** — matriz de riesgos con severidad calculada (probabilidad × impacto) y estrategia
  de mitigación/contingencia, y documentación del proyecto (archivos subidos o enlaces).
- **Hito 5** — dashboard de seguimiento por proyecto (avance, horas y balance presupuestal),
  informe ejecutivo en PDF, cierre del proyecto y despliegue en Render, Railway o PythonAnywhere.

Hecho con **Flask** y **sqlite3**. La única librería extra es **fpdf2**, para generar el PDF
(en el servidor se usa además **gunicorn**).

## Estructura

```
pagina.py         # aplicación Flask: rutas, sesión, decoradores de rol, recuperación de contraseña
base_datos.py     # conexión sqlite3, migraciones, datos de prueba y consultas SQL
validaciones.py   # validaciones de formularios (correo, contraseña segura, campos)
informes.py       # métricas del dashboard e informe ejecutivo en PDF
static/           # estilos.css
templates/        # plantillas HTML (Bootstrap 5 por CDN)
usuarios.db       # base de datos (se crea sola)
subidas/          # archivos adjuntos a los proyectos (se crea sola)
test_pagina.py    # pruebas automáticas
render.yaml       # despliegue en Render
Procfile          # despliegue en Railway (u otro servicio compatible)
```

## Puesta en marcha

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

python base_datos.py      # crea las tablas (migraciones) y carga todos los datos de prueba
python pagina.py          # http://127.0.0.1:5000
```

`python base_datos.py --reiniciar` borra la base de datos y la vuelve a crear desde cero.

## Usuarios de prueba

Contraseña de todos: `Demo1234!`

| Correo              | Rol                                 | Estado   |
|---------------------|-------------------------------------|----------|
| admin@demo.com      | Project Manager / Administrador     | Activo   |
| pm@demo.com         | Project Manager / Administrador     | Activo   |
| dev@demo.com        | Desarrollador / Miembro de Equipo   | Activo   |
| dev2@demo.com       | Desarrollador / Miembro de Equipo   | Activo   |
| cliente@demo.com    | Cliente / Stakeholder               | Activo   |
| inactivo@demo.com   | Cliente / Stakeholder               | Inactivo |

Proyectos de prueba: **Portal de clientes** (activo, 4 miembros, 5 fases) y
**App móvil de inventario** (en planificación, 2 miembros, 1 fase). Solo se cargan si no hay
ningún proyecto en la base de datos.

Tareas de prueba: 10 tareas repartidas en las fases de ambos proyectos, en los cuatro
estados y con horas ya registradas. Solo se cargan si no hay ninguna tarea.

Riesgos y documentos de prueba: 7 riesgos de distintos niveles, 4 documentos (enlaces de
ejemplo) y la tarifa por hora de ambos proyectos. Solo se cargan si no hay ningún riesgo.

## Base de datos y migraciones

En `base_datos.py`, la lista `MIGRACIONES` contiene scripts SQL. La versión aplicada se
guarda en `PRAGMA user_version`, así cada script se ejecuta una sola vez. Para cambiar el
esquema se **añade** un script nuevo al final de la lista; al arrancar `pagina.py` se
aplican las migraciones pendientes.

| Migración | Tablas |
|-----------|--------|
| 1 | `roles` (id, nombre, etiqueta, descripcion) y `usuarios` (id, nombre, correo único, contrasena con hash, activo, rol_id, creado, ultimo_acceso) |
| 2 | `proyectos` (id, nombre, descripcion, objetivos, fecha_inicio, fecha_fin, presupuesto, estado, creado), `miembros_proyecto` (proyecto_id, usuario_id, rol_proyecto, asignado) y `fases` (id, proyecto_id, nombre, descripcion, orden, fecha_inicio, fecha_fin, estado) |
| 3 | `tareas` (id, fase_id, titulo, descripcion, prioridad, responsable_id, estado, horas_estimadas, creado, actualizado) y `registros_horas` (id, tarea_id, usuario_id, fecha, horas, nota, creado) |
| 4 | Columnas `tarifa_hora`, `fecha_cierre` y `notas_cierre` en `proyectos`; tablas `riesgos` (id, proyecto_id, titulo, descripcion, categoria, probabilidad, impacto, estrategia, plan_mitigacion, plan_contingencia, responsable_id, estado, creado, actualizado) y `documentos` (id, proyecto_id, titulo, tipo, descripcion, fecha, enlace o archivo, nombre_archivo, tamano, subido_por, creado) |

Al borrar un proyecto se borran sus miembros, fases y tareas, y al borrar una tarea se borran
sus horas (`ON DELETE CASCADE`). Al borrar un usuario se le quita de todos los equipos; sus
tareas quedan sin responsable y sus horas registradas se conservan (`ON DELETE SET NULL`).
Las horas reales de una tarea no se guardan en la tabla `tareas`: son la suma de sus
`registros_horas`. Del mismo modo, la severidad de un riesgo no se guarda: se calcula en
cada consulta como `probabilidad * impacto`.

## Funcionalidades

**Autenticación**
- Registro: crea siempre usuarios con rol *Cliente*; el Administrador asigna otros roles.
- Login con "Recordarme", bloqueo de cuentas inactivas y protección contra redirecciones externas en `?next=`.
- Logout.
- Recuperación de contraseña con enlace firmado que caduca en 1 hora y solo sirve una vez.
  Sin SMTP configurado, el enlace se imprime en la consola donde corre `pagina.py`.
  Para enviarlo por correo, define las variables `SMTP_SERVIDOR`, `SMTP_PUERTO`,
  `SMTP_USUARIO`, `SMTP_CONTRASENA` (y opcionalmente `SMTP_REMITENTE`).
- Todos los formularios POST llevan token CSRF.

**Roles** — decoradores en `pagina.py`:
- `@login_requerido`: sin sesión → redirige al login.
- `@rol_requerido(ADMIN, ...)`: rol no permitido → error 403.
- Un usuario desactivado pierde la sesión en la siguiente petición.

| Ruta          | Administrador | Desarrollador | Cliente |
|---------------|:-------------:|:-------------:|:-------:|
| `/usuarios`   | ✔             | ✘             | ✘       |
| `/proyectos`  | ✔             | ✘             | ✘       |
| `/tareas`     | ✔             | ✔             | ✘       |
| `/informes`   | ✔             | ✔             | ✔       |

En `/informes`, y en el dashboard, los riesgos, la documentación y el PDF de cada proyecto,
el Administrador ve todos los proyectos y los demás roles solo aquellos de cuyo equipo forman
parte (ver *Permisos de seguimiento* más abajo).

**CRUD de usuarios** (solo Administrador)
- Listado con búsqueda por nombre/correo y filtros por rol y estado.
- Alta, edición (contraseña opcional), activar/desactivar y eliminar.
- Validaciones (`validaciones.py`): correo válido y único (sin distinguir mayúsculas),
  contraseña segura (≥ 8 caracteres, mayúscula, minúscula, número y carácter especial)
  y confirmación de contraseña.
- Un administrador no puede desactivarse, eliminarse ni quitarse el rol a sí mismo.

**Proyectos** (solo Administrador)
- Listado con búsqueda por nombre/descripción y filtro por estado; muestra presupuesto,
  tamaño del equipo y fases completadas.
- Alta, edición, detalle y eliminación. Campos: nombre, descripción, objetivos, fecha de
  inicio, fecha de fin estimada, presupuesto base y estado
  (*En planificación*, *Activo*, *Pausado*, *Finalizado*).
- Validaciones: fechas válidas y fin ≥ inicio, presupuesto numérico ≥ 0, estado válido, y al
  editar no se pueden cambiar las fechas si dejarían fases fuera del proyecto.

**Equipo del proyecto**
- En el detalle del proyecto se añaden usuarios activos y se elige su rol específico en el
  desarrollo (Project Manager, Líder técnico, Analista, Desarrollador backend/frontend, QA,
  DevOps, Stakeholder...; lista `ROLES_PROYECTO` en `base_datos.py`).
- Se puede cambiar el rol de un miembro o retirarlo del equipo.

**Fases / EDT**
- Cada proyecto se divide en fases o hitos con nombre, descripción/entregables, orden,
  fechas y estado (*Pendiente*, *En curso*, *Completada*).
- Las fechas de una fase deben estar dentro de las del proyecto.
- El detalle muestra el avance del proyecto según las fases completadas.

| Ruta                                              | Acción                          |
|---------------------------------------------------|---------------------------------|
| `GET /proyectos`                                  | Listado y filtros               |
| `GET/POST /proyectos/nuevo`                       | Crear proyecto                  |
| `GET /proyectos/<id>`                             | Detalle, equipo y fases         |
| `GET/POST /proyectos/<id>/editar`                 | Editar proyecto                 |
| `POST /proyectos/<id>/eliminar`                   | Eliminar proyecto               |
| `POST /proyectos/<id>/miembros`                   | Añadir miembro o cambiar su rol |
| `POST /proyectos/<id>/miembros/<usuario>/quitar`  | Retirar miembro                 |
| `GET/POST /proyectos/<id>/fases/nueva`            | Crear fase                      |
| `GET/POST /proyectos/<id>/fases/<fase>/editar`    | Editar fase                     |
| `POST /proyectos/<id>/fases/<fase>/eliminar`      | Eliminar fase                   |

**Tareas**
- Cada tarea pertenece a una fase de un proyecto. Campos: título, descripción, prioridad
  (*Baja*, *Media*, *Alta*, *Crítica*), responsable, estado (*Por hacer*, *En progreso*,
  *En revisión*, *Concluida*) y horas estimadas.
- El responsable es opcional, pero tiene que ser un miembro activo del equipo del proyecto.
  Si se retira a alguien del equipo, sus tareas de ese proyecto quedan sin responsable.
- Una fase con tareas no se puede eliminar; primero hay que mover o borrar sus tareas.

**Estimación de tiempos**
- Las horas planificadas se indican en la tarea; las reales se registran por día
  (fecha, horas y nota) desde el detalle de la tarea.
- Validaciones: entre 0 y 24 horas por registro y sin fechas futuras.
- El detalle muestra horas planificadas, reales, la desviación y el porcentaje consumido.
  En listas y tableros las horas reales salen en rojo si superan la estimación.
- El detalle del proyecto muestra las horas reales frente a las estimadas por fase y en total.

**Seguimiento**
- `/tareas` tiene dos vistas: **lista** (el estado se cambia desde un desplegable) y
  **tablero Kanban** (se arrastran las tarjetas entre columnas o se usan las flechas).
- Filtros por texto, proyecto, responsable (incluido *Sin asignar*), estado y prioridad, con
  un acceso directo a *Solo mis tareas*. Se muestran el total de tareas y de horas filtradas.

**Permisos sobre tareas**

| Acción                                | Administrador | Desarrollador                   |
|---------------------------------------|:-------------:|---------------------------------|
| Ver tareas y su detalle               | Todas         | Solo de sus proyectos           |
| Crear, editar y eliminar tareas       | ✔             | ✘                               |
| Cambiar el estado y registrar horas   | ✔             | Solo en tareas de las que es responsable |
| Eliminar un registro de horas         | ✔             | Solo los suyos                  |

| Ruta                                              | Acción                                  |
|---------------------------------------------------|-----------------------------------------|
| `GET /tareas`                                     | Lista o tablero (`?vista=kanban`) con filtros |
| `GET/POST /tareas/nueva?proyecto=<id>`            | Crear tarea (sin proyecto pide elegirlo) |
| `GET /tareas/<id>`                                | Detalle, estimación y horas             |
| `GET/POST /tareas/<id>/editar`                    | Editar tarea                            |
| `POST /tareas/<id>/eliminar`                      | Eliminar tarea                          |
| `POST /tareas/<id>/estado`                        | Cambiar estado (mover en el tablero)    |
| `POST /tareas/<id>/horas`                         | Registrar horas reales                  |
| `POST /tareas/<id>/horas/<registro>/eliminar`     | Eliminar un registro de horas           |

**Matriz de riesgos**
- Cada riesgo tiene título, descripción, clasificación (*Técnico*, *Financiero*, *Personal*,
  *Cronograma*, *Alcance*, *Legal*, *Externo*), probabilidad (1 a 5), impacto (1 a 5),
  estrategia (*Evitar*, *Mitigar*, *Transferir*, *Aceptar*), plan de mitigación, plan de
  contingencia, responsable (miembro del equipo) y estado (*Abierto*, *En tratamiento*, *Cerrado*).
- **Severidad = probabilidad × impacto** (de 1 a 25), calculada automáticamente:
  *Bajo* 1-4, *Medio* 5-9, *Alto* 10-14, *Crítico* 15-25 (`NIVELES_RIESGO` en `base_datos.py`).
  El formulario muestra la severidad mientras se eligen los valores.
- Validaciones: hace falta plan de mitigación salvo si se acepta el riesgo, y plan de
  contingencia si el nivel es alto o crítico.
- Mapa de calor de 5 × 5 con los riesgos activos; al pulsar una celda se filtra la lista.
  La lista se ordena de mayor a menor severidad y se filtra por clasificación y estado.

**Documentación**
- Cada documento es un **archivo subido** o un **enlace** (Drive, Confluence, repositorio...),
  con título, tipo (*Arquitectura*, *Requisitos*, *Diseño*, *Acta*, *Minuta*, *Manual*, *Otro*),
  fecha y descripción.
- Archivos permitidos: PDF, Office/LibreOffice, texto, CSV, imágenes y ZIP, de hasta 10 MB.
  Se guardan en `subidas/` con un nombre aleatorio y se descargan siempre como adjunto con
  su nombre original. Los enlaces tienen que empezar por `http://` o `https://`.
- Al borrar un documento o su proyecto, se borran también los archivos del disco.

**Dashboard de seguimiento** (`/proyectos/<id>/dashboard`)
- **Avance de tareas**: % de tareas concluidas (y % de horas estimadas ya concluidas).
- **Horas acumuladas vs. estimadas**, por fase y por persona.
- **Balance presupuestal**: el costo se calcula como horas × tarifa por hora del proyecto.
  Muestra presupuesto base, costo planificado, costo ejecutado, saldo disponible y el costo
  previsto al cierre (horas reales + horas estimadas aún pendientes de las tareas sin concluir).
- **Cronograma**: días transcurridos frente a la duración prevista.
- Riesgos activos por nivel, documentación reciente y **alertas** automáticas: sobrecosto
  previsto, horas por encima de lo estimado, fecha de fin superada, avance 20 puntos por
  detrás del tiempo transcurrido y riesgos críticos abiertos.
- `/informes` resume todos los proyectos visibles con sus indicadores principales.

**Informe ejecutivo en PDF** (`/proyectos/<id>/informe.pdf`)
- Resumen, indicadores, balance presupuestal, alertas, fases, tareas por estado, equipo,
  riesgos principales, documentación y, si está cerrado, los datos del cierre.

**Cierre del proyecto**
- Desde el dashboard, el Administrador ve lo que queda pendiente (tareas, fases y riesgos
  abiertos) y cierra el proyecto con unas notas o lecciones aprendidas: el estado pasa a
  *Finalizado* y se guarda la fecha de cierre. Si después se reabre, la fecha se borra.

**Permisos de seguimiento**

| Acción                                          | Administrador | Desarrollador         | Cliente               |
|-------------------------------------------------|:-------------:|-----------------------|-----------------------|
| Ver dashboard, riesgos, documentos e informe PDF | Todos         | Proyectos de su equipo | Proyectos de su equipo |
| Crear, editar y eliminar riesgos                | ✔             | ✘                     | ✘                     |
| Añadir documentos                               | ✔             | Proyectos de su equipo | ✘                     |
| Eliminar documentos                             | ✔             | Solo los suyos        | ✘                     |
| Cerrar el proyecto                              | ✔             | ✘                     | ✘                     |

| Ruta                                                  | Acción                               |
|-------------------------------------------------------|--------------------------------------|
| `GET /informes`                                       | Resumen de los proyectos visibles    |
| `GET /proyectos/<id>/dashboard`                       | Dashboard de seguimiento             |
| `GET /proyectos/<id>/informe.pdf`                     | Descargar el informe ejecutivo       |
| `POST /proyectos/<id>/cerrar`                         | Cerrar el proyecto                   |
| `GET /proyectos/<id>/riesgos`                         | Matriz y lista de riesgos            |
| `GET/POST /proyectos/<id>/riesgos/nuevo`              | Registrar riesgo                     |
| `GET/POST /proyectos/<id>/riesgos/<riesgo>/editar`    | Editar riesgo                        |
| `POST /proyectos/<id>/riesgos/<riesgo>/eliminar`      | Eliminar riesgo                      |
| `GET/POST /proyectos/<id>/documentos`                 | Listar y añadir documentos           |
| `GET /proyectos/<id>/documentos/<doc>/descargar`      | Descargar un archivo                 |
| `POST /proyectos/<id>/documentos/<doc>/eliminar`      | Eliminar documento                   |

## Pruebas

```bash
pytest
```

Cubren migraciones y seeders, registro, login/logout, cuentas inactivas, recuperación de
contraseña, CSRF, la matriz de acceso por rol, el CRUD de usuarios; del Hito 2, el CRUD de
proyectos, la asignación de miembros y las fases; y del Hito 3, el CRUD de tareas, los
filtros y el tablero, los cambios de estado, el registro de horas y los permisos de cada rol;
del Hito 4, la severidad y validación de riesgos, la matriz, la subida, descarga y borrado de
archivos y enlaces; y del Hito 5, las métricas y alertas, el dashboard, el PDF, el cierre y
quién puede ver el seguimiento de cada proyecto.

## Variables de entorno opcionales

| Variable          | Para qué                                                        | Por defecto            |
|-------------------|-----------------------------------------------------------------|------------------------|
| `SECRET_KEY`      | Firma de la sesión y de los enlaces (**obligatoria en un servidor**) | `dev-insegura-cambiar` |
| `BASE_DATOS`      | Ruta del archivo SQLite                                         | `usuarios.db`          |
| `CARPETA_SUBIDAS` | Carpeta de los archivos adjuntos                                | `subidas/`             |
| `SEMBRAR_DEMO`    | Con `1`, carga los datos de prueba al arrancar                  | —                      |
| `DETRAS_DE_PROXY` | Con `1`, confía en las cabeceras del proxy (HTTPS en Render, Railway, PythonAnywhere) | — |
| `PORT`            | Puerto de `python pagina.py`                                    | `5000`                 |
| `DEPURAR`         | Con `0`, desactiva el modo depuración de `python pagina.py`     | `1`                    |

## Despliegue demostrativo

**En local, durante la clase.** `python pagina.py` escucha en todas las interfaces, así que
otros equipos de la misma red pueden entrar con `http://<IP-de-tu-equipo>:5000`. Para la
demostración desactiva la depuración, porque si no cualquiera en la red podría ver los
errores con detalle:

```bash
set DEPURAR=0          # en PowerShell: $env:DEPURAR="0"
python pagina.py
```

**Render** (gratis). El repositorio ya incluye `render.yaml`:
1. En Render, *New → Blueprint* y elige este repositorio de GitHub.
2. Render instala `requirements.txt`, arranca `gunicorn pagina:app`, genera una `SECRET_KEY`
   y carga los datos de prueba (`SEMBRAR_DEMO=1`).
3. En el plan gratuito el disco es efímero: la base de datos y los archivos subidos se
   reinician en cada despliegue o cuando el servicio se duerme por inactividad. Para una
   demostración basta, porque los datos de prueba se vuelven a cargar solos.

**Railway.** Crea un proyecto desde el repositorio; usará el `Procfile`. Añade las variables
`SECRET_KEY` (un valor largo y aleatorio), `SEMBRAR_DEMO=1` y `DETRAS_DE_PROXY=1`. Si
quieres que los datos se conserven, añade un *volume* (por ejemplo en `/datos`) y define
`BASE_DATOS=/datos/usuarios.db` y `CARPETA_SUBIDAS=/datos/subidas`.

**PythonAnywhere** (gratis, con disco persistente; la mejor opción para SQLite):
1. En una consola *Bash*:
   ```bash
   git clone https://github.com/<tu-usuario>/<tu-repositorio>.git proyecto
   cd proyecto
   mkvirtualenv --python=python3.13 proyecto
   pip install -r requirements.txt
   python base_datos.py
   ```
2. En *Web → Add a new web app → Manual configuration*, elige la misma versión de Python,
   pon `/home/<tu-usuario>/.virtualenvs/proyecto` como *virtualenv* y deja el archivo WSGI así:
   ```python
   import os, sys
   sys.path.insert(0, "/home/<tu-usuario>/proyecto")
   os.environ["SECRET_KEY"] = "pon-aqui-un-valor-largo-y-aleatorio"
   os.environ["DETRAS_DE_PROXY"] = "1"
   from pagina import app as application
   ```
3. Pulsa *Reload*. La aplicación queda en `https://<tu-usuario>.pythonanywhere.com`.

En cualquier servidor usa **un solo proceso** de gunicorn (es el valor por defecto): SQLite y
las migraciones al arrancar no están pensadas para varios procesos a la vez.
