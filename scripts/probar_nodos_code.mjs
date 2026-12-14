// Ejecuta el JavaScript de los nodos Code de cada flujo con datos ficticios y compara el resultado.
//
//     node scripts/probar_nodos_code.mjs
//
// Simula solo lo que esos nodos usan de n8n ($input.all()). No necesita n8n, credenciales ni red.
// Además compila TODOS los nodos Code de workflows/*.json para detectar errores de sintaxis.
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const DIR = join(dirname(fileURLToPath(import.meta.url)), '..', 'workflows');
const flujos = Object.fromEntries(
  readdirSync(DIR).filter(f => f.endsWith('.json'))
    .map(f => [f.slice(0, 2), JSON.parse(readFileSync(join(DIR, f), 'utf8'))]));

function codigo(num, nodo) {
  const n = flujos[num].nodes.find(x => x.name === nodo);
  assert.ok(n, `no existe el nodo «${nodo}» en el flujo ${num}`);
  return n.parameters.jsCode;
}

function ejecutar(jsCode, filas) {
  const $input = { all: () => filas.map(json => ({ json })) };
  return new Function('$input', jsCode)($input);
}

const haceHoras = h => new Date(Date.now() - h * 3600 * 1000).toISOString();
let pruebas = 0;
function prueba(nombre, fn) {
  fn();
  pruebas++;
  console.log(`OK  ${nombre}`);
}

// ------------------------------------------------------------------ sintaxis de todos los nodos Code
for (const [num, wf] of Object.entries(flujos)) {
  for (const n of wf.nodes.filter(x => x.type === 'n8n-nodes-base.code')) {
    prueba(`compila: ${num} · ${n.name}`, () => { new Function('$input', n.parameters.jsCode); });
  }
}

// ------------------------------------------------------------------ 02 · Calcular KPIs
const kpis = codigo('02', 'Calcular KPIs');
prueba('02 cuenta solo las últimas 24 h, por programa y fuente', () => {
  const [{ json: r }] = ejecutar(kpis, [
    { fecha: haceHoras(2), programa: 'Técnico en Sistemas', fuente: 'instagram' },
    { fecha: haceHoras(5), programa: 'Técnico en Sistemas', fuente: 'web' },
    { fecha: haceHoras(10), programa: 'Auxiliar Contable', fuente: 'web' },
    { fecha: haceHoras(30), programa: 'Auxiliar Contable', fuente: 'web' },
  ]);
  assert.equal(r.total_acumulado, 4);
  assert.equal(r.nuevos_24h, 3);
  assert.deepEqual(r.por_programa, { 'Técnico en Sistemas': 2, 'Auxiliar Contable': 1 });
  assert.deepEqual(r.por_fuente, { instagram: 1, web: 2 });
});
prueba('02 sin registros recientes muestra «Sin registros»', () => {
  const [{ json: r }] = ejecutar(kpis, [{ fecha: haceHoras(50), programa: 'X', fuente: 'web' }]);
  assert.equal(r.nuevos_24h, 0);
  assert.match(r.tabla_html, /Sin registros/);
});
prueba('02 escapa el HTML que llega desde el formulario', () => {
  const [{ json: r }] = ejecutar(kpis, [{ fecha: haceHoras(1), programa: '<img src=x onerror=alert(1)>', fuente: 'web' }]);
  assert.ok(!r.tabla_html.includes('<img'), 'el HTML del formulario no debe llegar crudo al correo');
  assert.match(r.tabla_html, /&lt;img/);
});

// ------------------------------------------------------------------ 03 · Clasificar intención
const clasificar = codigo('03', 'Clasificar intención');
const area = mensaje => ejecutar(clasificar, [{ body: mensaje === undefined ? {} : { mensaje } }])[0].json.area;
prueba('03 clasifica cada área y usa «general» por defecto', () => {
  assert.equal(area('Quiero pagar mi cuota de diciembre'), 'cartera');
  assert.equal(area('¿Cuál es el horario de clase del sábado?'), 'academico');
  assert.equal(area('Necesito aplazar el semestre'), 'bienestar');
  assert.equal(area('Precio del programa de inglés'), 'admisiones');
  assert.equal(area('Hola, buenas tardes'), 'general');
});
prueba('03 ignora mayúsculas y tolera mensajes vacíos', () => {
  assert.equal(area('PAGO PENDIENTE'), 'cartera');
  assert.equal(area(''), 'general');
  assert.equal(area(undefined), 'general');
});

// ------------------------------------------------------------------ 05 · Filtrar sin contactar
const seguimiento = codigo('05', 'Filtrar sin contactar');
prueba('05 lista solo pendientes entre 48 h y 30 días, del más antiguo al más reciente', () => {
  const [{ json: r }] = ejecutar(seguimiento, [
    { nombre: 'Ana Prueba', email: 'ana@correo.com', programa: 'Técnico en Sistemas', fecha: haceHoras(72) },
    { nombre: 'Luis Prueba', email: 'luis@correo.com', programa: 'Auxiliar Contable', fecha: haceHoras(24 * 6), estado: 'nuevo' },
    { nombre: 'Reciente', email: 'reciente@correo.com', fecha: haceHoras(10) },
    { nombre: 'Gestionado', email: 'gestionado@correo.com', fecha: haceHoras(100), estado: 'Contactado' },
    { nombre: 'Muy antiguo', email: 'antiguo@correo.com', fecha: haceHoras(24 * 45) },
  ]);
  assert.equal(r.total, 2);
  assert.deepEqual(r.pendientes.map(p => p.email), ['luis@correo.com', 'ana@correo.com']);
  assert.deepEqual(r.pendientes.map(p => p.dias), [6, 3]);
});
prueba('05 no devuelve nada (y no envía correo) si no hay pendientes', () => {
  assert.deepEqual(ejecutar(seguimiento, [{ email: 'x@correo.com', fecha: haceHoras(5) }]), []);
  assert.deepEqual(ejecutar(seguimiento, []), []);
});
prueba('05 descarta filas sin email o con fecha ilegible', () => {
  assert.deepEqual(ejecutar(seguimiento, [
    { nombre: 'Sin email', fecha: haceHoras(80) },
    { nombre: 'Fecha mala', email: 'mala@correo.com', fecha: 'ayer' },
  ]), []);
});
prueba('05 no repite un email duplicado (manda la primera fila)', () => {
  const [{ json: r }] = ejecutar(seguimiento, [
    { nombre: 'Ana', email: 'Ana@Correo.com ', fecha: haceHoras(80) },
    { nombre: 'Ana otra vez', email: 'ana@correo.com', fecha: haceHoras(90) },
  ]);
  assert.equal(r.total, 1);
  assert.equal(r.pendientes[0].nombre, 'Ana');
});
prueba('05 escapa el HTML de los datos del prospecto', () => {
  const [{ json: r }] = ejecutar(seguimiento, [{ nombre: '<script>x</script>', email: 'a@correo.com', fecha: haceHoras(60) }]);
  assert.ok(!r.tabla_html.includes('<script>'));
});

console.log(`\n${pruebas} pruebas OK`);
