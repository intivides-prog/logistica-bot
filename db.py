"""
Base de datos SQLite para almacenar excursiones.
"""
import os
import sqlite3
from datetime import date, datetime
from typing import Optional

# En Railway, montar un volumen en /data y definir DB_PATH=/data/excursions.db
# para que los datos sobrevivan a cada redeploy.
DB_PATH = os.environ.get('DB_PATH', 'excursions.db')
_db_dir = os.path.dirname(DB_PATH)
if _db_dir:
    os.makedirs(_db_dir, exist_ok=True)


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_conn() as conn:
        conn.execute('''
            CREATE TABLE IF NOT EXISTS excursions (
                id                   INTEGER PRIMARY KEY AUTOINCREMENT,
                date                 TEXT NOT NULL,
                activity             TEXT,
                site                 TEXT,
                pax                  INTEGER,
                guide                TEXT,
                hotel                TEXT,
                client               TEXT,
                gastronomy_type      TEXT,
                dietary_restrictions TEXT,
                hora                 TEXT,
                planilla_path        TEXT,
                cancelled            INTEGER DEFAULT 0,
                calendar_event_id    TEXT,
                created_at           TEXT DEFAULT (datetime('now'))
            )
        ''')
        # Migraciones para DBs existentes
        for col, definition in [
            ('cancelled', 'INTEGER DEFAULT 0'),
            ('calendar_event_id', 'TEXT'),
            ('planilla_custom', 'TEXT'),
            ('item_edits', 'TEXT'),
            ('extras', 'TEXT'),
            ('agency', 'TEXT'),
            ('driver', 'TEXT'),
            ('wetsuit', 'TEXT'),
            ('personal', 'INTEGER'),
            ('hora_entrega', 'TEXT'),
            ('despacho_fila', 'INTEGER'),
            ('ebike', 'INTEGER DEFAULT 0'),
            ('planilla_link', 'TEXT'),
            ('observaciones', 'TEXT'),
        ]:
            try:
                conn.execute(f'ALTER TABLE excursions ADD COLUMN {col} {definition}')
            except Exception:
                pass
        conn.execute('''
            CREATE TABLE IF NOT EXISTS settings (
                key   TEXT PRIMARY KEY,
                value TEXT
            )
        ''')
        # Qué servicio de Backroads ya está espejado en el Calendar y en DESPACHOS
        conn.execute('''
            CREATE TABLE IF NOT EXISTS backroads_sync (
                clave             TEXT PRIMARY KEY,
                calendar_event_id TEXT,
                despacho_fila     INTEGER,
                updated_at        TEXT DEFAULT (datetime('now'))
            )
        ''')
        try:   # la hora del despacho, que la planilla de Backroads no tiene
            conn.execute('ALTER TABLE backroads_sync ADD COLUMN hora_entrega TEXT')
        except Exception:
            pass
        # Pax y personal que se mandaron por Telegram (los de la planilla no cuentan)
        for columna in ('pax', 'personal'):
            try:
                conn.execute(f'ALTER TABLE backroads_sync ADD COLUMN {columna} INTEGER')
            except Exception:
                pass
        # Notas sueltas: no son salidas, solo cosas para acordarse ese día
        conn.execute('''
            CREATE TABLE IF NOT EXISTS notas (
                id                INTEGER PRIMARY KEY AUTOINCREMENT,
                date              TEXT NOT NULL,
                texto             TEXT NOT NULL,
                destino           TEXT,
                pax               INTEGER,
                guide             TEXT,
                hora_entrega      TEXT,
                calendar_event_id TEXT,
                despacho_fila     INTEGER,
                created_at        TEXT DEFAULT (datetime('now'))
            )
        ''')


def save_excursion(data: dict) -> int:
    with get_conn() as conn:
        cur = conn.execute('''
            INSERT INTO excursions
                (date, activity, site, pax, guide, hotel, client,
                 gastronomy_type, dietary_restrictions, hora, planilla_path, calendar_event_id, extras,
                 agency, driver, wetsuit, personal, hora_entrega, ebike, planilla_link, observaciones)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        ''', (
            data.get('date').isoformat() if data.get('date') else None,
            data.get('activity'),
            data.get('site'),
            data.get('pax'),
            data.get('guide'),
            data.get('hotel'),
            data.get('client'),
            data.get('gastronomy_type', 'AC'),
            data.get('dietary_restrictions'),
            data.get('hora'),
            data.get('planilla_path'),
            data.get('calendar_event_id'),
            ','.join(data.get('extras') or []) if isinstance(data.get('extras'), (list, tuple)) else data.get('extras'),
            data.get('agency'), data.get('driver'), data.get('wetsuit'), data.get('personal'),
            data.get('hora_entrega'),
            1 if data.get('ebike') else 0,
            data.get('planilla_link'),
            data.get('observaciones'),
        ))
        return cur.lastrowid


