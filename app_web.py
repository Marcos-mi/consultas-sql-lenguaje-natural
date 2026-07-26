"""
Interfaz web conversacional (Streamlit) para el asistente de consultas SQL.

Incluye:
- Traducción a SQL vía Gemini.
- Explicación sencilla del SQL + Sugerencias de preguntas.
- Visualización automática de datos con Plotly (Gráficos y Métricas).
- Exportación en CSV/Excel y gestión de historial con modal de confirmación.

Para correr esta app:
    streamlit run app_web.py
"""

import io
import json
import os
import sqlite3

import google.generativeai as genai
import pandas as pd
import plotly.express as px
import streamlit as st

from historial import (
    inicializar_tabla_historial,
    guardar_en_historial,
    obtener_historial,
    borrar_historial_completo,
    borrar_registros_especificos,
)

DB_PATH = "tickets.db"
MODEL = "gemini-flash-latest"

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

SYSTEM_PROMPT = f"""Sos un asistente de bases de datos que traduce preguntas en español a SQL para SQLite y ofrece contexto.

Esquema de la base de datos:
{ESQUEMA}

Reglas estrictas:
- Respondé ÚNICAMENTE con un objeto JSON válido (sin etiquetas ```json, sin markdown).
- El JSON debe tener exactamente esta estructura:
{{
  "sql": "Consulta SQL estricta (una sola sentencia SELECT)",
  "explicacion": "Explicación breve de 2 oraciones en español para alguien no técnico",
  "sugerencias": ["Pregunta de seguimiento 1", "Pregunta de seguimiento 2", "Pregunta de seguimiento 3"]
}}
- Si la pregunta hace referencia a algo anterior, usá el contexto de la conversación.
"""


@st.cache_resource
def cargar_modelo(api_key: str):
    genai.configure(api_key=api_key)
    return genai.GenerativeModel(MODEL)


def procesar_consulta_completa(model, pregunta: str, chat_history_text: str) -> dict:
    prompt = f"{SYSTEM_PROMPT}\n\nHistorial reciente:\n{chat_history_text}\n\nPregunta actual: {pregunta}"
    respuesta = model.generate_content(prompt)
    texto = respuesta.text.strip().replace("```json", "").replace("```", "").strip()
    
    try:
        return json.loads(texto)
    except Exception:
        return {
            "sql": texto,
            "explicacion": "Consulta generada automáticamente.",
            "sugerencias": []
        }


def validar_sql(sql: str) -> bool:
    return sql.strip().lower().startswith("select")


def ejecutar_sql(sql: str) -> pd.DataFrame:
    conn = sqlite3.connect(DB_PATH)
    df = pd.read_sql_query(sql, conn)
    conn.close()
    return df


def renderizar_grafico_o_metrica(df: pd.DataFrame):
    """Detecta la estructura del DataFrame y genera el gráfico o métrica conveniente."""
    if df.empty:
        return

    num_filas, num_cols = df.shape

    # 1. Caso Métrica (1 fila, 1 columna numérica)
    if num_filas == 1 and num_cols == 1 and pd.api.types.is_numeric_dtype(df.iloc[:, 0]):
        val = df.iloc[0, 0]
        col_name = df.columns[0]
        val_formatted = f"{val:,.2f}".rstrip("0").rstrip(".") if isinstance(val, float) else f"{val:,}"
        st.metric(label=col_name.upper(), value=val_formatted)
        return

    # 2. Caso Gráfico (2 columnas: 1 texto/categoría + 1 numérica)
    if num_cols == 2:
        col_x, col_y = df.columns[0], df.columns[1]

        # Si la segunda columna es numérica y la primera no
        if not pd.api.types.is_numeric_dtype(df[col_x]) and pd.api.types.is_numeric_dtype(df[col_y]):
            # Si parece fecha -> Gráfico de líneas
            if "fecha" in col_x.lower() or "dia" in col_x.lower() or "mes" in col_x.lower():
                fig = px.line(df, x=col_x, y=col_y, markers=True, title=f"Evolución de {col_y} por {col_x}")
            else:
                # Caso general -> Gráfico de barras
                fig = px.bar(
                    df, 
                    x=col_x, 
                    y=col_y, 
                    text_auto=True, 
                    title=f"{col_y} por {col_x}",
                    color=col_x,
                    color_discrete_sequence=px.colors.qualitative.Plotly
                )
                fig.update_layout(showlegend=False)
            
            st.plotly_chart(fig, use_container_width=True)


