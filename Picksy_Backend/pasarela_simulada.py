"""
Pasarela de pagos SIMULADA (modo demostración). No cobra dinero real.

Imita lo esencial de una pasarela de verdad (Wompi, PayU, Stripe...):
  - Trabaja con un TOKEN del método de pago, nunca con el número de la tarjeta (el servidor no lo recibe).
  - Responde "aprobado" con un código de autorización, o "rechazado" con un código y un motivo.
  - El resultado depende de la tarjeta de prueba, igual que en el modo de pruebas de las pasarelas reales.
    Se reconoce por los ÚLTIMOS 4 dígitos (lo único que el servidor conoce de la tarjeta):

      4242 / 1111 / 4444 / 5100 / 0005 ... aprobado (Visa 4242 4242 4242 4242, Mastercard 5555 5555 5555 4444, etc.)
      0002  ->  rechazada por el banco                  (4000 0000 0000 0002)
      9995  ->  fondos insuficientes                    (4000 0000 0000 9995)
      0069  ->  tarjeta vencida                         (4000 0000 0000 0069)
      0127  ->  código de seguridad (CVV) incorrecto    (4000 0000 0000 0127)
      0119  ->  error al procesar, intenta de nuevo     (4000 0000 0000 0119)

  PSE siempre se aprueba. Para conectar una pasarela real solo hay que reemplazar la función cobrar().
"""
import secrets
from dataclasses import dataclass
from typing import Optional

RECHAZOS = {
    "0002": ("tarjeta_rechazada", "El banco rechazó la tarjeta. Prueba con otro método de pago."),
    "9995": ("fondos_insuficientes", "La tarjeta no tiene fondos suficientes."),
    "0069": ("tarjeta_vencida", "La tarjeta está vencida."),
    "0127": ("cvv_incorrecto", "El código de seguridad (CVV) no es correcto."),
    "0119": ("error_de_procesamiento", "No se pudo procesar el pago. Inténtalo de nuevo en un momento."),
}


@dataclass(frozen=True)
class Resultado:
    aprobado: bool
    codigo_autorizacion: Optional[str] = None   # solo si fue aprobado
    codigo_motivo: Optional[str] = None         # solo si fue rechazado (para registrar y para las pruebas)
    motivo: Optional[str] = None                # texto para la persona


def cobrar(tipo: str, ultimos4: Optional[str], valor, referencia: str) -> Resultado:
    """Simula el cobro. Siempre devuelve un resultado (nunca lanza error)."""
    if tipo != "pse" and ultimos4 in RECHAZOS:
        codigo, motivo = RECHAZOS[ultimos4]
        return Resultado(aprobado=False, codigo_motivo=codigo, motivo=motivo)
    return Resultado(aprobado=True, codigo_autorizacion="SIM-" + secrets.token_hex(3).upper())


def nuevo_token() -> str:
    """Identificador opaco del método de pago (como el 'token' de una pasarela real)."""
    return "tok_sim_" + secrets.token_urlsafe(18)
