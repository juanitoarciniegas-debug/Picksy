document.addEventListener("DOMContentLoaded", () => {
    const registerForm = document.getElementById("registerForm");
    if (!registerForm) return;

    const username = document.getElementById("username");
    const email = document.getElementById("registerEmail");
    const password = document.getElementById("registerPassword");
    const confirmPassword = document.getElementById("confirmPassword");
    const acceptTerms = document.getElementById("acceptTerms");

    const nameError = document.getElementById("nameError");
    const emailError = document.getElementById("registerEmailError");
    const passwordError = document.getElementById("registerPasswordError");
    const confirmPasswordError = document.getElementById("confirmPasswordError");
    const feedback = document.getElementById("registerFeedback");

    const sendCodeButton = document.getElementById("sendEmailCode");
    const codePanel = document.getElementById("emailCodePanel");
    const verificationCode = document.getElementById("emailVerificationCode");
    const verifyCodeButton = document.getElementById("verifyEmailCode");
    const verificationFeedback = document.getElementById("emailVerificationFeedback");
    const createAccountButton = document.getElementById("createAccountButton");

    let correoVerificado = null;
    let codigoEnviado = false;

    // ---- Espera entre envíos del código (60 s) ----
    // La hora en que se puede volver a pedir un código se guarda en sessionStorage, así que
    // recargar la página no permite saltarse la espera para ese mismo correo.
    // OJO: esto es una ayuda de usabilidad. El límite real de reenvíos debe aplicarlo el backend.
    const SEGUNDOS_ESPERA = 60;
    const CLAVE_ESPERA = "picksyReenvioCodigo";
    let temporizador = null;

    function leerEspera() {
        try {
            return JSON.parse(sessionStorage.getItem(CLAVE_ESPERA) || "null");
        } catch {
            return null;
        }
    }

    function guardarEspera(correo, segundos) {
        try {
            sessionStorage.setItem(
                CLAVE_ESPERA,
                JSON.stringify({ correo, hasta: Date.now() + segundos * 1000 })
            );
        } catch {
            /* sin almacenamiento: la espera sigue funcionando mientras no se recargue */
            esperaEnMemoria = { correo, hasta: Date.now() + segundos * 1000 };
        }
    }

    let esperaEnMemoria = null;

    function segundosRestantes(correo) {
        const espera = leerEspera() || esperaEnMemoria;
        if (!espera || espera.correo !== correo) return 0;
        return Math.max(0, Math.ceil((espera.hasta - Date.now()) / 1000));
    }

    function detenerCuentaRegresiva() {
        if (temporizador !== null) {
            window.clearInterval(temporizador);
            temporizador = null;
        }
    }

    function textoBotonEnvio() {
        return codigoEnviado ? "Reenviar código" : "Enviar código de verificación";
    }

    function iniciarCuentaRegresiva(correo) {
        detenerCuentaRegresiva();

        const pintar = () => {
            // Si ya se verificó el correo, el botón se queda deshabilitado de forma permanente.
            if (correoVerificado === correo) {
                detenerCuentaRegresiva();
                return false;
            }

            const resta = segundosRestantes(correo);
            if (resta <= 0) {
                detenerCuentaRegresiva();
                sendCodeButton.disabled = false;
                sendCodeButton.textContent = textoBotonEnvio();
                return false;
            }

            sendCodeButton.disabled = true;
            sendCodeButton.textContent = `${textoBotonEnvio()} en ${resta} s`;
            return true;
        };

        if (pintar()) {
            temporizador = window.setInterval(pintar, 1000);
        }
    }

    // Si vuelve a escribirse un correo al que se le pidió un código hace menos de 60 s,
    // se recupera el estado: panel del código visible y botón en espera.
    function restaurarEsperaSiExiste(correo) {
        if (!validarCorreo(correo) || segundosRestantes(correo) <= 0) return;

        codigoEnviado = true;
        codePanel.hidden = false;
        mostrarEstadoVerificacion(
            `Ya enviamos un código a ${correo}. Revísalo (y la carpeta de spam) antes de pedir otro.`,
            "info"
        );
        iniciarCuentaRegresiva(correo);
    }

    function validarCorreo(correo) {
        return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(correo);
    }

    function mostrarError(elemento, mensaje, campo) {
        if (elemento) elemento.textContent = mensaje;
        if (campo) {
            campo.classList.toggle("invalid", Boolean(mensaje));
            campo.setAttribute("aria-invalid", String(Boolean(mensaje)));
        }
    }

    function mostrarFeedback(mensaje, tipo = "info") {
        if (!feedback) return;
        feedback.textContent = mensaje;
        feedback.className = `register-feedback ${tipo}`;
    }

    function mostrarEstadoVerificacion(mensaje, tipo = "info") {
        verificationFeedback.textContent = mensaje;
        verificationFeedback.className = `register-feedback ${tipo}`;
    }

    function reiniciarVerificacionCorreo() {
        detenerCuentaRegresiva();
        correoVerificado = null;
        codigoEnviado = false;
        codePanel.hidden = true;
        verificationCode.value = "";
        createAccountButton.disabled = true;
        createAccountButton.textContent = "Verifica tu correo para continuar";
        sendCodeButton.disabled = false;
        sendCodeButton.textContent = "Enviar código de verificación";
        mostrarEstadoVerificacion("Verifica tu correo antes de crear la cuenta.", "info");
    }

    email.addEventListener("input", () => {
        const correo = email.value.trim();
        mostrarError(emailError, correo && !validarCorreo(correo)
            ? "Ingresa un correo electrónico válido."
            : "", email);

        // La verificación pertenece a una dirección concreta. Si cambia, deja de ser válida.
        if (correoVerificado !== null || codigoEnviado) {
            reiniciarVerificacionCorreo();
        }
        mostrarFeedback("");
        restaurarEsperaSiExiste(correo);
    });

    sendCodeButton.addEventListener("click", async () => {
        const correo = email.value.trim();
        mostrarError(emailError, "", email);

        if (!validarCorreo(correo)) {
            mostrarError(emailError, "Ingresa un correo electrónico válido.", email);
            email.focus();
            return;
        }

        if (!window.PicksyAPI) {
            mostrarEstadoVerificacion("No se pudo cargar el servicio de verificación.", "error");
            return;
        }

        // Aunque el botón esté deshabilitado, se vuelve a comprobar por si se manipula desde el navegador.
        if (segundosRestantes(correo) > 0) {
            iniciarCuentaRegresiva(correo);
            return;
        }

        sendCodeButton.disabled = true;
        sendCodeButton.textContent = "Enviando código...";
        mostrarEstadoVerificacion("Enviando el código de verificación...", "info");

        try {
            // Solo se envía el correo. Nombre y contraseña permanecen en el navegador.
            await PicksyAPI.enviarCodigoVerificacionRegistro(correo);

            codigoEnviado = true;
            codePanel.hidden = false;
            verificationCode.value = ""; // el código anterior ya no sirve
            guardarEspera(correo, SEGUNDOS_ESPERA);

            mostrarEstadoVerificacion(
                `Enviamos un código a ${correo}. Si no lo ves, revisa la carpeta de spam.`,
                "success"
            );
            verificationCode.focus();
        } catch (error) {
            if (error.estado === 429) {
                // Demasiadas solicitudes: se respeta el Retry-After del servidor si lo envía.
                const espera = Number.isFinite(error.retryAfter) && error.retryAfter > 0
                    ? error.retryAfter
                    : SEGUNDOS_ESPERA;
                guardarEspera(correo, espera);
                mostrarEstadoVerificacion(error.message, "error");
            } else {
                mostrarEstadoVerificacion(error.message || "No fue posible enviar el código.", "error");
                sendCodeButton.textContent = codigoEnviado ? "Reenviar código" : "Reintentar envío";
            }
        } finally {
            // Si hay una espera activa, la cuenta regresiva decide cuándo se habilita el botón.
            if (segundosRestantes(correo) > 0) {
                iniciarCuentaRegresiva(correo);
            } else {
                sendCodeButton.disabled = false;
            }
        }
    });

    verifyCodeButton.addEventListener("click", async () => {
        const correo = email.value.trim();
        const codigo = verificationCode.value.trim();

        if (!codigoEnviado || !validarCorreo(correo)) {
            mostrarEstadoVerificacion("Primero solicita un código para este correo.", "error");
            return;
        }

        if (!codigo) {
            mostrarEstadoVerificacion("Escribe el código que recibiste por correo.", "error");
            verificationCode.focus();
            return;
        }

        verifyCodeButton.disabled = true;
        verifyCodeButton.textContent = "Verificando...";
        mostrarEstadoVerificacion("Comprobando el código...", "info");

        try {
            await PicksyAPI.verificarCorreoRegistro(correo, codigo);
            correoVerificado = correo;
            createAccountButton.disabled = false;
            createAccountButton.textContent = "Crear mi cuenta →";
            detenerCuentaRegresiva();
            sendCodeButton.disabled = true;
            sendCodeButton.textContent = "Correo verificado ✓";
            mostrarEstadoVerificacion("Correo verificado correctamente. Ya puedes crear tu cuenta.", "success");
        } catch (error) {
            correoVerificado = null;
            createAccountButton.disabled = true;
            mostrarEstadoVerificacion(
                error.estado === 429
                    ? error.message
                    : (error.message || "El código no es válido o ha vencido. Puedes pedir uno nuevo."),
                "error"
            );
        } finally {
            verifyCodeButton.disabled = false;
            verifyCodeButton.textContent = "Verificar correo";
        }
    });

    verificationCode.addEventListener("input", () => {
        verificationCode.value = verificationCode.value.replace(/[^a-zA-Z0-9-]/g, "").slice(0, 12);
    });

    // Si el navegador autocompletó el correo, o se recargó la página durante la espera.
    restaurarEsperaSiExiste(email.value.trim());

    registerForm.addEventListener("submit", async (event) => {
        event.preventDefault();
        mostrarError(nameError, "", username);
        mostrarError(emailError, "", email);
        mostrarError(passwordError, "", password);
        mostrarError(confirmPasswordError, "", confirmPassword);
        mostrarFeedback("");

        const nombre = username.value.trim();
        const correo = email.value.trim();
        const clave = password.value;
        const confirmarClave = confirmPassword.value;

        let valido = true;

        if (nombre.length < 2) {
            mostrarError(nameError, "Ingresa un nombre de al menos 2 caracteres.", username);
            valido = false;
        }

        if (!validarCorreo(correo)) {
            mostrarError(emailError, "Ingresa un correo electrónico válido.", email);
            valido = false;
        }

        if (clave.length < 8) {
            mostrarError(passwordError, "La contraseña debe tener al menos 8 caracteres.", password);
            valido = false;
        } else if (clave.length > 50) {
            mostrarError(passwordError, "La contraseña no puede tener más de 50 caracteres.", password);
            valido = false;
        }

        if (clave !== confirmarClave) {
            mostrarError(confirmPasswordError, "Las contraseñas no coinciden.", confirmPassword);
            valido = false;
        }

        if (!acceptTerms.checked) {
            mostrarFeedback("Debes aceptar los términos y condiciones.", "error");
            valido = false;
        }

        // Segunda barrera: aunque se fuerce el botón desde las herramientas del navegador,
        // no se llama a POST /auth/registro sin haber verificado esta misma dirección.
        if (correoVerificado !== correo) {
            mostrarEstadoVerificacion("Debes verificar este correo antes de crear la cuenta.", "error");
            valido = false;
        }

        if (!valido) return;

        if (!window.PicksyAPI) {
            mostrarFeedback("No se pudo cargar el servicio de registro.", "error");
            return;
        }

        createAccountButton.disabled = true;
        createAccountButton.textContent = "Creando registro...";
        mostrarFeedback("Correo verificado. Preparando tu cuenta...", "info");

        try {
            // Este es el primer momento en que se envían nombre y contraseña al backend.
            const resultado = await PicksyAPI.registrar({
                nombre,
                correo,
                contrasena: clave
            });

            sessionStorage.setItem(
                "picksy2FARegistro",
                JSON.stringify({ ...resultado, correo })
            );
            registerForm.reset();
            window.location.href = "configurar-2fa.html";
        } catch (error) {
            mostrarFeedback(error.message || "No fue posible completar el registro.", "error");
            createAccountButton.disabled = false;
            createAccountButton.textContent = "Crear mi cuenta →";
        }
    });
});
