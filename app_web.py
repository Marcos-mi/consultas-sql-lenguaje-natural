"""
Interfaz web conversacional (Streamlit) para el asistente de consultas SQL.

Incluye:
- Traducción a SQL vía Groq (Llama 3.3 70B).
- Soporte para datos por defecto (tickets.db) o carga de datos propios (CSV / SQLite).
- Explorador interactivo de la Base de Datos Activa (Vista previa de tablas y esquema).
- Detección automática de esquema de datos subidos por el usuario.
- Explicación sencilla del SQL + Sugerencias de preguntas.
- Visualización automática de datos con Plotly (Gráficos y Métricas).
- Exportación en CSV/Excel y gestión de historial con modal de confirmación.

Para correr esta app:
    python -m streamlit run app_web.py
"""

import io
import json
import os
import sqlite3
import tempfile

from groq import Groq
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

DB_PATH_DEFAULT = "tickets.db"
MODEL = "llama-3.3-70b-versatile"

ESQUEMA_DEFAULT = """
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


@st.cache_resource
def cargar_cliente_groq(api_key: str):
    return Groq(api_key=api_key)


def obtener_prompt_sistema(esquema: str) -> str:
    return f"""Sos un asistente de bases de datos que traduce preguntas en español a SQL para SQLite y ofrece contexto.

Esquema de la base de datos a consultar:
{esquema}

