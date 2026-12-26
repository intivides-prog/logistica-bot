"""
Escribe las reservas en la planilla DESPACHOS de Google Sheets.

La planilla está agrupada por día: una fila combinada con la fecha y, debajo,
una fila por cada despacho de ese día. Este módulo busca el bloque del día,
mete la fila donde corresponde y, si ese día todavía no existe, crea el bloque
en orden cronológico.

Requiere:
  GOOGLE_CREDENTIALS_JSON   las credenciales de la cuenta de servicio
  DESPACHOS_SHEET_ID        el id de la planilla (compartida con esa cuenta)
"""
import os
import re
import json
import logging
import unicodedata
from datetime import date

try:
    from google.oauth2 import service_account
    from googleapiclient.discovery import build
    GOOGLE_AVAILABLE = True
except ImportError:
    GOOGLE_AVAILABLE = False

logger = logging.getLogger(__name__)

SCOPES = ['https://www.googleapis.com/auth/spreadsheets']

MESES = {'enero': 1, 'febrero': 2, 'marzo': 3, 'abril': 4, 'mayo': 5, 'junio': 6,
         'julio': 7, 'agosto': 8, 'septiembre': 9, 'setiembre': 9, 'octubre': 10,
         'noviembre': 11, 'diciembre': 12}
DIAS = ['lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo']

# Columnas de la planilla, en orden
COLUMNAS = ['Horario entrega', 'Cliente', 'Cantidad pax', 'Hotel', 'Actividad',
            'Detalles', 'Guía', 'Transporte', 'Observaciones']
PRIMERA_FILA_DATOS = 3      # fila 1 título, fila 2 encabezados


def _id_planilla():
    crudo = os.environ.get('DESPACHOS_SHEET_ID', '').strip()
    if not crudo:
        return None
    m = re.search(r'/spreadsheets/d/([A-Za-z0-9_-]+)', crudo)
    return m.group(1) if m else re.split(r'[?#/\s]', crudo)[0] or None


def disponible() -> bool:
    return bool(GOOGLE_AVAILABLE and os.environ.get('GOOGLE_CREDENTIALS_JSON') and _id_planilla())


def _servicio():
    creds = service_account.Credentials.from_service_account_info(
        json.loads(os.environ['GOOGLE_CREDENTIALS_JSON']), scopes=SCOPES)
    return build('sheets', 'v4', credentials=creds)


def _sin_tildes(texto) -> str:
    t = unicodedata.normalize('NFD', str(texto or '').lower())
    return ''.join(c for c in t if unicodedata.category(c) != 'Mn')


# ── Leer la estructura de la planilla ─────────────────────────────────────────

def leer_fecha(texto):
    """
    Entiende las fechas de las filas separadoras, en cualquiera de sus formas:
    'miércoles, 28 de octubre de 2026' · '29/10/2026 - EVENTO ROFINA' · '5/11/2026'
    """
    t = _sin_tildes(texto).strip()
    if not t:
        return None
    m = re.search(r'(\d{1,2})\s+de\s+([a-z]+)\s+de\s+(\d{4})', t)
    if m:
        mes = MESES.get(m.group(2))
        if mes:
            try:
                return date(int(m.group(3)), mes, int(m.group(1)))
            except ValueError:
                return None
    m = re.search(r'\b(\d{1,2})/(\d{1,2})/(\d{2,4})\b', t)
    if m:
        anio = int(m.group(3))
        anio = anio + 2000 if anio < 100 else anio
        try:
            return date(anio, int(m.group(2)), int(m.group(1)))
        except ValueError:
            return None
    return None


def _es_separador(fila) -> bool:
    """Una fila separadora trae la fecha en la primera celda y el resto vacío o repetido."""
    if not fila or not str(fila[0]).strip():
        return False
    if leer_fecha(fila[0]) is None:
        return False
    resto = [str(c).strip() for c in fila[1:] if str(c).strip()]
    return all(c == str(fila[0]).strip() for c in resto)


def _mapa_de_dias(valores) -> list:
    """
    Recorre la planilla y devuelve un bloque por día:
    {'fecha', 'titulo', 'fila_separador', 'primera', 'ultima'}  (filas 1-based)
    """
    bloques = []
    for i, fila in enumerate(valores):
        nro = i + 1
        if nro < PRIMERA_FILA_DATOS or not _es_separador(fila):
            continue
        if bloques:
            bloques[-1]['ultima'] = nro - 1
        bloques.append({'fecha': leer_fecha(fila[0]), 'titulo': str(fila[0]).strip(),
                        'fila_separador': nro, 'primera': nro + 1, 'ultima': None})
    if bloques:
        bloques[-1]['ultima'] = len(valores)
    return bloques


def _leer_todo(service, planilla_id, hoja, hasta='I'):
    res = service.spreadsheets().values().get(
        spreadsheetId=planilla_id, range=f"'{hoja}'!A:{hasta}").execute()
    return res.get('values', [])


def _primera_hoja(service, planilla_id):
    meta = service.spreadsheets().get(spreadsheetId=planilla_id,
                                      fields='sheets(properties(sheetId,title))').execute()
    props = meta['sheets'][0]['properties']
    return props['title'], props['sheetId']


# ── Armar la fila a partir de una salida ──────────────────────────────────────

def _observaciones(exc: dict) -> str:
    """Columna OBSERVACIONES de DESPACHOS: CANCELADO y lo que se anotó (p. ej. '2 menores')."""
    return ' · '.join(x for x in ('CANCELADO' if exc.get('cancelled') else '',
                                  exc.get('observaciones') or '') if x)


def armar_fila(exc: dict) -> list:
    """Pasa una salida del bot a las nueve columnas de la planilla."""
    import generator

    pax = exc.get('pax')
    actividad = exc.get('activity') or ''

    # Productos sin planilla (Bariloche Discover): solo qué se entrega, pax y guía
    if generator.sin_planilla(actividad):
        return [
            exc.get('hora_entrega') or '',
            exc.get('client') or exc.get('agency') or '',
            str(pax) if pax else '',
            exc.get('hotel') or '',
            generator.despacho_nombre(actividad, exc.get('site')),
            generator.detalle_sin_planilla(actividad),
            (exc.get('guide') or '').upper(),
            (exc.get('driver') or '').upper(),
            _observaciones(exc),
        ]

    personal = exc.get('personal')
    if personal is None:
        personal = generator.default_personal(exc.get('activity') or '', pax)
    cantidad = f"{pax} + {personal} perso" if pax else ''

    codigo = generator.gastro_code(exc.get('activity') or '')
    detalles = f"{pax} {codigo} + {personal} perso" if pax else codigo
    if exc.get('dietary_restrictions'):
        import scheduler
        cortas = scheduler._restricciones_cortas(exc['dietary_restrictions'])
        detalles += f" ({cortas})" if cortas else ''
    extras = generator.parse_extras(exc.get('extras'))
    if extras:
        detalles += ' + ' + ' + '.join(generator.EXTRAS_LABEL[e] for e in extras)

    observaciones = _observaciones(exc)

    return [
        # Si no se dictó una entrega aparte, vale la hora de retiro
        exc.get('hora_entrega') or exc.get('hora') or '',
        exc.get('client') or exc.get('agency') or '',
        cantidad,
        exc.get('hotel') or '',
        generator.despacho_nombre(exc.get('activity') or '', exc.get('site')),
        detalles,
        (exc.get('guide') or '').upper(),
        (exc.get('driver') or '').upper(),
        observaciones,
    ]


