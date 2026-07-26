# Consultas SQL en Lenguaje Natural (soporte técnico)

Herramienta de línea de comandos que permite consultar una base de datos de tickets de soporte técnico usando preguntas en español, sin escribir SQL manualmente. La IA (Gemini, de Google) traduce la pregunta a una consulta SQL válida en tiempo real, la ejecuta contra la base de datos, y devuelve el resultado.

## Motivación

Con 3 años de experiencia como Analista de Soporte L2 (Mercado Libre), gran parte de mi trabajo diario consistía en diagnosticar incidencias mediante consultas SQL (JOINs, subconsultas) sobre tickets clasificados por criticidad, categoría y SLA. Este proyecto automatiza esa tarea: en vez de escribir la consulta a mano cada vez, se la describo en lenguaje natural y la IA se encarga de traducirla.

A diferencia de "usar un chatbot para que me ayude a escribir código una vez", acá el modelo de IA es parte del flujo de ejecución: cada consulta que se hace, en cada corrida del programa, pasa por la API de Gemini en tiempo real.

## Cómo funciona

1. El usuario escribe una pregunta en español (ej: *"¿cuántos tickets críticos hubo en los últimos 7 días?"*).
2. El script le envía a la API de Gemini el esquema de la base de datos + la pregunta, pidiéndole que devuelva únicamente la consulta SQL correspondiente.
3. Se valida que la consulta generada sea un `SELECT` (por seguridad, nunca se ejecutan modificaciones a la base).
4. Se ejecuta la consulta contra una base SQLite local y se muestra el resultado en una tabla.

## Estructura de la base de datos simulada

La tabla `tickets` incluye: fecha, criticidad (bajo/medio/alto/crítico), categoría, país, equipo asignado, si se cumplió el SLA, tiempo de resolución en horas, y descripción. Está generada de forma sintética pero refleja la estructura y lógica de un entorno real de soporte L2.

## Instalación

```bash
git clone <este-repo>
cd sql-nl-project
pip install -r requirements.txt
```

Necesitás una API key gratuita de Google Gemini (se genera en [Google AI Studio](https://aistudio.google.com/app/apikey), sin tarjeta de crédito):

```bash
export GEMINI_API_KEY="tu-api-key"
```

## Uso

Primero generá la base de datos de ejemplo:

```bash
python generar_db.py
```

Después corré el asistente de consultas:

```bash
python consulta_nl_gemini.py
```

Ejemplos de preguntas que podés hacer:

- `¿Cuántos tickets críticos hubo en los últimos 7 días?`
- `¿Qué equipo tiene más tickets con SLA incumplido?`
- `Promedio de tiempo de resolución por país`
- `¿Cuál es la categoría más frecuente en tickets críticos?`

## Seguridad

El script solo permite ejecutar sentencias `SELECT`. Cualquier consulta generada que intente modificar datos (`INSERT`, `UPDATE`, `DELETE`, `DROP`) es descartada automáticamente antes de tocar la base de datos.

## Casos probados y limitaciones observadas

Además del uso básico, probé el asistente con 10 preguntas de complejidad creciente (agregaciones, subconsultas, rankings, comparaciones entre grupos). 8 de 10 generaron SQL correcto en el primer intento, incluyendo consultas con subconsultas anidadas y `GROUP BY` sobre múltiples columnas.

Dos hallazgos relevantes sobre las limitaciones del enfoque:

- **El modelo infiere reglas de negocio que no están en el esquema.** Al preguntar por tickets que tardaron "más del doble del límite de SLA", el límite de SLA no es una columna de la base de datos (varía según la criticidad y está definido solo en el script generador). El modelo resolvió esto calculando el doble del tiempo máximo entre los tickets que sí cumplieron el SLA — una interpretación razonable, pero no necesariamente la que se buscaba. En un caso real, esto se resolvería agregando esa regla de negocio explícitamente al esquema o al prompt del sistema.
- **Los resultados con muchos decimales requieren redondeo explícito.** Sin instrucciones específicas, el modelo generaba divisiones y promedios con decimales extensos (ej. `24.337226277372263`). Se resolvió con dos capas: una instrucción en el prompt del sistema pidiendo `ROUND(..., 2)`, y una función de redondeo en Python como respaldo por si el modelo no la aplica.

Esto muestra un patrón general al integrar LLMs en flujos de datos: el modelo puede acertar la sintaxis SQL casi siempre, pero las reglas de negocio implícitas (límites, formatos, definiciones de negocio) necesitan hacerse explícitas para obtener resultados confiables.

## Posibles mejoras futuras

- Exportar resultados a CSV o Excel
- Agregar una interfaz web simple (Streamlit o Flask)
- Guardar historial de preguntas y consultas generadas
- Soporte para bases de datos reales (PostgreSQL, MySQL)

## Stack

- Python 3
- SQLite
- API de Google Gemini
