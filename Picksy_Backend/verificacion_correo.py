"""
Verificación del correo ANTES de crear la cuenta (RF-01, corrige "se crean cuentas con correos que no existen").

Flujo (lo usa registro.html del frontend V9):
    1. POST /auth/registro/enviar-codigo     {correo}          -> envía un código de 6 dígitos al correo
    2. POST /auth/registro/verificar-correo  {correo, codigo}  -> 200 solo si el código es correcto, vigente y de ESE correo
    3. POST /auth/registro                   (auth.py)         -> exige que el correo esté verificado; si no, 403

Seguridad:
    - El código vale CODIGO_CORREO_MINUTOS (10), sirve una sola vez y en la base solo se guarda su huella (HMAC), no el código.
    - Reenvío: espera mínima de 60 s por correo, máximo 5 envíos por hora por correo y 20 por hora por conexión.
    - Intentos: tras 5 códigos equivocados el código se anula y hay que pedir uno nuevo.
    - Pedir el código NO marca el correo como verificado: solo lo hace acertar el código.
    - Se rechazan dominios que no existen (sin servidor de correo) y los de correo desechable (mailinator, yopmail...).
    - Esta ruta no crea usuarios ni recibe contraseñas.
Con VERIFICAR_CORREO=0 en el .env todo esto se apaga (solo para desarrollo y pruebas automáticas).
"""
import hashlib
import hmac
import logging
import secrets
import socket
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import text

import config
import correos
import limitador
from database import engine

log = logging.getLogger("picksy")
router = APIRouter(prefix="/auth/registro", tags=["Autenticación"])

# Correos desechables más comunes (no sirven para una cuenta real). Se pueden agregar más aquí.
DOMINIOS_DESECHABLES = {
    "mailinator.com", "yopmail.com", "yopmail.fr", "guerrillamail.com", "guerrillamail.net", "guerrillamail.org",
    "sharklasers.com", "10minutemail.com", "10minutemail.net", "tempmail.com", "temp-mail.org", "temp-mail.io",
    "tempmailo.com", "throwawaymail.com", "trashmail.com", "trashmail.net", "getnada.com", "nada.email",
    "maildrop.cc", "dispostable.com", "fakeinbox.com", "mailnesia.com", "mintemail.com", "mohmal.com",
    "emailondeck.com", "burnermail.io", "spamgourmet.com", "mytemp.email", "tmpmail.org", "tmpmail.net",
    "moakt.com", "discard.email", "inboxkitten.com", "mail.tm", "1secmail.com", "luxusmail.org",
}


class EnviarCodigoEntrada(BaseModel):
    correo: EmailStr


class VerificarCorreoEntrada(BaseModel):
    correo: EmailStr
    codigo: str = Field(min_length=4, max_length=10)


# ---------- Auxiliares ----------
def _huella(correo: str, codigo: str) -> str:
    """Huella del código (HMAC con la clave del servidor): el código real nunca se guarda."""
    clave = (config.PAGOS_CLAVE or config.TOTP_CLAVE or "picksy-sin-clave").encode()
    return hmac.new(clave, f"{correo}|{codigo}".encode(), hashlib.sha256).hexdigest()


def dominio_valido(correo: str) -> bool:
    """False si el dominio NO puede recibir correo (no existe o es desechable). Si no se puede consultar el DNS
    (sin internet, tiempo agotado), se deja pasar: el código por correo sigue siendo la barrera real."""
    dominio = correo.rsplit("@", 1)[-1].lower()
    if dominio in DOMINIOS_DESECHABLES:
        return False
    try:
        import dns.exception
        import dns.resolver
    except ImportError:
        return True
    resolvedor = dns.resolver.Resolver()
    resolvedor.lifetime = 3.0
    try:
        resolvedor.resolve(dominio, "MX")
        return True
    except dns.resolver.NoAnswer:
        try:                                  # sin MX, un dominio puede recibir correo en su registro A (regla de SMTP)
            resolvedor.resolve(dominio, "A")
            return True
        except dns.resolver.NoAnswer:
            return False
        except dns.resolver.NXDOMAIN:
            return False
        except Exception:  # noqa: BLE001
            return True
    except dns.resolver.NXDOMAIN:
        return False
    except (dns.exception.DNSException, socket.error, OSError):
        return True


def correo_verificado(conn, correo: str) -> bool:
    """¿Este correo exacto ya demostró que es de quien se registra (y todavía hay tiempo para terminar el registro)?"""
    fila = conn.execute(
        text("""SELECT 1 FROM verificaciones_correo
                WHERE correo = :c AND verificado_en IS NOT NULL
                  AND verificado_en > NOW() - (:m * INTERVAL '1 minute')"""),
        {"c": correo, "m": config.CORREO_VERIFICADO_MINUTOS},
    ).first()
    return fila is not None


def olvidar_verificacion(conn, correo: str) -> None:
    conn.execute(text("DELETE FROM verificaciones_correo WHERE correo = :c"), {"c": correo})


def _enviar_correo_codigo(destino: str, codigo: str) -> None:
    correos.codigo_verificacion(destino, codigo, config.CODIGO_CORREO_MINUTOS)


