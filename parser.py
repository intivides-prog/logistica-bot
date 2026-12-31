"""
Parser de lenguaje natural para pedidos de planilla.
Ejemplos que entiende:
  "hace una planilla para kayak mascardi para 4 pax"
  "plani kayak mascardi 3 pax el 14/4, guia julian"
  "kayak mascardi 5 pax 15/3, guia rodri, 2 vegetarianos"
  "fd kayak tres reyes 6 pax 20/4 julian donatelli"
"""

import re
from datetime import date, datetime, timedelta

SITES = {
    'mascardi':     'Lago Mascardi',
    'tres reyes':   'Tres Reyes',
    'nahuel':       'Lago Nahuel Huapi',
    'llao':         'Llao Llao',
    'pampa linda':  'Pampa Linda',
    'colonia suiza':'Colonia Suiza',
    'traful':       'Lago Traful',
    'espejo':       'Lago Espejo',
    'villa la angostura': 'Villa La Angostura',
    'vla':          'Villa La Angostura',
    'moreno':       'Lago Moreno',
    'gutierrez':    'Lago Gutiérrez',
    'guillelmo':    'Lago Guillelmo',
    'steffen':      'Lago Steffen',
    'hess':         'Lago Hess',
    'roca':         'Lago Roca',
    'correntoso':   'Lago Correntoso',
    'escondido':    'Lago Escondido',
    'catedral':     'Base Cerro Catedral',
    'frey':         'Refugio Frey',
    'goye':         'Cerro Goye',
    'bella vista':  'Bella Vista',
    'bahia lopez':  'Bahía López',
    'puerto panuelo': 'Puerto Pañuelo',
    'pañuelo':      'Puerto Pañuelo',
    'arelauquen':   'Arelauquen',
    'manso':        'Río Manso',
    'limay':        'Río Limay',
    'alerces':      'Cascada de los Alerces',
    'valle encantado': 'Valle Encantado',
    'tronador':     'Tronador',
    'san martin':   'San Martín de los Andes',
    'lopez':        'Cerro López',
    'ventana':      'Cerro Ventana',
    'cerro campanario': 'Cerro Campanario',
    'centinela':    'Cerro Centinela (VLA)',
    'arrayanes':    'Bosque de Arrayanes (VLA)',
    'tristeza':     'Brazo Tristeza',
    'cerro llao':   'Cerro Llao Llao',
    'lagos y montanas': 'Lagos y Montañas',
    'peninsula petit': 'Península Petit',
    'radisson':     'Radisson Blu',
    'circuito chico': 'Circuito Chico',
}

MONTHS_ES = {
    'enero':1,'febrero':2,'marzo':3,'abril':4,'mayo':5,'junio':6,
    'julio':7,'agosto':8,'septiembre':9,'octubre':10,'noviembre':11,'diciembre':12
}

DAYS_ES = {
    'lunes': 0, 'martes': 1, 'miércoles': 2, 'miercoles': 2,
    'jueves': 3, 'viernes': 4, 'sábado': 5, 'sabado': 5, 'domingo': 6,
}

# ── Consultas de fecha en lenguaje natural ────────────────────────────────────

# ══ Varias reservas en un mismo mensaje ══════════════════════════════════════

def split_reservas(text: str) -> list:
    """
    Separa un mensaje con varias salidas. Cada línea (o cada ítem numerado /
    con guión) es una salida, siempre que mencione una actividad.
    Devuelve [] si es un pedido de una sola salida.
    """
    bruto = [l.strip() for l in text.splitlines()]
    lineas = []
    for l in bruto:
        l = re.sub(r'^\s*(?:\d{1,2}[.)\-]|[-•*·])\s*', '', l).strip()
        if l:
            lineas.append(l)
    # Encabezado tipo "para el viernes:" que aplica a todas
    encabezado = ''
    if lineas and not mentions_activity(lineas[0]) and len(lineas) > 1:
        encabezado = lineas.pop(0).rstrip(':').strip()
    con_actividad = [l for l in lineas if mentions_activity(l)]
    if len(con_actividad) < 2:
        return []
    salidas = []
    for l in lineas:
        if not mentions_activity(l):
            # línea suelta de detalle: se suma a la anterior
            if salidas:
                salidas[-1] = salidas[-1] + ' ' + l
            continue
        salidas.append((encabezado + ' ' + l).strip() if encabezado else l)
    return salidas


def parse_reservas(text: str) -> list:
    """Devuelve una lista de salidas parseadas, o [] si no es un mensaje en lote."""
    trozos = split_reservas(text)
    if not trozos:
        return []
    return [parse_message(t) for t in trozos]


# "en la 2 el guía es Fede" / "la primera son 5 pax" / "a la 3 agregale hotel X"
ORDINALES = {
    'primera': 1, 'primero': 1, 'uno': 1, 'una': 1,
    'segunda': 2, 'segundo': 2, 'dos': 2,
    'tercera': 3, 'tercero': 3, 'tres': 3,
    'cuarta': 4, 'cuarto': 4, 'cuatro': 4,
    'quinta': 5, 'quinto': 5, 'cinco': 5,
    'ultima': 99, 'último': 99, 'ultimo': 99,
}


def parse_correccion_lote(text: str, total: int):
    """
    Detecta a qué salida del lote se refiere una corrección.
    Devuelve (indice_0based, texto_sin_la_referencia) o None.
    """
    t = _sin_tildes(text)
    m = re.search(r'\b(?:en|a|para|de)\s+(?:la|el)\s+(\d{1,2}|' + '|'.join(ORDINALES) + r')\b', t)
    if not m:
        m = re.search(r'^\s*(?:la|el)\s+(\d{1,2}|' + '|'.join(ORDINALES) + r')\b', t)
    if not m:
        return None
    crudo = m.group(1)
    num = int(crudo) if crudo.isdigit() else ORDINALES.get(crudo, 0)
    if num == 99:
        num = total
    if not (1 <= num <= total):
        return None
    resto = (text[:m.start()] + ' ' + text[m.end():]).strip()
    return num - 1, resto



BACKROADS_GRUPOS = {
    'multi adventure': 'Multi Adventure', 'multi': 'Multi Adventure', 'ma': 'Multi Adventure',
    'easygoing': 'Easygoing', 'easy': 'Easygoing',
    'regular': 'Regular',
}
# Las actividades y servicios tal como están escritos en la planilla de Backroads.
# Sirven para saber de qué fila habla el mensaje cuando hay varias el mismo día.
BACKROADS_ACTIVIDADES = {
    'valle encantado': 'Valle Encantado', 'valle': 'Valle Encantado',
    'cerro otto': 'Cerro Otto', 'otto': 'Cerro Otto',
    'cerro goye': 'Cerro Goye', 'goye': 'Cerro Goye',
    'challhuaco': 'Challhuaco', 'challu': 'Challhuaco',
    'pampa linda': 'Pampa Linda', 'pampa': 'Pampa Linda',
    'cerro huinca': 'Cerro Huinca', 'huinca': 'Cerro Huinca',
    'cerro centinela': 'Cerro Centinela', 'centinela': 'Cerro Centinela',
    'cerro llao llao': 'Cerro Llao Llao', 'llao llao': 'Cerro Llao Llao',
    'rafting': 'Rafting',
    'mtb': 'MTB', 'mountain bike': 'MTB', 'bici': 'MTB',
}
BACKROADS_SERVICIOS = {
    'choferes': 'Choferes', 'chofer': 'Choferes',
    'curanto': 'Curanto', 'eepp': 'EEPP',
    'blt': 'BLT',
}


def detect_opciones_bl(t: str) -> dict:
    """
    Las opciones de box lunch que eligió cada pasajero: "2 A, 2 B, 1 C".
    Una letra suelta después de un número es demasiado común en castellano
    ("10 a las 8"), así que solo se toma en serio si el mensaje habla de
    opciones o si vienen varias letras juntas, como en la planilla.
    """
    halladas = {}
    # "2 A," · "2a" · "1 C" al final · "5 D 3 E"
    for m in re.finditer(r'(\d+)\s*(?:opci(?:on|ón)(?:es)?\s*)?([a-e])'
                         r'(?=\s*[,;.]|\s*\by\b|\s*$|\s+\d)', t):
        halladas[m.group(2).upper()] = int(m.group(1))
    # "opción A: 2" · "opcion b 3"
    for m in re.finditer(r'opci(?:on|ón)(?:es)?\s*([a-e])\b\s*[:=]?\s*(\d+)', t):
        halladas[m.group(1).upper()] = int(m.group(2))

    if not halladas:
        return {}
    if 'opci' in t or len(halladas) >= 2:
        return halladas
    return {}


def parse_backroads(text: str) -> dict | None:
    """
    "Backroads Multi Adventure del 9/12, 12 pax, 2 veggie y 1 vegan"
    Devuelve los datos para completar la fila, o None si no habla de Backroads.
    """
    t = _sin_tildes(text)
    if 'backroads' not in t:
        return None

    grupo = None
    for clave in sorted(BACKROADS_GRUPOS, key=len, reverse=True):
        if re.search(rf'\b{re.escape(clave)}\b', t):
            grupo = BACKROADS_GRUPOS[clave]
            break

    dietas = {}
    for m in re.finditer(r'(\d+)\s*(regular(?:es)?)\b', t):
        dietas['regular'] = int(m.group(1))
    leidas = parse_restricciones(text) or ''
    for m in re.finditer(r'(\d+)x\s+(vegetariano|vegano|pescetariano)/a', leidas):
        dietas[{'vegetariano': 'veggie', 'vegano': 'vegan',
                'pescetariano': 'pescetarian'}[m.group(2)]] = int(m.group(1))

    personal = detect_personal(text)
    pax = detect_pax(text)
    if pax is None:
        m = re.search(r'\bson\s+(\d+)\b(?!\s*(?:x\s*)?(?:veg|celi|pesc|pesca|diab|alerg|intoler|sin\s|kosher|halal|menor|nin|chic|perso|bl\b|box))', t)
        pax = int(m.group(1)) if m else None
    if pax is None:
        # "20 box lunch", "20 BLT": los box lunch del servicio son uno por pasajero
        pax = detect_bl_servicio(text)
    if pax is None:
        # "20 + 3 perso", como se lee en DESPACHOS
        m = re.search(r'(?<![\d/:.-])\b(\d{1,3})\s*\+\s*\d+\s*(?:bl\s*)?perso', t)
        pax = int(m.group(1)) if m else None

    opciones = detect_opciones_bl(t)

    # La actividad y el servicio no se cargan: sirven para saber de qué fila habla
    # el mensaje cuando hay más de un servicio el mismo día.
    actividad = servicio = None
    for clave in sorted(BACKROADS_ACTIVIDADES, key=len, reverse=True):
        if re.search(rf'\b{re.escape(clave)}\b', t):
            actividad = BACKROADS_ACTIVIDADES[clave]
            break
    for clave in sorted(BACKROADS_SERVICIOS, key=len, reverse=True):
        if re.search(rf'\b{re.escape(clave)}\b', t):
            servicio = BACKROADS_SERVICIOS[clave]
            break

    return {
        'fecha': detect_date(text),
        'grupo': grupo,
        'actividad': actividad,
        'servicio': servicio,
        'pax': pax,
        'personal': personal,
        'dietas': dietas,
        'opciones': opciones,
        # "entrega 7:30", "despacho a las 8", "7:30 hs"
        'hora_entrega': detect_hora_entrega(text) or detect_hora(text),
    }


