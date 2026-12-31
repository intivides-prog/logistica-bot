"""
Lee filas copiadas del Excel de reservas y las pasa al formato de parser.parse_message.

Columnas: notas · agencia · notas 2 · fecha · día · d · m · aaaa · hora de pick up ·
nombre · pax · hotel · actividad · detalle · comida · permisos · guía · ayudante ·
transporte · transporte 2

Telegram suele cambiar cada tabulación por un espacio, así que hay dos lecturas: por
columnas (si llegaron las tabulaciones) y por vocabulario (si llegaron espacios).
Los pasaportes, teléfonos y fechas de nacimiento se descartan siempre.
"""
import csv
import io
import re
from datetime import date

import generator
import parser as p

DIAS = r'(?:lunes|martes|mi[eé]rcoles|jueves|viernes|s[aá]bado|domingo)'
# "31/12/2026 jueves 31 12 2026", o solo la fecha si se copió con esas columnas ocultas (va pegada a la hora)
ANCLA = re.compile(rf'(\d{{1,2}}/\d{{1,2}}/\d{{4}})(?:[ \t]+{DIAS}[ \t]+\d{{1,2}}[ \t]+\d{{1,2}}[ \t]+\d{{4}}|'
                   r'(?=[ \t]+\(?\d{1,2}[:.]\d{2}\)?\s*(?:hs)?\b))', re.I)

# Minutos entre el retiro del despacho y el pick up
MARGEN, MARGEN_VLA, MARGEN_COLONIA = 30, 100, 60

AGENCIAS = ['Say Hueque', 'Say Knowmad', 'Say VAYA', 'Travel 54', 'Borello Travel', 'Gador Viajes', 'Hi Travel',
            'HT Argentina', 'Argentina On The Go', 'Argentina Adventure', 'Glove Travel', 'Glove', 'Abercrombie',
            'V&V', 'Beyond BA', 'Kallpa Tour', 'Kallpa', 'Swan Turismo', 'GFT', 'Barlan Travel', 'Barlan',
            'De La Paz Tur', 'Latventure', 'Madi Lang', 'Aliwen', 'One Sixth Expeditions', 'Bioceánica']

TRANSPORTES = (r'(?:julio\s+picabea|sp\s+kawen|sp\s*\d|amarok|mechi|hiace|nissan|galooper|carlin|gast[oó]n\s+arroyo|'
               r'angostura\s+vip|manuel\s+pared|agust[ií]n\s+kato|h\s?\d\b|(?<=\s\s)\S+\s+\S+\s+auto\b)')

ACTIVIDADES = [
    r'FD KAYAK/KAYAK Y TREKKING (?:MASCARDI|LLAO[ -]LLAO|LAGO \w+|\w+)', r'FD KAYAK Y TREKKING PARQUE LLAO[ -]LLAO',
    r'HD KAYAK(?: LAGO)? \w+', r'FD VALLE ENCANTADO HIKING', r'(?:FD )?VALLE ENCANTADO (?:ASADO|POLLO|TRUCHA)',
    r'FD TREKKING BELLA VISTA (?:O CERRO |/ ?)GOYE', r'FD TREKKING CERRO CENTINELA(?: \(VLA\))?',
    r'FD TREKKING FREY(?: AGUJAS DEL CATEDRAL)?', r'FD TREKKING BASE CERRO CATEDRAL', r'FD DORA Y SANTA ANA(?: \(VLA\))?',
    r'BARILOCHE HIKING', r'BARILOCHE DISCOVER', r'HD HIKING CERRO LLAO[ -]LLAO', r'HD MTB LAGOS Y MONTA[NÑ]AS',
    r'HD MTB BOSQUE DE ARRAYANES(?: \(VLA\))?', r'HD MTB VALLE ENCANTADO', r'FD MTB SENDEROS DE LA ESTEPA',
    r'RIOS Y LAGOS DEL LIMAY', r'LAGOS Y CASCADAS DEL MANSO', r'(?:FD )?MONTA[NÑ]AS Y GLACIARES DEL TRONADOR',
    r'FD SAN MARTIN DE LOS ANDES', r'NAVEGACION BRAZO TRISTEZA/ISLA PVT', r'NAVEGACION PVT VILLA LA ANGOSTURA',
    r'BRAZO TRISTEZA REG TRF PVT(?: Y GUIA)?', r'PUERTO BLEST REG TRF PVT', r'VILLA LA ANGOSTURA FD',
    r'FD VILLA LA ANGOSTURA \+ NAV ARRAYANES', r'TRF (?:IN|OUT)\b[^\t]*?(?=  |$)', r'DIA LIBRE', r'EXPERIENCIA [A-ZÑ ]+?(?=  |$)',
]
RE_ACT = re.compile('|'.join(f'(?:{a})' for a in ACTIVIDADES), re.I)
SIN_DESPACHO = re.compile(r'^\s*(?:TRF\s+(?:IN|OUT)|TRANSFER|DIA\s+LIBRE)', re.I)
RE_COMIDA = re.compile(r'(?<![A-Za-z])(?:(\d+)\s+)?(AC|BLG|BLT|BLP|BL|EEPP|EPP|SNACKS?|Snacks?)(?![A-Za-z])')

RE_DIETA = re.compile(
    r'al[eé]rg|allerg|cel[ií]ac|coeliac|celiaq|gluten|tacc|vegan|veget|veggie|pesc[ae]t|kosher|halal|intoler|lactos|'
    r'diabet|embaraz|pregnan|\bno\s+com|\bno\s+eat|\bdoes\s*n.t\s+eat|:\s*NO\s+[a-záéíóúñ]|\bno\s+(?:beef|pork|pine|nuts?|fish|'
    r'shell|dairy|eggs?|red\s+meat|meat|seafood|cerdo|pescado|carne|man[ií]|nuez|nueces|huevo)|\bsin\s+(?:cerdo|carne|sal|'
    r'l[aá]cteos|huevo|man[ií]|nueces|pescado|mariscos)', re.I)
