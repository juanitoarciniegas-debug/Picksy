// Guardia de sesión. Vive en un archivo aparte (no dentro del HTML) para cumplir el CSP
// sin necesitar 'unsafe-inline' en script-src.
//
// - Páginas privadas (por defecto): sin token -> login.html
// - Páginas con <html data-guardia="publica"> (login): con token -> index.html
(function () {
  "use strict";
  var CLAVE_TOKEN = "picksy_token";
  var publica = document.documentElement.getAttribute("data-guardia") === "publica";
  var token = null;

  try {
    token = localStorage.getItem(CLAVE_TOKEN) || sessionStorage.getItem(CLAVE_TOKEN);
  } catch (error) {
    // Sin acceso al almacenamiento: se trata como "sin sesión".
    token = null;
  }

  if (publica) {
    if (token) location.replace("index.html");
  } else if (!token) {
    location.replace("login.html");
  }
})();
