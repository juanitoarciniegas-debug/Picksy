"""
Cifrado de los datos del método de pago en la base de datos (Fernet = AES-128-CBC + firma HMAC).

La clave sale de PAGOS_CLAVE (.env). Si no existe, se DERIVA de TOTP_CLAVE (así el servidor actual funciona sin
configurar nada más, y la clave de pagos es distinta a la del 2FA). Sin ninguna de las dos no se puede cifrar:
se prefiere fallar a guardar datos sin proteger.

Lo que NUNCA llega a la base: el número completo de la tarjeta ni el CVV (el servidor ni siquiera los recibe).
"""
import base64
import hashlib
import hmac
import json
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken

import config


class SinClaveDeCifrado(RuntimeError):
    pass


@lru_cache(maxsize=1)
def _clave_bytes() -> bytes:
    if config.PAGOS_CLAVE:
        return config.PAGOS_CLAVE.encode()
    if config.TOTP_CLAVE:
        derivada = hmac.new(config.TOTP_CLAVE.encode(), b"picksy-pagos-v1", hashlib.sha256).digest()
        return base64.urlsafe_b64encode(derivada)
    raise SinClaveDeCifrado("Falta PAGOS_CLAVE (o TOTP_CLAVE) en el .env para cifrar los datos de pago.")


def _fernet() -> Fernet:
    return Fernet(_clave_bytes())


def cifrar_datos(datos: dict) -> str:
    return _fernet().encrypt(json.dumps(datos, separators=(",", ":")).encode()).decode()


def descifrar_datos(guardado: str) -> dict:
    try:
        return json.loads(_fernet().decrypt(guardado.encode()))
    except InvalidToken as error:
        raise RuntimeError("PAGOS_CLAVE (o TOTP_CLAVE) no corresponde a la que cifró los datos de pago") from error


def firmar(*partes) -> str:
    """Firma HMAC-SHA256 de un registro (detecta si alguien lo altera en la base)."""
    mensaje = "|".join(str(p) for p in partes).encode()
    return hmac.new(_clave_bytes(), mensaje, hashlib.sha256).hexdigest()


def firma_valida(firma: str | None, *partes) -> bool:
    return bool(firma) and hmac.compare_digest(firma, firmar(*partes))


def limpiar_cache() -> None:
    """Para las pruebas: vuelve a leer la clave de la configuración."""
    _clave_bytes.cache_clear()