def convertir_multiples_a_excel(consultas_seleccionadas):
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        for idx, (pregunta, sql) in enumerate(consultas_seleccionadas, start=1):
            df = ejecutar_sql(sql)
            nombre_hoja = f"Q{idx}_{pregunta[:20]}".replace("?", "").replace("¿", "").strip()
            df.to_excel(writer, index=False, sheet_name=nombre_hoja[:30])
    return output.getvalue()


def convertir_multiples_a_csv(consultas_seleccionadas):
    lineas = []
    for idx, (pregunta, sql) in enumerate(consultas_seleccionadas, start=1):
        df = ejecutar_sql(sql)
        lineas.append(f"--- CONSULTA #{idx}: {pregunta} ---")
        lineas.append(f"SQL: {sql}")
        lineas.append(df.to_csv(index=False))
        lineas.append("\n" + "=" * 50 + "\n")
    return "\n".join(lineas).encode("utf-8")


@st.dialog("⚠️ Confirmar eliminación")
def modal_confirmar_borrado(ids_a_borrar: list = None):
    if ids_a_borrar:
        st.write(f"¿Estás seguro de que deseas eliminar las **{len(ids_a_borrar)}** consultas seleccionadas del historial?")
    else:
        st.write("¿Estás seguro de que deseas **eliminar TODO el historial** de consultas?")
    
    st.caption("Esta acción no se puede deshacer.")

    col_cancelar, col_confirmar = st.columns(2)
    with col_cancelar:
        if st.button("Cancelar", use_container_width=True):
            st.rerun()

    with col_confirmar:
        if st.button("Sí, borrar", type="primary", use_container_width=True):
            if ids_a_borrar:
                borrar_registros_especificos(ids_a_borrar)
            else:
                borrar_historial_completo()
            st.rerun()