RE_SIN_DIETA = re.compile(
    r'[^.,;\n(]*\b(?:no\s+(?:specific\s+)?(?:food|dietary)(?:\s+(?:restrictions?|requirements?))?|sin\s+restricci\w+|'
    r'no\s+tienen?\s+restricci\w+|no\s+restrictions?)[^.;\n)]*', re.I)

RE_SIN_INFORMAR = re.compile(r'restricci\w+\s+(?:no\s+informad\w+|sin\s+informar|a\s+confirmar|pendientes?)', re.I)
RE_SALUD = re.compile(r'rodilla|lesi[oó]n|lesionad|problemas?\s+(?:en|de|con)|operad[oa]|cirug[ií]a|asma|card[ií]ac|coraz[oó]n|epilep|'
                      r'movilidad|dolencia|accidente|espalda|escaleras|caminatas?\s+exigentes?|silla\s+de\s+ruedas|v[eé]rtigo|no\s+sabe\s+nadar|tener\s+en\s+cuenta|\bknee|injur|asthma|surgery|'
                      r'medical|heart|can.?t\s+swim|back\s+pain|wheelchair|epipen', re.I)

GLOSARIO = [(r'\b(?:is|are)\s+allergic\s+to\b', 'alergia a'), (r'\ballergic\s+to\b', 'alergia a'), (r'\ballerg(?:y|ies)\b', 'alergia'),
            (r'\bpine\s+nuts\b', 'piñones'), (r'\bpeanuts?\b', 'maní'), (r'\btree\s+nuts\b', 'frutos secos'), (r'\bnuts\b', 'frutos secos'),
            (r'\bbeef\b', 'carne vacuna'), (r'\bpork\b', 'cerdo'), (r'\bshellfish\b', 'mariscos'), (r'\bfish\b', 'pescado'),
            (r'\bseafood\b', 'mariscos y pescado'), (r'\bdairy\b', 'lácteos'), (r'\beggs?\b', 'huevo'), (r'\bcoeliac\b|\bceliac\b', 'celíaco'),
            (r'\blamb\b', 'cordero'), (r'\bgoat\s+cheese\b', 'queso de cabra'), (r'\s+or\s+', ' o '), (r'\s+and\s+', ' y '),
            (r'\bvegetarian\b', 'vegetariano'), (r'\bvegan\b', 'vegano'), (r'\bdoes\s*n.t\s+eat\b', 'no come')]

TALLE_H = {5: '37', 5.5: '37-38', 6: '38', 6.5: '39', 7: '39-40', 7.5: '40', 8: '40-41', 8.5: '41', 9: '41-42', 9.5: '42', 10: '42-43', 10.5: '43', 11: '44',
           11.5: '44-45', 12: '45', 12.5: '45-46', 13: '46', 14: '47'}
TALLE_M = {5: '35', 5.5: '35-36', 6: '36', 6.5: '36-37', 7: '37', 7.5: '37-38', 8: '38', 8.5: '38-39', 9: '39',
           9.5: '39-40', 10: '40', 10.5: '41', 11: '41-42', 12: '42-43'}


# ── Utilidades ────────────────────────────────────────────────────────────────

def parece_excel(text: str) -> bool:
    return bool(ANCLA.search(text or ''))


def _limpio(v) -> str:
    return re.sub(r'\s+', ' ', str(v or '')).strip(' \t,;')


SIGLAS = {'APAT', 'SP', 'VLA', 'VIP', 'GHO', 'BRC', 'FAM', 'GFT'}


def _nombre(v: str) -> str:
    """'JULIO PICABEA H1' → 'Julio Picabea H1'; 'Ronald KARLSBERG' → 'Ronald Karlsberg'."""
    v = _limpio(v)
    todo = v == v.upper()
    salida = []
    for w in v.split():
        letras = re.sub(r'[^A-Za-zÁÉÍÓÚÜÑáéíóúüñ]', '', w)
        if letras.lower() in ('y', 'de', 'del', 'la', 'o') and salida:
            w = w.lower()
        elif w.startswith('LLa'):
            w = 'Lla' + w[3:]
        elif letras.isupper() and letras not in SIGLAS and not any(c.isdigit() for c in w) and (todo or len(letras) > 3):
            w = w.capitalize()
        salida.append(w)
    return ' '.join(salida)


def sin_datos_personales(text: str) -> str:
    """Saca pasaportes, teléfonos, nacimientos y nacionalidades."""
    t = text or ''
    t = re.sub(r'\bpas+(?:a?port(?:es?|s)?)?s?\s+en\s+(?:carpeta|sistema)\b[^\n"-]{0,12}', ' ', t, flags=re.I)
    t = re.sub(r'^\s*(?:pasaporte|pa[ií]s|fecha\s+de\s+nacimiento|celular|tel[eé]?fono|nationality|passport)\b.*$', ' ', t, flags=re.I | re.M)
    t = re.sub(r'\b(?:cel(?:ular)?|tel[eé]?fono|tel)\b\.?\s*:?\s*(?=\+?\d)', ' ', t, flags=re.I)
    t = re.sub(r'\+\s?\d[\d\s().-]{7,}\d', ' ', t)                                # teléfonos
    t = re.sub(r'\b(?=[A-Z0-9]*\d)[A-Z0-9]{8,12}\b', ' ', t)                      # pasaportes
    t = re.sub(r'\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b', ' ', t)                      # nacimientos
    t = re.sub(r'\b\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{2,4}\b', ' ', t, flags=re.I)
    t = re.sub(r'\b(?:Estados\s+Unidos|M[eé]xico|Brasil|Canad[aá]|Espa[ñn]a|Deuts?c?hs?|USA|GER)\b', ' ', t)
    return t


