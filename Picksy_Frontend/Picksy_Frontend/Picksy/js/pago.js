// CAMBIO (pagos): ventana de membresía y pagos. Se llega desde el menú "Membresía" o desde el botón "Membresía" de un carrito.
//
// Picksy no vende los productos: lo único que se cobra es el uso de la página (membresía mensual, semestral o anual).
// Flujo: 1. plan  2. método de pago  3. "Continuar al pago" -> el backend crea el pago y envía el correo
//        4. "Confirmar y pagar" -> la membresía queda activa (y llega el comprobante por correo).
//
// MODO SIMULACIÓN: el pago es simulado y se usan tarjetas de PRUEBA. El número completo y el CVV se validan solo en el navegador
// (formato, Luhn, vencimiento) y NUNCA se envían ni se guardan: al backend solo viaja la marca y los últimos 4 dígitos.
// Pantallas: cargando, aprobado (vistaExito) y rechazado (vistaRechazado).
// Todo texto que viene del servidor se inserta con textContent (nunca como HTML).

const $ = (s) => document.querySelector(s);
const pesos = new Intl.NumberFormat("es-CO", { style: "currency", currency: "COP", maximumFractionDigits: 0 });

const TIPOS = [
  ["tarjeta_credito", "Tarjeta de crédito"],
  ["tarjeta_debito", "Tarjeta débito"],
  ["pse", "PSE (transferencia bancaria)"],
  ["nequi", "Nequi"],
];
const MARCAS = ["Visa", "Mastercard", "American Express", "Otra"];
const ESTADOS = { pendiente: "Pendiente", pagado: "Pagado", rechazado: "Rechazado", cancelado: "Cancelado", vencido: "Vencido" };

// Tarjetas de prueba conocidas (no son tarjetas reales). Cualquier otro número genera una advertencia.
const TARJETAS_DE_PRUEBA = [
  "4242424242424242", "4111111111111111", "4000000000000002", "4000000000009995",
  "5555555555554444", "5105105105105100", "378282246310005",
];

// Respuestas HTTP con las que el backend indica que el pago no se aprobó (a confirmar con backend).
// 5xx y errores de red NO cuentan como rechazo: se muestran como error y se puede reintentar.
const ESTADOS_HTTP_RECHAZO = [400, 402, 409, 410, 422];

const estado = { planes: [], metodos: [], metodoId: null, plan: "anual", pago: null };

// ---------- utilidades ----------
function el(etiqueta, atributos = {}, ...hijos) {
  const nodo = document.createElement(etiqueta);
  for (const [k, v] of Object.entries(atributos)) {
    if (k === "class") nodo.className = v;
    else if (k === "text") nodo.textContent = v;
    else nodo.setAttribute(k, v);
  }
  nodo.append(...hijos);
  return nodo;
}

function mensaje(texto, esError = false) {
  const f = $("#pagoFeedback");
  f.textContent = texto || "";
  f.style.color = esError ? "#B54E51" : "#65854C";
}

function aviso(texto) {
  const t = $("#toast");
  if (!t) return;
  t.textContent = texto;
  t.classList.add("show");
  window.clearTimeout(aviso.timer);
  aviso.timer = window.setTimeout(() => t.classList.remove("show"), 2600);
}

function mostrar(vista) {
  for (const id of ["vistaCheckout", "vistaCargando", "vistaConfirmar", "vistaExito", "vistaRechazado"]) {
    $("#" + id).hidden = id !== vista;
  }
}

function filas(dl, pares) {
  dl.replaceChildren();
  for (const [k, v, clase] of pares) {
    dl.append(el("dt", { text: k, class: clase || "" }), el("dd", { text: v, class: clase || "" }));
  }
}

function fecha(iso) {
  return new Date(iso).toLocaleString("es-CO", { dateStyle: "short", timeStyle: "short" });
}

async function intentar(accion, boton) {
  if (boton) boton.disabled = true;
  mensaje("");
  try {
    return await accion();
  } catch (error) {
    mensaje(error.message, true);
    return undefined;
  } finally {
    if (boton) boton.disabled = false;
  }
}

// ---------- validación de tarjeta (solo en el navegador) ----------
const soloDigitos = (v) => String(v || "").replace(/\D/g, "");