def main():
    st.set_page_config(page_title="Asistente SQL Conversacional", page_icon="💬", layout="wide")
    
    # Forzar idioma español en la app
    st.markdown('<html lang="es">', unsafe_allow_html=True)

    st.title("💬 Asistente SQL Conversacional")
    st.caption("Consultá datos de tickets de soporte hablando en lenguaje natural")

    if not os.path.exists(DB_PATH):
        st.error(f"No se encontró {DB_PATH}. Corré primero: `python generar_db.py`")
        st.stop()

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        st.error("Falta la variable de entorno GEMINI_API_KEY.")
        st.stop()

    inicializar_tabla_historial()
    model = cargar_modelo(api_key)

    if "messages" not in st.session_state:
        st.session_state.messages = []

    pregunta_sugerida = None

    # Barra lateral
    # Barra lateral
    st.info("ℹ️ **Nota de rendimiento:** Esta demo utiliza el Tier Gratuito de la API de Gemini. Si realizás muchas consultas en muy pocos segundos, la API puede pedir una pausa de 30 segundos.")
    with st.sidebar:
        st.header("🚀 ¿Qué puede hacer esta app?")
        st.markdown("""
        - **Traducción SQL con IA:** Convierte preguntas en español a consultas SQLite.
        - **Modo Chat:** Recuerda el contexto de la conversación para repreguntar.
        - **Visualización Automática:** Genera gráficos de barras, líneas y tarjetas de métricas según los datos.
        - **Explicación del SQL:** Explica en español sencillo qué hace cada consulta.
        - **Sugerencias Inteligentes:** Propone preguntas de seguimiento para continuar analizando.
        - **Exportación Flexible:** Permite descargar selecciones en CSV o Excel (con pestañas).
        - **Gestión de Historial:** Permite borrar registros específicos o vaciar todo con confirmación.
        """)
        
        st.divider()

        st.header("💡 Ejemplos de preguntas")
        
        st.markdown("**📊 Métricas Generales & SLA**")
        st.markdown("""
        - ¿Cuántos tickets hay en total en la base?
        - Porcentaje de cumplimiento de SLA por país
        - ¿Cuántos tickets críticos incumplieron el SLA?
        """)

        st.markdown("**👥 Equipos & Categorías**")
        st.markdown("""
        - ¿Qué equipo tiene más tickets con SLA incumplido?
        - ¿Cuál es la categoría más frecuente en tickets críticos?
        - Cantidad de tickets asignados por equipo
        """)

        st.markdown("**🌎 Análisis por País y Tiempos**")
        st.markdown("""
        - Promedio de tiempo de resolución por país
        - ¿Qué país tiene el mayor tiempo de resolución en tickets de error_pago?
        - Evolución o cantidad de tickets en los últimos 30 días
        """)

        st.divider()
        if st.button("🔄 Limpiar pantalla de chat", use_container_width=True):
            st.session_state.messages = []
            st.rerun()

    # Renderizado del chat
    for idx_msg, msg in enumerate(st.session_state.messages):
        with st.chat_message(msg["role"]):
            if msg["role"] == "user":
                st.write(msg["content"])
            else:
                st.code(msg["sql"], language="sql")
                if "df" in msg and msg["df"] is not None:
                    # RENDERIZADO VISUAL (Métrica o Gráfico)
                    renderizar_grafico_o_metrica(msg["df"])
                    # TABLA DE DATOS
                    st.dataframe(msg["df"], use_container_width=True)

                if "explicacion" in msg and msg["explicacion"]:
                    with st.expander("💡 ¿Cómo funciona esta consulta?"):
                        st.write(msg["explicacion"])
                
                if idx_msg == len(st.session_state.messages) - 1 and "sugerencias" in msg and msg["sugerencias"]:
                    st.markdown("**🔍 Preguntas sugeridas a continuación:**")
                    cols = st.columns(len(msg["sugerencias"]))
                    for idx_sug, sug in enumerate(msg["sugerencias"]):
                        with cols[idx_sug]:
                            if st.button(sug, key=f"sug_{idx_msg}_{idx_sug}", use_container_width=True):
                                pregunta_sugerida = sug

    pregunta_input = st.chat_input("Escribí tu pregunta sobre los tickets...")
    pregunta = pregunta_sugerida or pregunta_input

    if pregunta:
        st.session_state.messages.append({"role": "user", "content": pregunta})
        if pregunta_sugerida:
            st.rerun()

    if st.session_state.messages and st.session_state.messages[-1]["role"] == "user":
        pregunta_actual = st.session_state.messages[-1]["content"]

        with st.chat_message("assistant"):
            with st.spinner("Procesando consulta..."):
                chat_history_text = "\n".join([
                    f"Usuario: {m['content']}" if m['role'] == 'user' else f"SQL: {m['sql']}"
                    for m in st.session_state.messages[-6:]
                ])

                try:
                    res_json = procesar_consulta_completa(model, pregunta_actual, chat_history_text)
                    sql = res_json.get("sql", "")
                    explicacion = res_json.get("explicacion", "")
                    sugerencias = res_json.get("sugerencias", [])
                except Exception as e:
                    error_str = str(e)
                    if "429" in error_str or "Quota exceeded" in error_str:
                        st.warning("⚠️ La API alcanzó un límite temporal de peticiones. Esperá unos 30 segundos e intentá de nuevo.")
                    else:
                        st.error(f"Error procesando con Gemini: {e}")
                    guardar_en_historial(pregunta_actual, "(no generado)", exitosa=False, error=error_str)
                    st.stop()

            st.code(sql, language="sql")

            if not validar_sql(sql):
                st.error("La consulta generada no es un SELECT válido. Se descarta por seguridad.")
                guardar_en_historial(pregunta_actual, sql, exitosa=False, error="SQL no era un SELECT válido")
                st.stop()

            df = None
            try:
                df = ejecutar_sql(sql)
                if df.empty:
                    st.info("La consulta no devolvió resultados.")
                else:
                    renderizar_grafico_o_metrica(df)
                    st.dataframe(df, use_container_width=True)
                guardar_en_historial(pregunta_actual, sql, exitosa=True)
            except Exception as e:
                st.error(f"Error ejecutando SQL: {e}")
                guardar_en_historial(pregunta_actual, sql, exitosa=False, error=str(e))

            if explicacion:
                with st.expander("💡 ¿Cómo funciona esta consulta?"):
                    st.write(explicacion)

            st.session_state.messages.append({
                "role": "assistant",
                "sql": sql,
                "df": df,
                "explicacion": explicacion,
                "sugerencias": sugerencias
            })
            st.rerun()

    # --- HISTORIAL GLOBAL ---
    st.divider()
    with st.expander("📜 Historial de consultas registradas en BD y exportación", expanded=False):
        historial = obtener_historial(limite=15)
        if not historial:
            st.write("Todavía no hay consultas registradas.")
        else:
            st.caption("Marcá las consultas para exportar o borrar individualmente:")
            consultas_a_exportar = []
            ids_seleccionados = []
            
            for id_reg, reg in enumerate(historial):
                fecha_hora, preg, sql_gen, exitosa, error = reg
                col_check, col_info = st.columns([0.06, 0.94])
                with col_check:
                    marcado = st.checkbox("", key=f"check_{id_reg}")
                    if marcado:
                        ids_seleccionados.append(preg)
                        if exitosa:
                            consultas_a_exportar.append((preg, sql_gen))
                            
                with col_info:
                    icono = "✅" if exitosa else "❌"
                    st.markdown(f"**{icono} {fecha_hora}** — {preg}")
                    st.code(sql_gen, language="sql")
                    if error:
                        st.caption(f"Error: {error}")

            st.markdown("---")
            if ids_seleccionados:
                st.markdown(f"**⚙️ Acciones para {len(ids_seleccionados)} elemento(s) seleccionado(s):**")
                col_csv, col_excel, col_borrar_sel = st.columns([1.5, 2, 2])
                
                with col_csv:
                    if consultas_a_exportar:
                        data_csv = convertir_multiples_a_csv(consultas_a_exportar)
                        st.download_button(
                            label="📄 Descargar CSV",
                            data=data_csv,
                            file_name="consultas_seleccionadas.csv",
                            mime="text/csv",
                            use_container_width=True
                        )
                    
                with col_excel:
                    if consultas_a_exportar:
                        data_excel = convertir_multiples_a_excel(consultas_a_exportar)
                        st.download_button(
                            label="📊 Descargar Excel",
                            data=data_excel,
                            file_name="consultas_seleccionadas.xlsx",
                            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                            use_container_width=True
                        )

                with col_borrar_sel:
                    if st.button("🗑️ Borrar seleccionados", type="secondary", use_container_width=True):
                        conn = sqlite3.connect(DB_PATH)
                        cursor = conn.cursor()
                        placeholders = ",".join("?" * len(ids_seleccionados))
                        cursor.execute(f"SELECT id FROM historial_consultas WHERE pregunta IN ({placeholders})", ids_seleccionados)
                        ids_db = [row[0] for row in cursor.fetchall()]
                        conn.close()
                        
                        modal_confirmar_borrado(ids_a_borrar=ids_db)

            else:
                _, col_borrar_todo = st.columns([2, 1.5])
                with col_borrar_todo:
                    if st.button("🗑️ Borrar todo el historial", type="secondary", use_container_width=True):
                        modal_confirmar_borrado(ids_a_borrar=None)


if __name__ == "__main__":
    main()