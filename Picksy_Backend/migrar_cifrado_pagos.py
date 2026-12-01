"""
migrar_cifrado_pagos.py - Cifra UNA vez los métodos de pago que se guardaron antes del cifrado.

Qué hace: para cada método de pago que todavía tenga los últimos 4 dígitos o el banco en claro, los guarda cifrados
(columna datos_cifrados), les pone un token opaco y borra los datos en claro. Se puede repetir sin problema (lo ya cifrado se salta).

Uso (en el servidor, con el entorno virtual activado y desde la carpeta del backend):
    python migrar_cifrado_pagos.py            # muestra cuántos hay y los cifra
    python migrar_cifrado_pagos.py --solo-contar
    python migrar_cifrado_pagos.py --deshacer     # vuelve a dejar los datos en claro (solo si hay que volver al backend anterior)
"""
import sys

from sqlalchemy import text

import cifrado
import pasarela_simulada
from database import engine


def deshacer() -> int:
    """Para volver a una versión del backend SIN cifrado: descifra y deja ultimos4 y banco como antes."""
    with engine.begin() as conn:
        filas = conn.execute(text("SELECT id, datos_cifrados FROM metodos_pago WHERE datos_cifrados IS NOT NULL FOR UPDATE")).all()
        for f in filas:
            d = cifrado.descifrar_datos(f.datos_cifrados)
            conn.execute(text("UPDATE metodos_pago SET ultimos4 = :u, banco = :b, datos_cifrados = NULL WHERE id = :id"),
                         {"u": d.get("ultimos4"), "b": d.get("banco"), "id": f.id})
        print(f"Descifrados: {len(filas)} método(s).")
    return 0


def main() -> int:
    if "--deshacer" in sys.argv:
        return deshacer()
    solo_contar = "--solo-contar" in sys.argv
    with engine.begin() as conn:
        filas = conn.execute(
            text("SELECT id, ultimos4, banco FROM metodos_pago WHERE datos_cifrados IS NULL ORDER BY id FOR UPDATE")
        ).all()
        print(f"Métodos de pago sin cifrar: {len(filas)}")
        if solo_contar or not filas:
            return 0
        for f in filas:
            conn.execute(
                text("""UPDATE metodos_pago SET datos_cifrados = :c, token = COALESCE(token, :t), ultimos4 = NULL, banco = NULL
                        WHERE id = :id"""),
                {"c": cifrado.cifrar_datos({"ultimos4": (f.ultimos4 or "").strip() or None, "banco": f.banco}),
                 "t": pasarela_simulada.nuevo_token(), "id": f.id},
            )
        print(f"Listo: {len(filas)} método(s) cifrado(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
