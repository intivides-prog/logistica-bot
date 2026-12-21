"""
Borrar por Telegram un servicio, un día entero o un box lunch, de DESPACHOS y del Calendar.

    "borrar el kayak de Julie del 23/12"
    "borrá el día 23/12"            (todo lo de ese día)
    "borrá el box lunch de personal del 20/12"

Borrar no se deshace, así que el bot primero muestra exactamente qué filas de
DESPACHOS y qué eventos del Calendar se van, y borra solo cuando le contestan
"confirmar" (o "confirmar 2" para una sola de la lista).

Este módulo tiene solo la lógica: leer el pedido, elegir las filas y los eventos.
Leer y escribir en Google lo hacen sheets_service y calendar_service.
"""
import re
from datetime import date

import parser as msg_parser
from parser import _sin_tildes

# El pedido tiene que empezar con el verbo: así "sacá 2 vegetarianos" o
# "cambiá el guía" siguen siendo cambios de una salida, no borrados.
_VERBO = r'^\s*(?:che[\s,]+|porfa[\s,]+|por\s+favor[\s,]+)?(?:/?borr\w*|elimin\w*)\b'

# "borrá el guía / la hora / las restricciones ..." es editar un dato, no borrar el servicio
_CAMPO = (r'^\s*(?:el|la|los|las|un|una|\d+)?\s*(?:gu[ií]as?|hora\w*|restricci\w*|dietas?|hotel\w*|chofer\w*|'
          r'conductor\w*|nombres?|agencias?|talles?|observaci\w*|obs|menores?|extras?|'
          r'veg\w*|celi\w*|nota\s*#?\s*\d)\b')

# Palabras que hablan de qué borrar pero no sirven para buscar la fila
_RELLENO = {
    'el', 'la', 'los', 'las', 'lo', 'de', 'del', 'al', 'a', 'en', 'y', 'o', 'que', 'por', 'para',
    'un', 'una', 'unos', 'unas', 'ese', 'esa', 'eso', 'esos', 'esas', 'este', 'esta', 'esto',
    'favor', 'porfa', 'che', 'todo', 'toda', 'todos', 'todas', 'dia', 'dias', 'fecha',
    'servicio', 'servicios', 'salida', 'salidas', 'excursion', 'excursiones', 'despacho',
    'despachos', 'planilla', 'calendar', 'calendario', 'evento', 'eventos', 'fila', 'filas',
    'hay', 'tiene', 'tenemos', 'cargado', 'cargada', 'cargo', 'cargaste', 'pedido', 'pedi',
    'hoy', 'manana', 'pasado', 'lunes', 'martes', 'miercoles', 'jueves', 'viernes', 'sabado',
    'domingo', 'enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto',
    'septiembre', 'setiembre', 'octubre', 'noviembre', 'diciembre', 'con', 'sin', 'solo',
    'box', 'lunch', 'lunches', 'bl', 'blt', 'blg', 'perso', 'personal', 'pax', 'hs', 'entrega',
    'tal', 'cosa', 'ese', 'uno', 'dos', 'tres', 'cuatro', 'cinco', 'seis', 'siete', 'ocho',
    'nueve', 'diez', 'solamente',
}

_BL = r'\bbox\s*lunch\w*|\bbl[tg]?\b|\bblt?\s*perso'