def _titulo_de_fecha(fecha: date) -> str:
    return f"{DIAS[fecha.weekday()]}, {fecha.day} de " \
           f"{[k for k, v in MESES.items() if v == fecha.month][0]} de {fecha.year}"


# ── Escribir ──────────────────────────────────────────────────────────────────

def _insertar_filas(service, planilla_id, hoja_id, desde, cuantas=1):
    service.spreadsheets().batchUpdate(
        spreadsheetId=planilla_id,
        body={'requests': [{'insertDimension': {
            'range': {'sheetId': hoja_id, 'dimension': 'ROWS',
                      'startIndex': desde - 1, 'endIndex': desde - 1 + cuantas},
            'inheritFromBefore': False,
        }}]}).execute()


def _combinar(service, planilla_id, hoja_id, fila):
    service.spreadsheets().batchUpdate(
        spreadsheetId=planilla_id,
        body={'requests': [{'mergeCells': {
            'range': {'sheetId': hoja_id, 'startRowIndex': fila - 1, 'endRowIndex': fila,
                      'startColumnIndex': 0, 'endColumnIndex': 9},
            'mergeType': 'MERGE_ALL',
        }}]}).execute()


def _escribir(service, planilla_id, hoja, fila, valores):
    service.spreadsheets().values().update(
        spreadsheetId=planilla_id, range=f"'{hoja}'!A{fila}:I{fila}",
        valueInputOption='USER_ENTERED', body={'values': [valores]}).execute()


# ── Formato de la fila de fecha ───────────────────────────────────────────────

GRIS_DIA = {'red': 0.851, 'green': 0.851, 'blue': 0.851}      # #D9D9D9


def _es_titulo_de_dia(titulo) -> bool:
    """¿El separador es una fecha común y no un título especial (EVENTO, KAWEN DAY)?"""
    t = _sin_tildes(titulo)
    return any(t.startswith(_sin_tildes(d)) for d in DIAS)


def _es_fila_de_datos(fila) -> bool:
    """¿Es una fila de despacho normal, y no un separador ni un 'NADA' combinado?"""
    if _es_separador(fila):
        return False
    distintos = {str(c).strip() for c in list(fila)[:9] if str(c).strip()}
    return len(distintos) >= 3


def _fila_modelo(valores, bloques, fecha) -> int | None:
    """Fila de datos ya cargada de la que copiar el formato, para no heredar el gris."""
    propio = next((b for b in bloques if b['fecha'] == fecha), None)
    orden = []
    if propio and propio['ultima']:
        orden += list(range(propio['primera'], propio['ultima'] + 1))
    orden += list(range(PRIMERA_FILA_DATOS, len(valores) + 1))
    for nro in orden:
        if 0 < nro <= len(valores) and _es_fila_de_datos(valores[nro - 1]):
            return nro
    return None


def _dia_modelo(bloques, fecha) -> int | None:
    """Fila de fecha ya cargada de la que copiar el formato: la del día anterior."""
    normales = [b for b in bloques if b['fecha'] and _es_titulo_de_dia(b['titulo'])]
    if not normales:
        return None
    previas = [b for b in normales if b['fecha'] < fecha]
    elegido = (max(previas, key=lambda b: b['fecha']) if previas
               else min(normales, key=lambda b: b['fecha']))
    return elegido['fila_separador']


def _rango_fila(hoja_id, fila) -> dict:
    return {'sheetId': hoja_id, 'startRowIndex': fila - 1, 'endRowIndex': fila,
            'startColumnIndex': 0, 'endColumnIndex': 9}


def _pedido_copiar_formato(hoja_id, origen, destino) -> dict:
    """Le deja a una fila el mismo formato que otra ya cargada."""
    return {'copyPaste': {
        'source': _rango_fila(hoja_id, origen),
        'destination': _rango_fila(hoja_id, destino),
        'pasteType': 'PASTE_FORMAT',
    }}


def _pedido_gris_centrado(hoja_id, fila) -> dict:
    """Formato de respaldo para la fila de la fecha: gris, centrada y en negrita."""
    return {'repeatCell': {
        'range': _rango_fila(hoja_id, fila),
        'cell': {'userEnteredFormat': {
            'backgroundColor': GRIS_DIA,
            'horizontalAlignment': 'CENTER',
            'verticalAlignment': 'MIDDLE',
            'textFormat': {'bold': True},
        }},
        'fields': 'userEnteredFormat(backgroundColor,horizontalAlignment,'
                  'verticalAlignment,textFormat)',
    }}


def _aplicar_formato(service, planilla_id, pedidos, respaldo=None):
    """Manda los pedidos de formato. Si fallan, prueba el respaldo; nunca corta la carga."""
    if not pedidos:
        return
    try:
        service.spreadsheets().batchUpdate(
            spreadsheetId=planilla_id, body={'requests': pedidos}).execute()
    except Exception as e:
        logger.warning(f"[Despachos] No pude aplicar el formato: {e}")
        if respaldo:
            _aplicar_formato(service, planilla_id, respaldo)


def _como_fecha(valor):
    if isinstance(valor, str):
        try:
            return date.fromisoformat(valor[:10])
        except ValueError:
            return None
    return valor if isinstance(valor, date) else None


