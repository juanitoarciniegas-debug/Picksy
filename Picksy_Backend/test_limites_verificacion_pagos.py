"""
Pruebas de los cambios de la versión 7 del backend (ERS v1.1, RF-18 y lo pedido por el informe del equipo):
  1. Verificación del correo antes de crear la cuenta (se acabaron las cuentas con correos que no existen).
  2. Límites por plan: normal 5 carritos y 10 búsquedas al día; premium 50 carritos y 100 búsquedas al día.
  3. Pagos simulados: tarjetas de prueba que se aprueban o se rechazan, y datos del método de pago cifrados.

Ubicación: Picksy_Backend/test_limites_verificacion_pagos.py
Ejecutar:  pytest test_limites_verificacion_pagos.py -v      (con DB_NAME de una base de PRUEBA, por ejemplo picksy_test)
No envía correos de verdad: se intercepta correos.enviar. Los usuarios de prueba (v7_xxxx@test.com) se borran al terminar.
"""
import os
import re
import uuid

import psycopg2
import pyotp
import pytest
from dotenv import load_dotenv
from fastapi import HTTPException
from fastapi.testclient import TestClient

import cifrado
import config
import correos
import limitador
import roles
import verificacion_correo
from main import app

load_dotenv()
client = TestClient(app)
CLAVE = "Prueba1234"
USUARIOS = []


def _db(sql, params=None):
    con = psycopg2.connect(dbname=os.getenv("DB_NAME"), user=os.getenv("DB_USER"), password=os.getenv("DB_PASSWORD"),
                           host=os.getenv("DB_HOST"), port=os.getenv("DB_PORT"))
    try:
        with con, con.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchall() if cur.description else None
    finally:
        con.close()


@pytest.fixture(scope="module", autouse=True)
def _seguridad_y_limpieza():
    if "test" not in (os.getenv("DB_NAME") or "").lower():
        pytest.exit("DETENIDO: DB_NAME no parece una base de pruebas (debe contener 'test').", returncode=3)
    yield
    for correo in USUARIOS:
        _db("DELETE FROM usuarios WHERE correo = %s", (correo,))
        _db("DELETE FROM verificaciones_correo WHERE correo = %s", (correo,))
        _db("DELETE FROM registros_pendientes WHERE correo = %s", (correo,))


@pytest.fixture(autouse=True)
def _limpio(monkeypatch):
    limitador.reiniciar()
    # Por defecto las pruebas crean cuentas sin pasar por el código del correo; las de verificación lo activan.
    monkeypatch.setattr(config, "VERIFICAR_CORREO", False)
    # Sin consultar el DNS real: los dominios de prueba (test.com) no tienen por qué existir.
    monkeypatch.setattr(verificacion_correo, "dominio_valido",
                        lambda correo: correo.rsplit("@", 1)[-1] not in verificacion_correo.DOMINIOS_DESECHABLES)
    yield


@pytest.fixture
def correos_enviados(monkeypatch):
    enviados = []
    monkeypatch.setattr(correos, "enviar", lambda destino, asunto, texto, html_cuerpo=None:
                        enviados.append({"para": destino, "asunto": asunto, "texto": texto, "html": html_cuerpo or ""}))
    return enviados


def _correo_nuevo():
    correo = f"v7_{uuid.uuid4().hex[:8]}@test.com"
    USUARIOS.append(correo)
    return correo


def _crear_cuenta(rol="usuario"):
    correo = _correo_nuevo()
    # el correo ya aparece verificado (así sirve con la verificación activada o apagada)
    _db("""INSERT INTO verificaciones_correo (correo, codigo_huella, expira_en, verificado_en) VALUES (%s, 'x', NOW(), NOW())
           ON CONFLICT (correo) DO UPDATE SET verificado_en = NOW()""", (correo,))
    r1 = client.post("/auth/registro", json={"correo": correo, "contrasena": CLAVE})
    assert r1.status_code == 201, r1.text
    secreto = r1.json()["secreto"]
    r2 = client.post("/auth/registro/confirmar", json={"token_registro": r1.json()["token_registro"],
                                                       "codigo": pyotp.TOTP(secreto).now()})
    assert r2.status_code == 201, r2.text
    if rol != "usuario":
        _db("UPDATE usuarios SET rol = %s WHERE correo = %s", (rol, correo))
    r = client.post("/auth/login", json={"correo": correo, "contrasena": CLAVE})
    _db("UPDATE usuarios SET totp_ultimo_paso = 0 WHERE correo = %s", (correo,))
    r3 = client.post("/auth/2fa/login", json={"token_2fa": r.json()["token_2fa"], "codigo": pyotp.TOTP(secreto).now()})
    assert r3.status_code == 200, r3.text
    uid = _db("SELECT id FROM usuarios WHERE correo = %s", (correo,))[0][0]
    return {"correo": correo, "id": uid, "cab": {"Authorization": f"Bearer {r3.json()['token']}"}}


