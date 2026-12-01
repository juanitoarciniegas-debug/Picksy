"""
Configuración de Picksy: todo lo que cambia entre tu computador y el servidor (AWS) se lee del archivo .env.
Si una variable no está, se usa el valor por defecto de abajo, así que el proyecto funciona igual que antes.
"""
import os

from dotenv import load_dotenv

load_dotenv()


def _entero(nombre: str, defecto: int) -> int:
    try:
        return int(os.getenv(nombre, defecto))
    except ValueError:
        return defecto


# Cuánto dura una sesión (el profesor pidió tokens de corta duración).
SESION_HORAS = _entero("SESION_HORAS", 2)

# Direcciones del frontend que pueden llamar a la API (CORS), separadas por coma.
CORS_ORIGENES = [
    o.strip()
    for o in os.getenv(
        "CORS_ORIGENES",
        "http://127.0.0.1:5500,http://localhost:5500,http://127.0.0.1:5501,http://localhost:5501",
    ).split(",")
    if o.strip()
]

# Dirección pública del frontend: se usa para armar el enlace del correo de "recuperar contraseña".
FRONTEND_URL = os.getenv("FRONTEND_URL", "http://127.0.0.1:5500").rstrip("/")

# Clave para cifrar el secreto del Google Authenticator en la base de datos (ver preparar_base.py).
TOTP_CLAVE = os.getenv("TOTP_CLAVE", "").strip()

# Correo saliente (recuperar contraseña). Si SMTP_HOST está vacío, el enlace se imprime en la terminal del backend.
SMTP_HOST = os.getenv("SMTP_HOST", "").strip()
SMTP_PORT = _entero("SMTP_PORT", 587)
SMTP_USUARIO = os.getenv("SMTP_USUARIO", "").strip()
SMTP_CLAVE = os.getenv("SMTP_CLAVE", "")
SMTP_REMITENTE = os.getenv("SMTP_REMITENTE", SMTP_USUARIO or "no-responder@picksy.local")

# Límites de intentos (protección contra adivinar contraseñas o códigos).
LOGIN_MAX_FALLOS = _entero("LOGIN_MAX_FALLOS", 5)          # fallos por correo ...
LOGIN_VENTANA_SEG = _entero("LOGIN_VENTANA_SEG", 900)      # ... dentro de estos segundos (15 min)

# CAMBIO (alta disponibilidad) — OPCIONAL. Redis guarda los contadores del límite de intentos FUERA del proceso,
# para poder correr 2 o más instancias de la API compartiendo el mismo límite (ver limitador.py).
# Vacío (por defecto) = los contadores viven en la memoria, igual que antes.
# Ejemplo: REDIS_URL=redis://127.0.0.1:6379/0      (con clave: redis://:LA_CLAVE@127.0.0.1:6379/0)
REDIS_URL = os.getenv("REDIS_URL", "").strip()

# CAMBIO (disponibilidad de tiendas): si una tienda falla por un problema pasajero de red (corte, error 429 o 5xx),
# se vuelve a intentar esta cantidad de veces, siempre que quede tiempo dentro del límite de 8 s de la búsqueda.
# 0 = nunca reintentar (comportamiento anterior).
TIENDA_REINTENTOS = _entero("TIENDA_REINTENTOS", 1)

# CAMBIO (planes y límites, ERS v1.1 RF-18): límites por plan. Se cambian SOLO aquí o en el .env.
#   Cuenta normal ('usuario' sin membresía): 10 búsquedas al día y 5 carritos.
#   Premium (rol 'premium' o membresía vigente): 100 búsquedas al día y 50 carritos.
#   Personal (soporte, analista, moderador de tiendas y admin): sin límite de búsquedas y 50 carritos.
# 0 = sin límite de búsquedas (útil para una prueba de carga). El contador se reinicia a medianoche, hora de Colombia.
BUSQUEDAS_DIARIAS_USUARIO = _entero("BUSQUEDAS_DIARIAS_USUARIO", 10)
BUSQUEDAS_DIARIAS_PREMIUM = _entero("BUSQUEDAS_DIARIAS_PREMIUM", 100)
CARRITOS_USUARIO = _entero("CARRITOS_USUARIO", 5)
CARRITOS_PREMIUM = _entero("CARRITOS_PREMIUM", 50)

# CAMBIO (verificación de correo): para crear una cuenta hay que demostrar que el correo existe y es de quien se registra.
# Se envía un código de 6 dígitos al correo. 1 = obligatorio (producción). 0 = apagado (solo para desarrollo o pruebas).
VERIFICAR_CORREO = os.getenv("VERIFICAR_CORREO", "1").strip() not in ("0", "false", "no")
CODIGO_CORREO_MINUTOS = _entero("CODIGO_CORREO_MINUTOS", 10)        # cuánto vale el código
CODIGO_CORREO_ESPERA_SEG = _entero("CODIGO_CORREO_ESPERA_SEG", 60)  # espera mínima entre dos envíos al mismo correo
CODIGO_CORREO_MAX_ENVIOS = _entero("CODIGO_CORREO_MAX_ENVIOS", 5)   # envíos por correo cada hora
CODIGO_CORREO_MAX_INTENTOS = _entero("CODIGO_CORREO_MAX_INTENTOS", 5)  # códigos equivocados antes de pedir uno nuevo
CORREO_VERIFICADO_MINUTOS = _entero("CORREO_VERIFICADO_MINUTOS", 60)   # tiempo para terminar el registro tras verificar

# CAMBIO (pagos cifrados): clave que cifra los datos del método de pago en la base. Si no se define, se deriva de TOTP_CLAVE.
PAGOS_CLAVE = os.getenv("PAGOS_CLAVE", "").strip()

# CAMBIO (ERS: 10 tiendas) — OPCIONAL. Mercado Libre se activa SOLO si hay credenciales de su API.
# Se obtienen creando una aplicación en el DevCenter de Mercado Libre (ver MANUAL_OPERACION.md, sección 7).
# Sin ellas la tienda queda sin conector (como hasta ahora) y nada cambia.
ML_CLIENT_ID = os.getenv("ML_CLIENT_ID", "").strip()
ML_CLIENT_SECRET = os.getenv("ML_CLIENT_SECRET", "").strip()
