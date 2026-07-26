"""
Consultas SQL en lenguaje natural, usando la API de Claude (Anthropic).

Flujo:
1. El usuario escribe una pregunta en español sobre los tickets de soporte.
2. Se envía el esquema de la base + la pregunta a Claude, pidiendo SOLO la consulta SQL.
3. Se ejecuta esa consulta contra la base SQLite local.
4. Se muestra el resultado en una tabla legible en consola.

Este es un ejemplo de "IA integrada en el flujo" (no solo IA para escribir el script una vez),
ya que el modelo se llama en cada ejecución para traducir la pregunta.
"""

import os
import sqlite3
import sys
from anthropic import Anthropic

DB_PATH = "tickets.db"
MODEL = "claude-sonnet-4-6"

ESQUEMA = """
Tabla: tickets
Columnas:
  - id INTEGER (identificador único)
  - fecha TEXT (formato 'YYYY-MM-DD HH:MM:SS')
  - criticidad TEXT ('bajo', 'medio', 'alto', 'critico')
  - categoria TEXT ('bloqueo_usuario', 'cancelacion_orden', 'error_pago',
                     'falla_sistema', 'consulta_general', 'logistica')
  - pais TEXT ('Argentina', 'Brasil', 'Mexico', 'Chile', 'Colombia', 'Uruguay')
  - equipo_asignado TEXT ('Soporte L1', 'Soporte L2', 'Desarrollo', 'Infraestructura', 'Logistica')
  - sla_cumplido INTEGER (1 = cumplido, 0 = incumplido)
  - tiempo_resolucion_horas REAL
  - descripcion TEXT
"""

SYSTEM_PROMPT = f"""Sos un asistente que traduce preguntas en español a consultas SQL válidas para SQLite.

Esquema de la base de datos:
{ESQUEMA}

Reglas estrictas:
- Respondé ÚNICAMENTE con la consulta SQL, sin explicaciones, sin markdown, sin comillas triples.
- La consulta debe ser una sola sentencia SELECT (nunca INSERT, UPDATE, DELETE ni DROP).
- Usá solamente las columnas y valores listados en el esquema.
- Si la pregunta es ambigua, elegí la interpretación más razonable para un análisis de soporte técnico.
"""


def obtener_sql(client: Anthropic, pregunta: str) -> str:
    respuesta = client.messages.create(
        model=MODEL,
        max_tokens=300,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": pregunta}],
    )
    sql = respuesta.content[0].text.strip()

    # Limpieza por si el modelo agrega marcadores de código igual
    sql = sql.replace("```sql", "").replace("```", "").strip()
    return sql


def validar_sql(sql: str) -> bool:
    """Chequeo de seguridad básico: solo permitimos SELECT."""
    return sql.strip().lower().startswith("select")


def ejecutar_sql(sql: str):
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute(sql)
    columnas = [desc[0] for desc in cursor.description]
    filas = cursor.fetchall()
    conn.close()
    return columnas, filas


def imprimir_tabla(columnas, filas):
    if not filas:
        print("(sin resultados)")
        return

    anchos = [max(len(str(c)), max((len(str(f[i])) for f in filas), default=0)) for i, c in enumerate(columnas)]
    linea = " | ".join(c.ljust(anchos[i]) for i, c in enumerate(columnas))
    print(linea)
    print("-" * len(linea))
    for fila in filas:
        print(" | ".join(str(v).ljust(anchos[i]) for i, v in enumerate(fila)))


def main():
    if not os.path.exists(DB_PATH):
        print(f"No se encontró {DB_PATH}. Corré primero: python generar_db.py")
        sys.exit(1)

    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        print("Falta la variable de entorno ANTHROPIC_API_KEY.")
        print("Configurala con: export ANTHROPIC_API_KEY='tu-api-key'")
        sys.exit(1)

    client = Anthropic(api_key=api_key)

    print("=== Consultas SQL en lenguaje natural (tickets de soporte) ===")
    print("Escribí una pregunta en español, o 'salir' para terminar.\n")
    print("Ejemplos:")
    print("  - ¿Cuántos tickets críticos hubo en los últimos 7 días?")
    print("  - ¿Qué equipo tiene más tickets con SLA incumplido?")
    print("  - Promedio de tiempo de resolución por país\n")

    while True:
        pregunta = input("Pregunta > ").strip()
        if pregunta.lower() in ("salir", "exit", "quit"):
            break
        if not pregunta:
            continue

        try:
            sql = obtener_sql(client, pregunta)
            print(f"\nSQL generado:\n  {sql}\n")

            if not validar_sql(sql):
                print("La consulta generada no es un SELECT válido. Se descarta por seguridad.\n")
                continue

            columnas, filas = ejecutar_sql(sql)
            imprimir_tabla(columnas, filas)
            print()
        except sqlite3.Error as e:
            print(f"Error ejecutando la consulta SQL: {e}\n")
        except Exception as e:
            print(f"Error inesperado: {e}\n")


if __name__ == "__main__":
    main()