def get_excursions_for_date(target_date: date) -> list:
    with get_conn() as conn:
        rows = conn.execute(
            'SELECT * FROM excursions WHERE date = ? AND (cancelled IS NULL OR cancelled=0) ORDER BY hora',
            (target_date.isoformat(),)
        ).fetchall()
    return [dict(r) for r in rows]


def find_excursions(target_date: date, identifier: str = None, identifier_type: str = None) -> list:
    """Busca excursiones por fecha y opcionalmente por guía o cliente."""
    with get_conn() as conn:
        if identifier and identifier_type == 'guide':
            rows = conn.execute(
                'SELECT * FROM excursions WHERE date=? AND guide LIKE ? AND (cancelled IS NULL OR cancelled=0)',
                (target_date.isoformat(), f'%{identifier}%')
            ).fetchall()
        elif identifier and identifier_type == 'client':
            # Busca por cliente Y por guía (por si el nombre es del guía)
            rows = conn.execute(
                '''SELECT * FROM excursions WHERE date=?
                   AND (client LIKE ? OR guide LIKE ?)
                   AND (cancelled IS NULL OR cancelled=0)''',
                (target_date.isoformat(), f'%{identifier}%', f'%{identifier}%')
            ).fetchall()
        else:
            rows = conn.execute(
                'SELECT * FROM excursions WHERE date=? AND (cancelled IS NULL OR cancelled=0)',
                (target_date.isoformat(),)
            ).fetchall()
    return [dict(r) for r in rows]


def update_excursion(exc_id: int, field: str, value) -> bool:
    """Actualiza un campo de una excursión. Devuelve True si actualizó."""
    allowed = {'hora', 'guide', 'date', 'dietary_restrictions', 'pax', 'site', 'hotel', 'client', 'extras',
               'agency', 'driver', 'wetsuit', 'personal', 'hora_entrega', 'planilla_link', 'observaciones'}
    if field not in allowed:
        return False
    val = value.isoformat() if hasattr(value, 'isoformat') else value
    with get_conn() as conn:
        conn.execute(f'UPDATE excursions SET {field}=? WHERE id=?', (val, exc_id))
    return True


def append_restrictions(exc_id: int, new_restrictions: str) -> str:
    """Agrega restricciones a las existentes. Devuelve el valor final."""
    with get_conn() as conn:
        row = conn.execute('SELECT dietary_restrictions FROM excursions WHERE id=?', (exc_id,)).fetchone()
        existing = row['dietary_restrictions'] if row and row['dietary_restrictions'] else ''
        import parser as _p
        combined = _p.combinar_restricciones(existing, new_restrictions) or new_restrictions
        conn.execute('UPDATE excursions SET dietary_restrictions=? WHERE id=?', (combined, exc_id))
    return combined


def cancel_excursion(exc_id: int) -> bool:
    """Marca una excursión como cancelada (queda en la base como historial,
    pero ya no aparece en consultas, avisos ni resúmenes)."""
    with get_conn() as conn:
        conn.execute('UPDATE excursions SET cancelled=1 WHERE id=?', (exc_id,))
    return True


def save_setting(key: str, value: str):
    with get_conn() as conn:
        conn.execute(
            'INSERT OR REPLACE INTO settings (key, value) VALUES (?,?)',
            (key, value)
        )


def get_setting(key: str) -> Optional[str]:
    with get_conn() as conn:
        row = conn.execute(
            'SELECT value FROM settings WHERE key=?', (key,)
        ).fetchone()
    return row['value'] if row else None


def get_upcoming(days: int = 14) -> list:
    """Salidas activas desde hoy hasta dentro de `days` días."""
    from datetime import timedelta
    today = date.today()
    with get_conn() as conn:
        rows = conn.execute(
            '''SELECT * FROM excursions WHERE date >= ? AND date <= ?
               AND (cancelled IS NULL OR cancelled=0) ORDER BY date, hora''',
            (today.isoformat(), (today + timedelta(days=days)).isoformat())
        ).fetchall()
    return [dict(r) for r in rows]


def _month_key(name: str) -> str:
    return f"counter_{name}_{date.today().strftime('%Y-%m')}"


def incr_counter(name: str):
    key = _month_key(name)
    save_setting(key, str(int(get_setting(key) or 0) + 1))


def get_counter(name: str) -> int:
    return int(get_setting(_month_key(name)) or 0)


def get_excursion(exc_id: int):
    with get_conn() as conn:
        row = conn.execute('SELECT * FROM excursions WHERE id=?', (exc_id,)).fetchone()
    return dict(row) if row else None


# ── Espejo de Backroads ───────────────────────────────────────────────────────

def backroads_clave(s: dict) -> str:
    fecha = s.get('fecha')
    fecha = fecha.isoformat() if hasattr(fecha, 'isoformat') else str(fecha)
    return '|'.join([fecha, str(s.get('grupo') or ''),
                     str(s.get('actividad') or ''), str(s.get('servicio') or '')])


def get_backroads_sync(clave: str):
    with get_conn() as conn:
        row = conn.execute('SELECT * FROM backroads_sync WHERE clave=?', (clave,)).fetchone()
    return dict(row) if row else None