def escribir_en_dia(fecha, valores_fila: list) -> dict:
    """
    Mete una fila en el bloque del día que le toca, creando el bloque si no
    existe, y le deja el formato de las filas que ya estaban.
    Devuelve {'ok', 'fila', 'dia_nuevo', 'error'}.
    """
    if not disponible():
        return {'ok': False, 'error': 'La planilla DESPACHOS no está configurada.'}
    fecha = _como_fecha(fecha)
    if not fecha:
        return {'ok': False, 'error': 'Falta la fecha.'}

    planilla_id = _id_planilla()
    try:
        service = _servicio()
        hoja, hoja_id = _primera_hoja(service, planilla_id)
        valores = _leer_todo(service, planilla_id, hoja)
        bloques = _mapa_de_dias(valores)

        # Filas ya cargadas de las que copiar el formato, antes de mover nada
        modelo_dia = _dia_modelo(bloques, fecha)
        modelo_fila = _fila_modelo(valores, bloques, fecha)

        propio = next((b for b in bloques if b['fecha'] == fecha), None)
        if propio:
            destino = propio['ultima'] + 1
            dia_nuevo = False
            _insertar_filas(service, planilla_id, hoja_id, destino)
            corrimiento, desde = 1, destino
        else:
            posteriores = [b for b in bloques if b['fecha'] and b['fecha'] > fecha]
            inicio = (min(posteriores, key=lambda b: b['fecha'])['fila_separador']
                      if posteriores else len(valores) + 1)
            _insertar_filas(service, planilla_id, hoja_id, inicio, 2)
            _escribir(service, planilla_id, hoja, inicio, [_titulo_de_fecha(fecha)] + [''] * 8)
            _combinar(service, planilla_id, hoja_id, inicio)
            destino = inicio + 1
            dia_nuevo = True
            corrimiento, desde = 2, inicio

        # Las filas insertadas corren para abajo a las que estaban desde ahí
        if modelo_dia and modelo_dia >= desde:
            modelo_dia += corrimiento
        if modelo_fila and modelo_fila >= desde:
            modelo_fila += corrimiento

        _escribir(service, planilla_id, hoja, destino, valores_fila)

        # Formato: la fecha gris y centrada, la fila de datos como las demás
        pedidos, respaldo = [], []
        if dia_nuevo:
            if modelo_dia:
                pedidos.append(_pedido_copiar_formato(hoja_id, modelo_dia, inicio))
            else:
                pedidos.append(_pedido_gris_centrado(hoja_id, inicio))
            respaldo.append(_pedido_gris_centrado(hoja_id, inicio))
        if modelo_fila:
            pedidos.append(_pedido_copiar_formato(hoja_id, modelo_fila, destino))
        _aplicar_formato(service, planilla_id, pedidos, respaldo)

        return {'ok': True, 'fila': destino, 'dia_nuevo': dia_nuevo}
    except Exception as e:
        logger.error(f"[Despachos] No pude escribir: {e}")
        return {'ok': False, 'error': str(e)[:200]}


def agregar_despacho(exc: dict) -> dict:
    """Escribe la salida en la planilla, dentro del bloque de su fecha."""
    fecha = _como_fecha(exc.get('date'))
    if not fecha:
        return {'ok': False, 'error': 'La salida no tiene fecha.'}
    return escribir_en_dia(fecha, armar_fila(exc))


def agregar_nota(fecha, texto: str, pax=None, guide=None, hora_entrega=None) -> dict:
    """
    Anota algo suelto en el día: 'entregar orden', 'comprar hielo'.
    El texto va en la columna Actividad, que es la que se lee de un pantallazo.
    """
    if not str(texto or '').strip():
        return {'ok': False, 'error': 'La nota está vacía.'}
    return escribir_en_dia(fecha, [
        hora_entrega or '',
        '',                                  # Cliente
        str(pax) if pax else '',
        '',                                  # Hotel
        str(texto).strip(),                  # Actividad
        '',                                  # Detalles
        (guide or '').upper(),
        '',                                  # Transporte
        '',                                  # Observaciones
    ])


def bl_personal_actividad(nombre: str = None, pax=None) -> str:
    """
    Lo que se lee en la columna Actividad: el nombre que pusieron, o 'BOX LUNCH
    PERSONAL' ('BOX LUNCH' si también van los del servicio).
    """
    return (nombre or ('Box lunch' if pax else 'Box lunch personal')).strip().upper()


def bl_despacho_texto(cantidad, pax=None) -> str:
    """Detalles de un despacho de box lunch suelto: '3 BL perso' o '20 BL + 3 BL perso'."""
    cant = str(cantidad or '').strip()
    perso = f"{cant} BL perso" if cant else 'BL perso'
    return f"{pax} BL + {perso}" if pax else perso


def agregar_bl_personal(fecha, cantidad, nombre: str = None, guide=None,
                        hora_entrega=None, pax=None) -> dict:
    """
    Un despacho de box lunch sin salida detrás: Cantidad "3 perso" y Detalles
    "3 BL perso", como el personal de las salidas. Si también van los del servicio,
    Cantidad "20 + 3 perso" y Detalles "20 BL + 3 BL perso".
    Se borra igual que una nota, por el texto de la columna Actividad.
    """
    cant = str(cantidad or '').strip()
    cantidad_txt = f"{cant} perso" if cant else ''
    if pax:
        cantidad_txt = f"{pax} + {cantidad_txt}" if cantidad_txt else str(pax)
    return escribir_en_dia(fecha, [
        hora_entrega or '',
        '',                                  # Cliente
        cantidad_txt,
        '',                                  # Hotel
        bl_personal_actividad(nombre, pax),  # Actividad
        bl_despacho_texto(cant, pax),
        (guide or '').upper(),
        '',                                  # Transporte
        '',                                  # Observaciones
    ])


def borrar_nota(fecha, texto: str) -> dict:
    """
    Saca de la planilla la fila de una nota. La busca por su texto dentro del
    bloque del día, no por número de fila: las filas se corren al insertar otras.
    """
    if not disponible():
        return {'ok': False, 'error': 'La planilla DESPACHOS no está configurada.'}
    fecha = _como_fecha(fecha)
    if not fecha or not str(texto or '').strip():
        return {'ok': False, 'error': 'Faltan la fecha o el texto de la nota.'}

    planilla_id = _id_planilla()
    buscado = _sin_tildes(texto).strip()
    try:
        service = _servicio()
        hoja, hoja_id = _primera_hoja(service, planilla_id)
        valores = _leer_todo(service, planilla_id, hoja)
        bloque = next((b for b in _mapa_de_dias(valores) if b['fecha'] == fecha), None)
        if not bloque or not bloque['ultima']:
            return {'ok': False, 'error': 'No encontré ese día en la planilla.'}

        fila = None
        for nro in range(bloque['primera'], bloque['ultima'] + 1):
            celdas = list(valores[nro - 1]) + [''] * 9 if nro - 1 < len(valores) else [''] * 9
            if _sin_tildes(celdas[4]).strip() == buscado:
                fila = nro
                break
        if not fila:
            return {'ok': False, 'error': 'No encontré esa nota en la planilla.'}

        service.spreadsheets().batchUpdate(
            spreadsheetId=planilla_id,
            body={'requests': [{'deleteDimension': {
                'range': {'sheetId': hoja_id, 'dimension': 'ROWS',
                          'startIndex': fila - 1, 'endIndex': fila},
            }}]}).execute()
        return {'ok': True, 'fila': fila}
    except Exception as e:
        logger.error(f"[Despachos] No pude borrar la nota: {e}")
        return {'ok': False, 'error': str(e)[:200]}