def _carritos(cab, cuantos):
    estados = []
    for i in range(cuantos):
        estados.append(client.post("/carritos", json={"nombre": f"c{i}", "presupuesto": 100000}, headers=cab).status_code)
    return estados


# ================================================================= 1. VERIFICACIÓN DEL CORREO
@pytest.fixture
def con_verificacion(monkeypatch):
    monkeypatch.setattr(config, "VERIFICAR_CORREO", True)
    monkeypatch.setattr(config, "CODIGO_CORREO_ESPERA_SEG", 0)   # sin espera entre envíos, salvo en la prueba que la mide


def _pedir_codigo(correo, correos_enviados):
    r = client.post("/auth/registro/enviar-codigo", json={"correo": correo})
    assert r.status_code == 200, r.text
    mail = [c for c in correos_enviados if c["para"] == correo][-1]
    return re.search(r"\b(\d{6})\b", mail["texto"]).group(1)


def test_sin_verificar_el_registro_se_rechaza_con_403(con_verificacion):
    r = client.post("/auth/registro", json={"correo": _correo_nuevo(), "contrasena": CLAVE})
    assert r.status_code == 403
    assert "verificar tu correo" in r.json()["detail"]


def test_flujo_completo_codigo_correcto_permite_registrarse(con_verificacion, correos_enviados):
    correo = _correo_nuevo()
    codigo = _pedir_codigo(correo, correos_enviados)
    # pedir el código NO verifica el correo
    assert client.post("/auth/registro", json={"correo": correo, "contrasena": CLAVE}).status_code == 403
    r = client.post("/auth/registro/verificar-correo", json={"correo": correo, "codigo": codigo})
    assert r.status_code == 200 and r.json()["verificado"] is True
    r1 = client.post("/auth/registro", json={"correo": correo, "contrasena": CLAVE})
    assert r1.status_code == 201, r1.text
    r2 = client.post("/auth/registro/confirmar", json={"token_registro": r1.json()["token_registro"],
                                                       "codigo": pyotp.TOTP(r1.json()["secreto"]).now()})
    assert r2.status_code == 201
    # al terminar el registro la verificación se borra
    assert _db("SELECT 1 FROM verificaciones_correo WHERE correo = %s", (correo,)) == []


def test_la_verificacion_es_de_ese_correo_y_no_de_otro(con_verificacion, correos_enviados):
    a, b = _correo_nuevo(), _correo_nuevo()
    codigo = _pedir_codigo(a, correos_enviados)
    assert client.post("/auth/registro/verificar-correo", json={"correo": a, "codigo": codigo}).status_code == 200
    assert client.post("/auth/registro", json={"correo": b, "contrasena": CLAVE}).status_code == 403
    # el código de A tampoco sirve para B
    _pedir_codigo(b, correos_enviados)
    assert client.post("/auth/registro/verificar-correo", json={"correo": b, "codigo": codigo}).status_code == 400


def test_codigo_incorrecto_cuenta_intentos_y_se_anula(con_verificacion, correos_enviados):
    correo = _correo_nuevo()
    codigo = _pedir_codigo(correo, correos_enviados)
    mal = "000000" if codigo != "000000" else "111111"
    for esperado in (4, 3, 2, 1):
        r = client.post("/auth/registro/verificar-correo", json={"correo": correo, "codigo": mal})
        assert r.status_code == 400 and f"Te quedan {esperado}" in r.json()["detail"]
    r = client.post("/auth/registro/verificar-correo", json={"correo": correo, "codigo": mal})
    assert r.status_code == 400 and "Demasiados intentos" in r.json()["detail"]
    # ya anulado: ni siquiera el código bueno sirve
    assert client.post("/auth/registro/verificar-correo", json={"correo": correo, "codigo": codigo}).status_code == 400


