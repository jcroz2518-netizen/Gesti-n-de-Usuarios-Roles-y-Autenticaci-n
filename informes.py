"""Métricas del dashboard de seguimiento y generación del informe ejecutivo en PDF."""
from datetime import date

from fpdf import FPDF
from fpdf.fonts import FontFace

import base_datos
from base_datos import ESTADOS_FASE, ESTADOS_PROYECTO, ESTADOS_TAREA, NIVELES_RIESGO, nivel_riesgo

ETIQUETAS_NIVEL = {clave: etiqueta for _, clave, etiqueta in NIVELES_RIESGO}

# Si el avance de tareas va este número de puntos por detrás del tiempo consumido, se avisa.
MARGEN_RETRASO = 20


def porcentaje(parte, total):
    return round(100 * parte / total) if total else 0


def metricas_proyecto(proyecto, hoy=None):
    """Indicadores del proyecto: avance de tareas, horas, presupuesto, cronograma y riesgos."""
    hoy = hoy or date.today()
    tareas = base_datos.listar_tareas(proyecto=proyecto["id"])
    riesgos = base_datos.listar_riesgos(proyecto["id"])

    # --- Avance de tareas
    por_estado = {estado: sum(1 for t in tareas if t["estado"] == estado) for estado in ESTADOS_TAREA}
    total, concluidas = len(tareas), por_estado["concluida"]
    estimadas = sum(t["horas_estimadas"] for t in tareas)
    reales = sum(t["horas_reales"] for t in tareas)
    estimadas_concluidas = sum(t["horas_estimadas"] for t in tareas if t["estado"] == "concluida")
    # Lo que falta: horas estimadas aún no consumidas de las tareas sin concluir.
    pendientes = sum(max(t["horas_estimadas"] - t["horas_reales"], 0) for t in tareas if t["estado"] != "concluida")

    # --- Balance presupuestal (costo = horas x tarifa por hora del proyecto)
    tarifa, presupuesto = proyecto["tarifa_hora"], proyecto["presupuesto"]
    costo_planificado = estimadas * tarifa
    costo_ejecutado = reales * tarifa
    costo_previsto = (reales + pendientes) * tarifa  # estimación al cierre

    # --- Cronograma
    inicio, fin = date.fromisoformat(proyecto["fecha_inicio"]), date.fromisoformat(proyecto["fecha_fin"])
    duracion = (fin - inicio).days + 1
    transcurridos = min(max((hoy - inicio).days + 1, 0), duracion)

    # --- Riesgos que siguen activos (abiertos o en tratamiento)
    activos = [r for r in riesgos if r["estado"] != "cerrado"]
    por_nivel = {clave: 0 for _, clave, _ in NIVELES_RIESGO}
    for riesgo in activos:
        por_nivel[nivel_riesgo(riesgo["severidad"])] += 1

    m = {
        "tareas": {
            "total": total, "concluidas": concluidas, "por_estado": por_estado,
            "avance": porcentaje(concluidas, total),
            "avance_horas": porcentaje(estimadas_concluidas, estimadas),
        },
        "horas": {
            "estimadas": estimadas, "reales": reales, "pendientes": pendientes,
            "consumo": porcentaje(reales, estimadas), "desviacion": reales - estimadas,
        },
        "presupuesto": {
            "base": presupuesto, "tarifa": tarifa, "planificado": costo_planificado,
            "ejecutado": costo_ejecutado, "saldo": presupuesto - costo_ejecutado,
            "previsto": costo_previsto, "balance_previsto": presupuesto - costo_previsto,
            "consumo": porcentaje(costo_ejecutado, presupuesto),
        },
        "cronograma": {
            "duracion": duracion, "transcurridos": transcurridos, "restantes": duracion - transcurridos,
            "consumo": porcentaje(transcurridos, duracion), "vencido": hoy > fin,
        },
        "riesgos": {
            "total": len(riesgos), "activos": len(activos), "por_nivel": por_nivel,
            "principales": activos[:5],
        },
    }
    m["alertas"] = alertas(proyecto, m)
    return m


