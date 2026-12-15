"""
Integración con Google Calendar.
Requiere: GOOGLE_CREDENTIALS_JSON (contenido del JSON de service account) y GOOGLE_CALENDAR_ID
"""
import os
import json
from datetime import date, datetime, timedelta

try:
    from google.oauth2 import service_account
    from googleapiclient.discovery import build
    GOOGLE_AVAILABLE = True
except ImportError:
    GOOGLE_AVAILABLE = False

SCOPES = [
    'https://www.googleapis.com/auth/calendar',
    'https://www.googleapis.com/auth/drive',
]
CALENDAR_ID = os.environ.get('GOOGLE_CALENDAR_ID', 'primary')

# Abreviaciones de sitios para el título del calendario
SITE_SHORT = {
    'Lago Mascardi':      'Masc',
    'Tres Reyes':         '3 Reyes',
    'Llao Llao':          'Llao',
    'Lago Nahuel Huapi':  'Nahuel',
    'Pampa Linda':        'P. Linda',
    'Colonia Suiza':      'Col. Suiza',
    'Lago Traful':        'Traful',
    'Lago Espejo':        'Espejo',
}

# Sitios que son siempre FD (no se muestra prefijo)
ALWAYS_FD = {'Lago Mascardi'}

# Nombres cortos de actividad (sin el prefijo FD/HD)
ACTIVITY_SHORT = {
    'FD Kayak y Trekking': 'Kayak y Trekking',
    'FD Kayak':            'Kayak',
    'MTB':                 'MTB',
    'Trekking':            'Trekking',
    'Navegación':          'Naveg',
    'HD Kayak':            'Kayak',
    'Montañas y Glaciares del Tronador': 'Tronador',
    'Rios y Lagos del Limay':            'Limay',
    'Navegacion Regular':  'Naveg',
    'Navegacion AC':       'Naveg AC',
    'Valle Asado':         'Valle Asado',
    'Valle Encantado Pollo':  'Valle Pollo',
    'Valle Encantado Trucha': 'Valle Trucha',
    'FD Trekking':         'Trekking',
    'FD Trekking Frey':    'Trekking Frey',
    'FD Trekking Bella Vista / Goye': 'Trekking Goye',
    'Bariloche Hiking':    'BRC Hiking',
    'Lagos y Cascadas del Manso': 'Cascadas Manso',
    'San Martin de los Andes':    'SMA',
}


def _evento_de_entrega(params: dict, dia: date) -> dict:
    """
    Evento para los productos sin planilla (Bariloche Discover): no tienen hora
    ni sitio, solo algo que entregar ese día, así que va como evento de día entero.
    """
    import generator
    from datetime import timedelta as _td
    actividad = params.get('activity') or ''
    pax = params.get('pax') or ''
    partes = [
        generator.detalle_sin_planilla(actividad),
        f"Pax: {pax}" if pax else '',
        f"Guía: {params.get('guide')}" if params.get('guide') else '',
        f"Nombre: {params.get('client')}" if params.get('client') else '',
        f"Agencia: {params.get('agency')}" if params.get('agency') else '',
        f"Hotel: {params.get('hotel')}" if params.get('hotel') else '',
    ]
    return {
        'summary': f"{actividad} x{pax}" if pax else actividad,
        'description': '\n'.join(p for p in partes if p),
        'start': {'date': dia.isoformat()},
        'end':   {'date': (dia + _td(days=1)).isoformat()},
        'colorId': '5',   # amarillo: se distingue de las salidas
    }


def _evento_backroads(s: dict) -> dict:
    """Un servicio de Backroads como evento de día entero: la planilla no tiene hora."""
    import sheets_service
    from datetime import timedelta as _td
    dia = s['fecha']
    pax = str(s.get('pax') or '').strip()
    personal = str(s.get('personal') or '').strip()
    titulo = ' · '.join(p for p in (f"Backroads {s.get('grupo') or ''}".strip(),
                                    s.get('actividad') or '') if p)
    if pax:
        titulo += f" x{pax}"
    detalle = sheets_service.backroads_detalle_texto(s)
    rotulo = ('Opciones' if sheets_service.backroads_acepta(s.get('servicio')) == 'opciones'
              else 'Restricciones')
    partes = [
        f"Servicio: {s.get('servicio')}" if s.get('servicio') else '',
        f"Pasajeros: {pax}" if pax else 'Pasajeros: sin cargar',
        f"Personal: {personal}" if personal else '',
        f"{rotulo}: {detalle}" if detalle else '',
    ]
    return {
        'summary': titulo,
        'description': '\n'.join(p for p in partes if p),
        'start': {'date': dia.isoformat()},
        'end':   {'date': (dia + _td(days=1)).isoformat()},
        'colorId': '7',   # celeste: los servicios de Backroads
    }