def parse_borrar(text: str, today: date | None = None) -> dict | None:
    """
    Lee un pedido de borrado. Devuelve None si el mensaje no es eso.
    {'tipo': 'dia' | 'bl' | 'servicio', 'fecha': date o None, 'palabras': [...],
     'nombre': lo que vino entre comillas o None}
    """
    t = _sin_tildes(text)
    m = re.search(_VERBO, t)
    if not m:
        return None
    resto = t[m.end():]
    if re.match(_CAMPO, resto):
        return None

    fecha = msg_parser.detect_date(text, today)
    hoy = today or date.today()
    if fecha and (fecha - hoy).days > 180 and not re.search(r'\d{1,2}/\d{1,2}/\d{2,4}', t):
        # Sin año, "el 20/12" cuando hoy es 21/12 es ayer, no el año que viene:
        # para borrar tiene sentido mirar para atrás
        try:
            fecha = fecha.replace(year=fecha.year - 1)
        except ValueError:
            pass
    mq = re.search(r'["“”«»]([^"“”«»]{2,60})["“”«»]', text)
    nombre = ' '.join(mq.group(1).split()) if mq else None

    es_bl = bool(re.search(_BL, resto))
    # Sacar fechas y horas antes de buscar palabras
    limpio = re.sub(r'\b\d{1,2}\s*[/-]\s*\d{1,2}(?:\s*[/-]\s*\d{2,4})?\b', ' ', resto)
    limpio = re.sub(r'\b\d{1,2}\s+de\s+[a-z]+\b', ' ', limpio)
    limpio = re.sub(r'\b\d{1,2}(?::\d{2})?\s*(?:hs|h)\b', ' ', limpio)
    palabras = [w for w in re.findall(r'[a-z0-9]+', limpio)
                if len(w) >= 3 and not w.isdigit() and w not in _RELLENO]
    if nombre:
        palabras = [w for w in palabras if w not in _sin_tildes(nombre).split()]

    if es_bl:
        tipo = 'bl'
    elif not palabras and not nombre and re.search(r'\b(?:dia|todo|toda|todos|todas)\b', resto):
        tipo = 'dia'
    else:
        tipo = 'servicio'

    # "del calendar" solo saca eventos; "de despachos" solo saca filas
    cal = re.search(r'\b(?:calendar\w*|calendario|agenda)\b', resto)
    desp = re.search(r'\b(?:despachos|planilla)\b', resto)
    destino = 'calendar' if (cal and not desp) else ('despachos' if (desp and not cal) else 'ambos')

    # Sin fecha y sin nada que diga qué borrar, no es un pedido de borrado
    hay_objeto = bool(palabras or nombre or es_bl or
                      re.search(r'\b(?:dia|servicio|salida|excursion|despacho)', resto))
    if not fecha and not hay_objeto:
        return None
    return {'tipo': tipo, 'fecha': fecha, 'palabras': palabras, 'nombre': nombre,
            'destino': destino}


# ── Elegir filas ──────────────────────────────────────────────────────────────

def texto_fila(celdas: list) -> str:
    """Todo lo que se lee de una fila de DESPACHOS, para buscar palabras."""
    return _sin_tildes(' '.join(str(c) for c in celdas))


def es_fila_bl(celdas: list) -> bool:
    """Un despacho de box lunch: BOX LUNCH en Actividad o 'N BL perso' en Detalles."""
    actividad = _sin_tildes(celdas[4] if len(celdas) > 4 else '')
    detalles = _sin_tildes(celdas[5] if len(celdas) > 5 else '')
    return ('box lunch' in actividad or
            bool(re.search(r'^\s*(?:\d+\s*bl\s*\+\s*)?\d*\s*bl\s+perso\s*$', detalles)))


def _coincide(celdas: list, pedido: dict) -> bool:
    texto = texto_fila(celdas)
    if pedido.get('nombre') and _sin_tildes(pedido['nombre']) not in texto:
        return False
    return all(p in texto for p in pedido.get('palabras') or [])


def elegir_filas(filas: list, pedido: dict) -> list:
    """
    filas: [{'fila', 'celdas'}] del día. Devuelve las que pide el mensaje.
    Un día entero son todas; un box lunch, los despachos de box lunch (y entre
    ellos los que nombra); un servicio, las que tienen todas las palabras.
    """
    if pedido['tipo'] == 'dia':
        return list(filas)
    if pedido['tipo'] == 'bl':
        bls = [f for f in filas if es_fila_bl(f['celdas'])]
        elegidas = [f for f in bls if _coincide(f['celdas'], pedido)]
        if elegidas or not (pedido.get('palabras') or pedido.get('nombre')):
            return elegidas
        # "borrá el box lunch del kayak": no es un despacho suelto, es el de esa salida
        return [f for f in filas if _coincide(f['celdas'], pedido)]
    if not (pedido.get('palabras') or pedido.get('nombre')):
        return list(filas)           # sin pistas: se muestran todas y se elige por número
    return [f for f in filas if _coincide(f['celdas'], pedido)]


def necesita_numero(pedido: dict, items: list) -> bool:
    """Un servicio sin pistas y con varias cosas: hay que decir cuál."""
    return (pedido['tipo'] == 'servicio' and len(items) > 1
            and not (pedido.get('palabras') or pedido.get('nombre')))


# ── Elegir eventos ────────────────────────────────────────────────────────────

def _cliente(celdas: list) -> str:
    return _sin_tildes(celdas[1] if len(celdas) > 1 else '').strip()