def parse_date_query(text: str) -> date | None:
    """
    Detecta si el mensaje es una consulta de qué hay en una fecha.
    Ej: "qué hay el viernes", "que tenemos el 12/2", "qué salidas hay el viernes 2/3"
    Devuelve la fecha consultada, o None si no es una consulta.
    """
    t = text.lower().strip()

    if not re.search(
        r'qu[eé]\s+(?:hay|tenemos|salidas?|excursion|pasa|queda|sale)|'
        r'(?:hay|tenemos)\s+(?:algo|salidas?)|mostrame\s+(?:el|la|los)',
        t
    ):
        return None

    today = date.today()

    # "pasado mañana" — antes de "mañana"
    if re.search(r'pasado\s+ma[ñn]ana', t):
        return today + timedelta(days=2)

    # "mañana"
    if 'mañana' in t or 'manana' in t:
        return today + timedelta(days=1)

    # "hoy"
    if 'hoy' in t:
        return today

    # "esta semana" / "la semana que viene" → primer día
    if re.search(r'esta\s+semana', t):
        return today
    if re.search(r'semana\s+que\s+viene|pr[oó]xima\s+semana', t):
        monday = today + timedelta(days=(7 - today.weekday()))
        return monday

    # D/M — tiene prioridad sobre día de semana si viene con fecha exacta
    dm = re.search(r'\b(\d{1,2})/(\d{1,2})(?:/(\d{4}))?\b', text)
    if dm:
        day, month = int(dm.group(1)), int(dm.group(2))
        year = int(dm.group(3)) if dm.group(3) else (
            today.year if month >= today.month else today.year + 1
        )
        try:
            return date(year, month, day)
        except ValueError:
            pass

    # "D de mes"
    de_mes = re.search(r'\b(\d{1,2})\s+de\s+([a-záéíóú]+)', t)
    if de_mes:
        day = int(de_mes.group(1))
        month = MONTHS_ES.get(de_mes.group(2))
        if month:
            year = today.year if month >= today.month else today.year + 1
            try:
                return date(year, month, day)
            except ValueError:
                pass

    # Día de semana: "el viernes", "el próximo martes"
    for day_name, day_num in DAYS_ES.items():
        if day_name in t:
            days_ahead = day_num - today.weekday()
            if days_ahead <= 0:
                days_ahead += 7
            return today + timedelta(days=days_ahead)

    return None

# ── Números en palabras ───────────────────────────────────────────────────────
NUM_WORDS = {
    'un': '1', 'uno': '1', 'una': '1',
    'dos': '2', 'tres': '3', 'cuatro': '4', 'cinco': '5',
    'seis': '6', 'siete': '7', 'ocho': '8', 'nueve': '9', 'diez': '10',
}
# patrón que acepta dígito O palabra numérica
_NUM = r'(\d+|un[ao]?|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez)'

def _n(m, g=1):
    """Convierte grupo g del match a número string (dígito o palabra)."""
    val = (m.group(g) or '1').lower().strip()
    return NUM_WORDS.get(val, val if val.isdigit() else '1')

# Palabras clave para detección rápida en parse_update
DIET_KEYWORDS = (
    r'restrict|vegetar|veggie|vegan|pescatar|celi[aá]c|gluten|tacc|'
    r'lactosa|al[eé]rgi|alergi|intoleran|diab[eé]t|frutos?\s+secos?|mariscos?|kosher|halal|'
    r'no\s+come[n]?\s'
)



# ── Lectura de restricciones ─────────────────────────────────────────────────
# El mensaje se parte en ítems (por comas, "y", punto y coma, renglones o antes de
# cada número) y en cada ítem se busca la restricción con su cantidad, delante
# ("2 celíacos", "dos veganas", "2 pax vegetarianos") o detrás ("veggie x2",
# "vegetarianos: 2"). Lo que va después de "Restricciones:" se guarda entero:
# si un ítem no se reconoce ("sin cebolla", "alergia a la frutilla"), queda
# escrito tal cual en vez de perderse.

_NUM_R = r'(\d{1,2}|un[ao]?|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez)'
_QUIENES = (r'(?:\s*x)?(?:\s+(?:pax|personas?|pasajer[oa]s?|chicos?|ni[nñ]os?|'
            r'adultos?|de\s+ell[oa]s|son|es|people|guests?)\b)?\s*')
_DESPUES = r'\s*(?::|=|x|\(|-)\s*(\d{1,2})\b\)?'

# (etiqueta, patrón). El orden importa: lo más específico primero.
RESTRICCIONES = [
    ('celíaco/a (sin TACC)', r'celiac[oa]s?(?:\s*\(?\s*(?:sin\s+tacc|sin\s+gluten)\s*\)?)?|celiacs?'),
    ('sin TACC',             r'sin\s+tacc|sin\s+gluten|gluten[\s-]*free|libres?\s+de\s+gluten|'
                             r'intolerantes?\s+al\s+gluten|intolerancia\s+al\s+gluten|no\s+(?:come|comen|puede)\s+gluten'),
    ('vegano/a',             r'vegan[oa]s?|vegans?'),
    ('pescetariano/a',       r'pesc[ae]tarian[oa]s?|pesc[ae]tarians?'),
    ('vegetariano/a',        r'vegetarian[oa]s?|vegetarians?|veggies?|no\s+(?:come|comen)\s+carnes?'),
    ('sin lactosa',          r'sin\s+lactosa|intolerantes?\s+a\s+la\s+lactosa|intolerancia\s+a\s+la\s+lactosa|'
                             r'lactose[\s-]*free|dairy[\s-]*free|sin\s+lacteos|no\s+(?:come|comen|toma|toman)\s+lacteos'),
    ('diabético/a',          r'diabetic[oa]s?|diabetics?|sin\s+azucar'),
    ('embarazada',           r'embarazadas?|pregnant'),
    ('kosher',               r'kosher'),
    ('halal',                r'halal'),
]
_NUM_PALABRA = {'un': 1, 'uno': 1, 'una': 1, 'dos': 2, 'tres': 3, 'cuatro': 4, 'cinco': 5,
                'seis': 6, 'siete': 7, 'ocho': 8, 'nueve': 9, 'diez': 10}
_ALIMENTO_EN = {'nuts': 'frutos secos', 'nut': 'frutos secos', 'tree nuts': 'frutos secos',
                'peanut': 'maní', 'peanuts': 'maní', 'shellfish': 'mariscos', 'seafood': 'mariscos',
                'egg': 'huevo', 'eggs': 'huevo', 'dairy': 'lácteos', 'fish': 'pescado',
                'mani': 'maní', 'lacteos': 'lácteos', 'sesamo': 'sésamo', 'nuez': 'nueces'}
# Alergias e intolerancias con lo que no pueden comer: "alérgico a la frutilla", "nut allergy"
_ALERGIA = [
    r'(?:alergi[ao]s?|alergic[oa]s?|intolerantes?|intolerancias?)\s+(?:a\s+(?:la|los|las|el)\s+|al\s+|a\s+|de\s+|con\s+)?(.+)',
    r'(.+?)\s+allerg(?:y|ies|ic)\b',
    r'allergic\s+to\s+(.+)',
]
# Palabras de comida o salud: un ítem con número que las tenga y no se reconozca
# ("1 dieta keto", "1 low fodmap") se guarda tal cual aunque no diga "Restricciones:"
_PISTA_COMIDA = (r'\b(?:dieta\w*|keto|paleo|fodmap|ayun\w*|com[ea]n?|comer|toma\w*|alcohol|carnes?|cerdo|'
                 r'pollo|pescados?|huevos?|lact\w*|leche|queso|gluten|harinas?|azucar|sal|picante|ajo|'
                 r'cebollas?|frutas?|verduras?|mariscos?|soja|nueces|mani|sesamo|crud[oa]s?|organic\w*|'
                 r'aliment\w*|menu|vianda|medic\w*)\b')
# Lo que no come: "sin cebolla", "no come cerdo"
_NO_COME = r'(?:sin|no\s+(?:come|comen|puede\s+comer|pueden\s+comer|eats?)|no)\s+(.+)'
# Lo que no es restricción aunque aparezca en el mismo ítem
_RUIDO = (r'\b(?:pax|guia|hotel|chofer|conductor|agencia|nombre|reserva|kayak|trekking|salida|hs|'
          r'traslados?|transfer|equipos?|traje|neoprene|bicis?|personal|perso|menores?|chicos?|ninos?)\b')
# Dónde arranca la lista de restricciones escrita a mano
_ROTULO = r'\b(?:restricci\w*|dietas?|diet(?:ary)?|men[uú]s?\s+especial\w*)\s*(?:alimentari\w*\s*)?(?:son|ahora\s+son|quedan|=|:|-)?\s*:?\s*'
# Dónde termina: otro dato de la salida
_FIN_ROTULO = (r'\s*(?:\n|\b(?:gu[ií]a|hotel|chofer|conductor|agencia|nombre|reserva|hora|talles?|'
               r'pax)\b\s*[:=]|\b(?:en|para|del|de\s+la|al)\s+(?:el\s+|la\s+)?(?:kayak|trek\w*|tronador|'
               r'salida|reserva|valle)\b)')


def _a_numero(v) -> int | None:
    if not v:
        return None
    v = v.strip().lower()
    return int(v) if v.isdigit() else _NUM_PALABRA.get(v)


def _items(t: str) -> list:
    """Parte un texto en ítems de restricción."""
    partes = re.split(r'\s*(?:,|;|\n|\.\s|\s+y\s+|\s+e\s+|\s+and\s+|\s+\+\s+|\s+/\s+)\s*', t)
    items = []
    for p in partes:
        # "1 vegetariano 1 celiaco": un número nuevo arranca otro ítem
        items += [x for x in re.split(r'\s+(?=(?:\d{1,2}|un[ao]?|dos|tres|cuatro|cinco)\s*x?\s+[a-z])', p) if x]
    return [i.strip(' .:-') for i in items if i.strip(' .:-')]


def _cuanto(item: str, m, pax) -> tuple:
    """La cantidad de una restricción dentro de su ítem: detrás, delante, 'todos' o 1."""
    despues = re.match(_DESPUES, item[m.end():])
    if despues:
        return int(despues.group(1)), m.end() + despues.end()
    antes = re.search(rf'\b{_NUM_R}{_QUIENES}$', item[:m.start()])
    if antes:
        return _a_numero(antes.group(1)) or 1, m.end()
    if pax and re.search(r'\btod[oa]s\b|\ball\b', item[:m.start()]):
        return pax, m.end()
    return 1, m.end()


def _sin_cantidad(item: str) -> tuple:
    """'2x sin cebolla' → (2, 'sin cebolla'); 'sin cebolla (2)' → (2, 'sin cebolla')."""
    n = 1
    m = re.match(rf'{_NUM_R}{_QUIENES}', item)
    if m and m.group(1):
        n = _a_numero(m.group(1)) or 1
        item = item[m.end():]
    m = re.search(rf'{_DESPUES}\s*$', item)
    if m:
        n = int(m.group(1))
        item = item[:m.start()]
    return n, item.strip(' .:-')


