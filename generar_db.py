"""
Genera una base de datos SQLite simulada con tickets de soporte técnico.
Estructura inspirada en un entorno real de soporte L2 (criticidad, SLA, país, categoría).
"""

import sqlite3
import random
from datetime import datetime, timedelta

DB_PATH = "tickets.db"

CRITICIDADES = ["bajo", "medio", "alto", "critico"]
CATEGORIAS = ["bloqueo_usuario", "cancelacion_orden", "error_pago", "falla_sistema", "consulta_general", "logistica"]
PAISES = ["Argentina", "Brasil", "Mexico", "Chile", "Colombia", "Uruguay"]
EQUIPOS = ["Soporte L1", "Soporte L2", "Desarrollo", "Infraestructura", "Logistica"]


def crear_tablas(conn):
    conn.execute("DROP TABLE IF EXISTS tickets")
    conn.execute("""
        CREATE TABLE tickets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            fecha TEXT NOT NULL,
            criticidad TEXT NOT NULL,
            categoria TEXT NOT NULL,
            pais TEXT NOT NULL,
            equipo_asignado TEXT NOT NULL,
            sla_cumplido INTEGER NOT NULL,       -- 1 = cumplido, 0 = incumplido
            tiempo_resolucion_horas REAL NOT NULL,
            descripcion TEXT
        )
    """)


def generar_tickets(conn, cantidad=1200):
    hoy = datetime.now()
    descripciones = {
        "bloqueo_usuario": "Usuario reporta cuenta bloqueada tras intento de acceso",
        "cancelacion_orden": "Solicitud de cancelación de orden de alto volumen",
        "error_pago": "Fallo en la pasarela de pago durante checkout",
        "falla_sistema": "Caída parcial de servicio en interfaz interna",
        "consulta_general": "Consulta del cliente sobre estado de operación",
        "logistica": "Incidencia en centro logístico / warehouse",
    }

    filas = []
    for _ in range(cantidad):
        dias_atras = random.randint(0, 90)
        fecha = (hoy - timedelta(days=dias_atras, hours=random.randint(0, 23))).strftime("%Y-%m-%d %H:%M:%S")
        criticidad = random.choices(CRITICIDADES, weights=[40, 30, 20, 10])[0]
        categoria = random.choice(CATEGORIAS)
        pais = random.choice(PAISES)
        equipo = random.choice(EQUIPOS)

        # Los tickets críticos tienden a incumplir más el SLA si el tiempo de resolución es alto
        tiempo_resolucion = round(random.uniform(0.2, 48), 1)
        limite_sla = {"critico": 4, "alto": 8, "medio": 24, "bajo": 48}[criticidad]
        sla_cumplido = 1 if tiempo_resolucion <= limite_sla else 0

        filas.append((
            fecha, criticidad, categoria, pais, equipo,
            sla_cumplido, tiempo_resolucion, descripciones[categoria]
        ))

    conn.executemany("""
        INSERT INTO tickets (fecha, criticidad, categoria, pais, equipo_asignado,
                              sla_cumplido, tiempo_resolucion_horas, descripcion)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, filas)
    conn.commit()


def main():
    conn = sqlite3.connect(DB_PATH)
    crear_tablas(conn)
    generar_tickets(conn)
    total = conn.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]
    print(f"Base de datos generada: {DB_PATH}")
    print(f"Tickets insertados: {total}")
    conn.close()


if __name__ == "__main__":
    main()