def backroads_lote_en_despachos(lote) -> list:
    """
    Las filas de DESPACHOS que son exactamente las de un lote de Backroads:
    misma fecha, Cliente, Actividad y Detalles, y con el Horario entrega vacío
    (si alguien le puso hora, se pidió por Telegram y no es del lote).
    lote: [(fecha iso, cliente, actividad, detalles)].
    Devuelve [{'fila', 'fecha', 'cliente', 'actividad', 'detalles'}].
    """
    if not disponible():
        return []
    from collections import Counter
    faltan = Counter((str(f), c.strip(), a.strip(), d.strip()) for f, c, a, d in lote)
    service = _servicio()
    hoja, _ = _primera_hoja(service, _id_planilla())
    valores = _leer_todo(service, _id_planilla(), hoja)
    filas = []
    for b in _mapa_de_dias(valores):
        if not b['fecha'] or not b['ultima']:
            continue
        for nro in range(b['primera'], b['ultima'] + 1):
            if nro - 1 >= len(valores):
                break
            celdas = [str(c).strip() for c in list(valores[nro - 1]) + [''] * 9]
            clave = (b['fecha'].isoformat(), celdas[1], celdas[4], celdas[5])
            if celdas[0] or not faltan.get(clave):
                continue
            faltan[clave] -= 1
            filas.append({'fila': nro, 'fecha': b['fecha'], 'cliente': celdas[1],
                          'actividad': celdas[4], 'detalles': celdas[5]})
    return filas


def borrar_filas_despachos(nros: list) -> dict:
    """Saca de DESPACHOS esas filas (números de fila de la planilla). Las de fecha quedan."""
    if not disponible():
        return {'ok': False, 'error': 'La planilla DESPACHOS no está configurada.'}
    nros = sorted(set(int(n) for n in nros), reverse=True)
    if not nros:
        return {'ok': True, 'borradas': 0}
    try:
        service = _servicio()
        _, hoja_id = _primera_hoja(service, _id_planilla())
        # de abajo para arriba, así los números de fila no se corren
        pedidos = [{'deleteDimension': {'range': {
            'sheetId': hoja_id, 'dimension': 'ROWS',
            'startIndex': n - 1, 'endIndex': n}}} for n in nros]
        service.spreadsheets().batchUpdate(spreadsheetId=_id_planilla(),
                                           body={'requests': pedidos}).execute()
        return {'ok': True, 'borradas': len(nros)}
    except Exception as e:
        logger.error(f"[Despachos] No pude borrar las filas: {e}")
        return {'ok': False, 'error': str(e)[:200]}


def filas_del_dia(fecha) -> tuple:
    """
    Las filas cargadas en el bloque de un día de DESPACHOS (sin la fila de la fecha).
    Devuelve (filas, valores, bloques), con filas = [{'fila', 'celdas'}] y las
    celdas como texto, nueve por fila. Sin ese día, filas vacío.
    """
    if not disponible():
        return [], [], []
    fecha = _como_fecha(fecha)
    service = _servicio()
    hoja, _ = _primera_hoja(service, _id_planilla())
    valores = _leer_todo(service, _id_planilla(), hoja)
    bloques = _mapa_de_dias(valores)
    bloque = next((b for b in bloques if b['fecha'] == fecha), None)
    filas = []
    if bloque and bloque['ultima']:
        for nro in range(bloque['primera'], bloque['ultima'] + 1):
            if nro - 1 >= len(valores):
                break
            celdas = [str(c).strip() for c in list(valores[nro - 1]) + [''] * 9][:9]
            if any(celdas):
                filas.append({'fila': nro, 'celdas': celdas})
    return filas, valores, bloques


def borrar_filas_iguales(fecha, lista_celdas: list) -> dict:
    """
    Borra del día las filas que tienen exactamente esas celdas. Las vuelve a buscar
    en el momento, así no importa si alguien insertó o borró filas entre que se
    mostró la lista y se confirmó. Lo que ya no está igual, no se toca.
    Devuelve {'ok', 'borradas', 'faltaron', 'error'}.
    """
    from collections import Counter
    try:
        filas, _, _ = filas_del_dia(fecha)
    except Exception as e:
        logger.error(f"[Despachos] No pude leer el día para borrar: {e}")
        return {'ok': False, 'error': str(e)[:200], 'borradas': 0, 'faltaron': len(lista_celdas)}
    faltan = Counter(tuple(c) for c in lista_celdas)
    nros = []
    for f in filas:
        clave = tuple(f['celdas'])
        if faltan.get(clave):
            faltan[clave] -= 1
            nros.append(f['fila'])
    res = borrar_filas_despachos(nros)
    res['faltaron'] = sum(faltan.values())
    if not res.get('ok'):
        res['borradas'] = 0
    return res


def reformatear_dias() -> dict:
    """
    Deja todas las filas de fecha con el formato de la primera (la más vieja,
    hecha a mano). Sirve para arreglar de una vez las que cargó mal el bot.
    """
    if not disponible():
        return {'ok': False, 'error': 'La planilla DESPACHOS no está configurada.'}

    planilla_id = _id_planilla()
    try:
        service = _servicio()
        hoja, hoja_id = _primera_hoja(service, planilla_id)
        valores = _leer_todo(service, planilla_id, hoja)
        dias = [b['fila_separador'] for b in _mapa_de_dias(valores)
                if _es_titulo_de_dia(b['titulo'])]
        if len(dias) < 2:
            return {'ok': False, 'error': 'No hay suficientes filas de fecha para comparar.'}

        modelo, resto = dias[0], dias[1:]
        service.spreadsheets().batchUpdate(
            spreadsheetId=planilla_id,
            body={'requests': [_pedido_copiar_formato(hoja_id, modelo, f) for f in resto]}
        ).execute()
        return {'ok': True, 'modelo': modelo, 'arregladas': len(resto)}
    except Exception as e:
        logger.error(f"[Despachos] No pude reformatear los días: {e}")
        return {'ok': False, 'error': str(e)[:200]}


def _buscar_fila(valores, bloques, fecha, exc) -> int | None:
    """Ubica la fila de una salida ya escrita, por fecha más cliente o guía."""
    bloque = next((b for b in bloques if b['fecha'] == fecha), None)
    if not bloque:
        return None
    cliente = _sin_tildes(exc.get('client') or exc.get('agency') or '')
    guia = _sin_tildes(exc.get('guide') or '')
    import generator
    actividad = _sin_tildes(generator.despacho_nombre(exc.get('activity') or '', exc.get('site')))

    candidatas = []
    for nro in range(bloque['primera'], bloque['ultima'] + 1):
        fila = valores[nro - 1] if nro - 1 < len(valores) else []
        fila = list(fila) + [''] * (9 - len(fila))
        puntos = 0
        if cliente and _sin_tildes(fila[1]) == cliente:
            puntos += 2
        if guia and _sin_tildes(fila[6]) == guia:
            puntos += 2
        if actividad and _sin_tildes(fila[4]) == actividad:
            puntos += 1
        if puntos:
            candidatas.append((puntos, nro))
    if not candidatas:
        return None
    candidatas.sort(reverse=True)
    if len(candidatas) > 1 and candidatas[0][0] == candidatas[1][0]:
        return None          # dos filas igual de parecidas: mejor no tocar ninguna
    return candidatas[0][1]