def parse_restricciones_detalle(text: str, pax: int | None = None) -> tuple:
    """
    Devuelve (restricciones, dudosas): el texto en el formato del bot
    ("2x celíaco/a (sin TACC), 1x alergia a frutilla") y la lista de ítems que
    no se reconocieron y se dejaron tal cual (para pedir ayuda a la IA).
    """
    t = _sin_tildes(text or '').lower()
    # Fechas y horas no son cantidades: "20/12 veggie" no son 12 veggies
    t = re.sub(r'\b\d{1,2}[/:.-]\d{1,2}(?:[/:.-]\d{2,4})?\b|\b\d+\s*(?:hs|h)\b', ' § ', t)

    # La parte después de "Restricciones:" se lee entera; el resto, solo lo que se reconoce
    rot = re.search(_ROTULO, t)
    libre, resto = '', t
    if rot and rot.end() < len(t):
        cola = t[rot.end():]
        fin = re.search(_FIN_ROTULO, cola)
        libre = cola[:fin.start()] if fin else cola
        resto = t[:rot.start()] + ' , ' + (cola[fin.start():] if fin else '')
        if re.fullmatch(r'\s*(?:ninguna?|no|-|nada|sin)?\s*', libre):
            libre = ''

    cuentas, orden, dudosas = {}, [], []

    def sumar(etiqueta, n):
        if etiqueta not in cuentas:
            cuentas[etiqueta] = 0
            orden.append(etiqueta)
        cuentas[etiqueta] += n

    def leer(item: str, es_libre: bool, previa: str | None):
        """Lee un ítem. Devuelve la etiqueta de alergia si la hubo (para 'a nueces y maní')."""
        hallado = None
        # Dietas conocidas: puede haber más de una en el ítem ("celíaco vegetariano")
        for etiqueta, termino in RESTRICCIONES:
            while (m := re.search(rf'\b(?:{termino})\b', item)):
                n, hasta = _cuanto(item, m, pax)
                sumar(etiqueta, n)
                item = item[:m.start()] + ' ' * (hasta - m.start()) + item[hasta:]
                hallado = (etiqueta, n)
        n, cuerpo = _sin_cantidad(item.strip())
        cuerpo = re.sub(r'\s*§\s*', ' ', cuerpo).strip()
        if not cuerpo:
            return None
        if hallado:
            # Lo que acompaña a la dieta no se pierde: "embarazada (sin fiambres crudos)",
            # "vegetariano estricto, no come huevo" → "vegetariano/a (estricto, no come huevo)"
            resto_item = re.sub(r'[()]', ' ', cuerpo)
            resto_item = re.sub(r'\s+', ' ', resto_item).strip(' ,.-:')
            vale = (len(re.sub(r'[^a-z]', '', resto_item)) >= 3
                    and not re.fullmatch(r'(?:tod[oa]s|all|son|es|de\s+ell[oa]s|pax|personas?)', resto_item)
                    and not re.search(_RUIDO, resto_item)
                    and (es_libre or re.search(_PISTA_COMIDA, resto_item)))
            if vale:
                etiqueta, cant = hallado
                cuentas[etiqueta] -= cant
                nueva = f"{etiqueta} ({resto_item})" if '(' not in etiqueta else f"{etiqueta[:-1]}, {resto_item})"
                sumar(nueva, cant)
                if cuentas[etiqueta] <= 0:
                    del cuentas[etiqueta]
                    orden.remove(etiqueta)
                if not es_libre:
                    dudosas.append(resto_item)      # la IA puede ordenarlo mejor
            return None
        for pat in _ALERGIA:
            m = re.search(pat, cuerpo)
            if m:
                comida = _ALIMENTO_EN.get(m.group(1).strip(), m.group(1).strip())
                if comida and not re.search(_RUIDO, comida) and len(comida.split()) <= 4:
                    tipo = 'intolerancia' if re.match(r'intoleran', cuerpo) else 'alergia'
                    sumar(f"{tipo} a {comida}", n)
                    return 'alergia'
        con_numero = bool(re.match(rf'\s*{_NUM_R}\b', item))
        m = re.fullmatch(_NO_COME, cuerpo)
        if m and not re.search(_RUIDO, m.group(1)) and len(m.group(1).split()) <= 4 \
                and (es_libre or re.match(r'no\s+(?:come|comen|puede|pueden|eats?)\b', cuerpo)
                     or (con_numero and cuerpo.startswith('sin '))):      # "1 sin sal"
            sumar(f"sin {_ALIMENTO_EN.get(m.group(1), m.group(1))}", n)
            return None
        if previa == 'alergia' and not con_numero and len(cuerpo.split()) <= 3 \
                and not re.search(_RUIDO, cuerpo):
            sumar(f"alergia a {_ALIMENTO_EN.get(cuerpo, cuerpo)}", n)   # "alergia a nueces y maní"
            return 'alergia'
        sospechosa = con_numero and re.search(_PISTA_COMIDA, cuerpo) and len(cuerpo.split()) <= 6
        if (es_libre or sospechosa) and not hallado and not re.search(_RUIDO, cuerpo):
            sumar(cuerpo, n)              # no lo conozco: queda escrito tal cual
            dudosas.append(cuerpo)
        return None

    previa = None
    for item in _items(libre):
        previa = leer(item, True, previa)
    previa = None
    for item in _items(resto):
        previa = leer(item, False, previa)

    if not cuentas:
        return None, []
    partes = [f"{cuentas[e]}x {e}" for e in orden]
    return ', '.join(partes), dudosas


def _contar_restricciones(valor: str) -> list:
    """'2x vegano/a, kosher' → [('vegano/a', 2), ('kosher', 1)]."""
    out = []
    for parte in re.split(r'\s*,\s*', valor or ''):
        parte = parte.strip()
        if not parte or parte.lower() in ('ninguna', 'ninguno', '-'):
            continue
        m = re.match(r'(\d+)\s*x\s+(.+)', parte)
        out.append((m.group(2).strip(), int(m.group(1))) if m else (parte, 1))
    return out


def combinar_restricciones(antes: str, nuevas: str, sumar: bool = True) -> str | None:
    """
    Junta dos listas sin repetir: 'agregá 1 celíaco' a '1x celíaco/a (sin TACC)'
    da '2x celíaco/a (sin TACC)' (sumar=True). Con sumar=False la cantidad nueva
    reemplaza a la vieja, para cuando se corrige un borrador ("son 2 vegetarianos").
    """
    total = {}
    for etiqueta, n in _contar_restricciones(antes):
        total[etiqueta] = total.get(etiqueta, 0) + n
    for etiqueta, n in _contar_restricciones(nuevas):
        total[etiqueta] = (total.get(etiqueta, 0) + n) if sumar else n
    if not total:
        return None
    return ', '.join(f"{n}x {e}" for e, n in total.items())


def parse_restricciones(text: str, pax: int | None = None) -> str | None:
    """
    Lee las restricciones alimentarias de un mensaje, con su cantidad:
      "2 celíacos y 1 vegano"           → "2x celíaco/a (sin TACC), 1x vegano/a"
      "dos veganas, una vegetariana"     → "2x vegano/a, 1x vegetariano/a"
      "vegetarianos: 2, celiacos: 1"     → "2x vegetariano/a, 1x celíaco/a (sin TACC)"
      "1 alérgico a frutos secos"        → "1x alergia a frutos secos"
      "Restricciones: sin cebolla"       → "1x sin cebolla"
    Sin número cuenta 1. Si la misma restricción aparece dos veces, suma.
    """
    return parse_restricciones_detalle(text, pax)[0]


# ══ Detectores reutilizables (reglas) ════════════════════════════════════════

def _sin_tildes(text: str) -> str:
    import unicodedata
    return ''.join(c for c in unicodedata.normalize('NFD', text.lower())
                   if unicodedata.category(c) != 'Mn')


# Orden importa: lo más específico primero.
# (condición sobre el texto sin tildes, nombre de la actividad)
ACTIVITY_RULES = [
    # Las más específicas primero: si no, "valle encantado hiking" cae en Valle a secas
    (r'bariloche\s+discover|\bdiscover\b',                          'Bariloche Discover'),
    (r'valle\s+encantado\s+hiking|hiking\s+valle\s+encantado',    'FD Valle Encantado Hiking'),
    (r'centinela',                                                  'FD Trekking Cerro Centinela'),
    (r'senderos\s+de\s+la\s+estepa|\bestepa\b',                        'FD MTB Senderos de la Estepa'),
    (r'arrayanes',                                                  'HD MTB Bosque de Arrayanes'),
    (r'cerro\s+llao|llao\s*-?\s*llao\s+hiking|hiking\s+llao',     'HD Hiking Cerro Llao-Llao'),
    (r'(naveg|barco|lancha).*tristeza|tristeza.*(naveg|barco|lancha)',  'Navegacion AC'),
    (r'brazo\s+tristeza|tristeza',                                  'Brazo Tristeza REG TRF PVT'),
    (r'\b(hd|half\s*day|medio\s*dia)\b.*\bkayak|\bkayak\b.*\b(hd|half\s*day|medio\s*dia)\b', 'HD Kayak'),
    (r'\bkayak\b.*\btrek|\btrek.*\bkayak\b',                       'FD Kayak y Trekking'),
    (r'\bkayak',                                                    'FD Kayak'),

    (r'limay|rios\s+y\s+lagos',                                     'Rios y Lagos del Limay'),
    (r'cascada|alerces|\bmanso\b',                                  'Lagos y Cascadas del Manso'),
    (r'san\s+martin|\bsma\b',                                       'San Martin de los Andes'),
    (r'\btrucha',                                                   'Valle Encantado Trucha'),
    (r'\bpollo|\bdisco\b',                                          'Valle Encantado Pollo'),
    (r'\basado\b',                                                  'Valle Asado'),
    (r'(?:bariloche|brc)\s+hiking.*\bcampestre\b',                   'Bariloche Hiking con Almuerzo Campestre'),
    (r'hiking|\bbrc\b',                                             'Bariloche Hiking'),
    (r'\bfrey\b',                                                   'FD Trekking Frey'),
    (r'goye|bella\s+vista',                                         'FD Trekking Bella Vista / Goye'),
    (r'(naveg|barco|lancha).*\b(ac|almuerzo|pvt|privad[ao])\b|\b(ac|almuerzo|pvt|privad[ao])\b.*(naveg|barco|lancha)',
                                                                    'Navegacion AC'),
    (r'naveg|barco|lancha',                                         'Navegacion Regular'),
    (r'lagos\s+y\s+monta[nñ]as',                                    'MTB'),
    (r'\bmtb\b|mountain\s*bike|\bbici',                             'MTB'),
    (r'tronador|glaciares|monta[nñ]as',                             'Montañas y Glaciares del Tronador'),
    (r'\btrek',                                                     'FD Trekking'),
    # Al final: si el mensaje es de otra salida y además menciona el box, gana la salida
    (r'box\s+de\s+bienvenida',                                      'Bariloche Discover'),
]
ACTIVITY_WORDS = (r'kayak|tronador|glaciares|monta[nñ]as|limay|rios\s+y\s+lagos|valle\s+encantado|\basado\b|naveg|barco|lancha|'
                  r'\bmtb\b|mountain\s*bike|\bbici|\btrek|plani|cascada|alerces|\bmanso\b|san\s+martin|\bsma\b|'
                  r'trucha|\bpollo|hiking|\bbrc\b|\bfrey\b|goye|bella\s+vista|\bvalle\b|'
                  r'centinela|arrayanes|tristeza|cerro\s+llao|lagos\s+y\s+monta[nñ]as|'
                  r'\bdiscover\b|box\s+de\s+bienvenida')

# "Valle Encantado" solo, sin decir qué comida: hay que preguntar
VALLE_AMBIGUO = r'valle\s+encantado|\bvalle\b'


def detect_activity(text: str):
    t = _sin_tildes(text)
    for pattern, name in ACTIVITY_RULES:
        if re.search(pattern, t):
            return name
    return None