def test_el_codigo_sirve_una_sola_vez(con_verificacion, correos_enviados):
    correo = _correo_nuevo()
    codigo = _pedir_codigo(correo, correos_enviados)
    assert client.post("/auth/registro/verificar-correo", json={"correo": correo, "codigo": codigo}).status_code == 200
    assert client.post("/auth/registro/verificar-correo", json={"correo": correo, "codigo": codigo}).status_code == 400


def test_codigo_vencido_se_rechaza(con_verificacion, correos_enviados):
    correo = _correo_nuevo()
    codigo = _pedir_codigo(correo, correos_enviados)
    _db("UPDATE verificaciones_correo SET expira_en = NOW() - INTERVAL '1 minute' WHERE correo = %s", (correo,))
    r = client.post("/auth/registro/verificar-correo", json={"correo": correo, "codigo": codigo})
    assert r.status_code == 400 and "venció" in r.json()["detail"]


def test_reenvio_exige_esperar_y_tiene_tope_por_hora(con_verificacion, correos_enviados, monkeypatch):
    monkeypatch.setattr(config, "CODIGO_CORREO_ESPERA_SEG", 60)
    correo = _correo_nuevo()
    _pedir_codigo(correo, correos_enviados)
    r = client.post("/auth/registro/enviar-codigo", json={"correo": correo})
    assert r.status_code == 429 and int(r.headers["Retry-After"]) > 0
    # sin espera, el tope de envíos por hora (5) frena el sexto
    monkeypatch.setattr(config, "CODIGO_CORREO_ESPERA_SEG", 0)
    for _ in range(4):
        assert client.post("/auth/registro/enviar-codigo", json={"correo": correo}).status_code == 200
    r = client.post("/auth/registro/enviar-codigo", json={"correo": correo})
    assert r.status_code == 429 and "demasiados códigos" in r.json()["detail"].lower()


def test_en_la_base_solo_queda_la_huella_del_codigo(con_verificacion, correos_enviados):
    correo = _correo_nuevo()
    codigo = _pedir_codigo(correo, correos_enviados)
    huella = _db("SELECT codigo_huella FROM verificaciones_correo WHERE correo = %s", (correo,))[0][0]
    assert codigo not in huella and len(huella) == 64


def test_un_correo_con_cuenta_se_rechaza_y_no_se_manda_codigo(con_verificacion, correos_enviados):
    u = _crear_cuenta()
    correos_enviados.clear()
    r = client.post("/auth/registro/enviar-codigo", json={"correo": u["correo"]})
    assert r.status_code == 409 and correos_enviados == []


def test_correos_desechables_y_dominios_inexistentes_se_rechazan(con_verificacion, monkeypatch):
    monkeypatch.undo()   # vuelve a usar la función real de dominio_valido
    monkeypatch.setattr(config, "VERIFICAR_CORREO", True)
    r = client.post("/auth/registro/enviar-codigo", json={"correo": "alguien@mailinator.com"})
    assert r.status_code == 422 and "no parece existir" in r.json()["detail"]
    import dns.resolver

    def _no_existe(self, *a, **k):
        raise dns.resolver.NXDOMAIN()
    monkeypatch.setattr(dns.resolver.Resolver, "resolve", _no_existe)
    assert verificacion_correo.dominio_valido("x@dominio-que-no-existe-picksy.com") is False
    # si el DNS no responde (sin internet) se deja pasar: el código por correo sigue siendo la barrera
    def _sin_red(self, *a, **k):
        raise dns.resolver.NoNameservers()
    monkeypatch.setattr(dns.resolver.Resolver, "resolve", _sin_red)
    assert verificacion_correo.dominio_valido("x@gmail.com") is True


def test_con_verificacion_apagada_el_registro_funciona_como_antes():
    assert config.VERIFICAR_CORREO is False
    assert _crear_cuenta()["id"] > 0


