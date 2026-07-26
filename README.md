Asistente SQL Conversacional en Lenguaje Natural (Soporte Técnico)
Aplicación web conversacional e interactiva que permite consultar una base de datos de tickets de soporte técnico usando preguntas en español, sin escribir SQL manualmente. La IA (Gemini, de Google) traduce la pregunta a una consulta SQL válida en tiempo real, ejecuta la sentencia sobre SQLite, grafica los resultados automáticamente y explica la lógica utilizada.

💡 Motivación
Con 3 años de experiencia como Analista de Soporte L1/L2 en logística (Mercado Envíos / Mercado Libre), gran parte del trabajo diario consistía en diagnosticar incidencias mediante consultas SQL (JOINs, subconsultas, agrupaciones) sobre tickets clasificados por criticidad, categoría, país y SLA.

Este proyecto automatiza e interactiviza esa tarea: en vez de escribir la consulta a mano cada vez, se la describo en un chat en lenguaje natural. La IA no solo traduce y ejecuta la consulta en tiempo real, sino que actúa como un copiloto de datos sugiriendo análisis de seguimiento y visualizando métricas.

🚀 Capacidades y Funcionalidades Clave
💬 Modo Chat Conversacional con Memoria: Mantiene el contexto de la charla para permitir preguntas de seguimiento (ej: "¿Cuántos tickets hubo en Argentina?" y luego "¿Y cuántos incumplieron SLA?").

📊 Visualización Automática de Datos (Plotly): Detecta la estructura del resultado para renderizar gráficos de barras, gráficos de líneas para series temporales o tarjetas de métricas destacadas (st.metric).

💡 Explicación del SQL en Español Liso: Genera una breve explicación orientada a perfiles no técnicos sobre cómo funciona la consulta ejecutada.

🔍 Sugerencias Inteligentes de Preguntas: Propone automáticamente 3 preguntas de seguimiento relacionadas para continuar explorando los datos con un solo clic.

📥 Exportación Flexible a CSV y Excel: Permite seleccionar consultas específicas del historial para descargarlas en un único archivo CSV estructurado o en un Excel .xlsx formateado con pestañas independientes por consulta.

📜 Gestión Completa de Historial: Registra el historial en la base de datos con un flujo de borrado individual o masivo protegido mediante modal de confirmación.

🛠️ Cómo Funciona
Entrada de Usuario: El usuario hace una pregunta en español en la interfaz web de Streamlit.

Procesamiento Optimizado (Single-Prompt): En una sola llamada optimizada a la API de Gemini, el modelo recibe el esquema de la base + el contexto previo y devuelve en JSON el SQL estricto, la explicación técnica y las sugerencias posteriores.

Validación de Seguridad (Guardrails): Se verifica que la consulta generada sea un SELECT (descartando cualquier intento de modificación de datos como INSERT, UPDATE o DELETE).

Ejecución y Renderizado: Se ejecuta contra SQLite local y se procesa con Pandas/Plotly para mostrar gráficos, tablas interactivas y botones de exportación.

🗄️ Estructura de la Base de Datos Simulada
La tabla tickets incluye:

id (INTEGER): Identificador único.

fecha (TEXT): Fecha y hora del evento (YYYY-MM-DD HH:MM:SS).

criticidad (TEXT): bajo, medio, alto, critico.

categoria (TEXT): bloqueo_usuario, cancelacion_orden, error_pago, falla_sistema, consulta_general, logistica.

pais (TEXT): Argentina, Brasil, México, Chile, Colombia, Uruguay.

equipo_asignado (TEXT): Soporte L1, Soporte L2, Desarrollo, Infraestructura, Logística.

sla_cumplido (INTEGER): 1 (cumplido) o 0 (incumplido).

tiempo_resolucion_horas (REAL): Horas transcurridas hasta la resolución.

descripcion (TEXT): Detalle breve de la incidencia.

💻 Instalación y Uso
1. Clonar el repositorio e instalar dependencias
Bash
git clone <este-repo>
cd sql-nl-project
pip install -r requirements.txt
2. Configurar la API Key de Gemini
Generá una API key gratuita en Google AI Studio (sin tarjeta de crédito) y configurá la variable de entorno:

PowerShell:

PowerShell
$env:GEMINI_API_KEY="tu-api-key"
Linux / macOS:

Bash
export GEMINI_API_KEY="tu-api-key"
3. Generar la base de datos de prueba
Bash
python generar_db.py
4. Ejecutar la App Web
Bash
python -m streamlit run app_web.py
Accedé en tu navegador a http://localhost:8501.

🛡️ Seguridad
La aplicación solo permite ejecutar sentencias de lectura (SELECT). Cualquier consulta generada que intente modificar estructuradamente o alterar la base de datos es rechazada antes de tocar SQLite.

🛠️ Stack Tecnológico
- **Frontend / UI:** Streamlit
- **Motor de IA / LLM:** API de Groq Cloud (Llama 3.3 70B - `llama-3.3-70b-versatile`)
- **Visualización de Datos:** Plotly Express
- **Procesamiento de Datos:** Pandas / OpenPyXL (Excel)
- **Base de Datos:** SQLite 3
- **Lenguaje:** Python 3
