// Límites del plan (búsquedas por día y carritos) y el texto que se le muestra a la persona.
//
// Los límites se leen de lo que devuelve el backend en /auth/me:
//   limite_diario    -> búsquedas permitidas por día (null = sin límite, personal; si el campo no viene: 10 en plan normal)
//   busquedas_hoy    -> búsquedas ya usadas hoy
//   limite_carritos  -> carritos permitidos por plan (si no viene: 5)
//   carritos_usados  -> carritos que ya tiene (opcional; si no viene se cuenta con GET /carritos)
// Los valores por defecto son solo un respaldo mientras el backend no envíe esos campos.
(function () {
  "use strict";

  var BUSQUEDAS_POR_DEFECTO = 10;
  var CARRITOS_POR_DEFECTO = 5;
  var CLAVE_USUARIO = "picksy_usuario";

  function numeroONulo(valor) {
    if (valor === null || valor === undefined || valor === "") return null;
    var n = Number(valor);
    return Number.isFinite(n) ? n : null;
  }

  function plural(n, singular, pluralTexto) {
    return n + " " + (n === 1 ? singular : pluralTexto);
  }

  // Usuario guardado por PicksyAPI.usuarioActual() (sirve para páginas que no lo vuelven a pedir).
  function usuarioEnCache() {
    try {
      var crudo = localStorage.getItem(CLAVE_USUARIO) || sessionStorage.getItem(CLAVE_USUARIO);
      return crudo ? JSON.parse(crudo) : null;
    } catch (error) {
      return null;
    }
  }

  // Devuelve { esPremium, busquedas: {ilimitado, limite, usadas, restantes}, carritos: {limite, usados, restantes} }
  function leerLimites(usuario, carritosUsados) {
    usuario = usuario || {};
    var esPremium = usuario.premium === true || usuario.rol === "premium";

    // Si el backend manda limite_diario (aunque sea null = personal sin límite) se respeta tal cual.
    // Solo si el campo no existe se usa el respaldo: 10 en plan normal.
    var limiteB = numeroONulo(usuario.limite_diario);
    var backendLoEnvio = Object.prototype.hasOwnProperty.call(usuario, "limite_diario");
    if (limiteB === null && !backendLoEnvio && !esPremium) limiteB = BUSQUEDAS_POR_DEFECTO;
    var usadasB = numeroONulo(usuario.busquedas_hoy) || 0;

    var limiteC = numeroONulo(usuario.limite_carritos);
    if (limiteC === null) limiteC = CARRITOS_POR_DEFECTO;
    var usadosC = numeroONulo(usuario.carritos_usados);
    if (usadosC === null) usadosC = numeroONulo(carritosUsados);

    return {
      esPremium: esPremium,
      busquedas: limiteB === null
        ? { ilimitado: true, limite: null, usadas: usadasB, restantes: null }
        : { ilimitado: false, limite: limiteB, usadas: usadasB, restantes: Math.max(0, limiteB - usadasB) },
      carritos: {
        limite: limiteC,
        usados: usadosC,
        restantes: usadosC === null ? null : Math.max(0, limiteC - usadosC)
      }
    };
  }

  // "Te quedan 3 carritos y 7 búsquedas hoy"
  function textoResumen(limites) {
    var b = limites.busquedas;
    var c = limites.carritos;
    var tieneB = !b.ilimitado;
    var tieneC = c.restantes !== null;

    if (tieneB && tieneC) {
      return "Te quedan " + plural(c.restantes, "carrito", "carritos") +
        " y " + plural(b.restantes, "búsqueda", "búsquedas") + " hoy";
    }
    if (tieneC) {
      return "Te quedan " + plural(c.restantes, "carrito", "carritos") + " · búsquedas sin límite";
    }
    if (tieneB) {
      return "Te quedan " + plural(b.restantes, "búsqueda", "búsquedas") + " hoy";
    }
    return "";
  }

  // Mensajes claros cuando se llega al límite (cadena vacía si no se ha llegado).
  function mensajeBusquedasAgotadas(limites) {
    var b = limites.busquedas;
    if (b.ilimitado || b.restantes > 0) return "";
    return "Llegaste al límite de " + plural(b.limite, "búsqueda", "búsquedas") +
      " de hoy. Se renuevan mañana." +
      (limites.esPremium ? "" : " Si quieres seguir buscando ahora, hazte Premium.");
  }

  function mensajeCarritosAgotados(limites) {
    var c = limites.carritos;
    if (c.restantes === null || c.restantes > 0) return "";
    return "Llegaste al límite de " + plural(c.limite, "carrito", "carritos") +
      " de tu plan. Elimina uno para poder crear otro.";
  }

  window.PicksyLimites = {
    leerLimites: leerLimites,
    textoResumen: textoResumen,
    mensajeBusquedasAgotadas: mensajeBusquedasAgotadas,
    mensajeCarritosAgotados: mensajeCarritosAgotados,
    usuarioEnCache: usuarioEnCache
  };
})();