def alertas(proyecto, m):
    """Lista de (color Bootstrap, mensaje) con lo que requiere atención."""
    lista = []
    finalizado = proyecto["estado"] == "finalizado"
    p = m["presupuesto"]
    if not p["tarifa"]:
        lista.append(("info", "Define la tarifa por hora del proyecto para calcular el balance presupuestal."))
    elif p["previsto"] > p["base"]:
        lista.append(("danger", f"El costo previsto al cierre ($ {p['previsto']:,.2f}) supera el presupuesto "
                                f"en $ {p['previsto'] - p['base']:,.2f}."))
    if m["horas"]["reales"] > m["horas"]["estimadas"]:
        lista.append(("warning", "Las horas reales ya superan a las estimadas."))
    if not finalizado:
        if m["cronograma"]["vencido"]:
            lista.append(("danger", "La fecha de fin estimada ya pasó y el proyecto no se ha cerrado."))
        elif m["cronograma"]["consumo"] - m["tareas"]["avance"] >= MARGEN_RETRASO:
            lista.append(("warning", f"El avance de tareas ({m['tareas']['avance']} %) va por detrás del tiempo "
                                     f"transcurrido ({m['cronograma']['consumo']} %)."))
    criticos = m["riesgos"]["por_nivel"]["critico"]
    if criticos:
        lista.append(("danger", f"Hay {criticos} riesgo(s) crítico(s) sin cerrar."))
    return lista


# ---------------------------------------------------------------------------
# Informe ejecutivo en PDF
# Las fuentes estándar del PDF solo admiten latin-1: los caracteres que no
# caben se sustituyen por su equivalente más cercano.
# ---------------------------------------------------------------------------
SUSTITUCIONES = {"—": "-", "–": "-", "“": '"', "”": '"', "‘": "'", "’": "'", "…": "...", "•": "-", "€": "EUR"}

GRIS, AZUL, VERDE, ROJO = (108, 117, 125), (13, 110, 253), (25, 135, 84), (220, 53, 69)
BORDE, FONDO_ENCABEZADO, FONDO_ALTERNO = (206, 212, 218), (233, 236, 239), (248, 249, 250)


def texto(valor):
    valor = "" if valor is None else str(valor)
    for original, sustituto in SUSTITUCIONES.items():
        valor = valor.replace(original, sustituto)
    return valor.encode("latin-1", "replace").decode("latin-1")


def moneda(valor):
    return f"$ {valor:,.2f}"


def horas(valor):
    return f"{valor:,.2f}".rstrip("0").rstrip(".") + " h"