def actualizar_despacho(exc: dict, cancelada: bool = False) -> dict:
    """Reescribe la fila de una salida ya cargada. Si no la encuentra, avisa."""
    if not disponible():
        return {'ok': False, 'error': 'La planilla DESPACHOS no está configurada.'}

    fecha = exc.get('date')
    if isinstance(fecha, str):
        try:
            fecha = date.fromisoformat(fecha[:10])
        except ValueError:
            fecha = None
    if not fecha:
        return {'ok': False, 'error': 'La salida no tiene fecha.'}

    planilla_id = _id_planilla()
    try:
        service = _servicio()
        hoja, _ = _primera_hoja(service, planilla_id)
        valores = _leer_todo(service, planilla_id, hoja)
        fila = _buscar_fila(valores, _mapa_de_dias(valores), fecha, exc)
        if not fila:
            return {'ok': False, 'error': 'No encontré esa salida en la planilla.'}

        nueva = armar_fila({**exc, 'cancelled': cancelada or exc.get('cancelled')})
        if cancelada:
            previa = list(valores[fila - 1]) + [''] * 9
            nota = str(previa[8]).strip()
            nueva[8] = f"CANCELADO · {nota}" if nota and 'CANCELADO' not in nota.upper() else 'CANCELADO'
        _escribir(service, planilla_id, hoja, fila, nueva)
        return {'ok': True, 'fila': fila}
    except Exception as e:
        logger.error(f"[Despachos] No pude actualizar: {e}")
        return {'ok': False, 'error': str(e)[:200]}


def check() -> list:
    """Diagnóstico para /testdespachos."""
    crudo = os.environ.get('DESPACHOS_SHEET_ID')
    if not GOOGLE_AVAILABLE:
        return ["❌ Faltan las librerías de Google."]
    if not os.environ.get('GOOGLE_CREDENTIALS_JSON'):
        return ["❌ Falta GOOGLE_CREDENTIALS_JSON."]
    if not crudo:
        return ["❌ Falta la variable DESPACHOS_SHEET_ID."]

    lineas = [f"Planilla: `{_id_planilla()}`"]
    try:
        service = _servicio()
        hoja, _ = _primera_hoja(service, _id_planilla())
        valores = _leer_todo(service, _id_planilla(), hoja)
        bloques = _mapa_de_dias(valores)
        fechas = [b['fecha'] for b in bloques if b['fecha']]
        lineas.append(f"✅ La puedo leer. Hoja *{hoja}*, {len(valores)} filas, {len(bloques)} días.")
        if fechas:
            lineas.append(f"Van del {min(fechas).strftime('%d/%m/%Y')} al {max(fechas).strftime('%d/%m/%Y')}.")
    except Exception as e:
        err = str(e)
        lineas.append("❌ No pude abrirla: " + ('no está compartida con la cuenta del bot.'
                                                if '403' in err or '404' in err else err[:160]))
        try:
            import drive_service
            lineas.append(f"Cuenta del bot: `{drive_service.cuenta_del_bot()}`")
            lineas.append("_Compartile la planilla como *Editor*._")
        except Exception:
            pass
    return lineas


# ══ Planilla de despachos de Backroads ═══════════════════════════════════════
# Un calendario cargado de antemano: fecha, grupo, actividad y servicio ya
# están; el bot completa pasajeros, personal y el desglose por dieta a medida
# que los confirman.

BACKROADS_COLUMNAS = {'fecha': 0, 'grupo': 1, 'actividad': 2, 'servicio': 3,
                      'pax': 4, 'personal': 5,
                      'A': 6, 'B': 7, 'C': 8, 'D': 9, 'E': 10,
                      'regular': 11, 'veggie': 12,
                      'vegan': 13, 'pescetarian': 14}
BACKROADS_DIETAS = ('regular', 'veggie', 'vegan', 'pescetarian')
BACKROADS_OPCIONES = ('A', 'B', 'C', 'D', 'E')
BACKROADS_GRUPOS = ('Regular', 'Easygoing', 'Multi Adventure')


def backroads_acepta(servicio: str) -> str:
    """
    Qué se completa en esa fila, según el servicio. El resto de las celdas
    están en negro en la planilla y no se tocan.
      curanto/EEPP → restricciones (Regular/Veggie/Vegan/Pescetarian)
      BLT          → las opciones A a E que elige cada pasajero
      otro         → nada más que pasajeros y personal (Choferes)
    """
    s = _sin_tildes(servicio or '')
    if 'curanto' in s or 'eepp' in s:
        return 'dietas'
    if 'blt' in s:
        return 'opciones'
    return 'nada'


def _id_backroads():
    crudo = os.environ.get('BACKROADS_SHEET_ID', '').strip()
    if not crudo:
        return None
    m = re.search(r'/spreadsheets/d/([A-Za-z0-9_-]+)', crudo)
    return m.group(1) if m else re.split(r'[?#/\s]', crudo)[0] or None


def backroads_disponible() -> bool:
    return bool(GOOGLE_AVAILABLE and os.environ.get('GOOGLE_CREDENTIALS_JSON') and _id_backroads())


def _backroads_combinadas(service, planilla_id) -> dict:
    """
    Las celdas de fecha combinadas hacia abajo (dos servicios el mismo día).
    La API solo devuelve el valor en la primera fila de la combinación: las
    otras vienen vacías. Devuelve {fila de abajo: fila de arriba}, base 0.
    """
    meta = service.spreadsheets().get(spreadsheetId=planilla_id,
                                      fields='sheets(merges)').execute()
    combinadas = {}
    for m in (meta.get('sheets') or [{}])[0].get('merges', []):
        if m.get('startColumnIndex', 0) != 0:
            continue
        arriba, abajo = m.get('startRowIndex', 0), m.get('endRowIndex', 0)
        for fila in range(arriba + 1, abajo):
            combinadas[fila] = arriba
    return combinadas


def normalizar_hora(texto) -> str | None:
    """'7:30', '7:30:00', '07.30 hs', '8 hs' → '7:30 hs'; lo que no es hora → None."""
    t = str(texto or '').strip()
    if not t:
        return None
    m = re.fullmatch(r'(\d{1,2})(?:[:.](\d{2}))?(?::\d{2})?\s*(?:hs?|horas)?\.?', t.lower())
    if not m:
        import parser as msg_parser
        return msg_parser.detect_hora(t)
    h, mins = int(m.group(1)), m.group(2) or '00'
    if h > 23 or int(mins) > 59:
        return None
    return f"{h}:{mins} hs"


def _backroads_col_hora(valores) -> int | None:
    """
    Si la planilla de Backroads tiene una columna de horario (encabezado con
    "hora" o "entrega" en la fila de Fecha, Grupo...), su índice. Hoy no la tiene:
    la hora llega por mensaje. Si un día la agregan, el bot la lee sola.
    """
    for fila in valores:
        if fila and _sin_tildes(fila[0]).strip() == 'fecha':
            for i, celda in enumerate(fila):
                t = _sin_tildes(celda)
                if 'hora' in t or 'entrega' in t:
                    return i
            return None
    return None