def mentions_activity(text: str) -> bool:
    return bool(re.search(ACTIVITY_WORDS, _sin_tildes(text)))


def detect_site(text: str):
    t = _sin_tildes(text)
    # de la clave más larga a la más corta: "cerro llao" gana sobre "llao llao"
    for key in sorted(SITES, key=len, reverse=True):
        if key in t:
            return SITES[key]
    return None


def detect_pax(text: str):
    t = _sin_tildes(text)
    t = re.sub(r'\+?\s*\d+\s*perso(?:nal)?\b', ' ', t)     # "+2 perso" no es cantidad de pax
    for pat in (r'(\d+)\s*(?:pax|personas?|pasajeros?|pasaj|pers\b|pp\b|px\b)',
                r'\bx\s?(\d+)\b',
                r'\b(\d+)\s*x\b',
                r'\bson\s+(\d+)\b(?!\s*(?:x\s*)?(?:veg|celi|pesc|pesca|diab|alerg|intoler|sin\s|kosher|halal|menor|nin|chic|perso|bl\b|box))',
                r'\bgrupo\s+de\s+(\d+)\b',
                r'\b(?:para|de)\s+(\d+)(?!\s*[/:hd-])\b(?!\s*(?:hs?\s*)?(?:a|al|hasta|y)\s+\d)'):
        m = re.search(pat, t)
        if m:
            return int(m.group(1))
    m = re.search(r'\b(dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez)\s+(?:pax|personas?|pasajeros?)', t)
    if m:
        return int(NUM_WORDS[m.group(1)])
    return None


def detect_menores(text: str):
    """'2 menores', 'dos niños', 'menores: 2' → '2 menores' (va a observaciones, no a pax)."""
    t = _sin_tildes(text).lower()
    m = (re.search(r'\b(\d{1,2}|un[ao]?|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez)\s+'
                   r'(?:de\s+ell[oa]s\s+)?(?:son\s+)?(?:menor(?:es)?|ni[nñ][oa]s?|nen[ea]s?|chic[oa]s?|kids?|children)\b', t)
         or re.search(r'\b(?:menores|ni[nñ]os|kids|children)\s*[:=x]\s*(\d{1,2})\b', t))
    if not m:
        return None
    n = _a_numero(m.group(1)) or 1
    return f"{n} menor" if n == 1 else f"{n} menores"


# Cómo se anuncia una observación: "obs:", "observación:", "nota:", "aclaración:".
# Se lee hasta el final del renglón, tal cual, porque suele ser prosa con comas:
# "Silke alérgica al veneno de avispa, avisar al guía".
# Entre la palabra y los dos puntos puede ir la identificación de la salida:
# "obs del kayak del 23/12 guía Rodri: llegan tarde".
_OBS_PREFIJO = re.compile(
    r'\b(?:obs|observaci[oó]n(?:es)?|aclaraci[oó]n|nota|notas)\b[^:\n]{0,70}?:\s*(.+)',
    re.IGNORECASE)


def separar_observaciones(text: str):
    """
    Saca del mensaje lo que se dictó como observación y devuelve (texto libre,
    resto del mensaje). Hay que sacarlo antes de leer los demás campos: si no,
    una frase como "obs: el guía vuelve con ellos" termina poniendo un guía.
    """
    libres, resto = [], []
    for linea in str(text or '').splitlines():
        m = _OBS_PREFIJO.search(linea)
        if m:
            libre = m.group(1).strip(' .;,-')
            if libre:
                libres.append(libre)
                resto.append(linea[:m.start()])
                continue
        resto.append(linea)
    return ' · '.join(libres) or None, '\n'.join(resto)


def detect_observaciones(text: str):
    """Lo que va a la columna Observaciones: lo dictado con "obs:" más los menores."""
    libre, resto = separar_observaciones(text)
    partes = [libre] if libre else []
    menores = detect_menores(resto)
    if menores:
        partes.append(menores)
    return ' · '.join(partes) or None


def detect_ebike(text: str) -> bool:
    """¿La salida de MTB es en bicis eléctricas? ("ebike", "e-bikes", "bicis eléctricas")."""
    t = _sin_tildes(text.lower())
    return bool(re.search(r'\be-?bikes?\b|\bbicis?\s+electricas?\b', t))


# "box lunch" o "bl" (también "blt", "blg"), en singular o plural
_BL_PALABRA = r'(?:box\s*lunch(?:es|s)?|bl(?:t|g|trek|s)?)'
# Lo que dice que esos box lunch son del personal: "de personal", "del perso", "para el personal"
_DE_PERSONAL = r'\s*(?:de\s+|del\s+|para\s+(?:el\s+)?)?perso(?:nal)?\b'


def detect_personal(text: str):
    """
    Cuánta gente de la empresa va: '2 perso', '+1 personal', 'personal 2',
    '3 bl perso', '3 box lunch de personal', '3 de personal'.
    """
    t = _sin_tildes(text)
    m = (re.search(rf'(?<![\d/:.-])\b(\d+)\s*{_BL_PALABRA}{_DE_PERSONAL}', t)
         or re.search(r'\+?\s*(\d+)\s*perso(?:nal)?\b', t)
         or re.search(r'(?<![\d/:.-])\b(\d+)\s+del?\s+perso(?:nal)?\b', t)
         or re.search(r'perso(?:nal)?\s*:?\s*(\d+)\b', t)
         or re.search(r'(?:con|son)\s+(\d+)\s+de\s+la\s+empresa', t))
    if not m:
        return None
    n = int(m.group(1))
    return n if 0 <= n <= 9 else None


def detect_bl_servicio(text: str):
    """
    Los box lunch del servicio, o sea de los pasajeros: '20 box lunch', '12 BLT',
    '8 bl'. No cuenta los del personal ('3 box lunch de personal', '3 bl perso').
    Devuelve el número o None.
    """
    t = _sin_tildes(text)
    for m in re.finditer(rf'(?<![\d/:.-])\b(\d{{1,3}})\s*{_BL_PALABRA}\b', t):
        if re.match(_DE_PERSONAL, t[m.end():]):
            continue
        return int(m.group(1))
    return None


def _infer_year(day: int, month: int, today: date):
    """Sin año explícito: la próxima vez que ocurra esa fecha."""
    try:
        d = date(today.year, month, day)
    except ValueError:
        return None
    if d < today:
        try:
            d = date(today.year + 1, month, day)
        except ValueError:
            return None
    return d


def find_all_dates(text: str, today: date | None = None) -> list:
    """Todas las fechas explícitas (D/M, D/M/AAAA, 'D de mes'), en orden de aparición."""
    today = today or date.today()
    t = _sin_tildes(text)
    found = []
    for m in re.finditer(r'\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b', t):
        day, month = int(m.group(1)), int(m.group(2))
        if m.group(3):
            y = int(m.group(3)); y = y + 2000 if y < 100 else y
            try:
                found.append((m.start(), date(y, month, day)))
            except ValueError:
                pass
        else:
            d = _infer_year(day, month, today)
            if d: found.append((m.start(), d))
    # "20-12" o "20-12-2026", pero no rangos de horas ("9-13 hs") ni de pax ("2-3 pax")
    for m in re.finditer(r'(?<![\d/-])\b(\d{1,2})-(\d{1,2})(?:-(\d{2,4}))?\b(?![\d/-]|\s*(?:hs?\b|horas?|:|pax|personas?))', t):
        day, month = int(m.group(1)), int(m.group(2))
        if not (1 <= day <= 31 and 1 <= month <= 12):
            continue
        if m.group(3):
            y = int(m.group(3)); y = y + 2000 if y < 100 else y
            try:
                found.append((m.start(), date(y, month, day)))
            except ValueError:
                pass
        else:
            d = _infer_year(day, month, today)
            if d: found.append((m.start(), d))
    for m in re.finditer(r'\b(\d{1,2})\s+de\s+([a-z]+)', t):
        month = MONTHS_ES.get(m.group(2))
        if month:
            d = _infer_year(int(m.group(1)), month, today)
            if d: found.append((m.start(), d))
    return [d for _, d in sorted(found, key=lambda x: x[0])]


def detect_relative_date(text: str, today: date | None = None):
    """hoy / mañana / pasado mañana / día de la semana."""
    today = today or date.today()
    t = _sin_tildes(text)
    if re.search(r'pasado\s+manana', t):
        return today + timedelta(days=2)
    # "mañana" como día, no "a la mañana"
    if re.search(r'(?<!la\s)\bmanana\b', t):
        return today + timedelta(days=1)
    if re.search(r'\bhoy\b', t):
        return today
    for day_name, day_num in DAYS_ES.items():
        if re.search(rf'\b{_sin_tildes(day_name)}\b', t):
            ahead = day_num - today.weekday()
            if ahead <= 0:
                ahead += 7
            return today + timedelta(days=ahead)
    return None


def detect_date(text: str, today: date | None = None):
    dates = find_all_dates(text, today)
    return dates[0] if dates else detect_relative_date(text, today)


def detect_hora_entrega(text: str):
    """La hora en que se entrega el despacho: 'entrega 7hs', 'dejar 7 en pasillo'."""
    m = re.search(r'\b(?:entrega\w*|despach\w*|dej[aá]\w*|retir\w*\s+el\s+despacho)\b(.{0,28})',
                  text, re.IGNORECASE)
    if not m:
        return None
    return detect_hora(m.group(1))


def detect_hora(text: str):
    t = _sin_tildes(text).lower()
    h = mins = None
    m = re.search(r'\b(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)(?!\w)', t)
    if m:                                             # "9 am", "2.30pm"
        h, mins = int(m.group(1)), m.group(2) or '00'
        if m.group(3).startswith('p') and h < 12:
            h += 12
        elif m.group(3).startswith('a') and h == 12:
            h = 0
    else:
        # "de 9 a 13 hs", "9-13hs", "de las 9 a las 13": vale la de inicio
        rango = (re.search(r'(?<![/\d-])\b(\d{1,2})(?:[:.](\d{2}))?\s*(?:hs?\s*)?(?:a|hasta|-)\s*'
                           r'\d{1,2}(?:[:.]\d{2})?\s*(?:hs|h|horas)\b', t)
                 or re.search(r'\bde\s+las\s+(\d{1,2})(?:[:.](\d{2}))?\s*(?:hs?\s*)?(?:a|hasta|-)\s*las\s+\d', t))
        if rango:
            h, mins = int(rango.group(1)), rango.group(2) or '00'
    if h is None:
        m = (re.search(r'\b(\d{1,2})[:.](\d{2})\s*(?:hs?|horas)?\b', t)
             or re.search(r'\b(\d{1,2})\s*(?:hs|h|horas)\b', t)
             or re.search(r'\ba\s+las\s+(\d{1,2})\b', t)
             or re.search(r'\bhora(?:rio)?\s*:?\s*(\d{1,2})\b(?![/-]\d)', t))   # "hora 9", "horario: 8"
        if m:
            h = int(m.group(1))
            mins = m.group(2) if m.lastindex and m.lastindex >= 2 else '00'
    if h is None or h > 23 or int(mins) > 59:
        return None
    return f"{h}:{mins} hs"


EXTRA_PATTERNS = {
    'infusiones': (r'infusion|caja\s+de\s+te\b|\bte\s+y\s+cafe|\bcafe\s+y\s+te\b|set\s+de\s+(?:te|cafe)\b|'
                   r'set\s+(?:para\s+)?(?:infusion|cafe)|\bcafe\b|hace\s+frio|dia\s+frio|\bdia\s+de\s+frio'),
    'sopa':       r'\bsopa|calabaza',
}


