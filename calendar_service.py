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
    'Bariloche Hiking con Almuerzo Campestre': 'BRC Hiking + almuerzo campestre',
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
    titulo = f"{actividad} x{pax}" if pax else actividad
    grupo = (params.get('client') or params.get('agency') or '').strip()
    return {
        'summary': f"{grupo} · {titulo}" if grupo else titulo,
        'description': '\n'.join(p for p in partes if p),
        'start': {'date': dia.isoformat()},
        'end':   {'date': (dia + _td(days=1)).isoformat()},
        'colorId': '5',   # amarillo: se distingue de las salidas
    }


def _backroads_actividad(actividad: str) -> str:
    """'Pampa Linda' → 'TREKKING PAMPA LINDA' si el bot ya sabe el tipo; si no, en mayúsculas."""
    import sheets_service
    nombrar = getattr(sheets_service, 'backroads_actividad_despachos', None)
    if nombrar:
        return nombrar(actividad)
    return (actividad or '').strip().upper()


def _backroads_link() -> str:
    """El link a la planilla de Backroads, de donde sale el servicio."""
    import sheets_service
    planilla_id = sheets_service._id_backroads()
    return f"https://docs.google.com/spreadsheets/d/{planilla_id}/edit" if planilla_id else ''


# Si todavía no se sabe a qué hora se despacha, el evento va a esta hora y lo dice
BACKROADS_DURACION_MIN = 30


def _evento_backroads(s: dict) -> dict:
    """
    Un servicio de Backroads como tarea a la hora del despacho (no de día entero).
    La hora es solo la que se mandó por Telegram; sin hora no se arma el evento.
    """
    import sheets_service
    from datetime import timedelta as _td
    dia = s['fecha']
    pax = str(s.get('pax') or '').strip()
    personal = str(s.get('personal') or '').strip()
    grupo = f"Backroads {s.get('grupo') or ''}".strip()
    actividad = _backroads_actividad(s.get('actividad'))
    hora = s.get('hora_entrega')
    titulo = ' · '.join(p for p in (grupo, actividad) if p)
    if pax:
        titulo += f" x{pax}"
    detalle = sheets_service.backroads_detalle_texto(s)
    rotulo = ('Opciones' if sheets_service.backroads_acepta(s.get('servicio')) == 'opciones'
              else 'Restricciones')
    if pax and personal:
        gente = f"Pax: {pax} + {personal} personal"
    elif pax:
        gente = f"Pax: {pax}"
    elif personal:
        gente = f"Pax: sin cargar · Personal: {personal}"
    else:
        gente = "Pax: sin cargar"
    link = _backroads_link()
    partes = [
        f"Despacho: {hora}",
        f"Grupo: {grupo}",
        f"Actividad: {actividad}" if actividad else '',
        gente,
        f"Comida: {sheets_service.backroads_despacho_texto(s)}" if s.get('servicio') else '',
        f"{rotulo}: {detalle}" if detalle else '',
        f"\nPlanilla de Backroads: {link}" if link else '',
    ]
    inicio = _hora_inicio({'hora': hora}, dia)
    return {
        'summary': titulo,
        'description': '\n'.join(p for p in partes if p),
        'start': {'dateTime': inicio.isoformat(), 'timeZone': 'America/Argentina/Buenos_Aires'},
        'end':   {'dateTime': (inicio + _td(minutes=BACKROADS_DURACION_MIN)).isoformat(),
                  'timeZone': 'America/Argentina/Buenos_Aires'},
        'colorId': '7',   # celeste: los servicios de Backroads
    }


def guardar_backroads(s: dict, event_id: str = None) -> tuple:
    """
    Crea o actualiza el evento de un servicio de Backroads.
    Devuelve (id del evento, link). Si ya existía, lo actualiza en vez de duplicarlo.
    """
    if not os.environ.get('GOOGLE_CREDENTIALS_JSON') or not isinstance(s.get('fecha'), date):
        return None, None
    if not s.get('hora_entrega'):
        return None, None      # sin hora de entrega no va al Calendar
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


