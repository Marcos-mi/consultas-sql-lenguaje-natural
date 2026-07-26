"""
Módulo compartido para guardar y consultar el historial de preguntas
realizadas al asistente de consultas SQL en lenguaje natural.

Se guarda en la misma base SQLite (tickets.db), en una tabla separada
llamada 'historial_consultas', para no depender de un archivo extra.
"""

import sqlite3
from datetime import datetime

DB_PATH = "tickets.db"


def inicializar_tabla_historial():
    """Crea la tabla de historial si todavía no existe (no borra datos previos)."""
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS historial_consultas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            fecha_hora TEXT NOT NULL,
            pregunta TEXT NOT NULL,
            sql_generado TEXT NOT NULL,
            exitosa INTEGER NOT NULL,   -- 1 = se ejecutó bien, 0 = hubo error
            error TEXT                  -- detalle del error, si lo hubo
        )
    """)
    conn.commit()
    conn.close()


def guardar_en_historial(pregunta: str, sql_generado: str, exitosa: bool, error: str = None):
    """Guarda una consulta realizada en el historial."""
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        INSERT INTO historial_consultas (fecha_hora, pregunta, sql_generado, exitosa, error)
        VALUES (?, ?, ?, ?, ?)
    """, (
        datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        pregunta,
        sql_generado,
        1 if exitosa else 0,
        error,
    ))
    conn.commit()
    conn.close()


def obtener_historial(limite: int = 20):
    """Devuelve las últimas consultas realizadas, más recientes primero."""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.execute("""
        SELECT fecha_hora, pregunta, sql_generado, exitosa, error
        FROM historial_consultas
        ORDER BY id DESC
        LIMIT ?
    """, (limite,))
    filas = cursor.fetchall()
    conn.close()
    return filas


def borrar_historial_completo():
    """Elimina absolutamente todos los registros del historial."""
    conn = sqlite3.connect(DB_PATH)
    conn.execute("DELETE FROM historial_consultas")
    conn.commit()
    conn.close()


def borrar_registros_especificos(ids: list):
    """Elimina únicamente los registros con los IDs pasados en la lista."""
    if not ids:
        return
    conn = sqlite3.connect(DB_PATH)
    placeholders = ",".join("?" * len(ids))
    conn.execute(f"DELETE FROM historial_consultas WHERE id IN ({placeholders})", ids)
    conn.commit()
    conn.close()