def detect_extras(text: str) -> list:
    t = _sin_tildes(text)
    return [k for k, pat in EXTRA_PATTERNS.items() if re.search(pat, t)]


# ── Captura de nombres (guía, pasajero, agencia, conductor, hotel) ────────────
# Palabras que nunca forman parte de un nombre: marcan dónde termina.
STOP_NOMBRE = {
    'hotel', 'pax', 'personas', 'persona', 'pasajeros', 'pasajero', 'hay', 'con', 'para',
    'el', 'la', 'los', 'las', 'de', 'del', 'en', 'al', 'a', 'y', 'o', 'x', 'hs', 'horas',
    'reserva', 'guia', 'ayudante', 'agencia', 'operador', 'conductor', 'chofer', 'movil', 'vehiculo',
    'transporte', 'camioneta', 'combi', 'alojados', 'alojado', 'alojan', 'hospedados',
    'auto', 'talle', 'talles', 'botitas', 'botita', 'neoprene', 'neopren', 'nombre',
    'restricciones', 'restriccion', 'sin', 'mas', 'son', 'uno', 'una', 'un', 'dos', 'tres',
    'celiaco', 'celiacos', 'vegano', 'veganos', 'vegetariano', 'vegetarianos', 'veggie',
    'sopa', 'infusiones', 'infusion', 'cafe', 'te', 'termo', 'frio', 'hace', 'que', 'ahora',
    'nuevo', 'nueva', 'otra', 'otro', 'vuelta', 'planilla', 'excel', 'salida', 'excursion',
    'manana', 'hoy', 'pasado', 'lunes', 'martes', 'miercoles', 'jueves', 'viernes',
    'sabado', 'domingo', 'kayak', 'trekking', 'trek', 'mtb', 'navegacion', 'tronador',
}