def _sin_tildes(texto: str) -> str:
    import unicodedata
    texto = unicodedata.normalize('NFKD', str(texto or '').lower())
    return ''.join(c for c in texto if not unicodedata.combining(c))


def backroads_eventos(desde: date) -> list:
    """
    Los eventos de Backroads que ya están en el Calendar desde una fecha
    (los que puso el bot: el título empieza con "Backroads").
    Cada uno trae id, día, si es de día entero, título y descripción.
    """
    if not os.environ.get('GOOGLE_CREDENTIALS_JSON') or not isinstance(desde, date):
        return []
    service = _get_service()
    time_min = datetime(desde.year, desde.month, desde.day).isoformat() + '-03:00'
    eventos, token = [], None
    while True:
        r = service.events().list(calendarId=CALENDAR_ID, q='Backroads', timeMin=time_min,
                                  singleEvents=True, maxResults=250,
                                  pageToken=token).execute()
        for ev in r.get('items', []):
            if ev.get('status') == 'cancelled':
                continue
            if not (ev.get('summary') or '').startswith('Backroads'):
                continue
            inicio = ev.get('start') or {}
            texto_dia = inicio.get('date') or (inicio.get('dateTime') or '')[:10]
            try:
                dia = date.fromisoformat(texto_dia)
            except ValueError:
                continue
            eventos.append({
                'id': ev['id'],
                'dia': dia,
                'dia_entero': 'date' in inicio,
                'creado': ev.get('created') or '',
                'summary': ev.get('summary') or '',
                'description': ev.get('description') or '',
            })
        token = r.get('nextPageToken')
        if not token:
            return eventos


def backroads_buscar(eventos: list, s: dict, usados: set = None):
    """
    El evento que ya había para un servicio de Backroads: mismo día y misma
    actividad. Sirve cuando el bot no tiene guardado el id (o cambió el grupo
    en la planilla), así lo corrige en vez de poner otro al lado.
    Prefiere el que además nombra al mismo grupo. Devuelve el id o None.
    """
    usados = usados if usados is not None else set()
    fecha = s.get('fecha')
    actividades = {_sin_tildes(a) for a in (s.get('actividad'),
                                             _backroads_actividad(s.get('actividad'))) if a}
    grupo = _sin_tildes(s.get('grupo'))
    candidatos = []
    for ev in eventos:
        if ev['id'] in usados or ev['dia'] != fecha:
            continue
        texto = _sin_tildes(ev['summary'] + '\n' + ev['description'])
        if actividades and not any(a in texto for a in actividades):
            continue
        candidatos.append((grupo and grupo in texto, ev['dia_entero'], ev['id']))
    if not candidatos:
        return None
    candidatos.sort(reverse=True)
    return candidatos[0][2]


def backroads_creados_entre(desde: date, creados_desde, creados_hasta) -> list:
    """
    Los eventos de Backroads (desde una fecha) que se crearon en esa ventana de
    tiempo y siguen sin hora: el título todavía dice "hora a confirmar". Si alguien
    le puso la hora por Telegram después, el título cambió y no entra.
    """
    from datetime import datetime as _dt
    elegidos = []
    for ev in backroads_eventos(desde):
        try:
            creado = _dt.fromisoformat(ev['creado'].replace('Z', '+00:00'))
        except (ValueError, AttributeError):
            continue
        if not (creados_desde <= creado <= creados_hasta):
            continue
        if 'hora a confirmar' not in ev['summary'].lower():
            continue
        elegidos.append(ev)
    return elegidos