# ── Notas: dietas, talles, alturas ────────────────────────────────────────────

def _persona_del_renglon(linea: str, actual):
    """Un renglón que es solo un nombre ("Priti - ") vale para los que siguen, hasta una línea vacía."""
    l = linea.strip()
    if not l:
        return None
    if re.fullmatch(r"[A-ZÁÉÍÓÚÑ][\w'’]+(?:\s+[A-ZÁÉÍÓÚÑ][\w'’]+)?\s*[-–:]", l):
        return l.strip(' -–:')
    return actual


def leer_dietas(notas: str, pax) -> list:
    """Las dietas van con las palabras del mensaje: nunca se interpreta ni se resume una alergia."""
    salida, vistos, persona = [], set(), None
    for linea in re.split(r'[\n•]', notas):
        persona = _persona_del_renglon(linea, persona)
        linea = RE_SIN_DIETA.sub(' ', linea)
        if not RE_DIETA.search(linea):
            continue
        partes = [x.strip(' -–.,"') for x in re.split(r'\s+[-–]\s+|\.\s+(?=[A-ZÁÉÍÓÚÑ])', linea) if x.strip(' -–.,"')]
        for i, x in enumerate(partes):
            if not RE_DIETA.search(x):
                continue
            if i and not RE_DIETA.search(partes[0]) and re.fullmatch(r"[A-ZÁÉÍÓÚÑ][\w'’]+(?:\s+[A-ZÁÉÍÓÚÑ][\w'’]+)?", partes[0]):
                x = f"{partes[0]}: {x}"
            x = re.sub(r'^(?:dieta|dietary restrictions?|for dietary restrictions?)\s*[,:]?\s*', '', x, flags=re.I)
            for pat, rep in GLOSARIO:
                x = re.sub(pat, rep, x, flags=re.I)
            x = re.sub(r'\s+', ' ', x).strip(' .-,')
            if persona and re.match(r'no\b', x, re.I):
                x = f"{persona}: {x}"
            todos = re.fullmatch(r'no\s+comen\s*:?\s+(.+)', x, re.I)
            if todos:
                x = f"{pax}x sin {todos.group(1)}" if pax else x
            x = x.replace(',', ' /')              # la coma separa una restricción de otra en el resto del bot
            clave = re.sub(r'\W', '', p._sin_tildes(x))
            if x and not any(clave in v or v in clave for v in vistos):
                vistos.add(clave)
                salida.append(x)
    return salida


def _campera(t: str):
    t = t.lower().replace('meduim', 'medium')
    m = re.search(r'(extra\s+small|extra\s+large|x-?large|\bxxl\b|\bxl\b|\bxs\b|small\s*(?:/|or|-)\s*medium|\bs\s*/\s*m\b|small|medium|large|'
                  r'(?:(?<=jacket )|(?<=campera )|(?<=remera )|(?<=\s))[sml](?=\s|$|\(|,))', t)
    if not m:
        return None
    v = m.group(1)
    if v.startswith('extra') and 'small' in v:
        return 'XS'
    if 'extra' in v or v.startswith('x'):
        return {'xs': 'XS', 'xxl': 'XXL'}.get(v, 'XL')
    if 'small' in v and 'medium' in v or '/' in v:
        return 'S/M'
    return v[0].upper()


def _altura(t: str):
    m = re.search(r"\b([4-6])\s*[’'′´]\s*(\d{1,2})", t)
    if not m and re.search(r'peso|lbs', t, re.I):
        m = re.search(r'\b([4-6])\.(\d{1,2})\b', t)        # "Talle de pie: 5.11" con peso: es la altura
    if m and int(m.group(2)) < 12:
        return f"{(int(m.group(1)) * 30.48 + int(m.group(2)) * 2.54) / 100:.2f}".replace('.', ',') + ' m'
    m = re.search(r'\b([12])[.,](\d{2})\s*m?\b|\b(1\d{2}|20\d)\s*cm\b', t)
    if m:
        return (f"{m.group(1)},{m.group(2)}" if m.group(1) else f"{int(m.group(3)) / 100:.2f}".replace('.', ',')) + ' m'
    return None


def _talle_suelto(x: str) -> list:
    """'Max 42', 'Wes-6.5, S', '… - Melanie talla 38': una persona de un renglón con varias."""
    x = re.sub(r'\s+-\s+(?:s/|sin\s|talles?\s).*$', '', x, flags=re.I)
    m = None
    for m in re.finditer(r"([A-ZÁÉÍÓÚÑ][\w'’]+)\s*[-–:]?\s*(?:talla|talle|shoe(?:\s+size)?|calzado)?\s*"
                         r"(\d{1,2}(?:\.5)?(?:\s*o\s*\d{2})?)(?![\d/])", x):
        pass
    if not m:
        return []
    n = float(re.match(r'[\d.]+', m.group(2)).group(0))
    if not (4 <= n <= 14 or 34 <= n <= 48):
        return []
    if n >= 34:
        calzado = re.sub(r'\s*o\s*', '-', m.group(2))
    else:
        op = [f"{k} {t[n]}" for k, t in (('H', TALLE_H), ('M', TALLE_M)) if n in t]
        calzado = f"US {n:g}" + (f" ({' / '.join(op)})" if op else '')
    campera = _campera(' ' + x[m.end():])
    return [(m.group(1), m.group(1), ' '.join(y for y in (calzado, campera) if y))]


