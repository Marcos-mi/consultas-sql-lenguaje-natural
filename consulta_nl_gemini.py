"""
Consultas SQL en lenguaje natural, usando la API de Gemini (Google) - versión gratuita.

Flujo:
1. El usuario escribe una pregunta en español sobre los tickets de soporte.
2. Se envía el esquema de la base + la pregunta a Gemini, pidiendo SOLO la consulta SQL.
3. Se ejecuta esa consulta contra la base SQLite local.
4. Se muestra el resultado en una tabla legible en consola.

Esta versión usa la capa gratuita de Google AI Studio (Gemini API), que no requiere
tarjeta de crédito para empezar a probar.
"""

import os
import sqlite3
import sys
import google.generativeai as genai
from historial import inicializar_tabla_historial, guardar_en_historial, obtener_historial

DB_PATH = "tickets.db"
MODEL = "gemini-flash-latest"  # alias que Google mantiene apuntando al Flash vigente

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
- Cuando la consulta calcule promedios, porcentajes o divisiones, envolvé el resultado con ROUND(..., 2) para que quede con máximo 2 decimales.
- Si la pregunta es ambigua, elegí la interpretación más razonable para un análisis de soporte técnico.
"""


def obtener_sql(model, pregunta: str) -> str:
    respuesta = model.generate_content(
        f"{SYSTEM_PROMPT}\n\nPregunta: {pregunta}"
    )
    sql = respuesta.text.strip()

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


def redondear_valores(filas):
    """Redondea números flotantes a 2 decimales para que se vean legibles."""
    filas_redondeadas = []
    for fila in filas:
        nueva_fila = tuple(
            round(valor, 2) if isinstance(valor, float) else valor
            for valor in fila
        )
        filas_redondeadas.append(nueva_fila)
    return filas_redondeadas


def imprimir_tabla(columnas, filas):
    if not filas:
        print("(sin resultados)")
        return

    filas = redondear_valores(filas)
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

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        print("Falta la variable de entorno GEMINI_API_KEY.")
        print("Configurala con: $env:GEMINI_API_KEY='tu-api-key'  (PowerShell)")
        sys.exit(1)

    genai.configure(api_key=api_key)
    inicializar_tabla_historial()

    if len(sys.argv) > 1 and sys.argv[1] == "--listar-modelos":
        print("Modelos disponibles para tu cuenta:\n")
        for m in genai.list_models():
            if "generateContent" in m.supported_generation_methods:
                print(f"  - {m.name}")
        sys.exit(0)

    if len(sys.argv) > 1 and sys.argv[1] == "--historial":
        print("Últimas consultas realizadas:\n")
        for fecha_hora, pregunta, sql_generado, exitosa, error in obtener_historial():
            estado = "OK" if exitosa else f"ERROR: {error}"
            print(f"[{fecha_hora}] ({estado})")
            print(f"  Pregunta: {pregunta}")
            print(f"  SQL: {sql_generado}\n")
        sys.exit(0)

    model = genai.GenerativeModel("gemini-3.5-flash-lite")
    print("=== Consultas SQL en lenguaje natural (tickets de soporte) - Gemini ===")
    print("Escribí una pregunta en español, o 'salir' para terminar.")
    print("Usá 'python consulta_nl_gemini.py --historial' para ver consultas previas.\n")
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

        sql = None
        try:
            sql = obtener_sql(model, pregunta)
            print(f"\nSQL generado:\n  {sql}\n")

            if not validar_sql(sql):
                print("La consulta generada no es un SELECT válido. Se descarta por seguridad.\n")
                guardar_en_historial(pregunta, sql, exitosa=False, error="SQL no era un SELECT válido")
                continue

            columnas, filas = ejecutar_sql(sql)
            imprimir_tabla(columnas, filas)
            print()
            guardar_en_historial(pregunta, sql, exitosa=True)
        except sqlite3.Error as e:
            print(f"Error ejecutando la consulta SQL: {e}\n")
            guardar_en_historial(pregunta, sql or "(no generado)", exitosa=False, error=str(e))
        except Exception as e:
            print(f"Error inesperado: {e}\n")
            guardar_en_historial(pregunta, sql or "(no generado)", exitosa=False, error=str(e))


if __name__ == "__main__":
    main()