function detectarMarca(numero) {
  if (/^4/.test(numero)) return "Visa";
  if (/^(5[1-5]|2(2[2-9]|[3-6]\d|7[01]|720))/.test(numero)) return "Mastercard";
  if (/^3[47]/.test(numero)) return "American Express";
  return "Otra";
}

function pasaLuhn(numero) {
  let suma = 0;
  let doble = false;
  for (let i = numero.length - 1; i >= 0; i--) {
    let d = Number(numero[i]);
    if (doble) { d *= 2; if (d > 9) d -= 9; }
    suma += d;
    doble = !doble;
  }
  return suma % 10 === 0;
}

function formatearNumero(numero) {
  const n = soloDigitos(numero).slice(0, 19);
  if (/^3[47]/.test(n)) {                       // American Express: 4-6-5
    return [n.slice(0, 4), n.slice(4, 10), n.slice(10, 15)].filter(Boolean).join(" ");
  }
  return n.replace(/(.{4})/g, "$1 ").trim();
}

function formatearVence(valor) {
  const n = soloDigitos(valor).slice(0, 4);
  return n.length > 2 ? `${n.slice(0, 2)}/${n.slice(2)}` : n;
}

// Devuelve "" si todo está bien, o el mensaje del primer problema.
function validarTarjeta({ numero, vence, cvv }, ahora = new Date()) {
  const n = soloDigitos(numero);
  const marcaDetectada = detectarMarca(n);
  const largoValido = marcaDetectada === "American Express" ? n.length === 15
    : marcaDetectada === "Otra" ? n.length >= 13 && n.length <= 19
      : n.length === 16;
  if (!n) return "Escribe el número de la tarjeta de prueba.";
  if (!largoValido || !pasaLuhn(n)) return "El número de la tarjeta no es válido.";

  const m = /^(\d{2})\/(\d{2})$/.exec(vence || "");
  if (!m) return "Escribe el vencimiento con el formato MM/AA.";
  const mes = Number(m[1]);
  const anio = 2000 + Number(m[2]);
  if (mes < 1 || mes > 12) return "El mes de vencimiento debe estar entre 01 y 12.";
  const finDeMes = new Date(anio, mes, 0, 23, 59, 59);   // último día del mes de vencimiento
  if (finDeMes < ahora) return "La tarjeta está vencida.";
  if (anio > ahora.getFullYear() + 20) return "El año de vencimiento no es válido.";

  const largoCvv = marcaDetectada === "American Express" ? 4 : 3;
  if (soloDigitos(cvv).length !== largoCvv || soloDigitos(cvv) !== String(cvv)) {
    return `El CVV debe tener ${largoCvv} dígitos.`;
  }
  return "";
}