class InformePDF(FPDF):
    def __init__(self, proyecto):
        super().__init__(format="A4")
        self.proyecto = proyecto
        self.set_margins(15, 15, 15)
        self.set_auto_page_break(True, margin=18)
        self.set_title(texto(f"Informe ejecutivo - {proyecto['nombre']}"))

    def header(self):
        self.set_font("Helvetica", "", 8)
        self.set_text_color(*GRIS)
        self.cell(0, 5, texto(f"Informe ejecutivo · {self.proyecto['nombre']}"), align="R")
        self.ln(8)

    def footer(self):
        self.set_y(-12)
        self.set_font("Helvetica", "", 8)
        self.set_text_color(*GRIS)
        self.cell(0, 5, texto(f"Generado el {date.today().isoformat()} · Página {self.page_no()} de {{nb}}"), align="C")

    def seccion(self, titulo):
        if self.get_y() > self.h - 50:
            self.add_page()
        self.ln(4)
        self.set_font("Helvetica", "B", 12)
        self.set_text_color(*AZUL)
        self.cell(0, 7, texto(titulo), new_x="LMARGIN", new_y="NEXT")
        self.set_draw_color(*AZUL)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.ln(2)
        self.set_text_color(0)

    def parrafo(self, valor, estilo=""):
        self.set_font("Helvetica", estilo, 10)
        self.multi_cell(0, 5, texto(valor or "-"), new_x="LMARGIN", new_y="NEXT")

    def barra(self, etiqueta, valor, detalle, color=AZUL):
        """Fila con etiqueta, barra de progreso y detalle."""
        x, y = self.l_margin, self.get_y()
        self.set_font("Helvetica", "", 10)
        self.cell(55, 6, texto(etiqueta))
        ancho = 70
        self.set_fill_color(233, 236, 239)
        self.rect(x + 55, y + 1.5, ancho, 3.5, style="F")
        self.set_fill_color(*color)
        self.rect(x + 55, y + 1.5, ancho * min(valor, 100) / 100, 3.5, style="F")
        self.set_x(x + 55 + ancho + 3)
        self.set_font("Helvetica", "B", 10)
        self.cell(12, 6, f"{valor} %")
        self.set_font("Helvetica", "", 9)
        self.cell(0, 6, texto(detalle), new_x="LMARGIN", new_y="NEXT")

    def tabla(self, encabezados, filas, anchos, alineacion=None):
        self.set_font("Helvetica", "", 9)
        self.set_draw_color(*BORDE)
        self.set_fill_color(*FONDO_ALTERNO)
        self.set_text_color(0)
        with self.table(col_widths=anchos, text_align=alineacion or "LEFT", line_height=5,
                        headings_style=FontFace(emphasis="BOLD", fill_color=FONDO_ENCABEZADO),
                        cell_fill_color=FONDO_ALTERNO, cell_fill_mode="ROWS") as tabla:
            fila = tabla.row()
            for encabezado in encabezados:
                fila.cell(texto(encabezado))
            for valores in filas:
                fila = tabla.row()
                for valor in valores:
                    fila.cell(texto(valor))