def leer_talles(notas: str) -> list:
    """Un renglón por persona: calzado argentino aproximado, campera y altura si está."""
    salida, seccion, persona = [], None, None
    # "Kristina: shoe size 8 … Francis: shoe size 9 …", todo en un renglón
    notas = re.sub(r'(\b(?:[a-záéíóúñ][\w’\']*|jacket|small|medium|large|xl)[.,;)]?)\s+(?=[A-ZÁÉÍÓÚÑ]\w+\s*[:–-]\s*(?:shoe|talle|calzado))',
                   lambda m: m.group(1) + '\n', notas)
    notas = re.sub(r'\b(Jacket|Small|Medium|Large|XL)\s+(?=[A-ZÁÉÍÓÚÑ]\w+\s*[:–-]\s*(?:shoe|talle|calzado))', r'\1\n', notas)
    # "Melanie 168 cm, Jochen is 182 cm high"
    for nom, cm in re.findall(r"([A-ZÁÉÍÓÚÑ][a-záéíóúñ]+)\s+(?:is\s+|mide\s+)?(1\d{2}|20\d)\s*cm", notas):
        salida.append((nom, nom, f"{int(cm) / 100:.2f}".replace('.', ',') + ' m'))
    for linea in re.split(r'[\n•]', notas):
        persona = _persona_del_renglon(linea, persona)
        if re.match(r'\W*(?:buscar|pasar|entregar|llevar)\b', linea, re.I):
            continue
        varios = re.split(r"\s*/\s*(?=[A-ZÁÉÍÓÚÑ])|,\s*(?=[A-ZÁÉÍÓÚÑ][\w'’]+\s*[-–:]?\s*\d)", linea)
        if len(varios) > 1:
            for x in varios:
                for dato in _talle_suelto(x):
                    salida = [y for y in salida if y[0] != dato[0]] + [dato]
            continue
        if not linea.strip():
            seccion = None
        if re.search(r'\d\s*cm\b.*\d\s*cm\b', linea) or re.search(r'(?:talles?|shoes?)[^\d\n]{0,20}\d[\d.\s]*,[\s\d.]+,', linea, re.I):
            continue
        l = re.sub(r'\([^)]*(?:nickname|celiac)[^)]*\)', lambda m: m.group(0) if 'nick' in m.group(0) else ' ', linea).strip(' \t-–.,"')
        if re.fullmatch(r'(?:wo)?men:?|hombres:?|mujeres:?', l, re.I):
            seccion = 'M' if re.match(r'women|mujer', l, re.I) else 'H'
            continue
        # "… celiaquía severa - Phillip- large jacket, 11 men's shoe": la persona es la última antes del talle
        trozos = re.split(r'\s+-\s*(?=[A-Z][a-z]+\s*[-–:])', l)
        l = trozos[-1]
        if persona and re.match(r'\d', l):
            l = f"{persona} {l}"
        m = re.match(r"([A-ZÁÉÍÓÚÑ][\w'’.]*(?:\s+[A-ZÁÉÍÓÚÑ][\w'’.]*){0,3})(.*)", l)
        if not m:
            continue
        nombre, resto = m.group(1).strip(' .'), m.group(2)
        apodo = re.search(r'\(nickname\s+(?:is\s+)?([^)]+)\)', resto, re.I)
        if apodo:
            nombre = apodo.group(1).strip()
        # "Marc BERGER XL (h)": la talla de remera no es parte del nombre
        pegado = re.match(r'(.*?)\s+((?:XS|S|M|L|XL|XXL))$', nombre)
        if pegado:
            nombre, resto = pegado.group(1), ' ' + pegado.group(2) + resto
        altura = _altura(resto)
        sin_altura = re.sub(r"\b[4-6]\s*[’'′´]\s*\d{1,2}[’'′´\"”]*", ' ', resto)
        if altura and re.search(r'peso|lbs', resto, re.I):
            sin_altura = re.sub(r'\b[4-6]\.\d{1,2}\b|\d+\s*lbs', ' ', sin_altura)
        sin_altura = re.sub(r'\b[12][.,]\d{2}\b|\b\d{3}\s*cm\b', ' ', sin_altura)
        num = re.search(r'(?<![\d.,])(\d{1,2}(?:\.5)?)(?![\d])', sin_altura)
        campera = _campera(sin_altura)
        if not num and not altura:
            continue
        calzado = None
        if num and float(num.group(1)) > 50:
            num = None
        if num:
            n = float(num.group(1))
            sexo = ('M' if re.search(r"women|\(m\)|mujer|dama", resto, re.I) else
                    'H' if re.search(r"\bmen|\(h\)|hombre|\bhe\b", resto, re.I) else seccion)
            if n >= 30:
                calzado = f"{n:g}"
            elif sexo:
                calzado = (TALLE_M if sexo == 'M' else TALLE_H).get(n) or f"US {n:g}"
            else:
                opciones = [f"{s} {t[n]}" for s, t in (('H', TALLE_H), ('M', TALLE_M)) if n in t]
                calzado = f"US {n:g}" + (f" ({' / '.join(opciones)})" if opciones else '')
        if not (calzado and (campera or re.search(r'shoe|calzado|talle|\((?:h|m)\)', resto, re.I)) or altura):
            continue
        datos = ' '.join(x for x in (calzado, campera, altura) if x)
        corto = nombre.split()[0] if len(nombre.split()) > 1 else nombre
        salida.append((nombre, corto, datos))
    cortos = [c for _, c, _ in salida]
    return [f"{c if cortos.count(c) == 1 else n} {d}" for n, c, d in salida]


