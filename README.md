# Picksy

Aplicación web que compara precios de un producto en varias tiendas colombianas dentro de un presupuesto máximo. El usuario crea listas de productos con prioridad y el sistema elige qué comprar para gastar lo mínimo sin dejar por fuera lo más importante (problema de la mochila 0/1).

Sitio en línea: https://picksy.lat

## Tecnologías
- Backend: Python + FastAPI (puerto 8000)
- Frontend: HTML, CSS y JavaScript sin frameworks (puerto 5500)
- Base de datos: PostgreSQL
- Servidor: AWS EC2 con Nginx y HTTPS (Let's Encrypt)

## Cómo ejecutar
### Backend
```
cd Picksy_Backend
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env      (y completar tus datos)
python preparar_base.py     (crea las tablas)
uvicorn main:app --reload --port 8000
```
Para desarrollar sin enviar correos, pon `VERIFICAR_CORREO=0` en tu `.env`. En producción debe quedar en `1` (el registro exige un código que llega al correo).

### Frontend
Abrir `Picksy_Frontend/Picksy_Frontend/Picksy/index.html` con Live Server (puerto 5500).

### Pruebas automáticas
Usan una base de datos de prueba (el nombre debe contener `test`) y `VERIFICAR_CORREO=0`:
```
cd Picksy_Backend
pip install -r requirements-qa.txt
pytest qa
pytest test_api.py -m "not slow"
```

## Documentación
- Requisitos (ERS): `Picksy_ERS_Ingenieria_de_Requerimientos.docx`
- Procesos ISO/IEC/IEEE 15288: `Picksy_ISO_15288.docx`
- Documento completo del proyecto: `Picksy_Documento_Completo_del_Proyecto.docx`
- Guía de estudio por rol: `Picksy_Guia_de_Estudio_por_Rol.docx`
- Presentación: `Picksy_presentacion.pptx.pdf`
- Manual de operación del servidor: `Picksy_Backend/MANUAL_OPERACION.md`
- Roles y permisos: `Picksy_Backend/ROLES_Y_PERMISOS.md`

## Flujo de ramas
- `develop`: desarrollo
- `quality`: pruebas (QA)
- `main`: producción

Todo cambio entra por Pull Request: primero a `develop`, luego a `quality` (revisa QA) y al final a `main`.