# ================================================================= 2. LÍMITES POR PLAN
def test_usuario_normal_solo_puede_tener_5_carritos():
    u = _crear_cuenta()
    assert _carritos(u["cab"], 6) == [201, 201, 201, 201, 201, 409]
    detalle = client.post("/carritos", json={"nombre": "x", "presupuesto": 5000}, headers=u["cab"]).json()["detail"]
    assert "máximo de 5 carritos" in detalle and "50" in detalle   # menciona Premium


def test_premium_puede_tener_50_carritos_y_no_51():
    u = _crear_cuenta("premium")
    estados = _carritos(u["cab"], 51)
    assert estados[:50] == [201] * 50 and estados[50] == 409


def test_una_membresia_vigente_sube_el_limite_de_carritos_aunque_el_rol_sea_usuario():
    u = _crear_cuenta()
    assert _carritos(u["cab"], 5) == [201] * 5
    assert _carritos(u["cab"], 1) == [409]
    _db("INSERT INTO membresias (usuario_id, plan, vence_en) VALUES (%s, 'mensual', NOW() + INTERVAL '10 days')", (u["id"],))
    assert _carritos(u["cab"], 1) == [201]   # ahora ya es premium: puede pasar de 5
    _db("UPDATE membresias SET vence_en = NOW() - INTERVAL '1 day' WHERE usuario_id = %s", (u["id"],))
    assert _carritos(u["cab"], 1) == [409]   # membresía vencida: vuelve al límite normal (ya tiene 6)


def test_los_carritos_que_ya_existian_no_se_borran_si_baja_el_limite():
    u = _crear_cuenta()
    _db("INSERT INTO carritos (usuario_id, nombre, presupuesto) SELECT %s, 'v'||g, 1000 FROM generate_series(1, 8) g", (u["id"],))
    assert len(client.get("/carritos", headers=u["cab"]).json()) == 8
    assert _carritos(u["cab"], 1) == [409]


@pytest.mark.parametrize("rol,limite_busq,limite_carr,premium", [
    ("usuario", 10, 5, False), ("premium", 100, 50, True),
    ("soporte", None, 50, False), ("analista", None, 50, False), ("moderador_tiendas", None, 50, False), ("admin", None, 50, False),
])
def test_me_informa_los_limites_de_cada_plan(rol, limite_busq, limite_carr, premium):
    u = _crear_cuenta(rol)
    me = client.get("/auth/me", headers=u["cab"]).json()
    assert me["limite_diario"] == limite_busq and me["limite_carritos"] == limite_carr and me["premium"] is premium
    assert me["carritos_usados"] == 0 and me["busquedas_hoy"] == 0


def _gastar(usuario_id, n):
    _db("""INSERT INTO uso_diario (usuario_id, dia, busquedas) VALUES (%s, (NOW() AT TIME ZONE 'America/Bogota')::date, %s)
           ON CONFLICT (usuario_id, dia) DO UPDATE SET busquedas = EXCLUDED.busquedas""", (usuario_id, n))


def test_usuario_normal_10_busquedas_la_11_da_429_con_retry_after():
    u = _crear_cuenta()
    yo = {"id": u["id"], "rol": "usuario"}
    for _ in range(10):
        roles.consumir_busqueda(yo)
    with pytest.raises(HTTPException) as e:
        roles.consumir_busqueda(yo)
    assert e.value.status_code == 429 and int(e.value.headers["Retry-After"]) > 0
    assert "10 búsquedas" in e.value.detail and "100" in e.value.detail   # menciona el tope premium
    me = client.get("/auth/me", headers=u["cab"]).json()
    assert (me["busquedas_hoy"], me["busquedas_restantes"]) == (10, 0)


def test_premium_100_busquedas_la_101_da_429():
    u = _crear_cuenta("premium")
    yo = {"id": u["id"], "rol": "premium"}
    _gastar(u["id"], 99)
    roles.consumir_busqueda(yo)                     # la 100: pasa
    with pytest.raises(HTTPException) as e:
        roles.consumir_busqueda(yo)                 # la 101: 429
    assert e.value.status_code == 429 and "100 búsquedas" in e.value.detail