def guardar_backroads(s: dict, event_id: str = None) -> tuple:
    """
    Crea o actualiza el evento de un servicio de Backroads.
    Devuelve (id del evento, link). Si ya existía, lo actualiza en vez de duplicarlo.
    """
    if not os.environ.get('GOOGLE_CREDENTIALS_JSON') or not isinstance(s.get('fecha'), date):
        return None, None
    cuerpo = _evento_backroads(s)
    try:
        service = _get_service()
        if event_id:
            try:
                r = service.events().update(calendarId=CALENDAR_ID, eventId=event_id,
                                            body=cuerpo).execute()
                return r.get('id'), r.get('htmlLink')
            except Exception as e:
                print(f"[Calendar] El evento de Backroads ya no estaba ({e}), creo uno nuevo")
        r = service.events().insert(calendarId=CALENDAR_ID, body=cuerpo).execute()
        return r.get('id'), r.get('htmlLink')
    except Exception as e:
        print(f"[Calendar] Error con el servicio de Backroads: {e}")
        return None, None


def add_nota(dia: date, texto: str, pax=None, guide=None) -> tuple:
    """
    Anota algo suelto en el Calendar como evento de día entero: 'entregar orden'.
    Devuelve (id del evento, link) o (None, None).
    """
    if not os.environ.get('GOOGLE_CREDENTIALS_JSON') or not isinstance(dia, date):
        return None, None
    from datetime import timedelta as _td
    partes = [f"Pax: {pax}" if pax else '', f"Guía: {guide}" if guide else '']
    event = {
        'summary': texto,
        'description': '\n'.join(p for p in partes if p),
        'start': {'date': dia.isoformat()},
        'end':   {'date': (dia + _td(days=1)).isoformat()},
        'colorId': '8',   # gris: es una nota, no una salida
    }
    try:
        service = _get_service()
        result = service.events().insert(calendarId=CALENDAR_ID, body=event).execute()
        return result.get('id'), result.get('htmlLink')
    except Exception as e:
        print(f"[Calendar] Error al anotar: {e}")
        return None, None


def _build_cal_title(activity: str, site: str, pax, gtype: str) -> str:
    """Construye el título compacto para Google Calendar."""
    site_short = SITE_SHORT.get(site, site)
    act_short  = ACTIVITY_SHORT.get(activity, activity)
    prefix     = '' if site in ALWAYS_FD else ('HD ' if gtype == 'snacks' else 'FD ')
    return f"{prefix}{act_short} {site_short} x{pax}"


def _get_service():
    if not GOOGLE_AVAILABLE:
        raise RuntimeError("google-api-python-client no instalado")
    creds_json = os.environ.get('GOOGLE_CREDENTIALS_JSON')
    if not creds_json:
        raise RuntimeError("GOOGLE_CREDENTIALS_JSON no configurado")
    creds_info = json.loads(creds_json)
    creds = service_account.Credentials.from_service_account_info(
        creds_info, scopes=SCOPES
    )
    return build('calendar', 'v3', credentials=creds)


def test_connection() -> str:
    """Prueba la conexión con Google Calendar. Devuelve mensaje de éxito o error."""
    creds_json = os.environ.get('GOOGLE_CREDENTIALS_JSON')
    if not creds_json:
        return "❌ Variable GOOGLE_CREDENTIALS_JSON no encontrada en Railway."
    try:
        creds_info = json.loads(creds_json)
    except Exception as e:
        return f"❌ Error al parsear JSON de credenciales: {e}"
    try:
        creds = service_account.Credentials.from_service_account_info(creds_info, scopes=SCOPES)
        service = build('calendar', 'v3', credentials=creds)
        service.calendarList().list().execute()
        return f"✅ Conexión exitosa con Google Calendar. Calendar ID: {CALENDAR_ID}"
    except Exception as e:
        return f"❌ Error de conexión: {e}"