def leer_avisos(notas: str) -> list:
    """Pedidos operativos ("Entregar espumante en esta excursión") y listas de talles sin nombre."""
    out = []
    for l in re.split(r'[\n]', notas):
        l = _limpio(l.strip(' "'))
        if re.search(r'\b(?:entregar|llevar|cumplea|aniversario|sorpresa|regalo|espumante|luna\s+de\s+miel|honeymoon|birthday|buscar|pasar\s+a\s+buscar|pick\s*up)', l, re.I):
            out.append(re.split(r'\s+-\s+(?=\d)', l)[0][:160])
        # "8.5 M - 6 XS, 9 XL, 7 M": talles sin nombre
        sueltos = re.findall(r'(?<![\w.])\d{1,2}(?:\.5)?\s+(?:XS|S|M|L|XL|XXL)(?!\w)', l)
        if len(sueltos) > 2 and not re.search(r'[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+\s*[-:]?\s*\d{1,2}(?:\.5)?\s*,?\s+(?:XS|S|M|L|XL)\b', l):
            out.append('Calzado US / campera: ' + ', '.join(sueltos))
        m = re.search(r'(?:talles?|shoes?)[^\d\n]{0,20}((?:\d{1,2}(?:\.5)?\s*,\s*){2,}\d{1,2}(?:\.5)?)', l, re.I)
        if m:
            out.append('Calzado US: ' + _limpio(m.group(1)))
    return out


def leer_salud(notas: str) -> list:
    out = []
    anterior = False
    for l in re.split(r'\n|\s+[-–]\s+|//|(?<=[a-záéíóúñ])\.\s+(?=[A-ZÁÉÍÓÚÑ])', notas):
        l = _limpio(l.strip(' ".'))
        if RE_SALUD.search(l) and not RE_DIETA.search(l):
            if anterior:                      # "…problemas en la rodilla. Tener en cuenta…": va seguido
                out[-1] += '. ' + l[:200]
            else:
                out.append(l[:200])
            anterior = True
        elif l:
            anterior = False
    return out


def sin_interpretar(notas: str) -> str:
    """Lo que quedó afuera, para que lo mire una persona. Sin nombres sueltos ni datos personales."""
    comunes = (r'nombre|remera|calzado|talles?|talla|detalle|pasajeros?|peso|sistema|completos?|cargados?|shoes?|size|jacket|small|'
               r'medium|meduim|large|extra|women|child|high|years?|años|carpeta|requested|info|here|trip|kayaking|nickname|bikes|'
               r'restricciones|dietary|specific|both|active|sporty|informadas|tall|remeras?|para|with|from|that|this|pass|aylu|dani|astor')
    fuera = []
    for l in re.split(r'\n|\s+[-–]\s+|//|•', notas):
        l = _limpio(l.strip(' ".-'))
        if (not l or RE_DIETA.search(l) or RE_SALUD.search(l) or leer_avisos(l) or leer_talles(l) or _altura(l)
                or RE_SIN_INFORMAR.search(l) or RE_SIN_DIETA.search(l)):
            continue
        propias = [w for w in re.findall(r'(?<![\w])[a-záéíóúñ]{4,}', l) if not re.fullmatch(comunes, w)]
        if propias:
            fuera.append(l)
    return ' / '.join(fuera)[:300]


# ── Lectura de columnas ───────────────────────────────────────────────────────

CAMPOS = ('hora', 'nombre', 'pax', 'hotel', 'actividad', 'detalle', 'comida', 'permisos', 'guia', 'ayudante',
          'transporte', 'transporte2')


def _por_columnas(text: str) -> list:
    """Con tabulaciones: cada dato está en su columna."""
    filas = []
    for celdas in csv.reader(io.StringIO(text), delimiter='\t'):
        i = next((k for k, c in enumerate(celdas) if re.fullmatch(r'\s*\d{1,2}/\d{1,2}/\d{4}\s*', c)), None)
        # sin las columnas de día, mes y año, la hora viene pegada a la fecha
        salto = 5 if i is not None and i + 1 < len(celdas) and re.fullmatch(rf'\s*{DIAS}\s*', celdas[i + 1], re.I) else 1
        if i is None or i + salto + 4 >= len(celdas):
            if filas and i is None and any(c.strip() for c in celdas):
                filas[-1]['suelto'] = filas[-1].get('suelto', '') + ' ' + ' '.join(celdas)
            continue
        f = dict(zip(CAMPOS, celdas[i + salto:i + salto + 12]))
        f['fecha'] = celdas[i].strip()
        antes = [c for c in celdas[:i]]
        f['notas2'] = antes[-1] if antes else ''
        f['agencia'] = antes[-2] if len(antes) > 1 else ''
        f['notas'] = antes[-3] if len(antes) > 2 else ''
        if not f['agencia'].strip() and f['notas2'].strip():
            f['agencia'], f['notas2'] = f['notas2'], ''
        filas.append(f)
    return filas


def _separar_agencia(cabeza: str) -> tuple:
    """Lo que hay antes de la fecha: (notas, agencia, notas 2)."""
    cabeza = cabeza.strip('\n')
    q = cabeza.rfind('"')
    notas, resto = (cabeza[:q].strip().lstrip('"'), cabeza[q + 1:]) if q >= 0 else ('', cabeza)
    if '\n' in resto.strip():
        antes, resto = resto.strip().rsplit('\n', 1)
        notas = (notas + '\n' + antes).strip()
    for a in sorted(AGENCIAS, key=len, reverse=True):
        m = re.search(rf'(?<!\w){re.escape(a)}(?!\w)', resto, re.I)
        if m:
            return (notas + '\n' + resto[:m.start()]).strip(), a, resto[m.end():].strip()
    trozos = [x.strip() for x in re.split(r'\s{2,}', resto) if x.strip()]
    if len(trozos) > 1:
        return notas, trozos[0], ' '.join(trozos[1:])
    return notas, (trozos[0] if trozos else ''), ''


def _separar_personas(t: str, guias: list, con_ayudante: bool) -> tuple:
    """'VERONICA LARTIGUE PATO GIANELLA' → ('VERONICA LARTIGUE', 'PATO GIANELLA')."""
    t = t.strip()
    trozos = [x.strip() for x in re.split(r'\s{2,}', t) if x.strip()]
    if len(trozos) > 1:
        return trozos[0], ' '.join(trozos[1:])
    if not trozos:
        return '', ''
    norm = p._sin_tildes(t)
    for g in sorted({p._sin_tildes(x) for x in guias if x}, key=len, reverse=True):
        if norm.startswith(g + ' ') and not re.match(r'\s*[-+]', t[len(g):]):
            return t[:len(g)].strip(), t[len(g):].strip()
    # sin conocer al guía: nombre y apellido, y lo que sobra es el ayudante
    base = re.match(r'(?:\S+\s+-\s+)?\S+(?:\s+\S+)?', t).group(0)
    resto = t[len(base):].strip()
    if ' - ' not in base and not con_ayudante and len(t.split()) == 3:
        return t, ''
    return base, resto