def eventos_del_dia(dia: date) -> list:
    """
    Los eventos del Calendar de un día: id, título, descripción, hora y si los puso
    el bot (los crea la cuenta de servicio). Sin Calendar configurado, lista vacía.
    """
    if not os.environ.get('GOOGLE_CREDENTIALS_JSON') or not isinstance(dia, date):
        return []
    service = _get_service()
    desde = datetime(dia.year, dia.month, dia.day).isoformat() + '-03:00'
    hasta = (datetime(dia.year, dia.month, dia.day) + timedelta(days=1)).isoformat() + '-03:00'
    eventos, token = [], None
    while True:
        r = service.events().list(calendarId=CALENDAR_ID, timeMin=desde, timeMax=hasta,
                                  singleEvents=True, maxResults=250, pageToken=token).execute()
        for ev in r.get('items', []):
            if ev.get('status') == 'cancelled':
                continue
            inicio = ev.get('start') or {}
            texto_dia = inicio.get('date') or (inicio.get('dateTime') or '')[:10]
            if texto_dia != dia.isoformat():
                continue          # empieza otro día (de varios días o de la noche anterior)
            creador = ((ev.get('creator') or {}).get('email') or '').lower()
            eventos.append({
                'id': ev['id'],
                'summary': ev.get('summary') or '',
                'description': ev.get('description') or '',
                'hora': (inicio.get('dateTime') or '')[11:16],
                'del_bot': creador.endswith('gserviceaccount.com'),
            })
        token = r.get('nextPageToken')
        if not token:
            return eventos


def borrar_eventos(ids: list) -> list:
    """Borra esos eventos del Calendar. Devuelve los ids que pudo borrar."""
    return [i for i in ids if delete_excursion(i)]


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


def add_bl_personal(dia: date, cantidad, nombre: str = None, guide=None,
                    hora_entrega=None, pax=None) -> tuple:
    """
    Un despacho de box lunch del personal (y del servicio, si vienen: pax). Con hora
    de entrega va a esa hora; sin hora, de día entero.
    Devuelve (id del evento, link) o (None, None).
    """
    if not os.environ.get('GOOGLE_CREDENTIALS_JSON') or not isinstance(dia, date):
        return None, None
    from datetime import timedelta as _td
    cant = f"{cantidad} " if cantidad else ''
    titulo = f"{cant}BL personal"
    if pax:
        titulo = f"{pax} BL + {titulo}"
    if nombre:
        titulo = f"{nombre} · {titulo}"
    comida = (f"Comida: {cant}box lunch de personal" if cant
              else "Comida: box lunch de personal (cantidad sin cargar)")
    if pax:
        comida = f"Comida: {pax} box lunch del servicio + {cant}de personal"
    partes = [
        comida,
        f"Entrega: {hora_entrega}" if hora_entrega else 'Entrega: sin hora',
        f"Guía: {guide}" if guide else '',
        "Sin planilla: es solo el despacho.",
    ]
    event = {
        'summary': titulo,
        'description': '\n'.join(p for p in partes if p),
        'colorId': '5',   # amarillo: algo que se entrega, como los Discover
    }
    if hora_entrega:
        inicio = _hora_inicio({'hora': hora_entrega}, dia)
        event['start'] = {'dateTime': inicio.isoformat(), 'timeZone': 'America/Argentina/Buenos_Aires'}
        event['end'] = {'dateTime': (inicio + _td(hours=1)).isoformat(),
                        'timeZone': 'America/Argentina/Buenos_Aires'}
    else:
        event['start'] = {'date': dia.isoformat()}
        event['end'] = {'date': (dia + _td(days=1)).isoformat()}
    try:
        service = _get_service()
        result = service.events().insert(calendarId=CALENDAR_ID, body=event).execute()
        return result.get('id'), result.get('htmlLink')
    except Exception as e:
        print(f"[Calendar] Error con el box lunch de personal: {e}")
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


def _grupo(params: dict) -> str:
    """Quién es: el nombre de la reserva o, si no hay, la agencia (como en DESPACHOS)."""
    return (params.get('client') or params.get('agency') or '').strip()


def _hora_inicio(params: dict, dia: date) -> datetime:
    hora_clean = (params.get('hora') or '09:00').replace('hs', '').strip()
    try:
        h, m = hora_clean.split(':') if ':' in hora_clean else (hora_clean, '00')
        return datetime(dia.year, dia.month, dia.day, int(h), int(m))
    except Exception:
        return datetime(dia.year, dia.month, dia.day, 9, 0)