Reglas strictly necesarias:
- Respondé ÚNICAMENTE con un objeto JSON válido.
- El JSON debe tener exactamente esta estructura:
{{
  "sql": "Consulta SQL estricta (una sola sentencia SELECT)",
  "explicacion": "Explicación breve de 2 oraciones en español para alguien no técnico",
  "sugerencias": ["Pregunta de seguimiento 1", "Pregunta de seguimiento 2", "Pregunta de seguimiento 3"]
}}
- Si la pregunta hace referencia a algo anterior, usá el contexto de la conversación.
"""


def procesar_consulta_completa(client: Groq, pregunta: str, chat_history_text: str, system_prompt: str) -> dict:
    prompt_usuario = f"Historial reciente:\n{chat_history_text}\n\nPregunta actual: {pregunta}"
    
    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt_usuario}
        ],
        response_format={"type": "json_object"}
    )
    
    texto = response.choices[0].message.content.strip()
    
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


def ejecutar_sql(sql: str, conn: sqlite3.Connection) -> pd.DataFrame:
    df = pd.read_sql_query(sql, conn)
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

        if not pd.api.types.is_numeric_dtype(df[col_x]) and pd.api.types.is_numeric_dtype(df[col_y]):
            if "fecha" in col_x.lower() or "dia" in col_x.lower() or "mes" in col_x.lower():
                fig = px.line(df, x=col_x, y=col_y, markers=True, title=f"Evolución de {col_y} por {col_x}")
            else:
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
            return

    # Caso general: Tabla
    st.dataframe(df, use_container_width=True)


def convertir_multiples_a_excel(consultas_seleccionadas, conn):
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        for idx, (pregunta, sql) in enumerate(consultas_seleccionadas, start=1):
            df = ejecutar_sql(sql, conn)
            nombre_hoja = f"Q{idx}_{pregunta[:20]}".replace("?", "").replace("¿", "").strip()
            df.to_excel(writer, index=False, sheet_name=nombre_hoja[:30])
    return output.getvalue()


def convertir_multiples_a_csv(consultas_seleccionadas, conn):
    lineas = []
    for idx, (pregunta, sql) in enumerate(consultas_seleccionadas, start=1):
        df = ejecutar_sql(sql, conn)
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


def procesar_archivo_subido(uploaded_file):
    """Carga un CSV o SQLite subido a una conexión de BD y genera su esquema dinámico."""
    nombre_archivo = uploaded_file.name.lower()
    
    if nombre_archivo.endswith(".csv"):
        df = pd.read_csv(uploaded_file)
        df.columns = [col.strip().replace(" ", "_").replace("-", "_").lower() for col in df.columns]
        
        conn = sqlite3.connect(":memory:", check_same_thread=False)
        nombre_tabla = "datos_personalizados"
        df.to_sql(nombre_tabla, conn, index=False, if_exists="replace")
        
        columnas_info = []
        for col, dtype in zip(df.columns, df.dtypes):
            tipo_sql = "REAL" if "float" in str(dtype) else "INTEGER" if "int" in str(dtype) else "TEXT"
            columnas_info.append(f"  - {col} {tipo_sql}")
            
        esquema = f"Tabla: {nombre_tabla}\nColumnas:\n" + "\n".join(columnas_info)
        return conn, esquema, nombre_tabla, df

    elif nombre_archivo.endswith((".db", ".sqlite", ".sqlite3")):
        temp_dir = tempfile.gettempdir()
        temp_path = os.path.join(temp_dir, uploaded_file.name)
        with open(temp_path, "wb") as f:
            f.write(uploaded_file.getbuffer())
            
        conn = sqlite3.connect(temp_path, check_same_thread=False)
        cursor = conn.cursor()
        
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
        tablas = [row[0] for row in cursor.fetchall() if not row[0].startswith("sqlite_")]
        
        esquemas_tablas = []
        for t in tablas:
            cursor.execute(f"PRAGMA table_info({t});")
            cols = [f"  - {col[1]} {col[2]}" for col in cursor.fetchall()]
            esquemas_tablas.append(f"Tabla: {t}\nColumnas:\n" + "\n".join(cols))
            
        esquema = "\n\n".join(esquemas_tablas)
        return conn, esquema, ", ".join(tablas), None

    return None, None, None, None


def renderizar_explorador_bd(conn: sqlite3.Connection, origen_nombre: str, es_personalizado: bool):
    """Muestra un panel interactivo con la base de datos activa, tablas y filas."""
    with st.expander(f"🗄️ **Explorar Base de Datos Activa:** `{origen_nombre}`", expanded=False):
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
        tablas = [row[0] for row in cursor.fetchall() if not row[0].startswith("sqlite_") and row[0] != "historial_consultas"]
        
        if not tablas:
            st.info("No se encontraron tablas visibles en la base de datos.")
            return

        col_info_bd, col_tabla_sel = st.columns([1, 2])
        
        with col_info_bd:
            st.markdown(f"**📌 Estado:** `Conectada`")
            st.markdown(f"**📁 Tipo:** {'Archivo subido' if es_personalizado else 'Demo predeterminada (SQLite)'}")
            tabla_seleccionada = st.selectbox("Seleccioná una tabla para previsualizar:", tablas)
            
        with col_tabla_sel:
            if tabla_seleccionada:
                df_tabla = pd.read_sql_query(f"SELECT * FROM {tabla_seleccionada}", conn)
                m_filas, m_cols = df_tabla.shape
                
                c1, c2 = st.columns(2)
                c1.metric("Total de filas", f"{m_filas:,}")
                c2.metric("Total de columnas", m_cols)

        st.markdown("---")
        if tabla_seleccionada:
            st.markdown(f"**📄 Primeras filas de la tabla `{tabla_seleccionada}`:**")
            st.dataframe(df_tabla.head(50), use_container_width=True)


def main():
    st.set_page_config(
        page_title="Asistente SQL Conversacional Universal", 
        page_icon="💬", 
        layout="wide",
        initial_sidebar_state="expanded"
    )
    st.markdown("""
        <style>
            /* Le dice al navegador que no traduzca la app */
            html, body, [data-testid="stAppViewContainer"] {
                translate: no !important;
            }
        </style>
        <script>
            // Forzar los atributos 'lang' y 'notranslate' en la raíz real de la página
            window.parent.document.documentElement.lang = 'es';
            window.parent.document.documentElement.classList.add('notranslate');
            window.parent.document.documentElement.setAttribute('ng-non-bindable', '');
        </script>
    """, unsafe_allow_html=True)

    # Cabecera principal
    st.title("💬 Asistente SQL Conversacional Universal")
    st.caption("Consultá datos en lenguaje natural desde la demo de tickets o subiendo tu propio archivo")

    inicializar_tabla_historial()

    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        st.error("Falta la variable de entorno GROQ_API_KEY.")
        st.stop()

    client = cargar_cliente_groq(api_key)

    # BARRA LATERAL: BOTÓN PERSISTENTE + CARGA DE ARCHIVOS PERSONALIZADOS Y GUÍAS
    with st.sidebar:
        # Botón de limpiar chat siempre visible arriba de todo
        if st.button("🧹 Limpiar pantalla de chat", use_container_width=True, type="primary"):
            st.session_state.messages = []
            st.rerun()

        st.divider()

        st.header("📂 Fuente de Datos")
        fuente_opcion = st.radio(
            "Seleccioná el origen de los datos:",
            ["Demo Predeterminada (Tickets)", "Cargar archivo propio (CSV / SQLite)"]
        )
        
        conn_actual = None
        esquema_actual = None
        origen_nombre = "tickets.db"
        es_personalizado = False

        if fuente_opcion == "Cargar archivo propio (CSV / SQLite)":
            archivo_subido = st.file_uploader("Subí tu archivo CSV o base SQLite:", type=["csv", "db", "sqlite", "sqlite3"])
            if archivo_subido is not None:
                conn_actual, esquema_actual, origen_nombre, _ = procesar_archivo_subido(archivo_subido)
                st.success(f"✅ Cargado exitosamente: `{archivo_subido.name}`")
                es_personalizado = True
            else:
                st.info("👆 Subí un archivo para comenzar a hacerle preguntas.")
                st.stop()
        else:
            if not os.path.exists(DB_PATH_DEFAULT):
                st.error(f"No se encontró {DB_PATH_DEFAULT}. Corré primero: `python generar_db.py`")
                st.stop()
            conn_actual = sqlite3.connect(DB_PATH_DEFAULT, check_same_thread=False)
            esquema_actual = ESQUEMA_DEFAULT

        st.divider()

        # EJEMPLOS DE PREGUNTAS
        if not es_personalizado:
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
        else:
            st.header("💡 Qué podés preguntar sobre tu archivo")
            st.markdown("""
            - **Totales y Promedios:** *"¿Cuál es el promedio de [columna_numerica]?"*
            - **Agrupaciones:** *"Mostrame un resumen de [columna_A] por [columna_B]"*
            - **Filtros Específicos:** *"Buscá los registros donde [columna] sea mayor a X"*
            - **Rankings:** *"Mostrame el top 5 de..."*
            """)

        st.divider()
        st.header("🚀 Funcionalidades de la App")
        st.markdown("""
        - **Carga Universal:** Soporta CSVs y SQLite dinámicos.
        - **Explorador Integrado:** Vista previa de la base activa en la pantalla principal.
        - **IA Llama 3.3 70B:** Inferencia ultra rápida vía Groq.
        - **Visualizaciones:** Gráficos y métricas automáticas con Plotly.
        - **Historial y Exportación:** Selección múltiple para CSV/Excel.
        """)

    system_prompt = obtener_prompt_sistema(esquema_actual)

    if "messages" not in st.session_state:
        st.session_state.messages = []

    # EXPLORADOR DE BASE DE DATOS EN LA PANTALLA PRINCIPAL
    renderizar_explorador_bd(conn_actual, origen_nombre, es_personalizado)

    st.markdown("---")

    # RENDERIZADO DEL CHAT
    pregunta_sugerida = None

    # 1. Dibujar el historial de mensajes
    if not st.session_state.messages and not es_personalizado:
        st.markdown("##### 🚀 Probá la demo con un clic:")
        col1, col2, col3 = st.columns(3)
        
        pregunta_frecuente = None
        
        with col1:
            if st.button("📊 ¿Cuántos tickets hay en total?", use_container_width=True):
                pregunta_frecuente = "¿Cuántos tickets hay en total en la base?"
        with col2:
            if st.button("🌎 Cumplimiento de SLA por país", use_container_width=True):
                pregunta_frecuente = "Mostrame el porcentaje de cumplimiento de SLA por país"
        with col3:
            if st.button("🚨 Tickets críticos incumplidos", use_container_width=True):
                pregunta_frecuente = "¿Cuántos tickets críticos incumplieron el SLA?"

        if pregunta_frecuente:
            st.session_state.messages.append({"role": "user", "content": pregunta_frecuente})
            st.rerun()
    for idx_msg, msg in enumerate(st.session_state.messages):
        with st.chat_message(msg["role"]):
            if msg["role"] == "user":
                st.write(msg["content"])
            else:
                st.code(msg["sql"], language="sql")
                if "df" in msg and msg["df"] is not None and not msg["df"].empty:
                    renderizar_grafico_o_metrica(msg["df"])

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

    # 2. Input de consulta abajo de todo
    pregunta_input = st.chat_input("Escribí tu pregunta sobre los datos...")
    pregunta = pregunta_sugerida or pregunta_input

    if pregunta:
        st.session_state.messages.append({"role": "user", "content": pregunta})
        st.rerun()

    # 3. Procesar mensaje recién ingresado
    if st.session_state.messages and st.session_state.messages[-1]["role"] == "user":
        pregunta_actual = st.session_state.messages[-1]["content"]

        with st.chat_message("assistant"):
            with st.spinner("Procesando consulta..."):
                chat_history_text = "\n".join([
                    f"Usuario: {m['content']}" if m['role'] == 'user' else f"SQL: {m['sql']}"
                    for m in st.session_state.messages[-6:]
                ])

                try:
                    res_json = procesar_consulta_completa(client, pregunta_actual, chat_history_text, system_prompt)
                    sql = res_json.get("sql", "")
                    explicacion = res_json.get("explicacion", "")
                    sugerencias = res_json.get("sugerencias", [])
                except Exception as e:
                    error_str = str(e)
                    st.error(f"Error procesando con Groq: {e}")
                    guardar_en_historial(pregunta_actual, "(no generado)", exitosa=False, error=error_str)
                    st.stop()

            st.code(sql, language="sql")

            if not validar_sql(sql):
                st.error("La consulta generada no es un SELECT válido. Se descarta por seguridad.")
                guardar_en_historial(pregunta_actual, sql, exitosa=False, error="SQL no era un SELECT válido")
                st.stop()

            df = None
            try:
                df = ejecutar_sql(sql, conn_actual)
                if df.empty:
                    st.info("La consulta no devolvió resultados.")
                else:
                    renderizar_grafico_o_metrica(df)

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
            
            # --- BOTONES DE SELECCIÓN MASIVA ---
            col_sel_todo, col_desel_todo, _ = st.columns([1.5, 1.5, 4])
            with col_sel_todo:
                if st.button("☑️ Seleccionar todo", use_container_width=True):
                    for id_reg in range(len(historial)):
                        st.session_state[f"check_{id_reg}"] = True
                    st.rerun()

            with col_desel_todo:
                if st.button("◻️ Deseleccionar todo", use_container_width=True):
                    for id_reg in range(len(historial)):
                        st.session_state[f"check_{id_reg}"] = False
                    st.rerun()

            st.markdown("---")

            consultas_a_exportar = []
            ids_seleccionados = []
            
            for id_reg, reg in enumerate(historial):
                fecha_hora, preg, sql_gen, exitosa, error = reg
                col_check, col_info = st.columns([0.06, 0.94])
                
                if f"check_{id_reg}" not in st.session_state:
                    st.session_state[f"check_{id_reg}"] = False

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
                        data_csv = convertir_multiples_a_csv(consultas_a_exportar, conn_actual)
                        st.download_button(
                            label="📄 Descargar CSV",
                            data=data_csv,
                            file_name="consultas_seleccionadas.csv",
                            mime="text/csv",
                            use_container_width=True
                        )
                    
                with col_excel:
                    if consultas_a_exportar:
                        data_excel = convertir_multiples_a_excel(consultas_a_exportar, conn_actual)
                        st.download_button(
                            label="📊 Descargar Excel",
                            data=data_excel,
                            file_name="consultas_seleccionadas.xlsx",
                            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                            use_container_width=True
                        )

                with col_borrar_sel:
                    if st.button("🗑️ Borrar seleccionados", type="secondary", use_container_width=True):
                        conn = sqlite3.connect(DB_PATH_DEFAULT)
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