def _por_vocabulario(text: str, guias: list) -> list:
    """Sin tabulaciones: se ubica cada dato por lo que dice."""
    filas, fin = [], 0
    for m in ANCLA.finditer(text):
        corte = text.find('\n', m.end())
        corte = len(text) if corte < 0 else corte
        cola = re.sub(r'\bEPPP\b', 'EEPP', text[m.end():corte])
        f = dict.fromkeys(CAMPOS, '')
        f['fecha'] = m.group(1)
        f['notas'], f['agencia'], f['notas2'] = _separar_agencia(text[fin:m.start()])
        fin = corte
        h = re.match(r'(?:\s|\(|\)|-|\d{1,2}[:.]\d{2}|hs\b|a\s+(?=\d)|en\s+Colonia\s+Suiza|Pick\s*up\s+en\s+hotel|'
                     r'Horario\s+de\s+embarcaci[oó]n|Isla\s+Victoria|Barco(?:\s+Astor)?|de\s+(?=\d))+', cola, re.I)
        f['hora'], cola = (h.group(0), cola[h.end():]) if h else ('', cola)
        n = re.match(r'((?:APAT\s+\d+\s*-\s*\d+)|.+?)\s+(\d{1,2}(?:\s*\+\s*\d*\s*TC)?)(?=\s|$)', cola)
        if n:
            f['nombre'], f['pax'], cola = n.group(1), n.group(2), cola[n.end():]
        a = RE_ACT.search(cola)
        if a:
            f['hotel'], f['actividad'], cola = cola[:a.start()], a.group(0), cola[a.end():]
        else:
            trozos = re.split(r'\s{2,}', cola.strip(), maxsplit=1)
            f['hotel'], f['actividad'], cola = '', trozos[0], ' ' + (trozos[1] if len(trozos) > 1 else '')
        if '/' not in f['hotel']:
            f['hotel'] = re.sub(r'\([^)]*\)|\b\d+\b', ' ', f['hotel'])
        t = re.search(TRANSPORTES, cola, re.I)
        if t:
            f['transporte'], cola = cola[t.start():], cola[:t.start()] + '  '
            # segundo vehículo: "JULIO PICABEA H1 GALOOPER"
            otro = re.search(rf'(?<=\s){TRANSPORTES}', f['transporte'][t.end() - t.start():], re.I)
            if otro and not re.match(r'h\s?\d|sp\s*\d', otro.group(0), re.I):
                corte2 = t.end() - t.start() + otro.start()
                f['transporte'], f['transporte2'] = f['transporte'][:corte2], f['transporte'][corte2:]
        c = RE_COMIDA.search(cola)
        if c:
            f['detalle'], cola = cola[:c.start()], cola[c.start():]
            fin_c = re.search(r'\bIPN\b|\bBL\s*\+\s*GU[IÍ]A KAWEN|\s{2,}', cola)
            f['comida'], cola = (cola[:fin_c.start()], cola[fin_c.start():]) if fin_c else (cola, '')
            ipn = re.match(r'\s*IPN\b[^A-ZÁÉÍÓÚÑ\n]*', cola)
            if ipn:
                cola = cola[ipn.end():]
            suelto = re.match(r'\s*(OK .*?|BL\s*\+\s*GU[IÍ]A KAWEN)(?:\s{2,}|(?<=KAWEN)\s)', cola)
            if suelto:
                f['permisos'], cola = suelto.group(1), cola[suelto.end():]
        elif re.match(r'\s*ayudante\b', cola, re.I):
            # la fila pide ayudante pero no dice qué comida
            f['comida'], cola = 'Ayudante', re.sub(r'^\s*ayudante\s*(?:IPN\b)?', ' ', cola, flags=re.I)
        if not cola.strip():
            # todo pegado con un solo espacio: el guía quedó al final de la comida o de los permisos
            for campo in ('permisos', 'comida'):
                g = re.search(r'\s((?:[A-ZÁÉÍÓÚÑ]+\s+-\s+)?[A-ZÁÉÍÓÚÑ]{3,}\s+[A-ZÁÉÍÓÚÑ]{3,}(?:\s+[A-ZÁÉÍÓÚÑ]{3,}){0,2})\s*$', f[campo])
                if g:
                    f[campo], cola = f[campo][:g.start()], re.sub(r'^POLLO\s+', '', g.group(1))
                    break
        f['guia'], f['ayudante'] = _separar_personas(cola, guias, bool(re.search(r'ayudante', f['comida'], re.I)))
        filas.append(f)
    return filas


# ── De la fila al pedido del bot ──────────────────────────────────────────────

def _retiro(hora: str, vla: bool) -> tuple:
    m = re.search(r'(\d{1,2})[:.](\d{2})', hora or '')
    if not m:
        return None, None
    margen = MARGEN_VLA if vla else MARGEN_COLONIA if re.search(r'colonia\s+suiza', hora, re.I) else MARGEN
    total = int(m.group(1)) * 60 + int(m.group(2)) - margen
    return f"{total // 60}:{total % 60:02d} hs", f"{int(m.group(1))}:{m.group(2)}"