def descripcion_salida(params: dict) -> str:
    """
    Lo que se lee al abrir el evento: grupo, actividad, pax y personal, hora,
    guía y chofer, comida y restricciones, y el link a la planilla.
    Lo que todavía no está cargado dice "sin cargar" para que se vea qué falta.
    """
    import generator
    import scheduler
    actividad = params.get('activity') or ''
    pax = params.get('pax')
    personal = params.get('personal')
    if personal in (None, ''):
        personal = generator.default_personal(actividad, params.get('pax'))
    grupo = _grupo(params)
    if params.get('client') and params.get('agency'):
        grupo += f" ({params['agency']})"

    comida = generator.gastro_code(actividad)
    extras = generator.parse_extras(params.get('extras'))
    if extras:
        comida += ' + ' + ' + '.join(generator.EXTRAS_LABEL[e] for e in extras)
    diet = params.get('dietary_restrictions')
    restricciones = scheduler._restricciones_cortas(diet) or diet

    sitio = params.get('site') or generator.default_site(actividad) or ''
    partes = [
        f"Grupo: {grupo}" if grupo else '',
        f"Actividad: {generator.despacho_nombre(actividad, sitio)}",
        f"Pax: {pax} + {personal} personal" if pax else f"Pax: sin cargar · Personal: {personal}",
        f"Hora: {params.get('hora')}" if params.get('hora') else 'Hora: sin cargar',
        f"Guía: {params.get('guide') or 'sin cargar'}",
        f"Chofer: {params.get('driver') or 'sin cargar'}",
        f"Comida: {comida}",
        f"Restricciones: {restricciones}" if restricciones else '',
        f"Observaciones: {params.get('observaciones')}" if params.get('observaciones') else '',
        f"Hotel: {params.get('hotel')}" if params.get('hotel') else '',
        f"Talles: {params.get('wetsuit')}" if params.get('wetsuit') else '',
        f"\nPlanilla: {params.get('planilla_link')}" if params.get('planilla_link') else '',
    ]
    return '\n'.join(p for p in partes if p)


def _evento_salida(params: dict) -> dict:
    """El evento de una salida con planilla: con hora, y todo lo que hay que saber."""
    import generator
    excursion_date = params['date']
    if generator.sin_planilla(params.get('activity') or ''):
        return _evento_de_entrega(params, excursion_date)

    activity = params.get('activity') or 'Excursión'
    site     = params.get('site') or ''
    pax      = params.get('pax') or ''
    gtype    = params.get('gastronomy_type') or 'AC'

    start_dt = _hora_inicio(params, excursion_date)
    end_dt = start_dt + timedelta(hours=8 if gtype == 'AC' else 4)

    titulo = _build_cal_title(activity, site, pax, gtype)
    grupo = _grupo(params)
    if grupo:
        titulo = f"{grupo} · {titulo}"

    return {
        'summary': titulo,
        'description': descripcion_salida(params),
        'start': {'dateTime': start_dt.isoformat(), 'timeZone': 'America/Argentina/Buenos_Aires'},
        'end':   {'dateTime': end_dt.isoformat(),   'timeZone': 'America/Argentina/Buenos_Aires'},
        'colorId': '2',   # verde
    }


def add_excursion(params: dict) -> tuple:
    """
    Agrega la excursión al Google Calendar.
    Devuelve (id del evento, link) o (None, None) si falla.
    """
    if not os.environ.get('GOOGLE_CREDENTIALS_JSON'):
        return None, None   # Calendar no configurado — silencioso
    if not isinstance(params.get('date'), date):
        return None, None
    try:
        service = _get_service()
        result = service.events().insert(calendarId=CALENDAR_ID,
                                         body=_evento_salida(params)).execute()
        return result.get('id'), result.get('htmlLink')
    except Exception as e:
        print(f"[Calendar] Error: {e}")
        return None, None


def update_excursion(event_id: str, params: dict) -> bool:
    """Actualiza un evento existente en Google Calendar: título, hora y descripción."""
    if not event_id or not os.environ.get('GOOGLE_CREDENTIALS_JSON'):
        return False
    if not isinstance(params.get('date'), date):
        return False
    try:
        service = _get_service()
        service.events().update(calendarId=CALENDAR_ID, eventId=event_id,
                                body=_evento_salida(params)).execute()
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