def test_el_personal_no_tiene_limite_de_busquedas():
    u = _crear_cuenta("admin")
    _gastar(u["id"], 5000)
    roles.consumir_busqueda({"id": u["id"], "rol": "admin"})


def test_el_contador_se_reinicia_cada_dia():
    u = _crear_cuenta()
    _db("""INSERT INTO uso_diario (usuario_id, dia, busquedas) VALUES (%s, (NOW() AT TIME ZONE 'America/Bogota')::date - 1, 10)""", (u["id"],))
    roles.consumir_busqueda({"id": u["id"], "rol": "usuario"})   # ayer gastó 10, hoy empieza de cero


def test_los_limites_se_pueden_cambiar_desde_la_configuracion(monkeypatch):
    u = _crear_cuenta()
    monkeypatch.setattr(config, "CARRITOS_USUARIO", 2)
    assert _carritos(u["cab"], 3) == [201, 201, 409]


# ================================================================= 3. PAGOS SIMULADOS Y CIFRADOS
def _tarjeta(cab, ultimos4="4242", **extra):
    cuerpo = {"tipo": "tarjeta_credito", "alias": "Mi tarjeta", "marca": "Visa", "ultimos4": ultimos4, **extra}
    r = client.post("/pagos/metodos", json=cuerpo, headers=cab)
    assert r.status_code == 201, r.text
    return r.json()


def _pagar(cab, metodo_id, plan="mensual"):
    r = client.post("/pagos", json={"plan": plan, "metodo_id": metodo_id}, headers=cab)
    assert r.status_code == 201, r.text
    return r.json()


def test_los_datos_del_metodo_se_guardan_cifrados(correos_enviados):
    u = _crear_cuenta()
    m = _tarjeta(u["cab"], "4242")
    fila = _db("SELECT ultimos4, banco, token, datos_cifrados FROM metodos_pago WHERE id = %s", (m["id"],))[0]
    assert fila[0] is None and fila[1] is None                  # nada en claro
    assert fila[2].startswith("tok_sim_") and "4242" not in fila[3]
    assert cifrado.descifrar_datos(fila[3])["ultimos4"] == "4242"
    # la API sigue mostrando lo de siempre
    lista = client.get("/pagos/metodos", headers=u["cab"]).json()
    assert lista[0]["ultimos4"] == "4242" and lista[0]["descripcion"] == "Visa crédito ••••4242"


def test_pse_cifra_el_banco(correos_enviados):
    u = _crear_cuenta()
    r = client.post("/pagos/metodos", json={"tipo": "pse", "alias": "Mi PSE", "banco": "Bancolombia"}, headers=u["cab"])
    assert r.status_code == 201
    cif = _db("SELECT banco, datos_cifrados FROM metodos_pago WHERE id = %s", (r.json()["id"],))[0]
    assert cif[0] is None and "Bancolombia" not in cif[1]
    assert client.get("/pagos/metodos", headers=u["cab"]).json()[0]["banco"] == "Bancolombia"


def test_el_servidor_rechaza_un_numero_de_tarjeta_completo():
    u = _crear_cuenta()
    r = client.post("/pagos/metodos", json={"tipo": "tarjeta_credito", "alias": "x", "marca": "Visa",
                                            "ultimos4": "4242424242424242"}, headers=u["cab"])
    assert r.status_code == 422


def test_tarjeta_aprobada_activa_la_membresia_y_firma_el_pago(correos_enviados):
    u = _crear_cuenta()
    m = _tarjeta(u["cab"], "4242")
    p = _pagar(u["cab"], m["id"])
    r = client.post(f"/pagos/{p['id']}/confirmar", headers=u["cab"])
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["estado"] == "pagado" and d["autorizacion"].startswith("SIM-")
    firma, ref, valor = _db("SELECT firma, referencia, valor FROM pagos_membresia WHERE id = %s", (p["id"],))[0]
    assert cifrado.firma_valida(firma, ref, u["id"], valor, "pagado", d["autorizacion"])
    assert not cifrado.firma_valida(firma, ref, u["id"], valor + 1, "pagado", d["autorizacion"])   # alterar el valor se detecta
    assert client.get("/pagos/membresia", headers=u["cab"]).json()["activa"] is True
    assert client.get("/auth/me", headers=u["cab"]).json()["limite_diario"] == 100   # ya es premium