def generar_pdf(proyecto, m, miembros, fases, documentos):
    """Devuelve los bytes del informe ejecutivo del proyecto."""
    pdf = InformePDF(proyecto)
    pdf.add_page()

    # --- Portada
    pdf.set_font("Helvetica", "B", 18)
    pdf.multi_cell(0, 9, texto(proyecto["nombre"]), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    pdf.set_text_color(*GRIS)
    pdf.cell(0, 6, texto(
        f"Estado: {ESTADOS_PROYECTO[proyecto['estado']]} · Del {proyecto['fecha_inicio']} al {proyecto['fecha_fin']}"
        f" · Presupuesto base: {moneda(proyecto['presupuesto'])}"
    ), new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(0)

    pdf.seccion("Resumen general")
    pdf.parrafo("Descripción", "B")
    pdf.parrafo(proyecto["descripcion"])
    pdf.ln(1)
    pdf.parrafo("Objetivos", "B")
    pdf.parrafo(proyecto["objetivos"])

    # --- Indicadores
    t, h, p, c = m["tareas"], m["horas"], m["presupuesto"], m["cronograma"]
    pdf.seccion("Indicadores clave")
    pdf.barra("Avance de tareas", t["avance"], f"{t['concluidas']} de {t['total']} tareas concluidas", VERDE)
    pdf.barra("Horas consumidas", h["consumo"], f"{horas(h['reales'])} de {horas(h['estimadas'])} estimadas",
              ROJO if h["reales"] > h["estimadas"] else AZUL)
    pdf.barra("Presupuesto ejecutado", p["consumo"], f"{moneda(p['ejecutado'])} de {moneda(p['base'])}",
              ROJO if p["ejecutado"] > p["base"] else AZUL)
    pdf.barra("Tiempo transcurrido", c["consumo"], f"{c['transcurridos']} de {c['duracion']} días", GRIS)

    pdf.seccion("Balance presupuestal")
    pdf.tabla(
        ["Concepto", "Importe"],
        [
            ["Presupuesto base", moneda(p["base"])],
            ["Tarifa por hora", moneda(p["tarifa"])],
            [f"Costo planificado ({horas(h['estimadas'])} estimadas)", moneda(p["planificado"])],
            [f"Costo ejecutado ({horas(h['reales'])} reales)", moneda(p["ejecutado"])],
            ["Saldo disponible", moneda(p["saldo"])],
            [f"Costo previsto al cierre (+{horas(h['pendientes'])} pendientes)", moneda(p["previsto"])],
            ["Balance previsto al cierre", moneda(p["balance_previsto"])],
        ],
        (120, 60), ("LEFT", "RIGHT"),
    )

    if m["alertas"]:
        pdf.seccion("Alertas")
        for _, mensaje in m["alertas"]:
            pdf.parrafo(f"- {mensaje}")

    # --- Fases
    pdf.seccion("Fases (EDT)")
    if fases:
        pdf.tabla(
            ["#", "Fase", "Fechas", "Estado", "Tareas", "Horas reales / est."],
            [[f["orden"], f["nombre"], f"{f['fecha_inicio']} a {f['fecha_fin']}", ESTADOS_FASE[f["estado"]],
              f["num_tareas"], f"{horas(f['horas_reales'])} / {horas(f['horas_estimadas'])}"] for f in fases],
            (8, 52, 44, 24, 16, 36), ("CENTER", "LEFT", "LEFT", "LEFT", "CENTER", "RIGHT"),
        )
    else:
        pdf.parrafo("El proyecto no tiene fases.")

    pdf.seccion("Tareas por estado")
    pdf.tabla([ESTADOS_TAREA[e] for e in ESTADOS_TAREA], [[t["por_estado"][e] for e in ESTADOS_TAREA]],
              (45, 45, 45, 45), "CENTER")

    # --- Equipo
    pdf.seccion("Equipo del proyecto")
    if miembros:
        pdf.tabla(["Miembro", "Rol en el proyecto"], [[mi["nombre"], mi["rol_proyecto"]] for mi in miembros], (100, 80))
    else:
        pdf.parrafo("No hay miembros asignados.")

    # --- Riesgos
    r = m["riesgos"]
    pdf.seccion("Riesgos principales")
    resumen = ", ".join(f"{etiqueta}: {r['por_nivel'][clave]}" for _, clave, etiqueta in NIVELES_RIESGO)
    pdf.parrafo(f"{r['activos']} riesgo(s) activo(s) de {r['total']} registrados. Por nivel: {resumen}.")
    if r["principales"]:
        pdf.ln(1)
        pdf.tabla(
            ["Riesgo", "P", "I", "Severidad", "Estrategia / mitigación"],
            [[ri["titulo"], ri["probabilidad"], ri["impacto"],
              f"{ri['severidad']} ({ETIQUETAS_NIVEL[nivel_riesgo(ri['severidad'])]})",
              f"{base_datos.ESTRATEGIAS_RIESGO[ri['estrategia']]}: {ri['plan_mitigacion'] or '-'}"]
             for ri in r["principales"]],
            (52, 8, 8, 26, 86), ("LEFT", "CENTER", "CENTER", "CENTER", "LEFT"),
        )

    # --- Documentación
    pdf.seccion("Documentación")
    if documentos:
        pdf.tabla(
            ["Documento", "Tipo", "Fecha"],
            [[d["titulo"], base_datos.TIPOS_DOCUMENTO[d["tipo"]], d["fecha"] or "-"] for d in documentos],
            (110, 45, 25),
        )
    else:
        pdf.parrafo("No hay documentos registrados.")

    # --- Cierre
    if proyecto["estado"] == "finalizado":
        pdf.seccion("Cierre del proyecto")
        pdf.parrafo(f"Fecha de cierre: {proyecto['fecha_cierre'] or '-'}", "B")
        pdf.parrafo(proyecto["notas_cierre"] or "Sin notas de cierre.")

    return bytes(pdf.output())