def _actividad(cruda: str, comida: str) -> tuple:
    """(actividad del bot, sitio, aviso)."""
    a = _limpio(cruda)
    n = p._sin_tildes(a).replace('-', ' ')
    sitio = p.detect_site(n)
    if re.search(r'fd kayak/kayak', n):
        return 'FD Kayak', sitio, None
    if re.search(r'nav.*arrayanes|bays\s+and\s+forest', n):
        return 'Navegacion Regular', 'Villa La Angostura', None
    if 'puerto blest' in n:
        return 'Navegacion Regular', 'Puerto Blest', None
    act = p.detect_activity(n)
    if act == 'Bariloche Hiking' and re.search(r'\bAC\b', comida or ''):
        act = 'Bariloche Hiking con Almuerzo Campestre'
    if act:
        return act, sitio, None
    if re.search(r'\bBLT\b', comida or ''):
        return 'FD Trekking', _nombre(re.sub(r'^\s*(?:FD|HD)\s+', '', a)), f'no conozco "{a}", la puse como FD Trekking'
    return None, None, f'no conozco la actividad "{a}"'


def armar(f: dict) -> dict:
    """Una fila → el pedido, con '_avisos' para mostrar y '_saltear' si no lleva despacho."""
    avisos, obs = [], []
    cruda = _limpio(f.get('actividad'))
    d, m, a = (int(x) for x in f['fecha'].split('/'))
    nombre = _limpio(f.get('nombre'))
    edades = re.search(r'\(([^)]*(?:edad|años)[^)]*)\)?', nombre, re.I)
    if edades:
        obs.append(_limpio(edades.group(1)))
        nombre = re.sub(r'\s+\d+\s*$', '', nombre[:edades.start()].rstrip())
    r = {'date': date(a, m, d), 'extras': [], 'client': _nombre(nombre), 'agency': _limpio(f.get('agencia')) or None}
    if SIN_DESPACHO.match(cruda):
        return {**r, 'activity': cruda, '_saltear': True}

    npax = re.search(r'\d+', f.get('pax') or '')
    pax = int(npax.group(0)) if npax else None
    tc = re.search(r'\+\s*(\d*)\s*TC\b', f.get('pax') or '', re.I)
    if tc and pax:
        # el coordinador también come
        obs.append(f'son {pax} pax + {tc.group(1) or 1} TC')
        pax += int(tc.group(1) or 1)
    r['pax'] = pax
    comida = re.sub(r'\bEPPP\b', 'EPP' if re.search(r'pollo', cruda, re.I) else 'EEPP', _limpio(f.get('comida')))
    # "EEPP (1 NO COME CARNES ROJAS)": la dieta también puede venir en la comida o en el detalle
    dieta_aparte = []
    for campo in ('comida', 'detalle'):
        texto = comida if campo == 'comida' else _limpio(f.get('detalle'))
        for trozo in re.findall(r'\([^)]*\)', texto) + ([] if '(' in texto else re.split(r'\s+-\s+', texto)):
            if RE_DIETA.search(trozo):
                dieta_aparte.append(trozo.strip('() '))
                texto = texto.replace(trozo, ' ')
        if campo == 'comida':
            comida = _limpio(texto)
        else:
            f['detalle'] = _limpio(texto)
    r['activity'], r['site'], aviso = _actividad(cruda, comida)
    if aviso:
        avisos.append(aviso)
    if r['activity'] == 'Navegacion Regular' and r['site'] == 'Puerto Blest':
        obs.append('PUERTO BLEST')
    r['gastronomy_type'] = 'snacks' if r['activity'] == 'HD Kayak' else 'AC'
    r['ebike'] = r['activity'] == 'MTB' and p.detect_ebike(f"{cruda} {f.get('detalle') or ''}")

    hotel = _limpio(f.get('hotel'))
    if re.search(r'self\s*drive', hotel, re.I):
        obs.append('Self drive')
        hotel = ''
    dos = re.findall(r'([^/]+?)\s*x\s*(\d+)\s*(?:/|$)', hotel)
    if len(dos) > 1:
        obs.append('HOTELES: ' + ' y '.join(f"{_nombre(h)} x{n}" for h, n in dos))
        hotel = dos[0][0]
    r['hotel'] = {'charming': 'Charming Lodge'}.get(hotel.lower()) or _nombre(hotel) or None
    # El margen largo es cuando buscan a los pasajeros en Villa La Angostura, no por ir a pasear ahí
    en_vla = bool(re.search(r'\bvla\b|angostura|correntoso|las\s+balsas|bah[ií]a\s+manzano|\bluma\b', p._sin_tildes(hotel)))
    va_vla = bool(re.search(r'\bvla\b|angostura', p._sin_tildes(cruda)))
    vla = en_vla or (va_vla and not hotel)
    r['hora'], pick = _retiro(f.get('hora'), vla)
    if va_vla and not en_vla and r['hora']:
        avisos.append(f"va a Villa La Angostura y busca en {r['hotel'] or 'otro lado'}: confirmá el retiro")
    if re.search(r'colonia\s+suiza', f.get('hora') or '', re.I):
        obs.append(f'encuentro {pick} en Colonia Suiza')

    # Gente: guía, ayudante y cuántas comidas de personal
    guia, ayud = _nombre(f.get('guia')), _nombre(f.get('ayudante'))
    guia = re.sub(r'^Lark\s*[-–]\s*Melanie(?:\s+Gardner)?', 'Lark Melanie Gardner', guia, flags=re.I)   # es una sola persona
    pide = re.search(r'\bayudante\b\s*:?\s*([^-–,(+]*)', comida, re.I)
    if pide and not ayud:
        ayud = _nombre(pide.group(1).strip().title()) if pide.group(1).strip() else ''
        if not ayud:
            obs.append('VA CON AYUDANTE')
    ayud = re.sub(r'\s*\+\s*', ' - ', ayud)
    if len(guia) > 45 or re.search(r'\d', guia + ayud):
        # sin columnas y con texto suelto en el medio: mejor no adivinar
        obs.append(_limpio(guia + ' ' + ayud))
        avisos.append('no pude separar el guía, decime quién es')
        guia = ayud = ''
    r['guide'] = ' - '.join(x for x in (guia, ayud) if x) or None
    habitual = generator.default_personal(r['activity'] or '', pax)
    nombrados = len(r['guide'].split(' - ')) if r['guide'] else 0
    dicho = re.search(r'(\d+)\s*perso', comida, re.I)
    equipo = [int(n) for n in re.findall(r'(\d+)\s+(?:gu[ií]as?|ayudantes?|staff)\b', comida, re.I)]
    porciones = re.match(r'(\d+)\s+(?:EEPP|EPP|AC|BLT|BLG|BL)\b', comida)
    if dicho:
        r['personal'] = int(dicho.group(1))
        if '?' in comida:
            avisos.append(f"la fila duda del personal, puse {r['personal']}")
    elif len(equipo) > 1:
        r['personal'] = sum(equipo)
    elif re.match(r'BL\s*\+\s*GU[IÍ]A', _limpio(f.get('permisos')), re.I):
        r['personal'] = 1
    elif porciones and pax and 0 < int(porciones.group(1)) - pax <= 9:
        r['personal'] = int(porciones.group(1)) - pax
    else:
        r['personal'] = max(habitual, nombrados)

    transp = [_nombre(x) for x in (f.get('transporte'), f.get('transporte2')) if _limpio(x)]
    r['driver'] = ' y '.join(transp) or None

    # Comida: si la fila pide otra cosa que la habitual, se avisa
    codigo = RE_COMIDA.search(comida)
    propio = generator.gastro_code(r['activity'] or '')
    if codigo and r['activity'] and codigo.group(2) in ('AC', 'BLG', 'BLT', 'EEPP', 'EPP') and codigo.group(2) != propio:
        avisos.append(f"la fila pide {codigo.group(2)} y el bot pone {propio}")
        obs.append(f"LA RESERVA PIDE {codigo.group(2)}")
    if not comida and r['activity'] and 'MTB' in cruda.upper() or re.match(r'e-?bikes?', comida, re.I):
        avisos.append('la fila no pide comida: confirmá si lleva')
        obs.append('🔴 ATENCIÓN: la reserva no pide comida, CONFIRMAR')
    sobra = RE_COMIDA.sub(' ', comida, count=1)
    sobra = re.sub(r'\bayudante\b\s*:?\s*[^-–,(+]*', ' ', sobra, flags=re.I)
    if re.search(r'\bx\s*\d', sobra):
        sobra = comida                        # "EEPP x2 trucha x1": se entiende solo entero
    sobra = re.sub(r'\(?\d+\s*perso\s*\??\)?|presupuesto\s*\$?\s*[\d.,]+|\b(?:TE|IPN)\b|^\s*pollo\s*$', ' ', sobra, flags=re.I)
    sobra = _limpio(re.sub(r'\s*[-/+]\s*(?=[-/+]|$)|^\s*[-/+]+', ' ', _limpio(sobra)))
    detalle = _limpio(re.sub(r'\([^)]*se\s+cobra[^)]*\)|\(?\s*arreglado[^)]*\)?', ' ', f.get('detalle') or '', flags=re.I))
    permisos = _limpio(f.get('permisos'))
    if re.match(r'(?:ok\s+)?ipn|BL\s*\+\s*GU[IÍ]A', permisos, re.I):
        permisos = ''
    obs += [x.strip(' -') for x in (detalle, sobra, permisos) if len(x.strip(' -')) > 2]

    notas = sin_datos_personales('\n'.join(x for x in (f.get('notas'), f.get('notas2'), f.get('suelto')) if x))
    dietas = leer_dietas('\n'.join(dieta_aparte + [notas]), pax)
    if r['agency'] and RE_DIETA.search(r['agency']):
        # sin columnas y con una agencia que no conozco: la nota quedó pegada
        dietas.append(r['agency'].replace(',', ' /'))
        avisos.append(f"revisá la agencia y la dieta: \"{r['agency']}\"")
    if RE_SIN_INFORMAR.search(notas):
        obs.append('RESTRICCIONES NO INFORMADAS')
        avisos.append('la fila dice que no informaron las restricciones')
    obs += leer_salud(notas)
    r['dietary_restrictions'] = ', '.join(dietas) or None
    talles = leer_talles(notas)
    if talles:
        obs.append('Talles: ' + ', '.join(talles))
    obs += [x for x in leer_avisos(notas) if x not in obs]
    r['observaciones'] = ' · '.join(obs) or None
    resto = sin_interpretar(notas)
    if resto:
        avisos.append(f'no cargué esta nota, fijate si sirve: "{resto}"')
    blp = re.match(r'(\d+)\s*BLP\b', comida, re.I)
    if blp:
        # solo box lunch para el personal: no lleva planilla
        titulo = ' - '.join(x for x in (_nombre(re.sub(r'^(?:FD|HD)\s+', '', cruda)), r['driver']) if x)[:60]
        r['_blp'] = {'cantidad': int(blp.group(1)), 'nombre': titulo, 'guide': r['guide'], 'fecha': r['date'],
                     'hora_entrega': r['hora'], 'destino': 'ambos', 'pax': None}
    r['_avisos'] = avisos
    if not r['guide'] and not any('guía' in x for x in avisos):
        avisos.append('sin guía')
    r['_pick'] = pick
    return r


def leer(text: str, guias: list | None = None) -> list:
    """Todas las filas del mensaje, en orden. [] si no hay ninguna."""
    if not parece_excel(text):
        return []
    text = text.replace('\r\n', '\n').replace('\u00a0', ' ')
    filas = _por_columnas(text) if re.search(r'\d{1,2}/\d{1,2}/\d{4}\t', text) else _por_vocabulario(text, guias or [])
    return [armar(f) for f in filas]