@pytest.mark.parametrize("ultimos4,texto", [
    ("0002", "rechazó la tarjeta"), ("9995", "fondos"), ("0069", "vencida"), ("0127", "CVV"), ("0119", "procesar"),
])
def test_tarjetas_de_prueba_que_se_rechazan(ultimos4, texto, correos_enviados):
    u = _crear_cuenta()
    m = _tarjeta(u["cab"], ultimos4)
    p = _pagar(u["cab"], m["id"])
    r = client.post(f"/pagos/{p['id']}/confirmar", headers=u["cab"])
    assert r.status_code == 402 and texto in r.json()["detail"]
    historial = client.get("/pagos", headers=u["cab"]).json()
    assert historial[0]["estado"] == "rechazado" and texto in historial[0]["motivo"]
    assert client.get("/pagos/membresia", headers=u["cab"]).json()["activa"] is False   # no se activó nada
    assert any("no aprobado" in c["asunto"].lower() for c in correos_enviados)
    # un pago rechazado no se puede volver a confirmar: hay que iniciar uno nuevo
    assert client.post(f"/pagos/{p['id']}/confirmar", headers=u["cab"]).status_code == 409


def test_despues_de_un_rechazo_se_puede_pagar_con_otra_tarjeta(correos_enviados):
    u = _crear_cuenta()
    mala, buena = _tarjeta(u["cab"], "0002"), _tarjeta(u["cab"], "4242")
    p1 = _pagar(u["cab"], mala["id"])
    assert client.post(f"/pagos/{p1['id']}/confirmar", headers=u["cab"]).status_code == 402
    p2 = _pagar(u["cab"], buena["id"])
    assert client.post(f"/pagos/{p2['id']}/confirmar", headers=u["cab"]).status_code == 200


def test_pse_siempre_se_aprueba(correos_enviados):
    u = _crear_cuenta()
    m = client.post("/pagos/metodos", json={"tipo": "pse", "alias": "PSE", "banco": "Davivienda"}, headers=u["cab"]).json()
    p = _pagar(u["cab"], m["id"])
    assert client.post(f"/pagos/{p['id']}/confirmar", headers=u["cab"]).status_code == 200


def test_un_metodo_guardado_antes_del_cifrado_sigue_funcionando_y_se_migra(correos_enviados):
    u = _crear_cuenta()
    mid = _db("""INSERT INTO metodos_pago (usuario_id, tipo, alias, marca, ultimos4, predeterminado)
                 VALUES (%s, 'tarjeta_credito', 'Vieja', 'Visa', '9995', TRUE) RETURNING id""", (u["id"],))[0][0]
    lista = client.get("/pagos/metodos", headers=u["cab"]).json()
    assert lista[0]["ultimos4"] == "9995"                      # se lee en claro, como antes
    import migrar_cifrado_pagos
    assert migrar_cifrado_pagos.main() == 0
    fila = _db("SELECT ultimos4, datos_cifrados, token FROM metodos_pago WHERE id = %s", (mid,))[0]
    assert fila[0] is None and fila[1] and fila[2].startswith("tok_sim_")
    assert client.get("/pagos/metodos", headers=u["cab"]).json()[0]["ultimos4"] == "9995"   # igual que antes
    p = _pagar(u["cab"], mid)
    assert client.post(f"/pagos/{p['id']}/confirmar", headers=u["cab"]).status_code == 402   # 9995 = fondos insuficientes


def test_sin_clave_de_cifrado_no_se_guarda_nada_en_claro(monkeypatch):
    u = _crear_cuenta()
    monkeypatch.setattr(config, "PAGOS_CLAVE", "")
    monkeypatch.setattr(config, "TOTP_CLAVE", "")
    cifrado.limpiar_cache()
    try:
        with pytest.raises(cifrado.SinClaveDeCifrado):
            cifrado.cifrar_datos({"ultimos4": "4242"})
    finally:
        monkeypatch.undo()
        cifrado.limpiar_cache()