def _backroads_filas(valores, combinadas: dict = None) -> list:
    """
    Las filas de servicio: las que tienen una fecha que se pueda leer, propia
    o de una celda combinada con la de arriba, y alguna actividad o servicio.
    Las que no tienen fecha (todavía sin definir) quedan afuera: ver
    backroads_sin_fecha.
    """
    combinadas = combinadas or {}
    col_hora = _backroads_col_hora(valores)
    filas = []
    for i, fila in enumerate(valores):
        if not fila:
            continue
        celda = str(fila[0]).strip()
        if not celda and i in combinadas and combinadas[i] < len(valores) \
                and valores[combinadas[i]]:
            celda = str(valores[combinadas[i]][0]).strip()
        if not celda:
            continue
        fecha = leer_fecha(celda)
        if not fecha:
            continue
        completa = list(fila) + [''] * (15 - len(fila))
        actividad = str(completa[2]).strip()
        servicio = str(completa[3]).strip()
        if re.fullmatch(r'[-–—\s]+', servicio):
            servicio = ''   # "-----": sin servicio
        if not actividad and not servicio:
            continue      # fila de relleno: solo el grupo, nada que despachar
        hora = None
        if col_hora is not None and col_hora < len(completa):
            hora = normalizar_hora(completa[col_hora])
        filas.append({'nro': i + 1, 'fecha': fecha, 'hora_entrega': hora,
                      'grupo': str(completa[1]).strip(),
                      'actividad': actividad,
                      'servicio': servicio,
                      'pax': str(completa[4]).strip(),
                      'personal': str(completa[5]).strip(),
                      'dietas': {d: str(completa[BACKROADS_COLUMNAS[d]]).strip()
                                 for d in BACKROADS_DIETAS},
                      'opciones': {o: str(completa[BACKROADS_COLUMNAS[o]]).strip()
                                   for o in BACKROADS_OPCIONES}})
    return filas


def backroads_sin_fecha(valores, combinadas: dict = None) -> list:
    """
    Servicios cargados debajo de la tabla de fechas pero sin fecha propia ni
    combinada: no se pueden poner en DESPACHOS hasta que tengan día.
    """
    combinadas = combinadas or {}
    vistas_fechas = False
    sueltas = []
    for i, fila in enumerate(valores):
        completa = list(fila) + [''] * (15 - len(fila))
        if leer_fecha(str(completa[0]).strip()):
            vistas_fechas = True
            continue
        if not vistas_fechas or str(completa[0]).strip() or i in combinadas:
            continue
        grupo, actividad, servicio = (str(c).strip() for c in completa[1:4])
        if grupo and (actividad or servicio):
            sueltas.append({'nro': i + 1, 'grupo': grupo,
                            'actividad': actividad, 'servicio': servicio})
    return sueltas


def _leer_backroads():
    service = _servicio()
    planilla_id = _id_backroads()
    hoja, _ = _primera_hoja(service, planilla_id)
    # Hasta la O: las opciones D y E y las dietas están después de la I
    valores = _leer_todo(service, planilla_id, hoja, hasta='Z')
    try:
        combinadas = _backroads_combinadas(service, planilla_id)
    except Exception as e:
        logger.error(f"[Backroads] No pude leer las celdas combinadas: {e}")
        combinadas = {}
    return service, planilla_id, hoja, valores, combinadas


def backroads_servicios(fecha: date) -> list:
    """Los servicios de Backroads de una fecha."""
    if not backroads_disponible():
        return []
    try:
        _, _, _, valores, combinadas = _leer_backroads()
        return [f for f in _backroads_filas(valores, combinadas) if f['fecha'] == fecha]
    except Exception as e:
        logger.error(f"[Backroads] No pude leer la planilla: {e}")
        return []


def _aviso_bloque(fila: dict, mandaste: str, acepta: str) -> str:
    """Explica por qué no se puede cargar eso en esa fila."""
    quees = f"{fila['grupo']} · {fila['actividad'] or 'sin actividad'} ({fila['servicio']})"
    if acepta == 'dietas':
        return (f"En {quees} las {mandaste} no van: es un día de curanto, "
                "así que lleva restricciones (regular, veggie, vegan, pescetarian).")
    if acepta == 'opciones':
        return (f"En {quees} las {mandaste} no van: es un BLT, "
                "así que cada pasajero elige una opción de la A a la E.")
    return (f"En {quees} no se cargan {mandaste}: ese servicio solo lleva "
            "pasajeros y personal.")


def backroads_completar(fecha: date, grupo: str = None, actividad: str = None,
                        pax=None, personal=None, dietas: dict = None,
                        servicio: str = None, opciones: dict = None,
                        hora_entrega: str = None) -> dict:
    """
    Completa pasajeros, personal y dietas de un servicio ya cargado.
    Devuelve {'ok', 'fila', 'servicio', 'error', 'opciones'}.
    """
    if not backroads_disponible():
        return {'ok': False, 'error': 'La planilla de Backroads no está configurada.'}
    try:
        service, planilla_id, hoja, valores, combinadas = _leer_backroads()
        candidatas = [f for f in _backroads_filas(valores, combinadas) if f['fecha'] == fecha]
        if not candidatas:
            return {'ok': False, 'error': f'No hay servicios cargados el {fecha.strftime("%d/%m/%Y")}.'}
        if grupo:
            g = _sin_tildes(grupo)
            filtradas = [f for f in candidatas if g in _sin_tildes(f['grupo'])]
            candidatas = filtradas or candidatas
        if actividad:
            a = _sin_tildes(actividad)
            filtradas = [f for f in candidatas if a in _sin_tildes(f['actividad'])]
            candidatas = filtradas or candidatas
        if servicio:
            s = _sin_tildes(servicio)
            filtradas = [f for f in candidatas if s in _sin_tildes(f['servicio'])]
            candidatas = filtradas or candidatas
        if len(candidatas) > 1:
            return {'ok': False, 'error': 'Hay más de un servicio ese día.',
                    'opciones': [f"{f['grupo']} · {f['actividad'] or 'sin actividad'} · {f['servicio']}"
                                 for f in candidatas]}

        fila = candidatas[0]
        acepta = backroads_acepta(fila['servicio'])
        nuevos, ignorado = {}, None

        if pax is not None:
            nuevos[BACKROADS_COLUMNAS['pax']] = pax
        if personal is not None:
            nuevos[BACKROADS_COLUMNAS['personal']] = personal

        # Las restricciones solo existen los días de curanto; en los BLT cada
        # pasajero elige una opción. Las celdas del otro bloque están en negro.
        if dietas and acepta == 'dietas':
            for dieta, valor in dietas.items():
                if dieta in BACKROADS_COLUMNAS:
                    nuevos[BACKROADS_COLUMNAS[dieta]] = valor
        elif dietas:
            ignorado = ('restricciones', acepta)

        if opciones and acepta == 'opciones':
            for letra, valor in opciones.items():
                if letra in BACKROADS_COLUMNAS:
                    nuevos[BACKROADS_COLUMNAS[letra]] = valor
        elif opciones:
            ignorado = ('opciones', acepta)

        col_hora = _backroads_col_hora(valores)
        if hora_entrega and col_hora is not None:
            letra = chr(ord('A') + col_hora)
            service.spreadsheets().values().update(
                spreadsheetId=planilla_id, range=f"'{hoja}'!{letra}{fila['nro']}",
                valueInputOption='USER_ENTERED',
                body={'values': [[hora_entrega.replace(' hs', '')]]}).execute()

        if not nuevos and hora_entrega and not ignorado:
            # Solo la hora: no hay nada más que escribir en la planilla
            final = dict(fila)
            final['hora_entrega'] = hora_entrega
            return {'ok': True, 'fila': fila['nro'], 'servicio': final, 'acepta': acepta,
                    'aviso': None}

        if not nuevos:
            if ignorado:
                return {'ok': False, 'ignorado': ignorado, 'acepta': acepta,
                        'servicio': fila,
                        'error': _aviso_bloque(fila, *ignorado)}
            return {'ok': False, 'error': 'No me dijiste qué completar.'}

        actual = list(valores[fila['nro'] - 1]) + [''] * 15
        actual = actual[:15]
        for col, valor in nuevos.items():
            actual[col] = valor
        # Solo de Pasajeros (E) a Pescetarian (O): la fecha, el grupo, la actividad
        # y el servicio quedan como están (la fecha puede ser una celda combinada).
        service.spreadsheets().values().update(
            spreadsheetId=planilla_id, range=f"'{hoja}'!E{fila['nro']}:O{fila['nro']}",
            valueInputOption='USER_ENTERED', body={'values': [actual[4:15]]}).execute()

        # Cómo queda la fila después de escribir, para espejarla en DESPACHOS y el Calendar
        final = dict(fila)
        final['pax'] = str(actual[BACKROADS_COLUMNAS['pax']]).strip()
        final['personal'] = str(actual[BACKROADS_COLUMNAS['personal']]).strip()
        final['dietas'] = {d: str(actual[BACKROADS_COLUMNAS[d]]).strip()
                           for d in BACKROADS_DIETAS}
        final['opciones'] = {o: str(actual[BACKROADS_COLUMNAS[o]]).strip()
                             for o in BACKROADS_OPCIONES}
        if hora_entrega:
            final['hora_entrega'] = hora_entrega
        return {'ok': True, 'fila': fila['nro'], 'servicio': final,
                'acepta': acepta,
                'aviso': _aviso_bloque(fila, *ignorado) if ignorado else None}
    except Exception as e:
        logger.error(f"[Backroads] No pude completar: {e}")
        return {'ok': False, 'error': str(e)[:200]}