// ---------- formulario para agregar un método de pago ----------
// Nunca hay un campo para el número completo: solo los últimos 4 dígitos.
function formularioMetodo(contenedor, alGuardar) {
  contenedor.replaceChildren();
  const abrir = el("button", { type: "button", class: "button button-secondary button-mini", text: "+ Agregar método de pago" });

  const tipo = el("select", { id: "metodoTipo" }, ...TIPOS.map(([v, t]) => el("option", { value: v, text: t })));
  const marca = el("select", { id: "metodoMarca" }, ...MARCAS.map((m) => el("option", { value: m, text: m })));
  const numero = el("input", { id: "metodoNumero", type: "text", inputmode: "numeric", maxlength: "23", placeholder: "4242 4242 4242 4242", autocomplete: "off" });
  const vence = el("input", { id: "metodoVence", type: "text", inputmode: "numeric", maxlength: "5", placeholder: "MM/AA", autocomplete: "off" });
  const cvv = el("input", { id: "metodoCvv", type: "password", inputmode: "numeric", maxlength: "4", placeholder: "123", autocomplete: "off" });
  const ultimos4 = el("input", { id: "metodoUltimos4", type: "text", inputmode: "numeric", maxlength: "4", pattern: "[0-9]{4}", placeholder: "3001", autocomplete: "off" });
  const banco = el("input", { id: "metodoBanco", type: "text", maxlength: "60", placeholder: "Bancolombia" });
  const alias = el("input", { id: "metodoAlias", type: "text", maxlength: "50", placeholder: "Mi tarjeta personal", required: "" });
  const pred = el("input", { id: "metodoPred", type: "checkbox" });
  const campo = (etiqueta, input, extra = "") => el("div", { class: "form-vertical " + extra }, etiqueta, input);

  const cNumero = campo(el("label", { for: "metodoNumero", text: "Número de la tarjeta de prueba" }), numero);
  const cMarca = campo(el("label", { for: "metodoMarca", text: "Marca" }), marca);
  const cVence = campo(el("label", { for: "metodoVence", text: "Vencimiento" }), vence);
  const cCvv = campo(el("label", { for: "metodoCvv", text: "CVV" }), cvv);
  const filaVenceCvv = el("div", { class: "fila-2" }, cVence, cCvv);
  const etiquetaUltimos4 = el("label", { for: "metodoUltimos4", text: "Últimos 4 dígitos del celular Nequi" });
  const cUltimos = campo(etiquetaUltimos4, ultimos4);
  const cBanco = campo(el("label", { for: "metodoBanco", text: "Banco" }), banco, "campo-oculto");
  const notaPrueba = el("p", { class: "nota-prueba", role: "status", "aria-live": "polite" });
  const error = el("p", { class: "dialogo-error", role: "alert" });

  const guardar = el("button", { type: "submit", class: "button button-primary button-mini", text: "Guardar método" });
  const cancelar = el("button", { type: "button", class: "button button-secondary button-mini", text: "Cancelar" });

  const form = el("form", { class: "metodo-form form-vertical", id: "formMetodo", hidden: "", novalidate: "", autocomplete: "off" },
    campo(el("label", { for: "metodoTipo", text: "Tipo" }), tipo),
    cNumero, cMarca, filaVenceCvv, notaPrueba, cUltimos, cBanco,
    campo(el("label", { for: "metodoAlias", text: "Nombre para reconocerlo" }), alias),
    el("label", { class: "codigos-confirmar" }, pred, document.createTextNode(" Usar como método predeterminado")),
    el("p", { class: "nota", text: "Modo simulación: usa tarjetas de prueba. El número completo y el CVV solo se revisan en tu navegador; no se envían ni se guardan." }),
    error,
    el("div", { class: "acciones" }, guardar, cancelar));

  const esTarjeta = () => tipo.value === "tarjeta_credito" || tipo.value === "tarjeta_debito";

  function ajustar() {
    const t = tipo.value;
    const tarjeta = esTarjeta();
    cNumero.classList.toggle("campo-oculto", !tarjeta);
    cMarca.classList.toggle("campo-oculto", !tarjeta);
    filaVenceCvv.classList.toggle("campo-oculto", !tarjeta);
    notaPrueba.classList.toggle("campo-oculto", !tarjeta);
    cUltimos.classList.toggle("campo-oculto", t !== "nequi");
    cBanco.classList.toggle("campo-oculto", t !== "pse");
  }
  tipo.addEventListener("change", ajustar);
  ajustar();

  // Formato en vivo, marca automática y advertencia si no parece una tarjeta de prueba.
  numero.addEventListener("input", () => {
    numero.value = formatearNumero(numero.value);
    const n = soloDigitos(numero.value);
    marca.value = detectarMarca(n);
    const completo = n.length >= 15 && pasaLuhn(n);
    notaPrueba.textContent = completo && !TARJETAS_DE_PRUEBA.includes(n)
      ? "Este número no parece una tarjeta de prueba. No escribas tu tarjeta real: usa 4242 4242 4242 4242."
      : "";
  });
  vence.addEventListener("input", () => { vence.value = formatearVence(vence.value); });
  cvv.addEventListener("input", () => { cvv.value = soloDigitos(cvv.value).slice(0, 4); });
  ultimos4.addEventListener("input", () => { ultimos4.value = soloDigitos(ultimos4.value).slice(0, 4); });

  function limpiarDatosSensibles() {
    numero.value = ""; vence.value = ""; cvv.value = ""; notaPrueba.textContent = "";
  }

  abrir.addEventListener("click", () => { form.hidden = false; abrir.hidden = true; alias.focus(); });
  cancelar.addEventListener("click", () => {
    form.hidden = true; abrir.hidden = false; error.textContent = "";
    form.reset(); limpiarDatosSensibles(); ajustar();
  });

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    error.textContent = "";
    const t = tipo.value;
    const metodo = { tipo: t, alias: alias.value.trim(), predeterminado: pred.checked };

    if (esTarjeta()) {
      const problema = validarTarjeta({ numero: numero.value, vence: vence.value, cvv: cvv.value });
      if (problema) { error.textContent = problema; return; }
      const n = soloDigitos(numero.value);
      // Solo estos dos datos salen del navegador: la marca y los últimos 4 dígitos.
      metodo.marca = detectarMarca(n);
      metodo.ultimos4 = n.slice(-4);
    }
    if (t === "nequi") {
      if (!/^\d{4}$/.test(ultimos4.value.trim())) { error.textContent = "Escribe solo los 4 últimos dígitos."; return; }
      metodo.ultimos4 = ultimos4.value.trim();
    }
    if (t === "pse") {
      if (!banco.value.trim()) { error.textContent = "Escribe el banco."; return; }
      metodo.banco = banco.value.trim();
    }
    if (!metodo.alias) { error.textContent = "Ponle un nombre al método."; return; }
    guardar.disabled = true;
    try {
      const nuevo = await PicksyAPI.agregarMetodoPago(metodo);
      aviso("Método de pago guardado");
      await alGuardar(nuevo);
    } catch (err) {
      error.textContent = err.message;
    } finally {
      limpiarDatosSensibles();   // el número y el CVV no se conservan en pantalla
      guardar.disabled = false;
    }
  });

  contenedor.append(abrir, form);
}