# ---------- 1. Enviar el código ----------
@router.post("/enviar-codigo")
def enviar_codigo(datos: EnviarCodigoEntrada, request: Request, tareas: BackgroundTasks):
    correo = datos.correo.lower()
    ip = limitador.ip_de(request)
    limitador.exigir_libre(f"codigo-ip:{ip}", 20, 3600)
    limitador.anotar(f"codigo-ip:{ip}", 3600)

    if not dominio_valido(correo):
        raise HTTPException(status_code=422, detail="Ese correo no parece existir. Revisa que esté bien escrito y que no sea un correo temporal.")

    with engine.begin() as conn:
        if conn.execute(text("SELECT 1 FROM usuarios WHERE correo = :c"), {"c": correo}).first():
            raise HTTPException(status_code=409, detail="Ya existe una cuenta con ese correo")
        conn.execute(text("DELETE FROM verificaciones_correo WHERE expira_en < NOW() - INTERVAL '2 hours'"))

        previa = conn.execute(
            text("SELECT enviado_en, envios, ventana_desde FROM verificaciones_correo WHERE correo = :c FOR UPDATE"),
            {"c": correo},
        ).first()
        ahora = datetime.now(timezone.utc)
        envios = 1
        ventana = ahora
        if previa is not None:
            espera = config.CODIGO_CORREO_ESPERA_SEG - (ahora - previa.enviado_en).total_seconds()
            if espera > 0:
                n = int(espera) + 1
                raise HTTPException(status_code=429, detail=f"Espera {n} segundos antes de pedir otro código.",
                                    headers={"Retry-After": str(n)})
            if (ahora - previa.ventana_desde) < timedelta(hours=1):
                if previa.envios >= config.CODIGO_CORREO_MAX_ENVIOS:
                    n = int(3600 - (ahora - previa.ventana_desde).total_seconds()) + 1
                    raise HTTPException(status_code=429, detail="Pediste demasiados códigos para este correo. Inténtalo más tarde.",
                                        headers={"Retry-After": str(n)})
                envios, ventana = previa.envios + 1, previa.ventana_desde

        codigo = f"{secrets.randbelow(1_000_000):06d}"
        conn.execute(
            text("""INSERT INTO verificaciones_correo (correo, codigo_huella, expira_en, intentos, enviado_en, envios, ventana_desde, verificado_en)
                    VALUES (:c, :h, :e, 0, :ahora, :n, :v, NULL)
                    ON CONFLICT (correo) DO UPDATE SET codigo_huella = EXCLUDED.codigo_huella, expira_en = EXCLUDED.expira_en,
                        intentos = 0, enviado_en = EXCLUDED.enviado_en, envios = EXCLUDED.envios,
                        ventana_desde = EXCLUDED.ventana_desde, verificado_en = NULL"""),
            {"c": correo, "h": _huella(correo, codigo), "e": ahora + timedelta(minutes=config.CODIGO_CORREO_MINUTOS),
             "ahora": ahora, "n": envios, "v": ventana},
        )
    tareas.add_task(_enviar_correo_codigo, correo, codigo)
    return {"mensaje": f"Enviamos un código a {correo}. Revisa también la carpeta de spam.",
            "expira_en_segundos": config.CODIGO_CORREO_MINUTOS * 60,
            "espera_reenvio_segundos": config.CODIGO_CORREO_ESPERA_SEG}


# ---------- 2. Verificar el código ----------
@router.post("/verificar-correo")
def verificar_correo(datos: VerificarCorreoEntrada, request: Request):
    correo = datos.correo.lower()
    limitador.exigir_libre(f"verif-ip:{limitador.ip_de(request)}", 60, 3600)
    limitador.anotar(f"verif-ip:{limitador.ip_de(request)}", 3600)
    error = None
    with engine.begin() as conn:
        fila = conn.execute(
            text("""SELECT codigo_huella, expira_en, intentos, verificado_en FROM verificaciones_correo
                    WHERE correo = :c FOR UPDATE"""), {"c": correo},
        ).first()
        if fila is None or fila.verificado_en is not None or fila.expira_en <= datetime.now(timezone.utc):
            error = (400, "El código venció o no existe. Pide uno nuevo.")
        elif not hmac.compare_digest(fila.codigo_huella, _huella(correo, datos.codigo.strip())):
            intentos = fila.intentos + 1
            if intentos >= config.CODIGO_CORREO_MAX_INTENTOS:
                conn.execute(text("UPDATE verificaciones_correo SET expira_en = NOW() WHERE correo = :c"), {"c": correo})
                error = (400, "Demasiados intentos. Pide un código nuevo.")
            else:
                conn.execute(text("UPDATE verificaciones_correo SET intentos = :i WHERE correo = :c"), {"i": intentos, "c": correo})
                error = (400, f"Código incorrecto. Te quedan {config.CODIGO_CORREO_MAX_INTENTOS - intentos} intentos.")
        else:
            # Un solo uso: el código queda anulado y el correo queda verificado.
            conn.execute(text("UPDATE verificaciones_correo SET verificado_en = NOW(), expira_en = NOW() WHERE correo = :c"), {"c": correo})
    if error:
        raise HTTPException(status_code=error[0], detail=error[1])
    return {"verificado": True, "mensaje": "Correo verificado. Ya puedes crear tu cuenta."}