_PALABRA = r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ][A-Za-zÁÉÍÓÚÜÑáéíóúüñ'’.-]*"


# Palabritas de unión que viven adentro de un nombre propio y no deberían cortarlo:
# "Nido del Cóndor", "Alma del Lago", "Lagos y Montañas", "Juan de la Cruz".
CONECTORES_NOMBRE = {'de', 'del', 'la', 'las', 'los', 'el', 'y'}

# Guiones que unen dos partes de un nombre: "Lark - Melanie Gardner".
GUIONES_NOMBRE = {'-', '–', '—'}

# Códigos de reserva que van adentro del nombre: "APAT 6 - 191226", "H1", "02".
# No puede tener ni ":" ni "/", para no confundirse con una hora o una fecha.
_CODIGO_NOMBRE = re.compile(r'[A-Za-z]{0,4}\d{1,8}[A-Za-z]{0,3}')

# Si después del número viene una de estas, el número era una cantidad y no
# parte del nombre: "Juan 4 pax", "Rodri 2 perso".
UNIDADES_TRAS_NUMERO = {'pax', 'paxs', 'perso', 'persos', 'persona', 'personas', 'personal',
                        'hs', 'h', 'hora', 'horas', 'km', 'kms', 'kg', 'min', 'minutos',
                        'vegetariano', 'vegetarianos', 'vegano', 'veganos', 'celiaco',
                        'celiacos', 'veggie', 'talle', 'talles'}


def con_ayudante(guia: str, ayudante: str) -> str:
    """'Julián Donatelli' + 'Rodrigo García' → 'Julián Donatelli - Rodrigo García'."""
    guia = re.sub(r'^Lark\s*[-–]\s*Melanie(?:\s+Gardner)?', 'Lark Melanie Gardner', guia, flags=re.I)  # es una sola persona
    return f"{guia.split(' - ')[0]} - {ayudante}"


def detect_ayudante(text: str):
    return capture_name(text, r'\bayudante\b', max_words=3)


def _es_union(w: str) -> bool:
    return _sin_tildes(w) in CONECTORES_NOMBRE or w in GUIONES_NOMBRE


def capture_name(text: str, prefix: str, max_words: int = 2, por_tramos: bool = False):
    """
    Busca `prefix` (regex) y devuelve hasta `max_words` palabras siguientes,
    cortando en la primera palabra de STOP_NOMBRE o en algo que no sea una palabra.

    Con `por_tramos`, el límite vale para cada parte unida por "y", "/" o un guión:
    "SP Kawen 01 y Galooper / Inti" entra completo.
    """
    # Puede haber varios: "el nombre de la agencia es X y el pax es Y".
    # Se prueba cada aparición y gana la primera que deje un nombre usable.
    def une(w):
        return _es_union(w) or (por_tramos and w == '/')

    if por_tramos:                        # "Galooper/Inti" → "Galooper / Inti" (no toca fechas)
        text = re.sub(r'(?<=[^\W_])\s*/\s*(?=[^\W\d_])', ' / ', text)
    for m in re.finditer(prefix, text, re.IGNORECASE):
        resto = text[m.end():]
        resto = re.sub(r'^\s*(?::|es|son|va\s+a\s+ser|ser[aá])?\s*', '', resto, flags=re.IGNORECASE)
        resto = resto.split('\n')[0]      # un dato por línea: no cruza al renglón siguiente
        tokens = [t.group(0) for t in re.finditer(r'\S+', resto)]
        palabras, i, reales = [], 0, 0
        while i < len(tokens):
            crudo = tokens[i]
            w = crudo.strip('.,;:()[]')
            limpia = _sin_tildes(w)
            es_palabra = bool(re.fullmatch(_PALABRA, w))
            es_codigo = bool(_CODIGO_NOMBRE.fullmatch(w))
            corta_aca = crudo.rstrip().endswith(('.', ',', ';'))

            # "Nido del Cóndor", "Juan de la Cruz", "Lark - Melanie Gardner": las
            # palabritas de unión y los guiones no cortan el nombre si después viene
            # algo de verdad. Sí cortan cuando no hay nada más ("guía del").
            # "hotel El Casco": el artículo abre el nombre si después viene algo de verdad
            if (not palabras and limpia in ('el', 'la', 'los', 'las') and not corta_aca
                    and 'hotel' in m.group(0).lower() and i + 1 < len(tokens)):
                sigue = tokens[i + 1].strip('.,;:()[]')
                if (re.fullmatch(_PALABRA, sigue) and not _es_union(sigue)
                        and _sin_tildes(sigue) not in STOP_NOMBRE):
                    palabras.append(w)
                    i += 1
                    continue

            if une(w):
                j = i
                while j < len(tokens) and une(tokens[j].strip('.,;:()[]')):
                    j += 1
                sigue = tokens[j].strip('.,;:()[]') if j < len(tokens) else ''
                sirve = bool(re.fullmatch(_PALABRA, sigue) or _CODIGO_NOMBRE.fullmatch(sigue))
                if (not palabras or not sigue or not sirve
                        or _sin_tildes(sigue) in STOP_NOMBRE or corta_aca):
                    break
                union = [tokens[k].strip('.,;:()[]') for k in range(i, j)]
                if por_tramos and any(u.lower() == 'y' or u == '/' or u in GUIONES_NOMBRE for u in union):
                    reales = 0            # empieza otro tramo: se vuelve a contar
                elif reales >= max_words:
                    break
                palabras.extend(union)
                i = j
                continue

            # "APAT 6 - 191226", "SP Kawen 01": un número solo vale adentro de un
            # nombre ya empezado, y nunca si lo que sigue es una unidad ("4 pax").
            if es_codigo and not es_palabra:
                sigue = tokens[i + 1].strip('.,;:()[]') if i + 1 < len(tokens) else ''
                if not palabras or _sin_tildes(sigue) in UNIDADES_TRAS_NUMERO:
                    break
                palabras.append(w)
                i += 1
                if corta_aca:
                    break
                continue

            if not es_palabra or limpia in STOP_NOMBRE or reales >= max_words:
                break
            palabras.append(w)
            reales += 1
            i += 1
            if (reales >= max_words and not por_tramos) or corta_aca:
                break                    # "peninsula petit." termina ahí
        while palabras and une(palabras[-1]):
            palabras.pop()               # nunca terminar en "de", "del" o un guión
        if palabras:
            # 'lark' → 'Lark', pero 'GFT' queda como está. Las palabritas de unión
            # van en minúscula salvo que abran el nombre: "Nido del Cóndor", "Las Balsas".
            salida = []
            for pos, w in enumerate(palabras):
                if pos and _sin_tildes(w) in CONECTORES_NOMBRE:
                    salida.append(w.lower())
                else:
                    salida.append(w.capitalize() if w.islower() else w)
            return ' '.join(salida)
    return None


# ── Agencia / cliente corporativo ─────────────────────────────────────────────
# Agencias conocidas: se reconocen aunque no digan "agencia".
AGENCIES = [
    'say hueque', 'say vaya', 'beyond ba', 'gft', 'south american inside',
    'chimu', 'tangol', 'signature', 'kallpa', 'contours', 'lihue', 'nuevo mundo',
    'journey latin america', 'abercrombie', 'audley', 'swoop', 'pura aventura',
]
_NOMBRE = r'[A-Za-záéíóúüñÁÉÍÓÚÜÑ]+(?:\s+[A-Za-záéíóúüñÁÉÍÓÚÜÑ]+){0,2}'
_STOP_NOM = (r'(?:hotel|pax|hay|con|para|el|la|los|las|de|del|en|al|a|y|x|hs|reserva|guia|gu[ií]a|'
             r'son|uno|una|un|agencia|cliente|conductor|chofer|movil|m[oó]vil|talle|talles|'
             r'neoprene|botitas|nombre|restricciones|sin|mas|m[aá]s)\b')


# Formas de nombrar el hotel sin decir "hotel"
HOTEL_PREFIX = (r'\bhotel\b|\baloj\w*\s+en\b|\bhosped\w*\s+en\b|\bse\s+aloja\w*\s+en\b|'
                r'\bparan?\s+en\b|\best[aá]n?\s+en\s+(?=el\s|la\s|[A-Z])')


def detect_agency(text: str):
    val = capture_name(text, r'\b(?:agencia|operador|agency|agencia\s+es)\b', max_words=3)
    if val:
        return val
    t = _sin_tildes(text)
    for a in AGENCIES:
        m = re.search(rf'\b{re.escape(a)}\b', t)
        if m:
            original = text[m.start():m.end()]        # respeta cómo lo escribieron
            return original if any(c.isupper() for c in original) else original.title()
    return None


DRIVER_PREFIX = r'\b(?:conductor|chofer|m[oó]vil|movil|veh[ií]culo|vehiculo|transporte|camioneta|combi)\b'

# Móviles propios: se reconocen aunque el mensaje no diga "transporte".
# Solo los que no se confunden con un nombre de persona; los que son un nombre
# (Julio Picabea, Mechi, Gastón Arroyo) se escriben con "transporte" adelante.
VEHICULOS = [
    r'sp\s+kawen(?:\s+vuole)?(?:\s*\d{1,2})?',
    r'amarok(?:\s+kawen)?',
    r'carlin\s+gho',
    r'galooper',
]


def detect_driver(text: str):
    """Conductor o móvil: 'conductor Pablo', 'chofer sp 01', 'h1 julio picabea'."""
    def _codigo(m):
        return ' '.join(m.group(1).split()).upper() if m else None

    # El nombre del que maneja y, si lo dicen aparte, el código del móvil
    val = capture_name(text, r'\b(?:conductor|chofer|transporte|camioneta|combi)\b', max_words=3,
                       por_tramos=True)
    movil = _codigo(re.search(
        r'\b(?:m[oó]vil|movil|veh[ií]culo|vehiculo)\b\s*(?::|es\s+)?\s*([a-zA-Z]{0,3}\s?\d{1,2})\b',
        text, re.IGNORECASE))
    if val:
        # El número pegado ("Julio Picabea H1", "SP Kawen 01") ya viene en el nombre
        return f"{val} {movil}" if movil else val
    if movil:
        return movil
    m = re.search(DRIVER_PREFIX + r'\s*(?::|es\s+)?\s*([a-zA-Z]{1,3}\s?\d{1,2})\b',
                  text, re.IGNORECASE)
    if m:
        return _codigo(m)
    for pat in VEHICULOS:
        m = re.search(rf'\b{pat}', _sin_tildes(text))
        if m:
            return ' '.join(m.group(0).split()).upper()
    m = re.search(r'\b(sp\s?\d{1,2}|h\s?\d{1,2})\b', _sin_tildes(text))
    if m:
        return m.group(1).strip().upper()
    val = capture_name(text, r'\bauto\b')
    return f"Auto {val}" if val else None


def detect_wetsuit(text: str):
    """Talles de botitas de neoprene: 'talles 38, 40, 42' · 'botitas 2x40 1x43'."""
    t = _sin_tildes(text)
    m = re.search(r'(?:talles?|botitas?|neoprene|neopren)\s*(?:de\s+)?(?:neoprene\s*)?[:\s]\s*'
                  r'((?:\d{1,2}\s*x\s*)?\d{2}(?:\s*(?:,|y|/|\s)\s*(?:\d{1,2}\s*x\s*)?\d{2})*)', t)
    if not m:
        return None
    crudo = m.group(1)
    partes = re.findall(r'(?:(\d{1,2})\s*x\s*)?(\d{2})', crudo)
    out = []
    for cant, talle in partes:
        if not (34 <= int(talle) <= 48):      # un talle real, no una hora ni un año
            continue
        out.append(f"{cant}x{talle}" if cant else talle)
    return ', '.join(out) or None



CAMPOS_SUELTOS = ('client', 'agency', 'hotel', 'driver', 'guide', 'ayudante', 'hora', 'hora_entrega',
                  'wetsuit', 'personal', 'dietary_restrictions', 'observaciones')


# ── Notas sueltas al Calendar y/o a DESPACHOS ─────────────────────────────────
# "agregar al calendar entregar orden" · "anotá en despachos comprar hielo el 5/12"

NOTA_VERBO = (r'agrega\w*|agreg[aá]\w*|anota\w*|anot[aá]\w*|sum[aá]\w*|sumar|'
              r'pon[eé]\w*|poner|met[eé]\w*|meter|carg[aá]\w*|cargar|escrib[ií]\w*|escribir')
NOTA_CALENDAR = r'calendar\w*|calendario|agenda'
NOTA_DESPACHOS = r'despachos?|planilla\s+de\s+despachos?'

# La frase del destino con su preposición: "al calendar", "y a despachos"
_DESTINO_FRASE = (rf'\s*(?:y(?:/o)?|,|o)?\s*(?:a|al|en|para)?\s*(?:la|el)?\s*'
                  rf'(?:{NOTA_CALENDAR}|{NOTA_DESPACHOS})\b')

# La frase de la fecha, para sacarla del texto de la nota
_FECHA_FRASE = (r'\s*\b(?:el|para\s+el|para|del|de)?\s*'
                r'(?:\d{1,2}/\d{1,2}(?:/\d{2,4})?'
                r'|\d{1,2}\s+de\s+(?:enero|febrero|marzo|abril|mayo|junio|julio|agosto|'
                r'septiembre|setiembre|octubre|noviembre|diciembre)'
                r'|pasado\s+ma[nñ]ana|ma[nñ]ana|hoy'
                r'|lunes|martes|mi[eé]rcoles|miercoles|jueves|viernes|s[aá]bado|sabado|domingo)\b')


def parse_nota(text: str, today: date | None = None) -> dict | None:
    """
    Algo suelto para anotar en el Calendar, en DESPACHOS o en los dos.
    Pide un verbo ("agregar", "anotá") y un destino explícito; si no, no es una nota.
    Devuelve {'destino', 'texto', 'fecha', 'pax', 'guide', 'hora_entrega'} o None.
    """
    m = re.search(rf'\b(?:{NOTA_VERBO})\b', text, re.IGNORECASE)
    if not m:
        return None
    resto = text[m.end():]

    cal = re.search(rf'\b(?:{NOTA_CALENDAR})\b', resto, re.IGNORECASE)
    desp = re.search(rf'\b(?:{NOTA_DESPACHOS})\b', resto, re.IGNORECASE)
    if not cal and not desp:
        return None
    destino = 'ambos' if (cal and desp) else ('calendar' if cal else 'despachos')

    texto = re.sub(_DESTINO_FRASE, ' ', resto, flags=re.IGNORECASE)
    texto = re.sub(_FECHA_FRASE, ' ', texto, flags=re.IGNORECASE)
    texto = re.sub(r'\b(?:\d{1,2})\s*pax\b', ' ', texto, flags=re.IGNORECASE)
    texto = re.sub(r'\bgu[ií]a\s+\S+(?:\s+\S+)?', ' ', texto, flags=re.IGNORECASE)
    # Sobras de conexión al principio: "que hay que entregar" → "hay que entregar"
    texto = re.sub(r'^[\s:,;\-–]*(?:que|de|para|lo\s+de)?\s*', '', texto, flags=re.IGNORECASE)
    texto = ' '.join(texto.split()).strip(' ,.;:-–')

    mp = re.search(r'\b(\d{1,2})\s*pax\b', text, re.IGNORECASE)
    return {
        'destino': destino,
        'texto': texto or None,
        'fecha': detect_date(text, today) or (today or date.today()),
        'pax': int(mp.group(1)) if mp else None,
        'guide': capture_name(text, r'\bgu[ií]a\b'),
        'hora_entrega': detect_hora_entrega(text),
    }


# Despacho de box lunch solo para el personal: "3 box lunch de personal"
_BL_PERSONAL = (r'(?:box\s*lunch(?:es)?|\bbl)\s*(?:de\s+|del\s+|para\s+(?:el\s+)?)?perso(?:nal)?\b')
_BL_PERSONAL_DISPARADOR = rf'\b(?:{NOTA_VERBO}|despach\w*|mand[aá]\w*|mandar)\b'
_COMILLAS = r'["“”«»]([^"“”«»]{2,60})["“”«»]'


def parse_bl_personal(text: str, today: date | None = None) -> dict | None:
    """
    Un despacho de box lunch solo para el personal, sin salida ni planilla:
      "agregá 3 box lunch de personal el 20/12 entrega 7hs"
      "despacho 2 bl personal mañana a las 8 "Refugio Frey" guía Nico"
    Va a DESPACHOS y al Calendar, salvo que el mensaje nombre solo uno de los dos.
    El nombre entre comillas es opcional: si está, es lo que se lee en la fila.
    Si además trae los box lunch del servicio ("20 box lunch y 3 de personal"),
    van en 'pax' para que no se pierdan.
    Devuelve {'tipo', 'cantidad', 'nombre', 'destino', 'fecha', 'hora_entrega',
    'guide', 'pax'} o None si el mensaje no es eso.
    """
    t = _sin_tildes(text)
    m = re.search(rf'(?:\b(\d{{1,2}})\s*)?{_BL_PERSONAL}(?:\s*x?\s*(\d{{1,2}})\b)?', t,
                  re.IGNORECASE)
    if not m or not re.search(_BL_PERSONAL_DISPARADOR, t, re.IGNORECASE):
        return None
    cantidad = m.group(1) or m.group(2)
    mq = re.search(_COMILLAS, text)
    nombre = ' '.join(mq.group(1).split()) if mq else None
    sin_nombre = re.sub(_COMILLAS, ' ', text)

    # Destino: los dos, salvo que nombre solo uno ("al calendar", "a despachos").
    # "despacho 2 bl personal" es el pedido, no el destino.
    cal = re.search(rf'\b(?:{NOTA_CALENDAR})\b', t, re.IGNORECASE)
    desp = re.search(r'\b(?:a|al|en|para)\s+(?:la\s+)?(?:planilla\s+de\s+)?despachos?\b', t,
                     re.IGNORECASE)
    destino = 'calendar' if (cal and not desp) else ('despachos' if (desp and not cal) else 'ambos')
    sin_cantidad = re.sub(rf'(?:\b\d{{1,2}}\s*)?{_BL_PERSONAL}(?:\s*x?\s*\d{{1,2}}\b)?', ' ',
                          _sin_tildes(sin_nombre), flags=re.IGNORECASE)
    return {
        'tipo': 'bl_personal',
        'cantidad': int(cantidad) if cantidad else None,
        'nombre': nombre,
        'destino': destino,
        'fecha': detect_date(sin_nombre, today) or (today or date.today()),
        'hora_entrega': detect_hora_entrega(sin_cantidad) or detect_hora(sin_cantidad),
        'guide': capture_name(sin_nombre, r'\bgu[ií]a\b'),
        # "20 box lunch y 3 de personal": los del servicio también van
        'pax': detect_bl_servicio(sin_nombre),
    }


def campos_sueltos(text: str) -> dict:
    """
    Datos que llegan después, sin actividad ni fecha:
    "Nombre: oram david / Agencia: aliwen incoming / Hotel: peninsula petit".
    Devuelve solo los campos que el mensaje nombra explícitamente.
    """
    r = parse_message(text)
    out = {c: r[c] for c in CAMPOS_SUELTOS if r.get(c)}
    # Sin una etiqueta clara no se arriesga: evita tomar cualquier frase como nombre
    if not re.search(r'\b(?:nombre|cliente|reserva|agencia|hotel|aloja\w*|hosped\w*|conductor|chofer|'
                     r'veh[ií]culo|vehiculo|m[oó]vil|movil|transporte|camioneta|combi|gu[ií]a|ayudante|talles?|botitas?|'
                     r'perso\w*|entrega\w*|restricciones?|a\s+las?|se\s+llama|'
                     r'(?:pax|pasajeros?)\s+(?:es|son)|'
                     r'sp\s+kawen|amarok|carlin\s+gho|galooper|'
                     r'\bobs\b|observaci|aclaraci|menor(?:es)?|ni[nñ]os?)\b', _sin_tildes(text)):
        return {}
    return out


def merge_followup(text: str, pending: dict) -> dict | None:
    """
    Con un borrador pendiente, intenta completarlo/corregirlo con reglas.
    Devuelve el borrador actualizado, o None si no reconoce nada útil.
    """
    t = text.strip()
    new = parse_message(t)
    # Si el mensaje es un pedido completo nuevo, no es un complemento
    if new.get('activity') and new.get('pax') and new.get('date'):
        return None
    merged = dict(pending)
    changed = False
    for field in ('activity', 'site', 'pax', 'date', 'guide', 'client', 'hora', 'hotel',
                  'agency', 'driver', 'wetsuit', 'personal', 'hora_entrega', 'ebike', 'observaciones',
                  'ayudante'):
        if new.get(field) and new[field] != pending.get(field):
            merged[field] = new[field]; changed = True
    if merged.get('guide') and merged.get('ayudante'):
        merged['guide'] = con_ayudante(merged['guide'], merged['ayudante'])
    if new.get('activity'):
        merged['gastronomy_type'] = new.get('gastronomy_type', 'AC')
    for ex in new.get('extras') or []:
        if ex not in (merged.get('extras') or []):
            merged['extras'] = (merged.get('extras') or []) + [ex]; changed = True
    if new.get('dietary_restrictions'):
        if re.search(r'\b(?:restricci\w*|dietas?)\b', _sin_tildes(t).lower()):
            # "Restricciones: ..." manda la lista entera: reemplaza la anterior
            merged['dietary_restrictions'] = new['dietary_restrictions']
        else:
            # Suma lo nuevo; si repite una restricción, vale la cantidad nueva
            merged['dietary_restrictions'] = combinar_restricciones(
                pending.get('dietary_restrictions'), new['dietary_restrictions'], sumar=False)
        changed = True
    # Número suelto ("5") cuando falta la cantidad de pax
    if not pending.get('pax') and re.fullmatch(r'\d{1,2}', t):
        merged['pax'] = int(t); changed = True
    # Nombre suelto ("Rodri") cuando falta el guía
    if not changed and not pending.get('guide') and re.fullmatch(r'[A-Za-záéíóúñÁÉÍÓÚÑ]{3,15}', t):
        merged['guide'] = t.title(); changed = True
    return merged if changed else None


def update_is_complete(upd: dict) -> bool:
    """¿Las reglas entendieron la modificación lo suficiente como para ejecutarla?"""
    if not upd or not upd.get('action') or not upd.get('date'):
        return False
    if upd['action'] in ('cancel', 'resend_planilla', 'reset_planilla'):
        return True
    if upd['action'] in ('add_extra', 'remove_extra'):
        return bool(upd.get('new_value'))
    if upd['action'] == 'edit_item':
        nv = upd.get('new_value') or {}
        return bool(nv.get('item')) and (nv.get('op') == 'remove' or nv.get('qty') not in (None, ''))
    return upd.get('new_value') not in (None, '')


def parse_message(text: str) -> dict:
    # La observación se separa primero: es prosa libre y, si se deja, el resto
    # del parseo la mina buscando guía, hotel o restricciones donde no las hay.
    _obs_libre, text = separar_observaciones(text)
    result = {}

    # ── Actividad ────────────────────────────────────────────────────────────
    result['activity'] = detect_activity(text)
    result['extras'] = detect_extras(text)
    result['_valle'] = (result['activity'] is None and bool(re.search(VALLE_AMBIGUO, _sin_tildes(text))))

    # ── Modalidad FD / HD (para gastronomía) ─────────────────────────────────
    result['gastronomy_type'] = 'snacks' if result['activity'] == 'HD Kayak' else 'AC'

    # ── Sitio ─────────────────────────────────────────────────────────────────
    result['site'] = detect_site(text)

    # ── Cantidad de pax ───────────────────────────────────────────────────────
    result['pax'] = detect_pax(text)
    result['personal'] = detect_personal(text)
    result['ebike'] = detect_ebike(text)

    # ── Fecha ─────────────────────────────────────────────────────────────────
    result['date'] = detect_date(text)

    # ── Cliente / nombre de reserva ───────────────────────────────────────────
    result['client'] = capture_name(
        text, r'\b(?:reserva|a\s+nombre\s+de|nombre|cliente|'
              r'(?:pax|pasajeros?)\s+(?:es|son|se\s+llama[n]?))\b', max_words=3)

    # ── Guía ─────────────────────────────────────────────────────────────────
    # La segunda palabra NO puede ser una palabra clave (hotel, pax, hay, etc.)
    result['guide'] = capture_name(text, r'\b(?:gu[ií]a|guiada\s+por|gu[ií]ada\s+por|lo\s+lleva|la\s+lleva|va\s+con)\b', max_words=3)

    result['ayudante'] = detect_ayudante(text)
    if result['guide'] and result['ayudante']:
        result['guide'] = con_ayudante(result['guide'], result['ayudante'])

    # ── Agencia, conductor y talles de neoprene ──────────────────────────────
    result['agency']  = detect_agency(text)
    result['driver']  = detect_driver(text)
    result['wetsuit'] = detect_wetsuit(text)

    # ── Hora ─────────────────────────────────────────────────────────────────
    result['hora_entrega'] = detect_hora_entrega(text)
    # La hora de retiro se busca sobre el texto sin el pedazo de la entrega,
    # así "a las 9, entrega 7:30" no confunde una con la otra.
    sin_entrega = re.sub(r'\b(?:entrega\w*|despach\w*|dej[aá]\w*)\b.{0,28}', ' ', text, flags=re.IGNORECASE)
    result['hora'] = detect_hora(sin_entrega)

    # ── Hotel ─────────────────────────────────────────────────────────────────
    result['hotel'] = capture_name(text, HOTEL_PREFIX, max_words=3)
    # "hotel Llao Llao" no convierte a Llao Llao en el sitio de la excursión
    if result['hotel'] and result['site']:
        h = _sin_tildes(result['hotel'])
        if any(w in h for w in _sin_tildes(result['site']).split()):
            result['site'] = None

    # ── Restricciones alimentarias ────────────────────────────────────────────
    result['dietary_restrictions'] = parse_restricciones(text, pax=result.get('pax'))

    # ── Observaciones (por ahora: menores, que no se suman a los pax) ─────────
    _menores = detect_menores(text)
    result['observaciones'] = ' · '.join(x for x in (_obs_libre, _menores) if x) or None

    return result


# ══ Edición de ítems de la planilla desde el chat ═════════════════════════════
_ITEM = r'(?P<item>[a-zñ0-9][a-zñ0-9 .,/]*?)'
_TARGET = r'\s+(?:en|al|a\s+la|a|del|de\s+la|para)\s+(?:el|la|los|las)?\s*(?=' \
          r'kayak|trek|tronador|glaciares|limay|cascada|manso|san\s+martin|valle|hiking|brc|frey|goye|bella|naveg|barco|mtb|salida|excursion|' \
          r'reserva|planilla|grupo|\d|[a-zñ]+\s+(?:del|de|el)\b|[a-zñ]+$)'
_QTY = r'(?P<qty>\d+(?:[.,]\d+)?|un[ao]?|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|varios|varias)'

ITEM_EDIT_PATTERNS = [
    # "sacá las polainas del trekking de Rodri" / "quitale el vino a ..."
    ('remove', rf'\b(?:saca(?:le)?|quita(?:le)?|elimina(?:le)?|borra(?:le)?)\s+(?:(?:el|la|los|las)\s+)?{_ITEM}{_TARGET}'),
    # "agregá 2 termos al tronador de Rodri" / "sumale 1 vino"
    ('add',    rf'\b(?:agrega(?:le)?|suma(?:le)?|anadi(?:le)?)\s+{_QTY}\s+{_ITEM}{_TARGET}'),
    # "poné 4 vinos en el tronador de Rodri" / "dejá 2 heladeras"
    ('set',    rf'\b(?:pone(?:le)?|deja(?:le)?|cambia|modifica|que\s+sean)\s+{_QTY}\s+{_ITEM}{_TARGET}'),
    # "cambiá los vinos a 4 en el tronador de Rodri"
    ('set',    rf'\b(?:cambia|modifica|pone|deja)\s+(?:el|la|los|las)\s+{_ITEM}\s+(?:a|en)\s+{_QTY}\b'),
]


def parse_item_edit(text: str):
    """Detecta pedidos para cambiar un ítem de la planilla. Devuelve dict o None."""
    t = _sin_tildes(text)
    for op, pat in ITEM_EDIT_PATTERNS:
        m = re.search(pat, t)
        if not m:
            continue
        item = re.sub(r'^(?:el|la|los|las|un|una)\s+', '', m.group('item').strip(' .,'))
        if not item or item in ('hora', 'horario', 'guia', 'fecha', 'dia', 'pax', 'hotel', 'lugar', 'sitio'):
            return None
        qty = None
        if 'qty' in m.groupdict() and m.group('qty'):
            q = m.group('qty')
            qty = NUM_WORDS.get(q, q)
        return {'op': op, 'item': item, 'qty': qty, 'rest': t[m.end('item'):]}
    return None


def parse_set_restrictions(text: str):
    """'Las restricciones son: 1 celíaco' / 'sin restricciones' → valor completo nuevo."""
    t = _sin_tildes(text)
    if re.search(r'\b(?:sin|no\s+hay|no\s+tiene[n]?|saca(?:le)?\s+las|borra(?:le)?\s+las|quita(?:le)?\s+las)\s+restricciones', t):
        return 'Ninguna'
    m = re.search(r'restricciones?\s*(?:son|ahora\s+son|quedan|:)\s*:?\s*(.+)', text, re.IGNORECASE)
    if not m:
        return None
    # Se lee la lista entera: lo que no reconoce queda escrito tal cual
    return parse_restricciones(text)


def _valor_final(text: str):
    """El valor nuevo de un cambio suele ir al final, después de 'a' o 'es'."""
    partes = re.split(r'\s+(?:a|es|por)\s+', text, flags=re.IGNORECASE)
    if len(partes) < 2:
        return None
    return capture_name(' ' + partes[-1], r'^')


# Verbos que dejan claro que se habla de una salida YA cargada
VERBOS_MODIFICACION = (r'\b(?:cambi\w*|modific\w*|cancel\w*|reenv\w*|mand[aá]\w*\s+de\s+nuevo|'
                       r'agreg\w*|sum[aá]\w*|sac[aá]\w*|quit\w*|elimin\w*|borr\w*|pon[eé]\w*|dej[aá]\w*|'
                       r'ahora|ya\s+no|pas[aá]l[oa]|corr[eé]l[oa]|actualiz\w*|edit\w*)\b')


def parece_salida_nueva(text: str) -> bool:
    """
    Un mensaje con actividad + al menos dos datos propios (pax, fecha, guía)
    es una salida nueva, aunque diga "el nombre es X" o "la agencia es Y".
    """
    r = parse_message(text)
    if not r.get('activity'):
        return False
    return sum(1 for c in ('pax', 'date', 'guide') if r.get(c)) >= 2


def parse_update(text: str) -> dict | None:
    """
    Detecta si el mensaje es una actualización de excursión existente.
    Devuelve dict con: action, date, identifier, identifier_type, new_value
    O None si no parece una actualización.
    """
    t = text.lower().strip()

    # "El sábado hay un valle encantado con 2 pax, guía Fer. El nombre es X" es
    # una salida nueva, no una modificación: sin verbo de cambio, no se toca nada.
    # "son 1 perso, Valle del 24/12 guía Gabriela" corrige: nadie carga una salida así.
    corrige_personal = (re.search(r'\b(?:son|van?\s+con)\s+\d\s*perso', _sin_tildes(t))
                        and detect_pax(text) is None)
    if (parece_salida_nueva(text) and not corrige_personal
            and not re.search(VERBOS_MODIFICACION, _sin_tildes(t))):
        return None

    # Los verbos se buscan sin tildes: "cambiá" y "cambia" son lo mismo.
    t = _sin_tildes(t)

    VERBS = r'(?:cambia[r]?|modifica[r]?|actualiza[r]?|correg[ií][r]?|ponele?|pone[r]?|mov[eé][r]?|actualiz[ao])'

    # Detectar acción
    action = None
    if re.search(r'planilla\s+(?:original|autom[aá]tica)|volv[eé]\s+a\s+la\s+planilla', t):
        action = 'reset_planilla'
    elif re.search(r'cancel[ao]|no\s+va|se\s+cancela|suspende', t):
        action = 'cancel'
    elif re.search(rf'{VERBS}\s+(?:el\s+|la\s+)?(?:hora|horario)|nueva\s+hora|cambi[oó]\s+(?:la\s+)?hora', t):
        action = 'update_hora'
    elif re.search(r'\b(?:pas[aá]|mov[eé]|corr[eé])l[oa]s?\b', t) and detect_hora(text):
        action = 'update_hora'
    elif re.search(r'\b(?:pas[aá]|mov[eé]|corr[eé])l[oa]s?\b', t) and (find_all_dates(text) or detect_relative_date(text)):
        action = 'update_date'
    elif re.search(rf'(?:{VERBS}|agrega\w*|suma\w*)\s+(?:(?:el|un|a|de|como)\s+)*ayudante', t):
        action = 'update_ayudante'
    elif re.search(rf'{VERBS}\s+(?:el\s+)?(?:gu[ií]a|guia)|nuevo\s+gu[ií]a|cambi[oó]\s+(?:el\s+)?gu[ií]a', t):
        action = 'update_guide'
    elif re.search(rf'{VERBS}\s+(?:el\s+)?(?:d[ií]a|fecha)|nueva\s+fecha|cambi[oó]\s+(?:la\s+)?fecha|mov[eé]la?\s+al?', t):
        action = 'update_date'
    elif re.search(rf'{VERBS}\s+(?:el\s+)?(?:lugar|sitio|locaci[oó]n)|nueva\s+(?:lugar|sitio)|cambi[oó]\s+(?:el\s+)?(?:lugar|sitio)', t):
        action = 'update_site'
    elif re.search(rf'{VERBS}\s+(?:los?\s+)?(?:pax|pasajeros?|cantidad)|son\s+\d+\s+pax\s+ahora|ahora\s+son\s+\d+', t):
        action = 'update_pax'
    elif _OBS_PREFIJO.search(text) and separar_observaciones(text)[0]:
        action = 'update_observaciones'
    elif re.search(rf'{VERBS}\s+(?:el\s+)?hotel|agrega[r]?\s+(?:el\s+)?hotel|nuevo\s+hotel', t):
        action = 'update_hotel'
    elif re.search(rf'{VERBS}\s+(?:la\s+)?agencia|agrega[r]?\s+(?:la\s+)?agencia|'
                   rf'(?:la\s+)?agencia\s+(?:es|:)|nueva\s+agencia', t):
        action = 'update_agency'
    elif re.search(r'\b(?:conductor|chofer|m[oó]vil)\b', t) or re.search(
            rf'{VERBS}\s+(?:el\s+)?transporte', t):
        action = 'update_driver'
    elif detect_wetsuit(text) and re.search(r'\b(?:talles?|botitas?|neoprene)\b', t):
        action = 'update_wetsuit'
    elif re.search(r'\bperso(?:nal)?\b', _sin_tildes(t)) and detect_personal(text) is not None:
        action = 'update_personal'
    elif re.search(rf'{VERBS}\s+(?:el\s+)?(?:nombre|cliente)|(?:nombre|cliente)\s+(?:es|:)|'
                   rf'cambi[oó]\s+(?:el\s+)?nombre', t):
        action = 'update_client'
    elif re.search(r'plan[i]?|excel', t) and re.search(
            r'reenv[ií]\w*|mand[aá]\w*|pas[aá]\w*|manda\w*|volver\s+a\s+mandar|devolv[eé]\w*|'
            r'necesito|dame|quiero', t):
        action = 'resend_planilla'
    elif detect_extras(text) and re.search(r'\b(?:saca|quita|elimina|borra|sin)\w*', _sin_tildes(t)) and \
            re.search(r'\b(?:saca|quita|elimina|borra)\w*\s+(?:el|la|los|las)?\s*(?:set|infusion|sopa|te|cafe|termo)|\bsin\s+(?:sopa|infusion|cafe|te)', _sin_tildes(t)):
        action = 'remove_extra'
    elif detect_extras(text) and re.search(r'\b(?:agrega|suma|pone|lleva|quiero|incluye|anadi)\w*\s+(?:el\s+|la\s+|un\s+|una\s+)?(?:set|infusion|sopa|te|cafe|termo)', _sin_tildes(t)):
        action = 'add_extra'
    elif parse_set_restrictions(text):
        action = 'set_restrictions'
    elif re.search(r'como\s+restricci[oó]n', t):
        action = 'update_restrictions'
    elif re.search(DIET_KEYWORDS, _sin_tildes(t)) and re.search(r'agrega[r]?|anadi[r]?|suma[r]?', t):
        action = 'update_restrictions'
    elif re.search(DIET_KEYWORDS, _sin_tildes(t)) and re.search(
            r'hay\s+(?:un[ao]?|\d+|uno|dos|tres|cuatro|cinco)|tiene[n]?\s+(?:un[ao]?|\d+)', t):
        # "hay 2 celíacos" — solo es update si NO hay actividad en el mensaje
        # (con actividad = pedido nuevo de planilla)
        if not mentions_activity(text):
            action = 'update_restrictions'

    item_edit = None
    if not action:
        item_edit = parse_item_edit(text)
        if item_edit:
            action = 'edit_item'

    if not action:
        return None

    result = {
        'action': action,
        'date': None,
        'identifier': None,
        'identifier_type': None,
        'new_value': None,
    }

    # Extraer fecha(s) — la primera es la excursión a modificar
    all_dates = find_all_dates(text)
    if all_dates:
        result['date'] = all_dates[0]
    elif action != 'update_date':
        result['date'] = detect_relative_date(text)

    STOP_WORDS = {'el', 'la', 'los', 'las', 'en', 'al', 'del', 'un', 'una', 'de', 'para', 'con', 'hotel', 'pax', 'hay', 'reserva', 'a', 'y', 'hs'}

    # Identificador — guía o cliente (en ediciones de ítem, se busca después del ítem)
    id_text = item_edit['rest'] if item_edit else text
    if action in ('add_extra', 'remove_extra'):
        # "agregá el set de infusiones AL VALLE DE CINTIA": la salida viene después de al/del/en
        parts = re.split(r'\s(?:al|a\s+la|del|de\s+la|en\s+el|en\s+la|para\s+el|para\s+la)\s', text, maxsplit=1, flags=re.I)
        id_text = parts[1] if len(parts) > 1 else text
    guide_id = capture_name(id_text, r'\bgu[ií]a\b')
    if guide_id:
        result['identifier'] = guide_id
        result['identifier_type'] = 'guide'
    else:
        # Busca "de [Nombre]" — solo una palabra para evitar capturar "de Lark el 20/6"
        # Primera palabra after "de"/"para" que sea un nombre propio y no relleno
        for m_cli in re.finditer(r'\b(?:de|para)\s+([A-Za-záéíóúüñÁÉÍÓÚÜÑ]{3,})', id_text, re.IGNORECASE):
            word = m_cli.group(1)
            if word.lower() in STOP_WORDS or _sin_tildes(word) in STOP_NOMBRE:
                continue
            result['identifier'] = word.title()
            result['identifier_type'] = 'client'
            break

    # Extraer nuevo valor según acción
    if action == 'update_hora':
        # La hora nueva es la que viene después de "a las" / "para las"; si no, la primera
        tail = re.search(r'\b(?:a|para)\s+las?\s+(.*)$', text, re.IGNORECASE)
        result['new_value'] = (detect_hora('a las ' + tail.group(1)) if tail else None) or detect_hora(text)

    elif action == 'update_guide':
        new_m = re.search(
            r'\b(?:a|por|es|ser[aá])\s+([A-Za-záéíóúüñÁÉÍÓÚÜÑ]+(?:\s+[A-Za-záéíóúüñÁÉÍÓÚÜÑ]+)?)(?:\s*$)',
            text, re.IGNORECASE
        )
        if new_m:
            result['new_value'] = new_m.group(1).strip().title()

    elif action == 'update_ayudante':
        partes = re.split(r'\s+(?:a|es|por)\s+', text, flags=re.IGNORECASE)
        result['new_value'] = detect_ayudante(text) or (
            capture_name(' ' + partes[-1], r'^', max_words=3) if len(partes) > 1 else None)

    elif action == 'update_date':
        if len(all_dates) >= 2:
            result['new_value'] = all_dates[1]
        else:
            rel = detect_relative_date(text)
            if rel:
                result['new_value'] = rel
            elif len(all_dates) == 1 and not re.search(r'\bdel\s+\d', _sin_tildes(text)):
                # "pasalo al 22/6" sin decir la fecha original
                result['new_value'] = all_dates[0]
                result['date'] = None

    elif action == 'update_site':
        for key, val in SITES.items():
            if key in t:
                result['new_value'] = val
                break

    elif action == 'update_pax':
        result['new_value'] = detect_pax(text)

    elif action == 'update_observaciones':
        # "la observación del kayak de Lark es: llegan tarde" → texto tal cual
        libre, _ = separar_observaciones(text)
        result['new_value'] = libre

    elif action == 'update_hotel':
        # "agrega el hotel Llao Llao al kayak de Lark" / "el hotel es Panamericano"
        partes = re.split(r'\s+(?:a|es|por)\s+', text, flags=re.IGNORECASE)
        result['new_value'] = capture_name(text, r'\bhotel\b', max_words=3) or (
            capture_name('hotel ' + partes[-1], r'\bhotel\b', max_words=3) if len(partes) > 1 else None)

    elif action in ('add_extra', 'remove_extra'):
        result['new_value'] = detect_extras(text)

    elif action == 'update_agency':
        result['new_value'] = detect_agency(text)

    elif action == 'update_driver':
        # "cambiá el transporte del kayak de Lark a X y Z": vale lo que va al final
        partes = re.split(r'\s+(?:a|es|por)\s+', text, flags=re.IGNORECASE)
        final = capture_name(' ' + partes[-1], r'^', max_words=3, por_tramos=True) if len(partes) > 1 else None
        result['new_value'] = final or detect_driver(text)

    elif action == 'update_wetsuit':
        result['new_value'] = detect_wetsuit(text)

    elif action == 'update_personal':
        result['new_value'] = detect_personal(text)

    elif action == 'update_client':
        result['new_value'] = capture_name(text, r'\b(?:nombre|cliente)\b', max_words=3) or _valor_final(text)

    elif action == 'set_restrictions':
        result['new_value'] = parse_set_restrictions(text)

    elif action == 'edit_item':
        result['new_value'] = {k: v for k, v in item_edit.items() if k != 'rest'}

    elif action == 'update_restrictions':
        # Formato libre: "agrega X como restriccion"
        freeform_m = re.search(r'agrega[r]?\s+(.+?)\s+como\s+restricci[oó]n', text, re.IGNORECASE)
        if freeform_m:
            result['new_value'] = (parse_restricciones('restricciones: ' + freeform_m.group(1))
                                   or freeform_m.group(1).strip())
        else:
            result['new_value'] = parse_restricciones(text)

    return result


def format_missing(parsed: dict) -> list[str]:
    """Devuelve lista de campos faltantes para pedir al usuario."""
    missing = []
    if not parsed.get('activity'):
        if parsed.get('_valle'):
            missing.append('qué comida en Valle Encantado: asado, pollo al disco o trucha')
        else:
            missing.append('actividad (kayak, MTB, trekking, etc.)')
    if not parsed.get('pax'):      missing.append('cantidad de pax')
    if not parsed.get('date'):     missing.append('fecha (ej: 14/4)')
    return missing