// ---------- estado de la membresía ----------
function pintarEstadoMembresia(m) {
  const caja = $("#estadoMembresia");
  caja.className = "estado-membresia " + (m.activa ? "activa" : "inactiva");
  caja.replaceChildren(
    el("strong", { text: m.activa ? `Membresía activa: plan ${m.plan_nombre}` : "Aún no tienes una membresía activa" }),
    el("span", {
      text: m.activa
        ? `Vence el ${new Date(m.vence_en).toLocaleDateString("es-CO", { dateStyle: "long" })} (${m.dias_restantes} día(s) restantes).`
        : (m.vence_en ? `Tu membresía venció el ${new Date(m.vence_en).toLocaleDateString("es-CO", { dateStyle: "long" })}.` : "Elige un plan para empezar."),
    }));
}

// ---------- Vista 1: elegir plan y método ----------
async function vistaCheckout() {
  mostrar("vistaCheckout");
  $("#tituloPagos").textContent = "Membresía de Picksy";
  let pagos, membresia;
  try {
    [estado.planes, estado.metodos, membresia, pagos] = await Promise.all([
      PicksyAPI.planesMembresia(), PicksyAPI.listarMetodosPago(), PicksyAPI.estadoMembresia(), PicksyAPI.listarPagos(),
    ]);
  } catch (error) {
    mensaje(error.message, true);
    return;
  }
  pintarEstadoMembresia(membresia);
  const pred = estado.metodos.find((m) => m.predeterminado) || estado.metodos[0];
  if (!estado.metodos.some((m) => m.id === estado.metodoId)) estado.metodoId = pred ? pred.id : null;
  if (!estado.planes.some((p) => p.codigo === estado.plan)) estado.plan = estado.planes[0].codigo;

  const montarFormulario = () => formularioMetodo($("#formularioMetodoCheckout"), async (nuevo) => {
    estado.metodoId = nuevo.id;
    estado.metodos = await PicksyAPI.listarMetodosPago();
    pintarMetodos();
    montarFormulario();
  });
  montarFormulario();
  pintarMetodos();
  pintarPlanes();
  pintarHistorial(pagos);
}

const metodoActual = () => estado.metodos.find((m) => m.id === estado.metodoId);
const planActual = () => estado.planes.find((p) => p.codigo === estado.plan);