def add_excursion(params: dict) -> str | None:
    """
    Agrega la excursión al Google Calendar.
    Devuelve el link del evento o None si falla.
    """
    if not os.environ.get('GOOGLE_CREDENTIALS_JSON'):
        return None, None   # Calendar no configurado — silencioso

    excursion_date = params.get('date')
    if not isinstance(excursion_date, date):
        return None, None

    import generator
    if generator.sin_planilla(params.get('activity') or ''):
        try:
            service = _get_service()
            result = service.events().insert(
                calendarId=CALENDAR_ID,
                body=_evento_de_entrega(params, excursion_date)).execute()
            return result.get('id'), result.get('htmlLink')
        except Exception as e:
            print(f"[Calendar] Error: {e}")
            return None, None

    activity = params.get('activity', 'Excursión')
    site     = params.get('site', '')
    pax      = params.get('pax', '')
    guide    = params.get('guide', '')
    hora     = params.get('hora') or '09:00'
    gtype    = params.get('gastronomy_type', 'AC')

    # Parsear hora
    hora_clean = hora.replace('hs','').strip()
    try:
        h, m = hora_clean.split(':') if ':' in hora_clean else (hora_clean, '00')
        start_dt = datetime(excursion_date.year, excursion_date.month, excursion_date.day,
                            int(h), int(m))
    except Exception:
        start_dt = datetime(excursion_date.year, excursion_date.month, excursion_date.day, 9, 0)

    end_dt = start_dt + timedelta(hours=8 if gtype == 'AC' else 4)

    diet = params.get('dietary_restrictions')
    desc_parts = [
        f"Pax: {pax}",
        f"Guía: {guide}" if guide else '',
        f"Sitio: {site}" if site else '',
        f"Restricciones: {diet}" if diet else '',
    ]
    description = '\n'.join(p for p in desc_parts if p)

    event = {
        'summary': _build_cal_title(activity, site, pax, gtype),
        'description': description,
        'start': {'dateTime': start_dt.isoformat(), 'timeZone': 'America/Argentina/Buenos_Aires'},
        'end':   {'dateTime': end_dt.isoformat(),   'timeZone': 'America/Argentina/Buenos_Aires'},
        'colorId': '2',   # verde
    }

    try:
        service = _get_service()
        result  = service.events().insert(calendarId=CALENDAR_ID, body=event).execute()
        return result.get('id'), result.get('htmlLink')
    except Exception as e:
        print(f"[Calendar] Error: {e}")
        return None, None


def update_excursion(event_id: str, params: dict) -> bool:
    """Actualiza un evento existente en Google Calendar."""
    if not event_id or not os.environ.get('GOOGLE_CREDENTIALS_JSON'):
        return False

    excursion_date = params.get('date')
    if not isinstance(excursion_date, date):
        return False

    import generator
    if generator.sin_planilla(params.get('activity') or ''):
        try:
            service = _get_service()
            service.events().update(
                calendarId=CALENDAR_ID, eventId=event_id,
                body=_evento_de_entrega(params, excursion_date)).execute()
            return True
        except Exception as e:
            print(f"[Calendar] Error al actualizar: {e}")
            return False

    activity = params.get('activity', 'Excursión')
    site     = params.get('site', '')
    pax      = params.get('pax', '')
    guide    = params.get('guide', '')
    hora     = params.get('hora') or '09:00'
    gtype    = params.get('gastronomy_type', 'AC')

    hora_clean = hora.replace('hs', '').strip()
    try:
        h, m = hora_clean.split(':') if ':' in hora_clean else (hora_clean, '00')
        start_dt = datetime(excursion_date.year, excursion_date.month, excursion_date.day,
                            int(h), int(m))
    except Exception:
        start_dt = datetime(excursion_date.year, excursion_date.month, excursion_date.day, 9, 0)

    end_dt = start_dt + timedelta(hours=8 if gtype == 'AC' else 4)

    diet = params.get('dietary_restrictions')
    desc_parts = [
        f"Pax: {pax}",
        f"Guía: {guide}" if guide else '',
        f"Sitio: {site}" if site else '',
        f"Restricciones: {diet}" if diet else '',
    ]
    description = '\n'.join(p for p in desc_parts if p)

    event = {
        'summary': _build_cal_title(activity, site, pax, gtype),
        'description': description,
        'start': {'dateTime': start_dt.isoformat(), 'timeZone': 'America/Argentina/Buenos_Aires'},
        'end':   {'dateTime': end_dt.isoformat(),   'timeZone': 'America/Argentina/Buenos_Aires'},
        'colorId': '2',
    }

    try:
        service = _get_service()
        service.events().update(calendarId=CALENDAR_ID, eventId=event_id, body=event).execute()
        return True
    except Exception as e:
        print(f"[Calendar] Error al actualizar: {e}")
        return False



def delete_excursion(event_id: str) -> bool:
    """Borra un evento de Google Calendar (usado al cancelar una salida)."""
    if not event_id or not os.environ.get('GOOGLE_CREDENTIALS_JSON'):
        return False
    try:
        service = _get_service()
        service.events().delete(calendarId=CALENDAR_ID, eventId=event_id).execute()
        return True
    except Exception as e:
        print(f"[Calendar] Error al borrar: {e}")
        return False
