"""
Genera los flujos de n8n (JSON importables) de forma reproducible y valida su estructura.

    python scripts/build_workflows.py

Cada flujo se arma con funciones pequeñas para que sea fácil de leer y mantener.
Los nodos usan solo tipos núcleo de n8n; las credenciales NO se incluyen:
se asignan al importar (Gmail/SMTP, Google Sheets, Slack, etc.).
"""
from __future__ import annotations

import json
import uuid
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "workflows"


def node(name, type_, version, params, pos, **extra):
    return {
        "parameters": params,
        "id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{name}-{type_}")),
        "name": name,
        "type": type_,
        "typeVersion": version,
        "position": pos,
        **extra,
    }


def link(*pairs):
    """pairs: (origen, destino, salida_origen=0)."""
    conns: dict = {}
    for p in pairs:
        src, dst, out = (*p, 0) if len(p) == 2 else p
        main = conns.setdefault(src, {"main": []})["main"]
        while len(main) <= out:
            main.append([])
        main[out].append({"node": dst, "type": "main", "index": 0})
    return conns


def workflow(name, nodes, connections, tags):
    return {
        "name": name,
        "nodes": nodes,
        "connections": connections,
        "active": False,
        "settings": {"executionOrder": "v1", "timezone": "America/Bogota"},
        "tags": [{"name": t} for t in tags],
        "meta": {"templateCredsSetupCompleted": False},
    }


# --------------------------------------------------------------------------- 1
def flujo_captacion():
    """Formulario web -> validación -> Google Sheets (CRM ligero) -> correo al asesor + respuesta."""
    n = [
        node("Webhook: formulario de inscripción", "n8n-nodes-base.webhook", 2,
             {"httpMethod": "POST", "path": "inscripcion", "responseMode": "responseNode", "options": {}},
             [0, 300], webhookId=str(uuid.uuid5(uuid.NAMESPACE_URL, "inscripcion"))),
        node("Normalizar datos", "n8n-nodes-base.set", 3.4, {
            "mode": "manual",
            "assignments": {"assignments": [
                {"id": "a1", "name": "nombre", "value": "={{ ($json.body.nombre || '').trim() }}", "type": "string"},
                {"id": "a2", "name": "email", "value": "={{ ($json.body.email || '').trim().toLowerCase() }}", "type": "string"},
                {"id": "a3", "name": "telefono", "value": "={{ ($json.body.telefono || '').replace(/\\D/g, '') }}", "type": "string"},
                {"id": "a4", "name": "programa", "value": "={{ $json.body.programa || 'Sin especificar' }}", "type": "string"},
                {"id": "a5", "name": "fuente", "value": "={{ $json.body.utm_source || 'web' }}", "type": "string"},
                {"id": "a6", "name": "fecha", "value": "={{ $now.toISO() }}", "type": "string"},
            ]},
            "options": {}}, [220, 300]),
        node("¿Datos válidos?", "n8n-nodes-base.if", 2, {
            "conditions": {
                "options": {"caseSensitive": True, "typeValidation": "loose"},
                "conditions": [
                    {"id": "c1", "leftValue": "={{ $json.email }}", "rightValue": "^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$",
                     "operator": {"type": "string", "operation": "regex"}},
                    {"id": "c2", "leftValue": "={{ $json.nombre.length }}", "rightValue": 2,
                     "operator": {"type": "number", "operation": "gte"}},
                ],
                "combinator": "and"},
            "options": {}}, [440, 300]),
        node("Registrar prospecto (Sheets)", "n8n-nodes-base.googleSheets", 4.5, {
            "operation": "appendOrUpdate",
            "documentId": {"__rl": True, "mode": "id", "value": "REEMPLAZAR_ID_HOJA"},
            "sheetName": {"__rl": True, "mode": "name", "value": "prospectos"},
            "columns": {"mappingMode": "autoMapInputData", "matchingColumns": ["email"], "value": {}},
            "options": {}}, [680, 200]),
        node("Avisar al asesor", "n8n-nodes-base.emailSend", 2.1, {
            "fromEmail": "notificaciones@ejemplo.edu",
            "toEmail": "asesores@ejemplo.edu",
            "subject": "=Nuevo prospecto: {{ $('Normalizar datos').item.json.nombre }} ({{ $('Normalizar datos').item.json.programa }})",
            "emailFormat": "text",
            "text": "=Nombre: {{ $('Normalizar datos').item.json.nombre }}\nEmail: {{ $('Normalizar datos').item.json.email }}\nTeléfono: {{ $('Normalizar datos').item.json.telefono }}\nPrograma: {{ $('Normalizar datos').item.json.programa }}\nFuente: {{ $('Normalizar datos').item.json.fuente }}",
            "options": {}}, [900, 200]),
        node("Responder OK", "n8n-nodes-base.respondToWebhook", 1.1,
             {"respondWith": "json", "responseBody": "={{ { ok: true, mensaje: 'Recibimos tus datos. Un asesor te contactará pronto.' } }}", "options": {}},
             [1120, 200]),
        node("Responder error", "n8n-nodes-base.respondToWebhook", 1.1,
             {"respondWith": "json", "responseBody": "={{ { ok: false, mensaje: 'Revisa tu nombre y correo.' } }}",
              "options": {"responseCode": 422}}, [680, 420]),
    ]
    c = link(("Webhook: formulario de inscripción", "Normalizar datos"), ("Normalizar datos", "¿Datos válidos?"),
             ("¿Datos válidos?", "Registrar prospecto (Sheets)", 0), ("¿Datos válidos?", "Responder error", 1),
             ("Registrar prospecto (Sheets)", "Avisar al asesor"), ("Avisar al asesor", "Responder OK"))
    return workflow("01 · Captación de prospectos desde formulario web", n, c, ["captación", "crm"])