function pintarPlanes() {
  const caja = $("#planesElegir");
  caja.replaceChildren();
  for (const p of estado.planes) {
    const radio = el("input", { type: "radio", name: "plan", value: p.codigo });
    radio.checked = p.codigo === estado.plan;
    const detalle = p.meses === 1 ? "Sin renovación automática" : `${pesos.format(p.valor_por_mes)} al mes`;
    const fila = el("label", { class: "opcion" + (radio.checked ? " activa" : "") }, radio,
      el("span", { class: "opcion-texto" },
        el("strong", { text: `${p.nombre} · ${p.meses} ${p.meses === 1 ? "mes" : "meses"}` }),
        el("small", { text: detalle })),
      el("span", { class: "opcion-derecha" }, pesos.format(p.valor),
        p.ahorro_porcentaje > 0 ? el("small", { text: `Ahorras ${p.ahorro_porcentaje} %` }) : ""));
    radio.addEventListener("change", () => { estado.plan = p.codigo; pintarPlanes(); });
    caja.append(fila);
  }
  pintarResumen();
}

function pintarMetodos() {
  const caja = $("#metodosElegir");
  caja.replaceChildren();
  if (!estado.metodos.length) {
    caja.append(el("p", { class: "vacio-texto", text: "Agrega un método de pago para continuar." }));
    pintarResumen();
    return;
  }
  for (const m of estado.metodos) {
    const radio = el("input", { type: "radio", name: "metodo", value: String(m.id) });
    radio.checked = m.id === estado.metodoId;
    const fila = el("label", { class: "opcion" + (radio.checked ? " activa" : "") }, radio,
      el("span", { class: "opcion-texto" }, el("strong", { text: m.descripcion }), el("small", { text: m.alias })),
      m.predeterminado ? el("span", { class: "etiqueta-pred", text: "Predeterminado" }) : "");
    radio.addEventListener("change", () => { estado.metodoId = m.id; pintarMetodos(); });
    const quitar = el("button", { type: "button", class: "button button-secondary button-mini boton-peligro", text: "Quitar", "aria-label": `Quitar ${m.descripcion}` });
    quitar.addEventListener("click", () => intentar(async () => {
      await PicksyAPI.eliminarMetodoPago(m.id);
      estado.metodos = await PicksyAPI.listarMetodosPago();
      pintarMetodos();
      aviso("Método eliminado");
    }, quitar));
    caja.append(el("div", { class: "metodo-opcion" }, fila, quitar));
  }
  pintarResumen();
}

function pintarResumen() {
  const p = planActual();
  const metodo = metodoActual();
  if (!p) return;
  filas($("#resumenPago"), [
    ["Plan", `${p.nombre} · ${p.meses} ${p.meses === 1 ? "mes" : "meses"}`],
    ["Total", pesos.format(p.valor), "total-fila"],
    ["Método", metodo ? metodo.descripcion : "—"],
  ]);
  $("#botonContinuar").disabled = !metodo;
}

function pintarHistorial(pagos) {
  const tabla = $("#tablaPagos");
  const cuerpo = tabla.querySelector("tbody");
  cuerpo.replaceChildren();
  tabla.hidden = pagos.length === 0;
  $("#sinPagos").hidden = pagos.length > 0;
  for (const p of pagos) {
    let accion = "";
    if (p.estado === "pendiente") {
      accion = el("button", { type: "button", class: "button button-primary button-mini", text: "Confirmar" });
      accion.addEventListener("click", () => { estado.pago = p; vistaConfirmar(); });
    }
    cuerpo.append(el("tr", {},
      el("td", { text: p.referencia }), el("td", { text: fecha(p.creado_en) }),
      el("td", { text: p.plan_nombre }), el("td", { text: p.metodo }),
      el("td", { text: pesos.format(p.valor) }),
      el("td", {}, el("span", { class: "etiqueta-estado " + p.estado, text: ESTADOS[p.estado] || p.estado })),
      el("td", {}, accion)));
  }
}

const esperar = (ms) => new Promise((r) => window.setTimeout(r, ms));

// Muestra la pantalla de carga al menos un instante, para que no parpadee si el servidor responde muy rápido.
async function conCarga(promesa, ms = 700) {
  const pausa = esperar(ms);
  try {
    const resultado = await promesa;
    await pausa;
    return resultado;
  } catch (error) {
    await pausa;
    throw error;
  }
}

function mostrarCargando(titulo, texto) {
  mostrar("vistaCargando");
  $("#tituloPagos").textContent = "Procesando pago";
  $("#cargandoTitulo").textContent = titulo;
  $("#cargandoTexto").textContent = texto;
  mensaje("");
}