def backroads_reconfirmacion(fecha: date) -> str | None:
    """El aviso del día anterior, una línea por servicio."""
    servicios = backroads_servicios(fecha)
    if not servicios:
        return None
    lineas = [f"🚐 *BACKROADS — {fecha.strftime('%d/%m')}*\n"]
    faltan = []
    for s in servicios:
        partes = [s['grupo'] or 'Grupo', s['actividad'] or 'sin actividad']
        texto = ' · '.join(p for p in partes if p)
        pax = s['pax'] or '?'
        personal = s['personal'] or '?'
        linea = f"{texto} · {s['servicio'] or '—'} {pax} + {personal} perso"
        detalle = backroads_detalle_texto(s)
        if detalle:
            linea += f" ({detalle})"
        lineas.append(linea)
        if not s['pax']:
            faltan.append(texto)
    if faltan:
        lineas.append('')
        lineas.append('⚠️ _Sin pasajeros cargados: ' + ' · '.join(faltan) + '_')
    return '\n'.join(lineas)


def backroads_dietas_texto(s: dict) -> str:
    """Las restricciones de un servicio, en corto: '2 veggie - 1 vegan'."""
    partes = [f"{v} {d}" for d, v in (s.get('dietas') or {}).items()
              if d != 'regular' and v and str(v) not in ('-', '0')]
    return ' - '.join(partes)


def backroads_opciones_texto(s: dict) -> str:
    """Las opciones elegidas, en corto: '2 A · 2 B · 1 C'."""
    partes = [f"{v} {o}" for o in BACKROADS_OPCIONES
              for v in [(s.get('opciones') or {}).get(o)]
              if v and str(v) not in ('-', '0')]
    return ' · '.join(partes)


def backroads_detalle_texto(s: dict) -> str:
    """
    Lo que va en Observaciones: las opciones si es un BLT, las restricciones
    si es un día de curanto.
    """
    acepta = backroads_acepta(s.get('servicio'))
    if acepta == 'opciones':
        return backroads_opciones_texto(s)
    if acepta == 'dietas':
        return backroads_dietas_texto(s)
    return ''


def backroads_cliente(s: dict) -> str:
    """Cómo se identifica el servicio en la columna Cliente de DESPACHOS."""
    return f"Backroads {s.get('grupo')}".strip() if s.get('grupo') else 'Backroads'


# Qué tipo de actividad es cada lugar de la planilla de Backroads, para que en
# DESPACHOS se lea como el resto ("TREKKING CERRO HUINCA"). Lo que no está acá
# pasa tal cual, en mayúsculas.
BACKROADS_TIPO_ACTIVIDAD = {
    'cerro centinela': 'TREKKING', 'cerro huinca': 'TREKKING', 'huinca': 'TREKKING',
    'challhuaco': 'TREKKING', 'pampa linda': 'TREKKING', 'cerro goye': 'TREKKING',
    'cerro llao llao': 'HIKING', 'cerro otto': 'HIKING',
}


def backroads_actividad_despachos(actividad: str) -> str:
    """'Cerro Huinca' → 'TREKKING CERRO HUINCA'; 'MTB' → 'MTB'."""
    nombre = (actividad or '').strip()
    tipo = BACKROADS_TIPO_ACTIVIDAD.get(_sin_tildes(nombre).lower())
    if tipo and not _sin_tildes(nombre).lower().startswith(tipo.lower()):
        nombre = f"{tipo} {nombre}"
    return nombre.upper()


def _backroads_cantidad(pax: str, personal: str) -> str:
    """Lo de la columna Cantidad pax: '12 + 4 perso', '12' o '3 perso'."""
    if pax and personal:
        return f"{pax} + {personal} perso"
    if personal:
        return f"{personal} perso"
    return pax


def backroads_despacho_texto(s: dict) -> str:
    """
    Lo que se despacha, para la columna Detalles, con la misma forma que el
    resto de la planilla ("12 BLT + 4 perso"):
      BLT              → 12 BLT + 4 BL perso
      EEPP + Curanto   → 13 EEPP + CURANTO + 4 perso
      Personal         → 3 BL perso   (solo el personal lleva box lunch)
      Personal con pax → 20 BLT + 3 BL perso   (si por Telegram mandaron los del servicio)
      Choferes         → 2 choferes   (sin comida)
      sin servicio     → 12 + 4 perso
    """
    pax = str(s.get('pax') or '').strip()
    personal = str(s.get('personal') or '').strip()
    servicio = (s.get('servicio') or '').strip()
    clave = _sin_tildes(servicio).lower()

    if clave.startswith('chofer'):
        return f"{personal} choferes" if personal else 'Choferes'
    if clave == 'personal':
        # En la planilla de Kawen es un día con box lunch solo para el personal, pero
        # si por Telegram mandaron también los del servicio, esos van primero.
        if pax:
            return f"{pax} BLT + {personal} BL perso" if personal else f"{pax} BLT"
        return f"{personal} BL perso" if personal else 'BL perso'

    servicio = servicio.upper()
    # "BLT + Personal" en la planilla: el personal ya va aparte, con su número
    servicio = re.sub(r'\s*\+\s*PERSONAL\b', '', servicio).strip()
    texto = ' '.join(p for p in (pax, servicio) if p)
    if personal:
        # En un día de box lunch el personal también lleva box lunch: que se lea
        perso = f"{personal} BL perso" if clave.startswith('blt') else f"{personal} perso"
        texto = f"{texto} + {perso}" if texto else perso
    return texto


