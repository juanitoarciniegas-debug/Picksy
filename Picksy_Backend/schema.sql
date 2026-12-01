-- =====================================================
-- SmartBudget · Esquema de base de datos (tarea B-01)
-- Ejecutar en pgAdmin sobre la base de datos "smartbudget"
-- =====================================================

-- 1. USUARIOS (RF-01 a RF-03)
--    CAMBIO (2FA/roles): ahora la tabla trae TODO lo que usa el backend (DEF-06):
--    - totp_*  : datos de Google Authenticator. Todo usuario nuevo nace con el 2FA ya activado.
--    - rol     : 'usuario' (normal), 'premium', 'soporte', 'analista', 'moderador_tiendas' o 'admin'
--                (los 4 intermedios son nuevos: ver roles.py y ROLES_Y_PERMISOS.md).
CREATE TABLE IF NOT EXISTS usuarios (
    id               SERIAL PRIMARY KEY,
    correo           VARCHAR(255) NOT NULL UNIQUE,   -- UNIQUE: rechaza correos repetidos
    contrasena_hash  VARCHAR(255) NOT NULL,          -- nunca se guarda la contraseña real
    creado_en        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    totp_secreto     VARCHAR(64),                    -- clave secreta del Google Authenticator
    totp_activo      BOOLEAN NOT NULL DEFAULT FALSE,
    totp_ultimo_paso BIGINT NOT NULL DEFAULT 0,      -- evita reutilizar un mismo código de 6 dígitos
    rol              VARCHAR(20) NOT NULL DEFAULT 'usuario' CHECK (rol IN ('usuario', 'premium', 'soporte', 'analista', 'moderador_tiendas', 'admin'))
);

-- Si la tabla "usuarios" ya existía (base creada con una versión anterior), estas líneas agregan lo que falta.
-- En una base nueva no hacen nada. Se pueden ejecutar todas las veces que haga falta.
ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS totp_secreto     VARCHAR(64);
ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS totp_activo      BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS totp_ultimo_paso BIGINT NOT NULL DEFAULT 0;
ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS rol              VARCHAR(20) NOT NULL DEFAULT 'usuario'
    CHECK (rol IN ('usuario', 'premium', 'soporte', 'analista', 'moderador_tiendas', 'admin'));

-- CAMBIO (roles): una base que ya existía conserva la restricción vieja (solo 'usuario' y 'admin').
-- Este bloque la cambia por la nueva UNA sola vez: si ya permite los roles nuevos, no hace nada (se puede repetir).
DO $$
DECLARE
    c RECORD;
    ya_actualizada BOOLEAN := FALSE;
BEGIN
    FOR c IN
        SELECT conname, pg_get_constraintdef(oid) AS definicion
        FROM pg_constraint
        WHERE conrelid = 'usuarios'::regclass AND contype = 'c' AND pg_get_constraintdef(oid) ~ '\mrol\M'
    LOOP
        IF c.definicion LIKE '%moderador_tiendas%' THEN
            ya_actualizada := TRUE;
        ELSE
            EXECUTE format('ALTER TABLE usuarios DROP CONSTRAINT %I', c.conname);
        END IF;
    END LOOP;
    IF NOT ya_actualizada THEN
        ALTER TABLE usuarios ADD CONSTRAINT usuarios_rol_check
            CHECK (rol IN ('usuario', 'premium', 'soporte', 'analista', 'moderador_tiendas', 'admin'));
    END IF;
END $$;

-- CAMBIO (seguridad): el secreto del Google Authenticator ahora se guarda CIFRADO (clave TOTP_CLAVE del .env).
-- Un texto cifrado es más largo que 64 caracteres, por eso se amplía la columna.
ALTER TABLE usuarios ALTER COLUMN totp_secreto TYPE VARCHAR(255);

-- Inicio de sesión a medias: la contraseña ya fue correcta, falta el código del Google Authenticator.
CREATE TABLE IF NOT EXISTS login_pendientes (
    token       VARCHAR(64) PRIMARY KEY,
    usuario_id  INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    expira_en   TIMESTAMPTZ NOT NULL,
    intentos    INTEGER NOT NULL DEFAULT 0
);