# --------------------------------------------------------------------------- 2
def flujo_reporte_diario():
    """Cada mañana: consulta datos -> calcula KPIs -> correo HTML a dirección."""
    n = [
        node("Cada día 7:00 a. m.", "n8n-nodes-base.scheduleTrigger", 1.2,
             {"rule": {"interval": [{"field": "cronExpression", "expression": "0 7 * * 1-5"}]}}, [0, 300]),
        node("Leer prospectos (Sheets)", "n8n-nodes-base.googleSheets", 4.5, {
            "documentId": {"__rl": True, "mode": "id", "value": "REEMPLAZAR_ID_HOJA"},
            "sheetName": {"__rl": True, "mode": "name", "value": "prospectos"}, "options": {}}, [220, 300]),
        node("Calcular KPIs", "n8n-nodes-base.code", 2, {"jsCode": """// KPIs de las últimas 24 horas y acumulado por programa
// Los textos vienen de un formulario público: se escapan antes de armar el HTML del correo.
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const ahora = new Date();
const desde = new Date(ahora.getTime() - 24 * 3600 * 1000);
const filas = $input.all().map(i => i.json);
const nuevos = filas.filter(f => new Date(f.fecha) >= desde);
const porPrograma = {};
for (const f of nuevos) porPrograma[f.programa] = (porPrograma[f.programa] || 0) + 1;
const porFuente = {};
for (const f of nuevos) porFuente[f.fuente] = (porFuente[f.fuente] || 0) + 1;
const filasHtml = Object.entries(porPrograma)
  .sort((a, b) => b[1] - a[1])
  .map(([p, n]) => `<tr><td>${esc(p)}</td><td style="text-align:right">${n}</td></tr>`).join('');
return [{ json: {
  total_acumulado: filas.length,
  nuevos_24h: nuevos.length,
  por_programa: porPrograma,
  por_fuente: porFuente,
  tabla_html: `<table border="1" cellpadding="6" style="border-collapse:collapse">
    <tr><th>Programa</th><th>Nuevos (24 h)</th></tr>${filasHtml || '<tr><td colspan=2>Sin registros</td></tr>'}</table>`
}}];"""}, [440, 300]),
        node("Enviar reporte a dirección", "n8n-nodes-base.emailSend", 2.1, {
            "fromEmail": "reportes@ejemplo.edu", "toEmail": "direccion@ejemplo.edu",
            "subject": "=Reporte diario de captación · {{ $now.toFormat('dd/LL/yyyy') }}",
            "emailFormat": "html",
            "html": "=<h2>Captación de las últimas 24 horas</h2><p><b>Nuevos prospectos:</b> {{ $json.nuevos_24h }} · <b>Acumulado:</b> {{ $json.total_acumulado }}</p>{{ $json.tabla_html }}<p style='color:#888'>Generado automáticamente con n8n.</p>",
            "options": {}}, [660, 300]),
    ]
    c = link(("Cada día 7:00 a. m.", "Leer prospectos (Sheets)"), ("Leer prospectos (Sheets)", "Calcular KPIs"),
             ("Calcular KPIs", "Enviar reporte a dirección"))
    return workflow("02 · Reporte diario de KPIs por correo", n, c, ["reportes", "kpi"])


