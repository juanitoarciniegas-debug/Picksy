"""
Roles de Picksy y límite diario de búsquedas.

Roles (columna usuarios.rol):
  - 'usuario'           cuenta normal: busca, mochila, historial, membresía. Tiene un límite de búsquedas por día
                        (BUSQUEDAS_DIARIAS_USUARIO = 10) y de carritos (CARRITOS_USUARIO = 5) mientras no tenga
                        una membresía vigente.
  - 'premium'           lo mismo que 'usuario' pero con límites mayores: 100 búsquedas al día
                        (BUSQUEDAS_DIARIAS_PREMIUM) y 50 carritos (CARRITOS_PREMIUM). También es premium quien tiene
                        una membresía vigente, aunque su rol siga siendo 'usuario'.
  - 'soporte'           ayuda a los usuarios: ve sus datos básicos, desbloquea cuentas y cierra sesiones.
                        No puede borrar usuarios ni cambiar roles, ni tocar cuentas de administrador.
  - 'analista'          ve estadísticas agregadas (sin datos personales): búsquedas, tiendas, membresías.
  - 'moderador_tiendas' activa o desactiva tiendas (una tienda desactivada deja de salir en las búsquedas).
  - 'admin'             puede todo lo anterior, además de ver/borrar usuarios y cambiar roles (admin.py).

Nadie sin sesión entra: no existe un rol de invitado (orden del profesor). Los roles se asignan SOLO con
PATCH /admin/usuarios/{id}/rol (o crear_admin.py para el primer administrador). El registro nunca los acepta.
"""
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import text

import config
from database import engine

ROLES = ("usuario", "premium", "soporte", "analista", "moderador_tiendas", "admin")

# CAMBIO (planes y límites): el personal busca sin límite diario (necesita probar sin toparse con el tope).
# 'premium' YA NO está aquí: tiene su propio tope de búsquedas (BUSQUEDAS_DIARIAS_PREMIUM).
ROLES_SIN_LIMITE = ("soporte", "analista", "moderador_tiendas", "admin")
ROLES_PERSONAL = ROLES_SIN_LIMITE

# Colombia no tiene horario de verano: UTC-5 fijo (así no se depende de la base de zonas horarias del sistema).
_COLOMBIA = timezone(timedelta(hours=-5))
_HOY = "(NOW() AT TIME ZONE 'America/Bogota')::date"


def _membresia_vigente(conn, usuario_id: int) -> bool:
    fila = conn.execute(
        text("SELECT 1 FROM membresias WHERE usuario_id = :u AND vence_en > NOW()"), {"u": usuario_id}
    ).first()
    return fila is not None


def es_premium(conn, usuario: dict) -> bool:
    """Premium = rol 'premium' o una membresía vigente."""
    return usuario["rol"] == "premium" or _membresia_vigente(conn, usuario["id"])


def _limite_diario(conn, usuario: dict) -> Optional[int]:
    """Cuántas búsquedas por día puede hacer esta cuenta. None = sin límite."""
    if config.BUSQUEDAS_DIARIAS_USUARIO <= 0 or usuario["rol"] in ROLES_SIN_LIMITE:
        return None   # 0 en BUSQUEDAS_DIARIAS_USUARIO = sin límite para todos (pruebas de carga)
    tope = config.BUSQUEDAS_DIARIAS_PREMIUM if es_premium(conn, usuario) else config.BUSQUEDAS_DIARIAS_USUARIO
    return tope if tope > 0 else None   # 0 = sin límite (prueba de carga)


def limite_carritos(conn, usuario: dict) -> int:
    """Cuántos carritos puede tener esta cuenta: 5 la normal, 50 la premium y el personal."""
    if usuario["rol"] in ROLES_PERSONAL or es_premium(conn, usuario):
        return config.CARRITOS_PREMIUM
    return config.CARRITOS_USUARIO


def _segundos_hasta_medianoche() -> int:
    ahora = datetime.now(_COLOMBIA)
    manana = (ahora + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return max(1, int((manana - ahora).total_seconds()))


def consumir_busqueda(usuario: dict) -> None:
    """Cuenta una búsqueda del día. Si la cuenta ya llegó a su límite diario responde 429.

    Es una sola sentencia atómica: dos búsquedas simultáneas no pueden pasarse del tope."""
    with engine.begin() as conn:
        limite = _limite_diario(conn, usuario)
        es_premium_cuenta = es_premium(conn, usuario)
        fila = conn.execute(
            text(f"""
                INSERT INTO uso_diario (usuario_id, dia, busquedas)
                VALUES (:u, {_HOY}, 1)
                ON CONFLICT (usuario_id, dia) DO UPDATE SET busquedas = uso_diario.busquedas + 1
                WHERE CAST(:limite AS INTEGER) IS NULL OR uso_diario.busquedas < CAST(:limite AS INTEGER)
                RETURNING busquedas
            """),
            {"u": usuario["id"], "limite": limite},
        ).first()
    if fila is None:
        espera = _segundos_hasta_medianoche()
        if es_premium_cuenta:
            consejo = "Tu plan Premium permite hasta %d búsquedas al día." % limite
        else:
            consejo = "Con una membresía Premium puedes hacer hasta %d búsquedas al día." % config.BUSQUEDAS_DIARIAS_PREMIUM
        raise HTTPException(
            status_code=429,
            detail=(f"Llegaste al límite de {limite} búsquedas de hoy. {consejo} "
                    "El contador se reinicia a medianoche (hora de Colombia)."),
            headers={"Retry-After": str(espera)},
        )


def estado_cupo(conn, usuario: dict) -> dict:
    """Datos para que el frontend muestre la insignia Premium y cuánto le queda al usuario (se agrega a /auth/me).

    limite_diario None = sin límite de búsquedas (personal). limite_carritos y carritos_usados siempre vienen."""
    limite = _limite_diario(conn, usuario)
    usadas = conn.execute(
        text(f"SELECT COALESCE(SUM(busquedas), 0) FROM uso_diario WHERE usuario_id = :u AND dia = {_HOY}"),
        {"u": usuario["id"]},
    ).scalar()
    carritos = conn.execute(text("SELECT COUNT(*) FROM carritos WHERE usuario_id = :u"), {"u": usuario["id"]}).scalar()
    tope_carritos = limite_carritos(conn, usuario)
    return {
        "premium": es_premium(conn, usuario),
        "limite_diario": limite,                                        # None = sin límite
        "busquedas_hoy": int(usadas),
        "busquedas_restantes": None if limite is None else max(0, limite - int(usadas)),
        "limite_carritos": tope_carritos,
        "carritos_usados": int(carritos),
        "carritos_restantes": max(0, tope_carritos - int(carritos)),
    }