-- CAMBIO (2FA): registro a medias. El usuario NO existe en "usuarios" hasta que confirme el código del
-- Google Authenticator; mientras tanto sus datos esperan aquí (y se borran solos al vencer).
CREATE TABLE IF NOT EXISTS registros_pendientes (
    token            VARCHAR(64) PRIMARY KEY,
    correo           VARCHAR(255) NOT NULL,
    contrasena_hash  VARCHAR(255) NOT NULL,
    totp_secreto     VARCHAR(255) NOT NULL,
    expira_en        TIMESTAMPTZ NOT NULL,
    intentos         INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_registros_pendientes_correo ON registros_pendientes (correo);
ALTER TABLE registros_pendientes ALTER COLUMN totp_secreto TYPE VARCHAR(255);

-- CAMBIO (recuperación): códigos de recuperación del 2FA (para quien pierde el teléfono).
-- Solo se guarda el hash; cada código sirve UNA vez.
CREATE TABLE IF NOT EXISTS codigos_recuperacion (
    id           SERIAL PRIMARY KEY,
    usuario_id   INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    codigo_hash  VARCHAR(64) NOT NULL,
    usado_en     TIMESTAMPTZ,
    UNIQUE (usuario_id, codigo_hash)
);

-- CAMBIO (recuperación): enlaces para restablecer la contraseña (válidos poco tiempo; se guarda solo el hash).
CREATE TABLE IF NOT EXISTS recuperaciones_clave (
    token_hash  VARCHAR(64) PRIMARY KEY,
    usuario_id  INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    expira_en   TIMESTAMPTZ NOT NULL
);

-- 2. TIENDAS (las 10 del alcance)
CREATE TABLE IF NOT EXISTS tiendas (
    id         SERIAL PRIMARY KEY,
    nombre     VARCHAR(100) NOT NULL UNIQUE,
    sitio_web  VARCHAR(255) NOT NULL,
    activa     BOOLEAN NOT NULL DEFAULT TRUE
);

-- 3. PRODUCTOS (un producto tal como aparece en una tienda)
CREATE TABLE IF NOT EXISTS productos (
    id          SERIAL PRIMARY KEY,
    tienda_id   INTEGER NOT NULL REFERENCES tiendas(id),
    nombre      VARCHAR(500) NOT NULL,
    url         TEXT NOT NULL,                      -- enlace a la tienda original (RF-12)
    imagen_url  TEXT,
    categoria   VARCHAR(50),
    UNIQUE (tienda_id, url)
);

-- 4. PRECIOS (cada fila es una "foto" del precio en un momento)
--    Sirve para la caché (RF-05), la fecha de actualización (RNF-08)
--    y la variación de precios en el tiempo (RF-16)
CREATE TABLE IF NOT EXISTS precios (
    id            SERIAL PRIMARY KEY,
    producto_id   INTEGER NOT NULL REFERENCES productos(id) ON DELETE CASCADE,
    precio        NUMERIC(12,2) NOT NULL CHECK (precio >= 0),
    envio         NUMERIC(12,2) CHECK (envio >= 0),  -- NULL = la tienda no lo informa
    disponible    BOOLEAN NOT NULL DEFAULT TRUE,    -- agotado = FALSE (A-05)
    consultado_en TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_precios_producto_fecha
    ON precios (producto_id, consultado_en DESC);

-- 5. HISTORIAL DE BÚSQUEDAS (RF-15)
CREATE TABLE IF NOT EXISTS historial_busquedas (
    id           SERIAL PRIMARY KEY,
    usuario_id   INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    termino      VARCHAR(255) NOT NULL,
    presupuesto  NUMERIC(12,2) NOT NULL CHECK (presupuesto > 0),
    resultado    JSONB,                             -- resumen de lo que se mostró
    creado_en    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 6. CARRITOS (RF-13, RF-14, RF-17)
CREATE TABLE IF NOT EXISTS carritos (
    id           SERIAL PRIMARY KEY,
    usuario_id   INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    nombre       VARCHAR(100),
    presupuesto  NUMERIC(12,2) NOT NULL CHECK (presupuesto > 0),
    total        NUMERIC(12,2) NOT NULL DEFAULT 0,
    creado_en    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- CAMBIO (RF-14/RF-17): fecha en que la mochila calculó este carrito (NULL = todavía no se ha optimizado).
ALTER TABLE carritos ADD COLUMN IF NOT EXISTS optimizado_en TIMESTAMPTZ;

-- 7. ITEMS DEL CARRITO (productos con prioridad)
CREATE TABLE IF NOT EXISTS carrito_items (
    id               SERIAL PRIMARY KEY,
    carrito_id       INTEGER NOT NULL REFERENCES carritos(id) ON DELETE CASCADE,
    producto_id      INTEGER NOT NULL REFERENCES productos(id),
    prioridad        INTEGER NOT NULL CHECK (prioridad BETWEEN 1 AND 5),  -- A-03: 1 a 5
    precio_total     NUMERIC(12,2) NOT NULL,        -- precio + envío al momento de armar el carrito
    incluido         BOOLEAN NOT NULL DEFAULT FALSE -- TRUE si la mochila lo dejó dentro
);

-- Un producto no puede estar dos veces en el mismo carrito.
CREATE UNIQUE INDEX IF NOT EXISTS ux_carrito_items_producto ON carrito_items (carrito_id, producto_id);
CREATE INDEX IF NOT EXISTS idx_carritos_usuario ON carritos (usuario_id);

-- 8. SESIONES (B-02: login, logout y expiración, RF-02 y RF-03; la duración se configura en el .env)
CREATE TABLE IF NOT EXISTS sesiones (
    token       VARCHAR(100) PRIMARY KEY,
    usuario_id  INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    creada_en   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expira_en   TIMESTAMPTZ NOT NULL
);

-- 9. CACHÉ DE BÚSQUEDAS (RF-05: no volver a consultar las tiendas durante 24 h)
CREATE TABLE IF NOT EXISTS cache_busquedas (
    id             SERIAL PRIMARY KEY,
    termino        VARCHAR(100) NOT NULL,
    tienda_id      INTEGER NOT NULL REFERENCES tiendas(id),
    consultado_en  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (termino, tienda_id)
);

-- 10. QUÉ PRODUCTOS DEVOLVIÓ CADA BÚSQUEDA GUARDADA
CREATE TABLE IF NOT EXISTS cache_resultados (
    cache_id     INTEGER NOT NULL REFERENCES cache_busquedas(id) ON DELETE CASCADE,
    producto_id  INTEGER NOT NULL REFERENCES productos(id) ON DELETE CASCADE,
    PRIMARY KEY (cache_id, producto_id)
);

-- 11. MÉTODOS DE PAGO (CAMBIO pagos). NUNCA se guarda el número completo de la tarjeta ni el CVV:
--     solo la marca y los últimos 4 dígitos para que el usuario reconozca cuál es.
CREATE TABLE IF NOT EXISTS metodos_pago (
    id             SERIAL PRIMARY KEY,
    usuario_id     INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    tipo           VARCHAR(20) NOT NULL CHECK (tipo IN ('tarjeta_credito', 'tarjeta_debito', 'pse', 'nequi')),
    alias          VARCHAR(50) NOT NULL,
    marca          VARCHAR(20),
    ultimos4       CHAR(4),
    banco          VARCHAR(60),
    predeterminado BOOLEAN NOT NULL DEFAULT FALSE,
    creado_en      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_metodos_pago_usuario ON metodos_pago (usuario_id);

-- 12. MEMBRESÍA (CAMBIO pagos): Picksy no vende productos; lo único que se cobra es el uso de la página.
--     Una fila por usuario con el plan y hasta cuándo está activa. Sin fila (o vencida) = sin membresía.
CREATE TABLE IF NOT EXISTS membresias (
    usuario_id INTEGER PRIMARY KEY REFERENCES usuarios(id) ON DELETE CASCADE,
    plan       VARCHAR(20) NOT NULL,
    inicia_en  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    vence_en   TIMESTAMPTZ NOT NULL
);

-- 13. PAGOS DE LA MEMBRESÍA: nace "pendiente" (se envía el correo), pasa a "pagado" al confirmarlo o a "cancelado".
--     El precio se guarda al crear el pago: si los precios de los planes cambian después, este pago no cambia.
CREATE TABLE IF NOT EXISTS pagos_membresia (
    id                 SERIAL PRIMARY KEY,
    referencia         VARCHAR(20) NOT NULL UNIQUE,
    usuario_id         INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    plan               VARCHAR(20) NOT NULL,
    meses              INTEGER NOT NULL CHECK (meses >= 1),
    valor              NUMERIC(14,2) NOT NULL CHECK (valor > 0),
    metodo_id          INTEGER REFERENCES metodos_pago(id) ON DELETE SET NULL,
    metodo_descripcion VARCHAR(120) NOT NULL,
    estado             VARCHAR(12) NOT NULL DEFAULT 'pendiente' CHECK (estado IN ('pendiente', 'pagado', 'cancelado')),
    creado_en          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expira_en          TIMESTAMPTZ NOT NULL,
    pagado_en          TIMESTAMPTZ,
    membresia_hasta    TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_pagos_membresia_usuario ON pagos_membresia (usuario_id, creado_en DESC);

-- 14. USO DIARIO (CAMBIO roles): cuántas búsquedas hizo cada cuenta cada día (hora de Colombia).
--     Sirve para el límite diario de las cuentas normales y para las estadísticas del analista.
--     Es independiente del historial: borrar el historial NO reinicia el contador.
CREATE TABLE IF NOT EXISTS uso_diario (
    usuario_id INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    dia        DATE NOT NULL,
    busquedas  INTEGER NOT NULL DEFAULT 0 CHECK (busquedas >= 0),
    PRIMARY KEY (usuario_id, dia)
);

-- 15. CAMBIO (pagos simulados y cifrados). Se pueden ejecutar todas las veces que haga falta.
--     metodos_pago: "token" es un identificador opaco (como el que da una pasarela real) y "datos_cifrados" guarda
--     los últimos 4 dígitos y el banco CIFRADOS (Fernet). En las filas nuevas ultimos4 y banco quedan vacíos.
ALTER TABLE metodos_pago ADD COLUMN IF NOT EXISTS token          VARCHAR(40);
ALTER TABLE metodos_pago ADD COLUMN IF NOT EXISTS datos_cifrados TEXT;
CREATE UNIQUE INDEX IF NOT EXISTS idx_metodos_pago_token ON metodos_pago (token) WHERE token IS NOT NULL;

--     pagos_membresia: ahora un pago puede quedar "rechazado" (la pasarela simulada no lo aprobó).
--     codigo_autorizacion = código que devuelve la pasarela al aprobar; motivo_rechazo = por qué no se aprobó;
--     firma = HMAC del pago (referencia, valor, estado, usuario): permite detectar si alguien alteró el registro.
ALTER TABLE pagos_membresia ADD COLUMN IF NOT EXISTS codigo_autorizacion VARCHAR(20);
ALTER TABLE pagos_membresia ADD COLUMN IF NOT EXISTS motivo_rechazo      VARCHAR(120);
ALTER TABLE pagos_membresia ADD COLUMN IF NOT EXISTS firma               VARCHAR(64);
DO $$
DECLARE
    c RECORD;
    ya_actualizada BOOLEAN := FALSE;
BEGIN
    FOR c IN
        SELECT conname, pg_get_constraintdef(oid) AS definicion
        FROM pg_constraint
        WHERE conrelid = 'pagos_membresia'::regclass AND contype = 'c' AND pg_get_constraintdef(oid) ~ '\mestado\M'
    LOOP
        IF c.definicion LIKE '%rechazado%' THEN
            ya_actualizada := TRUE;
        ELSE
            EXECUTE format('ALTER TABLE pagos_membresia DROP CONSTRAINT %I', c.conname);
        END IF;
    END LOOP;
    IF NOT ya_actualizada THEN
        ALTER TABLE pagos_membresia ADD CONSTRAINT pagos_membresia_estado_check
            CHECK (estado IN ('pendiente', 'pagado', 'cancelado', 'rechazado'));
    END IF;
END $$;

-- 16. CAMBIO (correo verificado): código que se envía al correo ANTES de crear la cuenta.
--     Solo se guarda la huella (HMAC) del código, nunca el código. "verificado_en" se llena al acertar el código.
CREATE TABLE IF NOT EXISTS verificaciones_correo (
    correo        VARCHAR(255) PRIMARY KEY,
    codigo_huella VARCHAR(64)  NOT NULL,
    expira_en     TIMESTAMPTZ  NOT NULL,
    intentos      INTEGER      NOT NULL DEFAULT 0,
    enviado_en    TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    envios        INTEGER      NOT NULL DEFAULT 1,
    ventana_desde TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    verificado_en TIMESTAMPTZ
);

-- =====================================================
-- DATOS INICIALES: las 10 tiendas
-- =====================================================
INSERT INTO tiendas (nombre, sitio_web) VALUES
    ('Mercado Libre', 'https://www.mercadolibre.com.co'),
    ('Alkosto',       'https://www.alkosto.com'),
    ('Homecenter',    'https://www.homecenter.com.co'),
    ('Éxito',         'https://www.exito.com'),
    ('Falabella',     'https://www.falabella.com.co'),
    ('Ktronix',       'https://www.ktronix.com'),
    ('Farmatodo',     'https://www.farmatodo.com.co'),
    ('Alkomprar',     'https://www.alkomprar.com'),
    ('Olímpica',      'https://www.olimpica.com'),
    ('Buscalibre',    'https://www.buscalibre.com.co')
ON CONFLICT (nombre) DO NOTHING;