# --------------------------------------------------------------------------- 3
def flujo_enrutamiento():
    """Mensaje entrante (WhatsApp/chat vía webhook) -> clasifica intención -> área responsable."""
    n = [
        node("Webhook: mensaje entrante", "n8n-nodes-base.webhook", 2,
             {"httpMethod": "POST", "path": "mensaje-entrante", "responseMode": "onReceived", "options": {}},
             [0, 300], webhookId=str(uuid.uuid5(uuid.NAMESPACE_URL, "mensaje-entrante"))),
        node("Clasificar intención", "n8n-nodes-base.code", 2, {"jsCode": """// Clasificación por palabras clave (reemplazable por un modelo de IA)
const reglas = [
  { area: 'cartera',     palabras: ['pago', 'pagar', 'saldo', 'factura', 'devolución', 'cuota'] },
  { area: 'academico',   palabras: ['nota', 'módulo', 'modulo', 'horario', 'clase', 'docente'] },
  { area: 'bienestar',   palabras: ['reintegro', 'retiro', 'aplazar', 'apoyo', 'psicolog'] },
  { area: 'admisiones',  palabras: ['inscrip', 'matrícula', 'matricula', 'programa', 'precio', 'costo'] },
];
return $input.all().map(item => {
  const texto = (item.json.body?.mensaje || '').toLowerCase();
  const hit = reglas.find(r => r.palabras.some(p => texto.includes(p)));
  return { json: { ...item.json.body, area: hit ? hit.area : 'general', texto } };
});"""}, [220, 300]),
        node("Enrutar por área", "n8n-nodes-base.switch", 3, {
            "rules": {"values": [
                {"conditions": {"options": {"caseSensitive": True, "typeValidation": "strict"}, "combinator": "and",
                                "conditions": [{"leftValue": "={{ $json.area }}", "rightValue": a,
                                                "operator": {"type": "string", "operation": "equals"}}]},
                 "renameOutput": True, "outputKey": a}
                for a in ["cartera", "academico", "bienestar", "admisiones"]]},
            "options": {"fallbackOutput": "extra"}}, [440, 300]),
    ]
    destinos = {"cartera": "cartera@ejemplo.edu", "academico": "coordinacion@ejemplo.edu",
                "bienestar": "bienestar@ejemplo.edu", "admisiones": "admisiones@ejemplo.edu", "general": "atencion@ejemplo.edu"}
    pairs = [("Webhook: mensaje entrante", "Clasificar intención"), ("Clasificar intención", "Enrutar por área")]
    for i, (area, correo) in enumerate(destinos.items()):
        nombre = f"Notificar · {area}"
        n.append(node(nombre, "n8n-nodes-base.emailSend", 2.1, {
            "fromEmail": "bot@ejemplo.edu", "toEmail": correo,
            "subject": f"=[{area}] Nueva consulta de {{{{ $json.nombre || $json.telefono }}}}",
            "emailFormat": "text", "text": "=Mensaje: {{ $json.mensaje }}\nContacto: {{ $json.telefono }}",
            "options": {}}, [700, 80 + i * 110]))
        pairs.append(("Enrutar por área", nombre, i))
    return workflow("03 · Enrutamiento de consultas por área", n, link(*pairs), ["atención", "whatsapp"])


# --------------------------------------------------------------------------- 4
def flujo_alerta_errores():
    """Flujo de error global: cualquier flujo que falle avisa con contexto."""
    n = [
        node("Cuando falle un flujo", "n8n-nodes-base.errorTrigger", 1, {}, [0, 300]),
        node("Armar mensaje", "n8n-nodes-base.set", 3.4, {
            "mode": "manual",
            "assignments": {"assignments": [
                {"id": "e1", "name": "titulo", "value": "=⚠️ Falló el flujo «{{ $json.workflow.name }}»", "type": "string"},
                {"id": "e2", "name": "detalle", "value": "=Nodo: {{ $json.execution.lastNodeExecuted }}\nError: {{ $json.execution.error.message }}\nEjecución: {{ $json.execution.url }}", "type": "string"},
            ]}, "options": {}}, [220, 300]),
        node("Enviar alerta", "n8n-nodes-base.emailSend", 2.1, {
            "fromEmail": "alertas@ejemplo.edu", "toEmail": "transformacion.digital@ejemplo.edu",
            "subject": "={{ $json.titulo }}", "emailFormat": "text", "text": "={{ $json.detalle }}", "options": {}}, [440, 300]),
    ]
    c = link(("Cuando falle un flujo", "Armar mensaje"), ("Armar mensaje", "Enviar alerta"))
    return workflow("04 · Alerta global de errores", n, c, ["monitoreo"])


