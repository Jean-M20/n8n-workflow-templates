# ⚙️ Plantillas de flujos n8n para instituciones educativas

Cuatro flujos de **n8n** listos para importar, que resuelven tareas comunes de captación, reportería, atención y monitoreo. Son plantillas genéricas: correos `@ejemplo.edu`, IDs de hoja de ejemplo y **sin credenciales**.

| # | Flujo | Disparador | Qué resuelve |
|---|---|---|---|
| 01 | [Captación de prospectos](workflows/01-captacion-prospectos.json) | Webhook (formulario web) | Normaliza y valida los datos, registra/actualiza el prospecto en Google Sheets sin duplicar por email, avisa al asesor y responde al formulario (200 o 422). |
| 02 | [Reporte diario de KPIs](workflows/02-reporte-diario-kpis.json) | Programado (L-V 7:00 a. m.) | Lee los prospectos, calcula nuevos de 24 h por programa y fuente y envía un correo HTML a dirección. |
| 03 | [Enrutamiento de consultas](workflows/03-enrutamiento-consultas.json) | Webhook (WhatsApp/chat) | Clasifica la intención del mensaje (cartera, académico, bienestar, admisiones) y lo envía al área responsable, con salida por defecto. |
| 04 | [Alerta global de errores](workflows/04-alerta-errores.json) | Error Trigger | Si cualquier flujo falla, avisa con el nombre del flujo, el nodo, el error y el enlace a la ejecución. |

## Arquitectura

```mermaid
flowchart LR
    F[Formulario web] -->|01| S[(Google Sheets<br/>prospectos)]
    S -->|02 · cada mañana| D[📧 Dirección]
    W[WhatsApp / chat] -->|03| R{Clasificar}
    R --> C[Cartera]
    R --> A[Académico]
    R --> B[Bienestar]
    R --> M[Admisiones]
    X[Cualquier flujo] -.falla.-> E[04 · Alerta a TI]
```

## Cómo importarlos

1. En n8n: **Workflows → Import from File** y elige el `.json`.
2. Asigna tus credenciales (Google Sheets y SMTP/Gmail) en los nodos que las piden.
3. Reemplaza `REEMPLAZAR_ID_HOJA` y los correos `@ejemplo.edu`.
4. En **Settings** de cada flujo, selecciona `04 · Alerta global de errores` como *Error Workflow*.

Prueba del flujo 01:

```bash
curl -X POST https://TU-N8N/webhook-test/inscripcion \
  -H "Content-Type: application/json" \
  -d '{"nombre":"Ana Pérez","email":"ana@correo.com","telefono":"300 123 4567","programa":"Técnico en Sistemas","utm_source":"instagram"}'
```

## Decisiones de diseño

- **Validar en la entrada**: los datos se normalizan (minúsculas, teléfono solo dígitos) antes de guardar; lo inválido se rechaza con `422` y un mensaje claro.
- **Sin duplicados**: el registro usa *append or update* con el email como llave.
- **Clasificación reemplazable**: el flujo 03 usa reglas por palabras clave, fáciles de auditar; el nodo puede cambiarse por un modelo de IA sin tocar el enrutamiento.
- **Fallar con ruido**: un flujo de errores central evita fallas silenciosas.
- **Reproducibles**: los JSON se generan y validan con [`scripts/build_workflows.py`](scripts/build_workflows.py) (sin nodos huérfanos ni conexiones rotas).

---

**English summary** — Four importable n8n workflows for education teams: lead capture from a web form (validation, de-duplication in Google Sheets, advisor alert), a daily KPI email report, keyword-based routing of incoming chat messages to the right department, and a global error-alert workflow. Generic placeholders, no credentials included.

**Autor:** [Jean Manotas](https://www.linkedin.com/in/jean-manotas) · Licencia MIT