function esRechazo(error) {
  return ESTADOS_HTTP_RECHAZO.includes(error?.estado) || error?.datos?.estado === "rechazado";
}

async function continuar() {
  mostrarCargando("Creando tu pago…", "Estamos preparando el resumen. No cierres esta página.");
  let pago;
  try {
    pago = await conCarga(PicksyAPI.iniciarPago(estado.plan, estado.metodoId));
  } catch (error) {
    mostrar("vistaCheckout");                 // el checkout sigue armado: se vuelve a él con el error a la vista
    $("#tituloPagos").textContent = "Membresía de Picksy";
    mensaje(error.message, true);
    return;
  }
  estado.pago = pago;
  if (pago.estado === "rechazado") { vistaRechazado(pago.motivo || pago.mensaje); return; }
  vistaConfirmar();
}

// ---------- Vista 2: confirmar ----------
function vistaConfirmar() {
  const p = estado.pago;
  mostrar("vistaConfirmar");
  $("#tituloPagos").textContent = "Confirmar pago";
  mensaje("");
  filas($("#datosConfirmar"), [
    ["Referencia", p.referencia],
    ["Membresía", `${p.plan_nombre} · ${p.meses} ${p.meses === 1 ? "mes" : "meses"}`],
    ["Método", p.metodo],
    ["Total", pesos.format(p.valor), "total-fila"],
  ]);
  $("#venceEn").textContent = `Este pago vence el ${fecha(p.expira_en)}.`;
}

async function confirmar() {
  mostrarCargando("Procesando tu pago…", "Esto toma unos segundos. No cierres ni recargues esta página.");
  let pago;
  try {
    pago = await conCarga(PicksyAPI.confirmarPago(estado.pago.id));
  } catch (error) {
    if (esRechazo(error)) { vistaRechazado(error.message); return; }
    vistaConfirmar();                         // error de red o del servidor: se puede volver a intentar
    mensaje(error.message, true);
    return;
  }

  if (pago.estado === "rechazado") { estado.pago = pago; vistaRechazado(pago.motivo || pago.mensaje); return; }

  estado.pago = pago;
  mostrar("vistaExito");
  $("#tituloPagos").textContent = "Pago confirmado";
  filas($("#datosExito"), [
    ["Referencia", pago.referencia],
    ["Membresía", `${pago.plan_nombre} · ${pago.meses} ${pago.meses === 1 ? "mes" : "meses"}`],
    ["Total", pesos.format(pago.valor), "total-fila"],
    ["Activa hasta", new Date(pago.membresia_hasta).toLocaleDateString("es-CO", { dateStyle: "long" })],
  ]);
  try { pintarEstadoMembresia(await PicksyAPI.estadoMembresia()); } catch { /* el estado se ve al recargar */ }
}

// ---------- Pantalla: pago rechazado ----------
function vistaRechazado(motivo) {
  const p = estado.pago || {};
  mostrar("vistaRechazado");
  $("#tituloPagos").textContent = "Pago rechazado";
  mensaje("");
  $("#motivoRechazo").textContent = motivo || "El pago no fue aprobado. Revisa los datos de tu método de pago e inténtalo de nuevo.";
  filas($("#datosRechazo"), [
    ["Referencia", p.referencia || "—"],
    ["Membresía", p.plan_nombre ? `${p.plan_nombre} · ${p.meses} ${p.meses === 1 ? "mes" : "meses"}` : "—"],
    ["Método", p.metodo || "—"],
    ["Total", p.valor !== undefined ? pesos.format(p.valor) : "—", "total-fila"],
  ]);
}

async function cancelar() {
  const boton = $("#botonCancelarPago");
  const pago = await intentar(() => PicksyAPI.cancelarPago(estado.pago.id), boton);
  if (!pago) return;
  aviso("Pago cancelado. No se cobró nada.");
  vistaCheckout();
}

// ---------- inicio ----------
(async function iniciar() {
  if (!PicksyAPI.exigirSesion()) return;
  $("#botonContinuar").addEventListener("click", continuar);
  $("#botonConfirmarPago").addEventListener("click", confirmar);
  $("#botonCancelarPago").addEventListener("click", cancelar);
  $("#botonReintentar").addEventListener("click", () => vistaCheckout());
  await vistaCheckout();
})();