# --------------------------------------------------------------------------- 5
def flujo_seguimiento():
    """Cada mañana: prospectos sin contactar hace más de 48 h -> lista priorizada a asesores."""
    n = [
        node("Cada día 9:00 a. m.", "n8n-nodes-base.scheduleTrigger", 1.2,
             {"rule": {"interval": [{"field": "cronExpression", "expression": "0 9 * * 1-5"}]}}, [0, 300]),
        node("Leer prospectos (Sheets)", "n8n-nodes-base.googleSheets", 4.5, {
            "documentId": {"__rl": True, "mode": "id", "value": "REEMPLAZAR_ID_HOJA"},
            "sheetName": {"__rl": True, "mode": "name", "value": "prospectos"}, "options": {}}, [220, 300]),
        node("Filtrar sin contactar", "n8n-nodes-base.code", 2, {"jsCode": """// Prospectos sin gestión: más de 48 h y menos de 30 días desde el registro.
// La columna «estado» la llena el asesor (p. ej. «contactado», «matriculado», «descartado»);
// vacía o «nuevo» significa pendiente. Si no hay pendientes no se devuelve nada y no sale correo.
const HORAS_MIN = 48;
const DIAS_MAX = 30;
const ahora = Date.now();
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const vistos = new Set();
const pendientes = [];
for (const { json: f } of $input.all()) {
  const email = String(f.email || '').trim().toLowerCase();
  if (!email || vistos.has(email)) continue;   // la primera fila de cada email manda
  vistos.add(email);
  const registro = new Date(f.fecha).getTime();
  if (Number.isNaN(registro)) continue;        // fecha ilegible: no se adivina
  const horas = (ahora - registro) / 3600000;
  const estado = String(f.estado || '').trim().toLowerCase();
  if (estado && estado !== 'nuevo') continue;
  if (horas < HORAS_MIN || horas > DIAS_MAX * 24) continue;
  pendientes.push({
    nombre: String(f.nombre || ''), email, telefono: String(f.telefono || ''),
    programa: f.programa || 'Sin especificar', dias: Math.floor(horas / 24),
  });
}
if (!pendientes.length) return [];
pendientes.sort((a, b) => b.dias - a.dias);
const filas = pendientes.map(p =>
  `<tr><td>${esc(p.nombre)}</td><td>${esc(p.programa)}</td><td>${esc(p.telefono)}</td><td>${esc(p.email)}</td><td style="text-align:right">${p.dias}</td></tr>`).join('');
return [{ json: {
  total: pendientes.length,
  pendientes,
  tabla_html: `<table border="1" cellpadding="6" style="border-collapse:collapse">
    <tr><th>Nombre</th><th>Programa</th><th>Teléfono</th><th>Email</th><th>Días sin contacto</th></tr>${filas}</table>`
}}];"""}, [440, 300]),
        node("Enviar lista a asesores", "n8n-nodes-base.emailSend", 2.1, {
            "fromEmail": "notificaciones@ejemplo.edu", "toEmail": "asesores@ejemplo.edu",
            "subject": "={{ $json.total }} prospecto(s) sin contactar hace más de 48 h",
            "emailFormat": "html",
            "html": "=<h2>Prospectos pendientes de contacto</h2><p>Ordenados por antigüedad. Al gestionarlos, escribe el resultado en la columna <b>estado</b> de la hoja.</p>{{ $json.tabla_html }}<p style='color:#888'>Generado automáticamente con n8n.</p>",
            "options": {}}, [660, 300]),
    ]
    c = link(("Cada día 9:00 a. m.", "Leer prospectos (Sheets)"), ("Leer prospectos (Sheets)", "Filtrar sin contactar"),
             ("Filtrar sin contactar", "Enviar lista a asesores"))
    return workflow("05 · Seguimiento de prospectos sin contactar", n, c, ["captación", "seguimiento"])


def validar(wf: dict) -> None:
    nombres = {n["name"] for n in wf["nodes"]}
    assert len(nombres) == len(wf["nodes"]), "nombres de nodo duplicados"
    for src, data in wf["connections"].items():
        assert src in nombres, f"origen inexistente: {src}"
        for salida in data["main"]:
            for d in salida:
                assert d["node"] in nombres, f"destino inexistente: {d['node']}"
    conectados = set(wf["connections"]) | {d["node"] for v in wf["connections"].values() for s in v["main"] for d in s}
    huerfanos = nombres - conectados
    assert not huerfanos, f"nodos sin conectar: {huerfanos}"


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    flujos = [flujo_captacion, flujo_reporte_diario, flujo_enrutamiento, flujo_alerta_errores, flujo_seguimiento]
    slugs = ["captacion-prospectos", "reporte-diario-kpis", "enrutamiento-consultas", "alerta-errores",
             "seguimiento-prospectos"]
    for i, (f, slug) in enumerate(zip(flujos, slugs), 1):
        wf = f()
        validar(wf)
        ruta = OUT / f"{i:02d}-{slug}.json"
        ruta.write_text(json.dumps(wf, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"OK  {ruta.name}  ({len(wf['nodes'])} nodos)")