def set_backroads_sync(clave: str, calendar_event_id=None, despacho_fila=None,
                       hora_entrega=None, pax=None, personal=None):
    with get_conn() as conn:
        conn.execute(
            '''INSERT INTO backroads_sync (clave, calendar_event_id, despacho_fila, hora_entrega,
                                           pax, personal)
               VALUES (?,?,?,?,?,?)
               ON CONFLICT(clave) DO UPDATE SET
                 calendar_event_id = COALESCE(excluded.calendar_event_id, calendar_event_id),
                 despacho_fila     = COALESCE(excluded.despacho_fila, despacho_fila),
                 hora_entrega      = COALESCE(excluded.hora_entrega, hora_entrega),
                 pax               = COALESCE(excluded.pax, pax),
                 personal          = COALESCE(excluded.personal, personal),
                 updated_at        = datetime('now')''',
            (clave, calendar_event_id, despacho_fila, hora_entrega, pax, personal))


def olvidar_eventos_backroads(event_ids: list) -> None:
    """Olvida los servicios de Backroads que apuntaban a esos eventos (ya borrados)."""
    ids = list(event_ids or [])
    if not ids:
        return
    with get_conn() as conn:
        conn.execute(f"DELETE FROM backroads_sync WHERE calendar_event_id IN "
                     f"({','.join('?' * len(ids))})", ids)


def backroads_sync_del_dia(fecha) -> list:
    """Los servicios de Backroads de ese día que el bot ya espejó (clave = 'fecha|grupo|actividad|servicio')."""
    iso = fecha.isoformat() if hasattr(fecha, 'isoformat') else str(fecha)
    with get_conn() as conn:
        filas = conn.execute('SELECT * FROM backroads_sync WHERE clave LIKE ?',
                             (iso + '|%',)).fetchall()
    return [dict(f) for f in filas]


def olvidar_backroads(claves: list) -> None:
    """Olvida esos servicios de Backroads (se borraron de DESPACHOS y del Calendar)."""
    claves = list(claves or [])
    if not claves:
        return
    with get_conn() as conn:
        conn.execute(f"DELETE FROM backroads_sync WHERE clave IN ({','.join('?' * len(claves))})",
                     claves)


# ── Notas sueltas ─────────────────────────────────────────────────────────────

def save_nota(datos: dict) -> int:
    fecha = datos.get('date')
    with get_conn() as conn:
        cur = conn.execute(
            '''INSERT INTO notas (date, texto, destino, pax, guide, hora_entrega,
                                  calendar_event_id, despacho_fila)
               VALUES (?,?,?,?,?,?,?,?)''',
            (fecha.isoformat() if hasattr(fecha, 'isoformat') else fecha,
             datos.get('texto'), datos.get('destino'), datos.get('pax'), datos.get('guide'),
             datos.get('hora_entrega'), datos.get('calendar_event_id'),
             datos.get('despacho_fila')))
        return cur.lastrowid


def get_notas_for_date(target_date) -> list:
    iso = target_date.isoformat() if hasattr(target_date, 'isoformat') else target_date
    with get_conn() as conn:
        filas = conn.execute('SELECT * FROM notas WHERE date=? ORDER BY id', (iso,)).fetchall()
    return [dict(f) for f in filas]


def get_nota(nota_id: int):
    with get_conn() as conn:
        row = conn.execute('SELECT * FROM notas WHERE id=?', (nota_id,)).fetchone()
    return dict(row) if row else None


def delete_nota(nota_id: int) -> bool:
    with get_conn() as conn:
        cur = conn.execute('DELETE FROM notas WHERE id=?', (nota_id,))
    return cur.rowcount > 0


def set_custom_planilla(exc_id: int, path):
    with get_conn() as conn:
        conn.execute('UPDATE excursions SET planilla_custom=? WHERE id=?', (path, exc_id))


def known_guides() -> list:
    """Nombres de guías ya usados (para reconocer "con Rodri")."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT DISTINCT guide FROM excursions WHERE guide IS NOT NULL AND guide != ''"
        ).fetchall()
    return [r['guide'] for r in rows]


def get_item_edits(exc_id: int) -> list:
    import json
    row = get_excursion(exc_id)
    try:
        return json.loads(row['item_edits']) if row and row.get('item_edits') else []
    except ValueError:
        return []


def add_item_edit(exc_id: int, edit: dict):
    """Guarda un cambio de ítem (se aplican en orden cada vez que se arma la planilla)."""
    import json
    edits = get_item_edits(exc_id) + [edit]
    with get_conn() as conn:
        conn.execute('UPDATE excursions SET item_edits=? WHERE id=?', (json.dumps(edits, ensure_ascii=False), exc_id))


def clear_item_edits(exc_id: int):
    with get_conn() as conn:
        conn.execute('UPDATE excursions SET item_edits=NULL WHERE id=?', (exc_id,))