def evento_es_de_fila(ev: dict, celdas: list) -> bool:
    """
    ¿Este evento del Calendar es el de esta fila? Se usa cuando el bot no tiene
    guardado el id: por el cliente (o el grupo de Backroads), por la nota tal cual,
    o por la cantidad de box lunch de personal.
    """
    titulo = _sin_tildes(ev.get('summary'))
    cliente = _cliente(celdas)
    if cliente.startswith('backroads'):
        # "Backroads ARL-M-HC-T-~~-037:2026-12-23." en DESPACHOS, el mismo grupo en el título,
        # y la misma actividad
        actividad = _sin_tildes(celdas[4] if len(celdas) > 4 else '').strip()
        return cliente.rstrip('.') in titulo and (not actividad or actividad in titulo)
    if cliente and len(cliente) >= 3 and cliente in titulo:
        return True
    actividad = _sin_tildes(celdas[4] if len(celdas) > 4 else '').strip()
    if actividad and actividad == titulo.strip():
        return True                                     # una nota: el título es el texto
    if es_fila_bl(celdas):
        m = re.search(r'(\d+)\s*bl\s+perso', _sin_tildes(celdas[5] if len(celdas) > 5 else ''))
        cant = m.group(1) if m else ''
        return bool(re.search(rf'\b{cant}\s*bl personal\b', titulo)) if cant else 'bl personal' in titulo
    return False


def eventos_de_fila(f: dict, eventos: list, ligados: dict) -> list:
    """Los eventos de una fila: los que el bot tiene guardados y los que la nombran."""
    ids = list(ligados.get(f['fila']) or [])
    for ev in eventos:
        if ev['id'] not in ids and evento_es_de_fila(ev, f['celdas']):
            ids.append(ev['id'])
    por_id = {ev['id']: ev for ev in eventos}
    return [por_id[i] for i in ids if i in por_id]


def evento_coincide(ev: dict, pedido: dict) -> bool:
    """Un evento sin fila en DESPACHOS que el pedido nombra igual (por título o descripción)."""
    texto = _sin_tildes((ev.get('summary') or '') + '\n' + (ev.get('description') or ''))
    palabras = pedido.get('palabras') or []
    if pedido['tipo'] == 'dia':
        return bool(ev.get('del_bot'))
    if pedido['tipo'] == 'bl' and not palabras and not pedido.get('nombre'):
        return bool(re.search(r'\bbl personal\b|box lunch', texto))
    if not palabras and not pedido.get('nombre'):
        return False
    if pedido.get('nombre') and _sin_tildes(pedido['nombre']) not in texto:
        return False
    return all(p in texto for p in palabras)


def armar_items(elegidas: list, eventos: list, pedido: dict, ligados: dict) -> list:
    """
    La lista numerada que se muestra antes de borrar. Cada ítem es una fila de
    DESPACHOS con sus eventos, o un evento suelto del Calendar (sin fila).
    Con "del calendar" las filas no se tocan: cada evento es un ítem.
    Con "de despachos" los eventos no se tocan.
    """
    destino = pedido.get('destino') or 'ambos'
    items, usados = [], set()
    for f in elegidas:
        evs = eventos_de_fila(f, eventos, ligados)
        usados.update(ev['id'] for ev in evs)
        if destino == 'calendar':
            items += [{'fila': None, 'eventos': [ev]} for ev in evs]
        else:
            items.append({'fila': f, 'eventos': evs if destino == 'ambos' else []})
    if destino != 'despachos':
        for ev in eventos:
            if ev['id'] not in usados and evento_coincide(ev, pedido):
                usados.add(ev['id'])
                items.append({'fila': None, 'eventos': [ev]})
    return items


def numeros_elegidos(texto: str, cuantas: int) -> list | None:
    """'confirmar' → todas (None); 'confirmar 2' o 'confirmar 1 y 3' → [1, 3]."""
    nums = [int(n) for n in re.findall(r'\d+', texto)]
    if not nums:
        return None
    return sorted({n for n in nums if 1 <= n <= cuantas})


def linea_fila(i: int, celdas: list) -> str:
    """'1. 7:30 hs · Backroads ARL… · TREKKING CERRO CENTINELA · 3 BL perso'"""
    partes = [str(c).strip() for c in (celdas[0], celdas[1], celdas[4], celdas[5], celdas[6])
              if str(c).strip()]
    return f"{i}. " + ' · '.join(partes) if partes else f"{i}. (fila vacía)"