# Lo que va en Horario entrega cuando todavía no se sabe la hora
BACKROADS_SIN_HORA = ''   # sin hora cargada, la celda queda vacía (no "A coordinar")


def backroads_fila_despachos(s: dict) -> list:
    """
    La fila que le corresponde a un servicio de Backroads en DESPACHOS.
    Lo esencial: el grupo (Cliente), la actividad con su tipo, pax y personal,
    y qué se despacha (Detalles). Observaciones lleva las opciones de BLT o las
    restricciones del curanto, que es lo que se prepara.
    """
    pax = str(s.get('pax') or '').strip()
    personal = str(s.get('personal') or '').strip()
    return [
        s.get('hora_entrega') or BACKROADS_SIN_HORA,  # Horario entrega
        backroads_cliente(s),                         # Cliente
        _backroads_cantidad(pax, personal),           # Cantidad pax
        '',                                           # Hotel
        backroads_actividad_despachos(s.get('actividad')),   # Actividad
        backroads_despacho_texto(s),                  # Detalles
        '',                                           # Guía
        '',                                           # Transporte
        backroads_detalle_texto(s),                   # Observaciones
    ]


def backroads_a_despachos(s: dict) -> dict:
    """
    Pone (o actualiza) el servicio de Backroads en la planilla DESPACHOS.
    Lo busca por cliente + actividad dentro del día, así no duplica cuando
    completás los datos en dos mensajes distintos.
    """
    if not disponible():
        return {'ok': False, 'error': 'La planilla DESPACHOS no está configurada.'}
    fecha = _como_fecha(s.get('fecha'))
    if not fecha:
        return {'ok': False, 'error': 'El servicio no tiene fecha.'}
    if not any(str(s.get(k) or '').strip() for k in ('servicio', 'pax', 'personal')):
        # Solo la actividad (ej. un rafting de otro prestador): nada que despachar
        return {'ok': True, 'omitida': True, 'fila': None}

    nueva = backroads_fila_despachos(s)
    cliente = _sin_tildes(nueva[1]).strip()
    # La actividad como queda ahora y como la escribían las versiones anteriores
    # (sin el tipo), así no se duplica la fila al volver a sincronizar.
    actividades = {_sin_tildes(nueva[4]).strip(),
                   _sin_tildes((s.get('actividad') or '').upper()).strip()}
    planilla_id = _id_planilla()
    try:
        service = _servicio()
        hoja, _ = _primera_hoja(service, planilla_id)
        valores = _leer_todo(service, planilla_id, hoja)
        bloque = next((b for b in _mapa_de_dias(valores) if b['fecha'] == fecha), None)

        if bloque and bloque['ultima']:
            for nro in range(bloque['primera'], bloque['ultima'] + 1):
                if nro - 1 >= len(valores):
                    break
                celdas = list(valores[nro - 1]) + [''] * 9
                if (_sin_tildes(celdas[1]).strip() == cliente
                        and _sin_tildes(celdas[4]).strip() in actividades):
                    hora = s.get('hora_entrega')
                    if not hora and str(celdas[0]).strip():
                        # Sin hora nueva: queda la que ya tenía la fila
                        nueva[0] = str(celdas[0]).strip()
                        hora = normalizar_hora(nueva[0])
                    _escribir(service, planilla_id, hoja, nro, nueva)
                    return {'ok': True, 'fila': nro, 'actualizada': True, 'hora': hora}

        res = escribir_en_dia(fecha, nueva)
        res['hora'] = s.get('hora_entrega')
        return res
    except Exception as e:
        logger.error(f"[Despachos] No pude espejar el servicio de Backroads: {e}")
        return {'ok': False, 'error': str(e)[:200]}


def backroads_pendientes(desde: date) -> list:
    """Todos los servicios de Backroads desde una fecha en adelante."""
    if not backroads_disponible():
        return []
    try:
        _, _, _, valores, combinadas = _leer_backroads()
        filas = [f for f in _backroads_filas(valores, combinadas) if f['fecha'] >= desde]
        return sorted(filas, key=lambda f: (f['fecha'], f['grupo'], f['actividad']))
    except Exception as e:
        logger.error(f"[Backroads] No pude leer la planilla: {e}")
        return []


def backroads_sueltas() -> list:
    """Los servicios de la planilla de Backroads que todavía no tienen fecha."""
    if not backroads_disponible():
        return []
    try:
        _, _, _, valores, combinadas = _leer_backroads()
        return backroads_sin_fecha(valores, combinadas)
    except Exception as e:
        logger.error(f"[Backroads] No pude leer la planilla: {e}")
        return []


def backroads_check() -> list:
    if not GOOGLE_AVAILABLE:
        return ["❌ Faltan las librerías de Google."]
    if not os.environ.get('GOOGLE_CREDENTIALS_JSON'):
        return ["❌ Falta GOOGLE_CREDENTIALS_JSON."]
    if not _id_backroads():
        return ["❌ Falta la variable BACKROADS_SHEET_ID."]
    lineas = [f"Planilla: `{_id_backroads()}`"]
    try:
        _, _, hoja, valores, combinadas = _leer_backroads()
        filas = _backroads_filas(valores, combinadas)
        sin_pax = [f for f in filas if not f['pax']]
        lineas.append(f"✅ La puedo leer. Hoja *{hoja}*, {len(filas)} servicios cargados.")
        if filas:
            fechas = [f['fecha'] for f in filas]
            lineas.append(f"Van del {min(fechas).strftime('%d/%m/%Y')} al {max(fechas).strftime('%d/%m/%Y')}.")
            lineas.append(f"Sin pasajeros cargados: {len(sin_pax)}.")
        sueltas = backroads_sin_fecha(valores, combinadas)
        if sueltas:
            lineas.append(f"Sin fecha (no van a DESPACHOS): {len(sueltas)}, "
                          f"filas {', '.join(str(f['nro']) for f in sueltas)}.")
    except Exception as e:
        err = str(e)
        lineas.append("❌ No pude abrirla: " + ('no está compartida con la cuenta del bot.'
                                                if '403' in err or '404' in err else err[:160]))
        try:
            import drive_service
            lineas.append(f"Cuenta del bot: `{drive_service.cuenta_del_bot()}`")
        except Exception:
            pass
    return lineas
