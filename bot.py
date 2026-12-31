"""
Bot principal de Telegram para generación de planillas de excursiones.
"""
import os
import asyncio
import re
import logging
import tempfile
from datetime import date, datetime, timedelta

from telegram import Update
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    filters, ContextTypes
)

import db
import parser as msg_parser
import generator
import scheduler as sched_module
import calendar_service
import backroads_lote
import drive_service
import ai_parser
import planillas
import sheets_service
import borrado
import excel_filas

logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

TOKEN       = os.environ['TELEGRAM_TOKEN']
OWNER_ID    = int(os.environ.get('TELEGRAM_OWNER_ID', '0'))  # tu chat_id

# Planillas pendientes de confirmación: (chat_id, user_id) -> parsed dict
# Lotes pendientes (varias reservas en un mensaje): (chat_id, user_id) -> [parsed, ...]
PENDING_BATCH = {}
# Última salida que tocó cada persona: los datos sueltos que mande después van ahí
LAST_EXCURSION = {}
PENDING_PLANILLAS: dict = {}
# Borrados que esperan "confirmar": (chat_id, user_id) -> lo que se mostró
PENDING_BORRADO: dict = {}
BORRADO_VENCE_MIN = 15


# ── Handlers ──────────────────────────────────────────────────────────────────

async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    db.save_setting('chat_id', str(chat_id))

    await update.message.reply_text(
        "👋 Hola! Soy tu asistente de logística.\n\n"
        "Podés pedirme cosas como:\n"
        '• _"Hace una planilla para kayak mascardi, 4 pax, el 14/4, guía Julián"_\n'
        '• _"Plani kayak tres reyes 6 pax 20/4, 2 vegetarianos"_\n'
        '• _"Plani fd kayak mascardi 3 pax 2/4 guia rodri"_\n'
        '• _"Bariloche Discover 4 pax el 12/12 guía Nico"_ — este no lleva planilla: '
        "lo anoto en DESPACHOS y en el Calendar, nada más.\n"
        '• _"agregar al calendar y a despachos entregar orden el 5/12"_ — una nota suelta, '
        'sin planilla. Para sacarla: _"borrá la nota 3"_.\n'
        '• _"despacho 3 box lunch de personal el 20/12 entrega 7hs"_ — box lunch solo del '
        'personal: va a DESPACHOS y al Calendar, sin planilla. Si querés un nombre, '
        'ponelo entre comillas. Si también van los del servicio: '
        '_"despacho 20 box lunch y 3 de personal el 23/12"_.\n'
        '• _"borrar el kayak del 23/12"_, _"borrar el día 23/12"_ o '
        '_"borrar el box lunch de personal del 20/12"_ — te muestro qué borraría de DESPACHOS '
        'y del Calendar, y lo borro solo si me contestás _confirmar_.\n\n'
        "Comandos disponibles:\n"
        "/proximas — ver próximas excursiones\n"
        "/gastro — gastronomía de mañana (o /gastro 25/12)\n"
        "/guias — mensajes para guías de mañana (o /guias 25/12)\n"
        "/uso — cuántos mensajes usaron IA este mes\n"
        "/backroads — servicios de Backroads de mañana\n"
        "/avisos — a dónde llegan los avisos diarios\n"
        "/arreglarfechas — igualar el formato de las filas de fecha en DESPACHOS\n"
        "/backroadssinhora — ver los eventos de Backroads del Calendar que todavía no tienen "
        "hora de entrega\n"
        "/borrarbackroads — ver y sacar de DESPACHOS y del Calendar solo lo que cargó la "
        "sincronización de Backroads del 17/12; borra solo con /borrarbackroads confirmar\n"
        "/borrar — lo mismo que _borrar…_: /borrar kayak 23/12, /borrar día 23/12, "
        "/borrar confirmar\n"
        "/actualizarcalendario — poner los eventos de las próximas salidas con el formato "
        "nuevo (grupo, datos y link a la planilla)\n"
        "/version — qué versión del bot está corriendo\n\n"
        "🔔 Los avisos diarios (11 hs y 16 hs) van a llegar a este chat.",
        parse_mode='Markdown'
    )


async def cmd_proximas(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    from datetime import timedelta
    today = date.today()
    lines = []
    for i in range(7):
        d = today + timedelta(days=i)
        excs = db.get_excursions_for_date(d)
        for ex in excs:
            label = "HOY" if i == 0 else ("MAÑANA" if i == 1 else d.strftime('%d/%m'))
            lines.append(
                f"*{label}* — {ex['activity']} {ex['site'] or ''} "
                f"({ex['pax']} pax) — Guía: {ex['guide'] or '—'}"
            )
    if lines:
        await update.message.reply_text(
            "📅 *Próximas 7 días:*\n\n" + '\n'.join(lines),
            parse_mode='Markdown'
        )
    else:
        await update.message.reply_text("No hay excursiones registradas en los próximos 7 días.")


def _fecha_pedida(ctx) -> date:
    """La fecha que pusieron después del comando; si no hay, mañana."""
    from datetime import timedelta
    args = ' '.join(getattr(ctx, 'args', None) or []).strip()
    if args:
        fecha = msg_parser.detect_date(args)
        if fecha:
            return fecha
    return date.today() + timedelta(days=1)


def _como_se_dice(fecha: date) -> str:
    from datetime import timedelta
    if fecha == date.today():
        return f"hoy ({fecha.strftime('%d/%m')})"
    if fecha == date.today() + timedelta(days=1):
        return f"mañana ({fecha.strftime('%d/%m')})"
    return f"el {fecha.strftime('%d/%m/%Y')}"


async def cmd_gastro(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    fecha      = _fecha_pedida(ctx)
    excursions = db.get_excursions_for_date(fecha)
    summary    = sched_module.build_gastro_summary(excursions)
    if summary:
        await update.message.reply_text(summary, parse_mode='Markdown')
    else:
        await update.message.reply_text(
            f"No hay salidas registradas para {_como_se_dice(fecha)}.\n"
            f"_Podés pedir otro día: /gastro 25/12_", parse_mode='Markdown')


async def cmd_guias(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    fecha      = _fecha_pedida(ctx)
    excursions = db.get_excursions_for_date(fecha)
    sin_guia   = [e for e in excursions if not (e.get('guide') or '').strip()]
    messages   = sched_module.build_guide_messages(excursions)
    if not messages:
        await update.message.reply_text(
            f"No hay guías para notificar {_como_se_dice(fecha)}.\n"
            f"_Podés pedir otro día: /guias 25/12_", parse_mode='Markdown')
        return
    if sin_guia:
        detalle = '\n'.join(f"• {e.get('activity') or '—'} — {e.get('pax') or '?'} pax"
                            + (f" ({e['client']})" if e.get('client') else '')
                            for e in sin_guia)
        await update.message.reply_text(
            f"⚠️ *{len(sin_guia)} salida(s) sin guía asignado:*\n{detalle}", parse_mode='Markdown')
    for msg in messages:
        await update.message.reply_text(msg, parse_mode='Markdown')


async def cmd_testcal(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    result = calendar_service.test_connection()
    await update.message.reply_text(result)


async def cmd_actualizarcalendario(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """
    Pone al día los eventos de las próximas salidas con el formato nuevo:
    grupo en el título, datos en la descripción y link a la planilla.
    No vuelve a subir planillas: el link lo busca en la carpeta de Drive.
    """
    salidas = [s for s in db.get_upcoming(days=90) if s.get('calendar_event_id')]
    if not salidas:
        await update.message.reply_text("No hay salidas próximas con evento en el Calendar.")
        return
    await update.message.reply_text(f"⏳ Actualizando {len(salidas)} eventos...")

    def _hacer():
        ok, sin_link, fallados = 0, [], []
        for s in salidas:
            if not s.get('planilla_link') and not generator.sin_planilla(s.get('activity') or ''):
                try:
                    with tempfile.TemporaryDirectory() as tmpdir:
                        path, _ = planillas.build_file(s, tmpdir)
                        link = drive_service.buscar_link(os.path.basename(path))
                    if link:
                        db.update_excursion(s['id'], 'planilla_link', link)
                except Exception as e:
                    logger.error(f"[Calendar] No pude buscar la planilla de {s['id']}: {e}")
            nombre = f"{date.fromisoformat(s['date']).strftime('%d/%m')} · {s.get('activity')}"
            if _refrescar_calendario(s['id']):
                ok += 1
                fila = db.get_excursion(s['id'])
                if not fila.get('planilla_link') and not generator.sin_planilla(s.get('activity') or ''):
                    sin_link.append(nombre)
            else:
                fallados.append(nombre)
        return ok, sin_link, fallados

    ok, sin_link, fallados = await asyncio.get_event_loop().run_in_executor(None, _hacer)
    texto = f"✅ Actualicé {ok} eventos del Calendar."
    if sin_link:
        texto += ("\n\n📁 No encontré la planilla en Drive de:\n• " + '\n• '.join(sin_link) +
                  "\nSe suma sola la próxima vez que la reenvíe.")
    if fallados:
        texto += "\n\n⚠️ No pude con:\n• " + '\n• '.join(fallados)
    await update.message.reply_text(texto)


async def cmd_testdrive(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Prueba de verdad el acceso a la carpeta de Drive."""
    import drive_service as ds
    await update.message.reply_text("🔎 Probando el acceso a Drive...")
    try:
        lineas = await asyncio.get_event_loop().run_in_executor(None, ds.check)
    except Exception as e:
        lineas = [f"❌ Error inesperado: {e}"]
    await update.message.reply_text('\n'.join(lineas), parse_mode='Markdown')


async def cmd_testdespachos(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Prueba el acceso a la planilla DESPACHOS."""
    await update.message.reply_text("🔎 Probando la planilla DESPACHOS...")
    try:
        lineas = await asyncio.get_event_loop().run_in_executor(None, sheets_service.check)
    except Exception as e:
        lineas = [f"❌ Error inesperado: {e}"]
    await update.message.reply_text('\n'.join(lineas), parse_mode='Markdown')


async def cmd_arreglarfechas(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Deja todas las filas de fecha de DESPACHOS con el mismo formato."""
    await update.message.reply_text("🎨 Repasando las filas de fecha en DESPACHOS...")
    res = await asyncio.get_event_loop().run_in_executor(None, sheets_service.reformatear_dias)
    if not res.get('ok'):
        await update.message.reply_text(f"No pude: {res.get('error')}")
        return
    await update.message.reply_text(
        f"✅ Listo. Copié el formato de la fila {res['modelo']} (el día más viejo) "
        f"a las otras {res['arregladas']} filas de fecha.\n"
        "Las filas con título especial (EVENTO, KAWEN DAY) las dejé como estaban.")


async def cmd_cuenta(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Muestra la dirección de la cuenta del bot, para compartirle planillas."""
    import drive_service as ds
    mail = ds.cuenta_del_bot()
    if not mail:
        await update.message.reply_text("No encontré la cuenta del bot. ¿Está cargada GOOGLE_CREDENTIALS_JSON?")
        return
    await update.message.reply_text(
        f"La cuenta del bot es:\n`{mail}`\n\n"
        "Para que pueda escribir en una planilla o carpeta de Drive, compartísela "
        "con esa dirección y permiso de *Editor*.",
        parse_mode='Markdown')


async def handle_update_request(update: Update, upd: dict):
    """Maneja pedidos de modificación de excursiones existentes."""
    action      = upd['action']
    target_date = upd['date']
    identifier  = upd.get('identifier')
    id_type     = upd.get('identifier_type')
    new_value   = upd.get('new_value')
    if action in ('set_restrictions', 'update_restrictions') and new_value != 'Ninguna' \
            and update.message and update.message.text:
        ayuda = await _con_ayuda_en_restricciones(update.message.text, {})
        if ayuda.get('_restricciones_ia'):
            new_value = ayuda['dietary_restrictions']

    # Buscar excursiones
    logger.info(f"[UPDATE] action={action} date={target_date} identifier={identifier} id_type={id_type}")
    matches = db.find_excursions(target_date, identifier, id_type)

    # Si no encontró con identificador, intentar sin él (por si el nombre no matchea exacto)
    if not matches and identifier:
        matches = db.find_excursions(target_date)

    logger.info(f"[UPDATE] matches encontrados: {len(matches)}")

    if not matches:
        hint = f" ({identifier})" if identifier else ""
        await update.message.reply_text(
            f"No encontré excursiones para el {target_date.strftime('%d/%m/%Y')}{hint}.\n"
            f"Usá /proximas para ver las salidas registradas."
        )
        return

    if len(matches) > 1:
        lines = [f"• {ex['activity']} — Guía: {ex['guide'] or '?'}" for ex in matches]
        await update.message.reply_text(
            f"Hay {len(matches)} salidas ese día. ¿Cuál querés modificar?\n" +
            '\n'.join(lines) +
            "\n\nEspecificá el nombre del guía."
        )
        return

    exc = matches[0]
    exc_id = exc['id']
    fecha_str = target_date.strftime('%d/%m/%Y')

    # ── Helper: regenera planilla con datos actualizados ─────────────────────
    # (también rearma el evento del Calendar, con la descripción y el link nuevos)
    async def _regenerate_planilla():
        resultado = await _sincronizar_despacho(exc_id)
        extra = ""
        if resultado and not resultado.get('ok'):
            extra = f"\n⚠️ En DESPACHOS no pude actualizarla: {resultado.get('error')}"
        await _send_planilla(update, exc_id, "📋 Planilla actualizada" + extra)

    if action == 'edit_item':
        nv = new_value or {}
        if not nv.get('item'):
            await update.message.reply_text(
                "No entendí qué ítem cambiar. Ej: _\"poné 4 vinos en el tronador de Rodri\"_",
                parse_mode='Markdown')
            return
        edit = {'op': nv.get('op', 'set'), 'item': nv['item'], 'qty': nv.get('qty')}
        # Simulación: aplica el cambio sobre la planilla actual para ver qué pasa
        from openpyxl import load_workbook as _lw
        with tempfile.TemporaryDirectory() as tmpdir:
            path, _ = planillas.build_file(db.get_excursion(exc_id), tmpdir)
            report = planillas.apply_item_edits(_lw(path).worksheets[0], [edit])
        msg = report[0] if report else 'Cambio guardado'
        if msg.startswith('No encontré'):
            await update.message.reply_text(f"⚠️ {msg} de {exc['activity']} ({fecha_str}). No cambié nada.")
            return
        db.add_item_edit(exc_id, edit)
        await update.message.reply_text(
            f"✅ {msg}\n{exc['activity']} — {fecha_str} (Guía: {exc['guide'] or '—'})")
        await _regenerate_planilla()
        return

    if action in ('add_extra', 'remove_extra'):
        current = generator.parse_extras(exc.get('extras'))
        asked = generator.parse_extras(new_value)
        if action == 'add_extra':
            nuevos = current + [e for e in asked if e not in current]
            verbo = 'Agregué'
        else:
            if not any(e in current for e in asked):
                # No tenía ese extra: quizás es un ítem suelto (ej. el café del Valle)
                item = msg_parser.parse_item_edit(update.message.text or '')
                if item and item['op'] == 'remove':
                    await handle_update_request(update, {**upd, 'action': 'edit_item',
                                                         'new_value': {k: v for k, v in item.items() if k != 'rest'}})
                    return
                await update.message.reply_text("Esa salida no tenía ese extra. No cambié nada.")
                return
            nuevos = [e for e in current if e not in asked]
            verbo = 'Saqué'
        db.update_excursion(exc_id, 'extras', ','.join(nuevos) or None)
        nombres = ' y '.join(generator.EXTRAS_LABEL[e] for e in asked)
        await update.message.reply_text(
            f"✅ {verbo} {nombres}\n{exc['activity']} — {fecha_str} (Guía: {exc['guide'] or '—'})")
        await _regenerate_planilla()
        return

    if action == 'set_restrictions':
        db.update_excursion(exc_id, 'dietary_restrictions', new_value)
        await update.message.reply_text(
            f"✅ Restricciones: *{new_value}*\n{exc['activity']} — {fecha_str} (Guía: {exc['guide'] or '—'})",
            parse_mode='Markdown')
        await _regenerate_planilla()
        return

    if action == 'reset_planilla':
        planillas.drop_custom(exc_id)
        db.clear_item_edits(exc_id)
        await _send_planilla(update, exc_id, "🔄 Volví a la planilla automática")
        return

    if action == 'cancel':
        db.cancel_excursion(exc_id)
        desp = await _sincronizar_despacho(exc_id, cancelada=True)
        desp_msg = ''
        if desp:
            desp_msg = ("\n📄 Marcada como CANCELADO en DESPACHOS." if desp.get('ok')
                        else "\n⚠️ No pude marcarla en DESPACHOS, revisala a mano.")
        cal_msg = ''
        if exc.get('calendar_event_id'):
            ok = calendar_service.delete_excursion(exc['calendar_event_id'])
            cal_msg = "\n📆 Evento borrado del Calendar." if ok else "\n⚠️ No pude borrar el evento del Calendar, borralo a mano."
        await update.message.reply_text(
            f"✅ Salida cancelada: {exc['activity']} — {fecha_str} "
            f"(Guía: {exc['guide'] or '—'}){cal_msg}{desp_msg}"
        )

    elif action == 'update_hora':
        if not new_value:
            await update.message.reply_text("No entendí la nueva hora. Ejemplo: _\"a las 10hs\"_", parse_mode='Markdown')
            return
        db.update_excursion(exc_id, 'hora', new_value)
        await update.message.reply_text(
            f"✅ Hora actualizada a *{new_value}*\n"
            f"{exc['activity']} — {fecha_str} (Guía: {exc['guide'] or '—'})",
            parse_mode='Markdown'
        )
        await _regenerate_planilla()

    elif action == 'update_guide':
        if not new_value:
            await update.message.reply_text("No entendí el nuevo guía. Ejemplo: _\"cambia el guía de la salida del 25/6 guía Julián a Rodri\"_", parse_mode='Markdown')
            return
        if ' - ' in (exc.get('guide') or '') and ' - ' not in new_value:
            # cambia el guía, el ayudante sigue siendo el mismo
            new_value = msg_parser.con_ayudante(new_value, exc['guide'].split(' - ', 1)[1])
        db.update_excursion(exc_id, 'guide', new_value)
        await update.message.reply_text(
            f"✅ Guía actualizado a *{new_value}*\n"
            f"{exc['activity']} — {fecha_str}",
            parse_mode='Markdown'
        )
        await _regenerate_planilla()

    elif action == 'update_date':
        if not new_value:
            await update.message.reply_text("No entendí la nueva fecha. Ejemplo: _\"cambia el día de la salida del 25/6 guía Julián al 27/6\"_", parse_mode='Markdown')
            return
        db.update_excursion(exc_id, 'date', new_value)
        await update.message.reply_text(
            f"✅ Fecha actualizada al *{new_value.strftime('%d/%m/%Y')}*\n"
            f"{exc['activity']} — Guía: {exc['guide'] or '—'}",
            parse_mode='Markdown'
        )
        await _regenerate_planilla()

    elif action == 'update_site':
        if not new_value:
            await update.message.reply_text("No entendí el nuevo lugar. Mencioná el sitio (ej: mascardi, llao, tres reyes).")
            return
        db.update_excursion(exc_id, 'site', new_value)
        await update.message.reply_text(
            f"✅ Lugar actualizado a *{new_value}*\n"
            f"{exc['activity']} — {fecha_str} (Guía: {exc['guide'] or '—'})",
            parse_mode='Markdown'
        )
        await _regenerate_planilla()

    elif action == 'update_pax':
        if not new_value:
            await update.message.reply_text("No entendí la nueva cantidad. Ejemplo: _\"son 6 pax ahora\"_", parse_mode='Markdown')
            return
        db.update_excursion(exc_id, 'pax', new_value)
        await update.message.reply_text(
            f"✅ Pax actualizado a *{new_value}*\n"
            f"{exc['activity']} — {fecha_str} (Guía: {exc['guide'] or '—'})",
            parse_mode='Markdown'
        )
        await _regenerate_planilla()

    elif action == 'update_observaciones':
        if not new_value:
            await update.message.reply_text(
                "No entendí la observación. Ejemplo: "
                "_\"la observación del kayak de Lark es: llegan tarde\"_", parse_mode='Markdown')
            return
        db.update_excursion(exc_id, 'observaciones', new_value)
        await update.message.reply_text(
            f"✅ Observaciones: *{new_value}*\n"
            f"{exc['activity']} — {fecha_str} (Guía: {exc['guide'] or '—'})",
            parse_mode='Markdown')
        await _regenerate_planilla()
        return

    elif action == 'update_ayudante':
        if not new_value:
            await update.message.reply_text("No entendí el ayudante. No cambié nada.")
            return
        if not exc.get('guide'):
            await update.message.reply_text("Esa salida no tiene guía todavía. Cargá primero el guía y después el ayudante.")
            return
        nuevo = msg_parser.con_ayudante(exc['guide'], new_value)
        db.update_excursion(exc_id, 'guide', nuevo)
        await update.message.reply_text(f"✅ Guía y ayudante: {nuevo}\n{exc['activity']} — {fecha_str}")
        await _regenerate_planilla()

    elif action in CAMPO_DE_ACCION:
        campo = CAMPO_DE_ACCION[action]
        if new_value in (None, ''):
            await update.message.reply_text(f"No entendí el dato nuevo ({ETIQUETAS[campo]}). No cambié nada.")
            return
        db.update_excursion(exc_id, campo, new_value)
        await update.message.reply_text(
            f"✅ {ETIQUETAS[campo]}: {new_value}\n"
            f"{exc['activity']} — {fecha_str} (Guía: {exc['guide'] or '—'})")
        await _regenerate_planilla()

    elif action == 'update_hotel':
        if not new_value:
            await update.message.reply_text("No entendí el hotel. Ejemplo: _\"agrega el hotel Llao Llao\"_", parse_mode='Markdown')
            return
        db.update_excursion(exc_id, 'hotel', new_value)
        await update.message.reply_text(
            f"✅ Hotel actualizado a *{new_value}*\n"
            f"{exc['activity']} — {fecha_str} (Guía: {exc['guide'] or '—'})",
            parse_mode='Markdown'
        )
        await _regenerate_planilla()

    elif action == 'update_restrictions':
        if not new_value:
            await update.message.reply_text("No entendí las restricciones. Ejemplo: _\"agrega 1 celíaco\"_", parse_mode='Markdown')
            return
        combined = db.append_restrictions(exc_id, new_value)
        await update.message.reply_text(
            f"✅ Restricciones actualizadas: *{combined}*\n"
            f"{exc['activity']} — {fecha_str} (Guía: {exc['guide'] or '—'})",
            parse_mode='Markdown'
        )
        await _regenerate_planilla()

    elif action == 'resend_planilla':
        row = db.get_excursion(exc_id)
        await _send_planilla(
            update, exc_id,
            f"📋 {row['activity']} — {fecha_str}\n"
            f"Guía: {row['guide'] or '—'} | Pax: {row['pax']} | Hora: {row['hora'] or '09:00 hs'}"
        )


async def _sincronizar_despacho(exc_id: int, cancelada: bool = False):
    """Refleja en la planilla DESPACHOS lo que cambió en una salida."""
    if not sheets_service.disponible():
        return None
    try:
        fila = db.get_excursion(exc_id)
        if not fila:
            return None
        return sheets_service.actualizar_despacho(fila, cancelada=cancelada)
    except Exception as e:
        logger.error(f"[Despachos] Error sincronizando: {e}")
        return {'ok': False, 'error': str(e)[:120]}


def _refrescar_calendario(exc_id: int) -> bool:
    """
    Rearma el evento de una salida con lo que está guardado: título con el grupo,
    hora, descripción completa y link a la planilla. Se llama cada vez que cambia algo.
    """
    row = db.get_excursion(exc_id)
    if not row or row.get('cancelled') or not row.get('calendar_event_id'):
        return False
    try:
        params = {**row, 'date': (date.fromisoformat(row['date'])
                                  if isinstance(row['date'], str) else row['date'])}
        ok = calendar_service.update_excursion(row['calendar_event_id'], params)
        if not ok:
            logger.warning(f"[Calendar] No se pudo actualizar el evento de la salida {exc_id}")
        return ok
    except Exception as e:
        logger.error(f"[Calendar] Error actualizando evento: {e}")
        return False


async def _send_planilla(update: Update, exc_id: int, caption: str):
    """Manda la planilla de una salida (la editada a mano si existe)."""
    try:
        row = db.get_excursion(exc_id)
        if not row:
            await update.message.reply_text("No encontré los datos de esa excursión.")
            return
        if generator.sin_planilla(row.get('activity') or ''):
            _refrescar_calendario(exc_id)
            await update.message.reply_text(
                f"ℹ️ *{row['activity']}* no lleva planilla. "
                "El cambio quedó guardado en DESPACHOS y en el Calendar.",
                parse_mode='Markdown')
            return
        with tempfile.TemporaryDirectory() as tmpdir:
            filepath, editada = planillas.build_file(row, tmpdir)
            if editada:
                caption += "\n✏️ Versión editada a mano (actualicé solo la cabecera)"
            try:
                link = drive_service.upload_file(filepath, os.path.basename(filepath))
            except Exception as e:
                logger.error(f"[Drive] No pude subir la planilla actualizada: {e}")
                link = None
            # Si cambió el nombre (otra fecha o pax), es otro archivo: el evento apunta al nuevo
            if link and link != row.get('planilla_link'):
                db.update_excursion(exc_id, 'planilla_link', link)
            _refrescar_calendario(exc_id)
            with open(filepath, 'rb') as f:
                await update.message.reply_document(
                    document=f, filename=os.path.basename(filepath), caption=caption)
    except Exception as e:
        logger.error(f"[Planilla] Error enviando: {e}")
        _refrescar_calendario(exc_id)    # el Calendar igual se entera del cambio
        await update.message.reply_text("No pude armar la planilla. Intentá de nuevo.")


# Datos de la cabecera que el bot adopta cuando se edita la planilla a mano.
# No incluye actividad, sitio ni fecha: esos identifican la salida.
CAMPOS_DE_CABECERA = ('client', 'agency', 'hotel', 'guide', 'driver', 'hora', 'pax',
                      'dietary_restrictions')


def _adoptar_cabecera(exc: dict, header: dict) -> list:
    """
    Toma de una planilla editada a mano los datos que cambiaron y los guarda.
    Un campo vacío se interpreta como "no lo completó", así que no borra nada.
    Devuelve la lista de cambios, ya en castellano.
    """
    cambios = []
    for campo in CAMPOS_DE_CABECERA:
        nuevo = header.get(campo)
        if nuevo is None or not str(nuevo).strip():
            continue
        nuevo = str(nuevo).strip()
        if campo == 'dietary_restrictions' and nuevo.lower() in ('ninguna', 'ninguno', '-'):
            continue
        if campo == 'pax':
            try:
                nuevo = int(float(nuevo))
            except ValueError:
                continue
            if exc.get('pax') == nuevo:
                continue
        elif str(exc.get(campo) or '').strip().lower() == nuevo.lower():
            continue
        if db.update_excursion(exc['id'], campo, nuevo):
            cambios.append(f"{ETIQUETAS.get(campo, campo)}: {nuevo}")
    return cambios


async def handle_document(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Recibe una planilla editada a mano (.xlsx) y la asocia a su salida."""
    doc = update.message.document
    if not doc or not (doc.file_name or '').lower().endswith('.xlsx'):
        return
    with tempfile.TemporaryDirectory() as tmpdir:
        path = os.path.join(tmpdir, 'subida.xlsx')
        tg_file = await doc.get_file()
        await tg_file.download_to_drive(path)
        try:
            header = planillas.read_header(path)
        except Exception as e:
            logger.error(f"[Planilla] No pude leer el Excel: {e}")
            await update.message.reply_text("No pude leer ese Excel. ¿Es una planilla generada por el bot?")
            return
        exc, cands = planillas.match_excursion(header)
        if not exc:
            if not header.get('date'):
                msg = "No encontré la fecha en la planilla (celda B4). No la borres al editar."
            elif not cands:
                msg = f"No hay salidas registradas el {header['date'].strftime('%d/%m/%Y')}."
            else:
                msg = ("Hay varias salidas ese día y no pude saber cuál es. "
                       "Revisá que el guía (celda B10) coincida con el registrado.")
            await update.message.reply_text(msg)
            return
        planillas.save_custom(exc['id'], path)
        cambios = _adoptar_cabecera(exc, header)

    detalle = ""
    if cambios:
        _refrescar_calendario(exc['id'])
        detalle = "\n\n📝 Me quedé con lo que cambiaste en la cabecera:\n• " + "\n• ".join(cambios)
        despacho = await _sincronizar_despacho(exc['id'])
        if despacho and despacho.get('ok'):
            detalle += f"\n📊 Lo pasé a DESPACHOS (fila {despacho['fila']})."
        elif despacho and not despacho.get('ok'):
            detalle += f"\n⚠️ En DESPACHOS no pude actualizarla: {despacho.get('error')}"

    await update.message.reply_text(
        f"✅ Guardé tu planilla editada para *{exc['activity']}* del "
        f"{date.fromisoformat(exc['date']).strftime('%d/%m/%Y')} (guía {exc['guide'] or '—'}).\n"
        f"Desde ahora reenvío esta versión, y si cambia la hora, pax o guía, actualizo solo la cabecera.\n"
        f"Para volver a la planilla automática: _\"volvé a la planilla original de Lark el 20/6\"_"
        f"{detalle}",
        parse_mode='Markdown'
    )


def _linea_lote(i: int, p: dict) -> str:
    fecha = p['date'].strftime('%d/%m') if p.get('date') else '?'
    partes = [f"{i}. *{p.get('activity') or '(actividad?)'}*"]
    if p.get('site'):
        partes.append(p['site'])
    partes.append(f"{p.get('pax') or '?'} pax")
    partes.append(fecha)
    if p.get('guide'):
        partes.append(f"guía {p['guide']}")
    linea = ' · '.join(partes)
    extra = []
    for campo, etiqueta in (('hora', ''), ('client', 'nombre'), ('agency', 'agencia'),
                            ('hotel', 'hotel'), ('driver', 'conductor'), ('wetsuit', 'talles'),
                            ('dietary_restrictions', '')):
        if p.get(campo):
            extra.append(_sin_marcas(f"{etiqueta} {p[campo]}".strip()))
    if p.get('extras'):
        extra.append(', '.join(generator.EXTRAS_LABEL[e] for e in generator.parse_extras(p['extras'])))
    if extra:
        linea += "\n     _" + ' · '.join(extra) + "_"
    if p.get('personal') is not None:
        linea += f"\n     👥 {p['personal']} perso"
        if p.get('_pick'):
            linea += f" · pick up {p['_pick']}"
    if p.get('observaciones'):
        linea += f"\n     📝 {_sin_marcas(p['observaciones'])}"
    for aviso in p.get('_avisos') or []:
        linea += f"\n     ⚠️ {_sin_marcas(aviso)}"
    faltan = msg_parser.format_missing(p)
    if faltan:
        linea += "\n     ⚠️ falta: " + ', '.join(faltan)
    return linea


# ── Filas pegadas del Excel ───────────────────────────────────────────────────
# Telegram corta los mensajes largos en varios: se juntan los que llegan seguidos.
EXCEL_BUFFER = {}
ESPERA_EXCEL = 3.0


def _junta_excel(key, text: str) -> bool:
    """¿Este mensaje es parte de una tanda de filas del Excel?"""
    return key in EXCEL_BUFFER or excel_filas.parece_excel(text) or len(text) > 3500


async def _recibir_excel(update: Update, key, text: str):
    tanda = EXCEL_BUFFER.setdefault(key, {'partes': {}, 'tarea': None})
    tanda['partes'][update.message.message_id] = text
    if tanda['tarea']:
        tanda['tarea'].cancel()

    async def _esperar():
        await asyncio.sleep(ESPERA_EXCEL)
        EXCEL_BUFFER.pop(key, None)
        try:
            await _procesar_excel(update, key, [tanda['partes'][k] for k in sorted(tanda['partes'])])
        except Exception as e:
            logger.exception(f"[Excel] No pude leer las filas: {e}")
            await update.message.reply_text("⚠️ No pude leer esas filas. No cargué nada.")
    tanda['tarea'] = asyncio.create_task(_esperar())


def _unir_partes(partes: list) -> str:
    """Una parte de casi 4096 letras fue cortada por Telegram a mitad de fila; si no, son mensajes aparte."""
    texto = partes[0]
    for antes, sigue in zip(partes, partes[1:]):
        texto += (' ' if len(antes) > 3900 else '\n') + sigue
    return texto


async def _procesar_excel(update: Update, key, partes: list):
    filas = excel_filas.leer(_unir_partes(partes), db.known_guides())
    if not filas:
        await update.message.reply_text("No encontré filas del Excel en ese mensaje. No cargué nada.")
        return
    salteadas = [f for f in filas if f.get('_saltear')]
    lista = [f for f in filas if not f.get('_saltear') and not f.get('_blp')]
    solo_perso = [f['_blp'] for f in filas if f.get('_blp')]
    db.incr_counter('reglas')
    if salteadas:
        await update.message.reply_text("Estas no llevan despacho, las salteo:\n" + '\n'.join(
            f"• {f['activity']} — {f.get('client') or '?'} ({f['date'].strftime('%d/%m')})" for f in salteadas))
    for b in solo_perso:
        await update.message.reply_text(
            "🥪 Esta lleva solo box lunch de personal, sin planilla. Si está bien, copiá y mandame:\n\n"
            f"despacho {b['cantidad']} box lunch de personal el {b['fecha'].strftime('%d/%m/%Y')} "
            f"entrega {b['hora_entrega'] or '?'} \"{b['nombre']}\"" + (f" guía {b['guide']}" if b['guide'] else ''))
    if lista:
        await _mostrar_lote(update, key, lista)


def _sin_marcas(texto) -> str:
    """Saca los signos que Telegram toma como formato y harían fallar el mensaje."""
    return re.sub(r'[*_`\[\]]', ' ', str(texto))


async def _responder_largo(update: Update, texto: str):
    """Telegram admite 4096 letras por mensaje: si es más largo, se parte entre salidas."""
    actual = ''
    for bloque in re.split(r'\n(?=\d+\. |\n)', texto):
        if actual and len(actual) + len(bloque) > 3600:
            await update.message.reply_text(actual, parse_mode='Markdown')
            actual = ''
        actual += ('\n' if actual else '') + bloque
    if actual.strip():
        await update.message.reply_text(actual, parse_mode='Markdown')


async def _mostrar_lote(update: Update, key, lista: list):
    PENDING_BATCH[key] = lista
    PENDING_PLANILLAS.pop(key, None)
    cuerpo = '\n'.join(_linea_lote(i + 1, p) for i, p in enumerate(lista))
    incompletas = [i + 1 for i, p in enumerate(lista) if msg_parser.format_missing(p)]
    if incompletas:
        pie = ("\n\nFaltan datos en: " + ', '.join(f"la {n}" for n in incompletas) +
               ".\nCompletalas así: _\"en la 2 son 5 pax\"_")
    else:
        pregunta = f"¿Genero las {len(lista)} planillas?" if len(lista) > 1 else "¿Genero la planilla?"
        pie = (f"\n\n{pregunta} _(sí / no)_\n"
               f"Para corregir algo: _\"en la {min(2, len(lista))} el guía es Fede\"_")
    titulo = f"Entendí {len(lista)} salidas:" if len(lista) > 1 else "Entendí 1 salida:"
    await _responder_largo(update, f"{titulo}\n\n{cuerpo}{pie}")


async def _generar_lote(update: Update, lista: list):
    await update.message.reply_text(f"⏳ Generando {len(lista)} planillas...")
    for i, p in enumerate(lista, 1):
        try:
            await _generate_and_send(update, {k: v for k, v in p.items() if not k.startswith('_')},
                                     avisar=False)
        except Exception as e:
            logger.error(f"[Lote] Error en la salida {i}: {e}")
            await update.message.reply_text(f"⚠️ No pude generar la salida {i} ({p.get('activity')}).")
    await update.message.reply_text("✅ Listo, esas son todas.")


async def _cargar_sin_planilla(update: Update, parsed: dict):
    """
    Productos que solo se anotan (Bariloche Discover): van al Calendar y a la
    planilla DESPACHOS, pero no generan Excel porque no hay nada que cargar.
    """
    cal_event_id = cal_link = None
    try:
        cal_event_id, cal_link = calendar_service.add_excursion(parsed)
    except Exception as e:
        logger.error(f"[Calendar] Error: {e}")

    exc_id = db.save_excursion({**parsed, 'planilla_path': None,
                                'calendar_event_id': cal_event_id})
    LAST_EXCURSION[(update.effective_chat.id,
                    update.effective_user.id if update.effective_user else 0)] = exc_id

    despacho = sheets_service.agregar_despacho({**parsed, 'id': exc_id})
    if despacho.get('ok'):
        db.update_excursion(exc_id, 'despacho_fila', despacho['fila'])

    fecha_str = parsed['date'].strftime('%d/%m/%Y') if parsed.get('date') else '—'
    texto = (
        f"✅ *{parsed['activity']}* — {generator.detalle_sin_planilla(parsed.get('activity') or '')}\n"
        f"📅 {fecha_str}  |  👥 {parsed.get('pax') or '?'} pax\n"
        f"👤 Guía: {parsed.get('guide') or '(pendiente)'}"
    )
    if parsed.get('client'):
        texto += f"\n🪪 Reserva: {parsed['client']}"
    if parsed.get('hotel'):
        texto += f"\n🏨 Hotel: {parsed['hotel']}"
    if cal_link:
        texto += f"\n📆 [Ver en Calendar]({cal_link})"
    if sheets_service.disponible():
        texto += ("\n📄 Anotado en DESPACHOS" + (" (día nuevo)" if despacho.get('dia_nuevo') else '')
                  if despacho.get('ok') else
                  f"\n⚠️ No pude anotarlo en DESPACHOS: {despacho.get('error')}")
    texto += "\n\n_Este producto no lleva planilla._"
    await update.message.reply_text(texto, parse_mode='Markdown')


async def _generate_and_send(update: Update, parsed: dict, avisar: bool = True):
    """Genera la planilla y la envía. Usado tanto en creación como en confirmación."""
    if parsed.get('ayudante') and not parsed.get('guide'):
        # Sin guía todavía: el ayudante queda anotado para que no se pierda
        parsed = {**parsed, 'observaciones': ' · '.join(
            x for x in (parsed.get('observaciones'), f"ayudante {parsed['ayudante']}") if x)}
    if generator.sin_planilla(parsed.get('activity') or ''):
        await _cargar_sin_planilla(update, parsed)
        return

    if avisar:
        await update.message.reply_text("⏳ Generando planilla...")

    with tempfile.TemporaryDirectory() as tmpdir:
        filepath = generator.generate(parsed, output_dir=tmpdir)

        # Primero Drive, así el evento del Calendar ya sale con el link a la planilla
        try:
            drive_link = drive_service.upload_file(filepath, os.path.basename(filepath))
        except Exception as e:
            logger.error(f"[Drive] Error: {e}")
            drive_link = None

        cal_event_id = None
        cal_link = None
        try:
            cal_event_id, cal_link = calendar_service.add_excursion(
                {**parsed, 'planilla_link': drive_link})
        except Exception as e:
            logger.error(f"[Calendar] Error: {e}")

        exc_id = db.save_excursion({**parsed, 'planilla_path': filepath,
                                    'calendar_event_id': cal_event_id,
                                    'planilla_link': drive_link})
        LAST_EXCURSION[(update.effective_chat.id,
                        update.effective_user.id if update.effective_user else 0)] = exc_id

        despacho = sheets_service.agregar_despacho({**parsed, 'id': exc_id})
        if despacho.get('ok'):
            db.update_excursion(exc_id, 'despacho_fila', despacho['fila'])

        fecha_str = parsed['date'].strftime('%d/%m/%Y') if parsed.get('date') else '—'
        caption = (
            f"✅ *{parsed['activity']}*\n"
            f"📍 {parsed.get('site') or '(completar sitio)'}\n"
            f"📅 {fecha_str}  |  👥 {parsed['pax']} pax\n"
            f"👤 Guía: {parsed.get('guide') or '(pendiente)'}"
        )
        if parsed.get('client'):
            caption += f"\n🪪 Reserva: {parsed['client']}"
        if parsed.get('hotel'):
            caption += f"\n🏨 Hotel: {parsed['hotel']}"
        if parsed.get('dietary_restrictions'):
            caption += f"\n⚠️ Restricciones: {parsed['dietary_restrictions']}"
        if cal_link:
            caption += f"\n📆 [Ver en Calendar]({cal_link})"
        if sheets_service.disponible():
            caption += ("\n📄 Anotada en DESPACHOS" + (" (día nuevo)" if despacho.get('dia_nuevo') else '')
                        if despacho.get('ok') else "\n⚠️ No pude anotarla en DESPACHOS")
        if drive_link:
            caption += f"\n📁 [Ver en Drive]({drive_link})"

        with open(filepath, 'rb') as f:
            await update.message.reply_document(
                document=f,
                filename=os.path.basename(filepath),
                caption=caption,
                parse_mode='Markdown'
            )


async def handle_date_query(update: Update, query_date: date):
    """Muestra las excursiones de una fecha consultada en lenguaje natural."""
    excursions = db.get_excursions_for_date(query_date)
    # Filtrar canceladas
    excursions = [e for e in excursions if not e.get('cancelled')]
    notas = db.get_notas_for_date(query_date)

    day_names = ['lunes','martes','miércoles','jueves','viernes','sábado','domingo']
    day_name = day_names[query_date.weekday()]
    fecha_str = f"{day_name} {query_date.strftime('%d/%m/%Y')}"

    if not excursions and not notas:
        await update.message.reply_text(f"No hay salidas registradas para el {fecha_str}.")
        return
    if not excursions:
        await update.message.reply_text(
            f"📅 *{fecha_str}:* no hay salidas, pero está anotado:\n" +
            '\n'.join(f"• 📝 {n['texto']} _(nota {n['id']})_" for n in notas),
            parse_mode='Markdown')
        return

    lines = [f"📅 *Salidas del {fecha_str}:*\n"]
    for ex in excursions:
        hora = ex.get('hora') or '09:00 hs'
        guide = ex.get('guide') or '(sin guía)'
        hotel = f" — Hotel: {ex['hotel']}" if ex.get('hotel') else ''
        pax = ex.get('pax') or '?'
        restr = f"\n   ⚠️ {ex['dietary_restrictions']}" if ex.get('dietary_restrictions') else ''
        lines.append(
            f"• *{ex['activity']}* {ex.get('site') or ''}\n"
            f"   🕐 {hora} | 👥 {pax} pax | 👤 {guide}{hotel}{restr}"
        )

    for n in notas:
        lines.append(f"• 📝 {n['texto']} _(nota {n['id']})_")

    await update.message.reply_text('\n'.join(lines), parse_mode='Markdown')


def _resumen_borrador(parsed: dict) -> str:
    fecha_str = parsed['date'].strftime('%d/%m/%Y') if parsed.get('date') else '—'
    # Los productos sin planilla no tienen sitio: se entregan, no se sale a ningún lado
    if generator.sin_planilla(parsed.get('activity') or ''):
        encabezado = (f"• *{parsed['activity']}* — "
                      f"{generator.detalle_sin_planilla(parsed['activity'])}")
    else:
        encabezado = (f"• *{parsed.get('activity') or '(actividad?)'}* — "
                      f"{parsed.get('site') or '(sitio no especificado)'}")
    resumen = (
        f"Entendí esto:\n"
        f"{encabezado}\n"
        f"• Fecha: {fecha_str}  |  Pax: {parsed.get('pax') or '?'}\n"
        f"• Guía: {parsed.get('guide') or '(no especificado)'}"
        + (f"\n• Ayudante: {parsed['ayudante']}" if parsed.get('ayudante') and not parsed.get('guide') else '')
    )
    if parsed.get('client'):
        resumen += f"\n• Nombre: {parsed['client']}"
    if parsed.get('agency'):
        resumen += f"\n• Agencia: {parsed['agency']}"
    if parsed.get('hotel'):
        resumen += f"\n• Hotel: {parsed['hotel']}"
    if parsed.get('personal'):
        resumen += f"\n• Personal: {parsed['personal']}"
    if parsed.get('driver'):
        resumen += f"\n• Conductor: {parsed['driver']}"
    if parsed.get('wetsuit'):
        resumen += f"\n• Talles neoprene: {parsed['wetsuit']}"
    if parsed.get('hora'):
        resumen += f"\n• Hora de retiro: {parsed['hora']}"
    if parsed.get('hora_entrega'):
        resumen += f"\n• Entrega del despacho: {parsed['hora_entrega']}"
    if parsed.get('dietary_restrictions'):
        resumen += f"\n• Restricciones: {parsed['dietary_restrictions']}"
    if parsed.get('observaciones'):
        resumen += f"\n• Observaciones: {parsed['observaciones']}"
    extras = generator.parse_extras(parsed.get('extras'))
    if extras:
        resumen += "\n• Extras: " + ', '.join(generator.EXTRAS_LABEL[e] for e in extras)
    return resumen


async def _con_ayuda_en_restricciones(text: str, parsed: dict) -> dict:
    """
    Si las reglas no reconocieron alguna restricción del mensaje, le pide a la IA
    que la ordene (si está la API key). Si no, deja lo que leyeron las reglas.
    """
    if not ai_parser.available():
        return parsed
    _, dudosas = msg_parser.parse_restricciones_detalle(text, parsed.get('pax'))
    if not dudosas:
        return parsed
    valor, uso_ia = await asyncio.get_event_loop().run_in_executor(
        None, lambda: ai_parser.ayudar_restricciones(text, parsed.get('pax')))
    if uso_ia:
        db.incr_counter('ia')
        return {**parsed, 'dietary_restrictions': valor, '_restricciones_ia': True}
    return parsed


async def _handle_create(update: Update, key, parsed: dict):
    """Muestra el borrador: pide lo que falta o pide confirmación."""
    if parsed.get('activity') and not parsed.get('site'):
        parsed = {**parsed, 'site': generator.default_site(parsed['activity'])}
    missing = msg_parser.format_missing(parsed)
    PENDING_PLANILLAS[key] = {**parsed, '_complete': not missing}
    if missing:
        extra = ("\n\nRespondé solo con lo que falta (ej: _\"6 pax\"_) y lo completo."
                 if ai_parser.available() else
                 "\n\nMandame el pedido completo de nuevo con esos datos.")
        await update.message.reply_text(
            _resumen_borrador(parsed) + "\n\nFaltaría:\n• " + '\n• '.join(missing) + extra,
            parse_mode='Markdown'
        )
        return
    await update.message.reply_text(
        _resumen_borrador(parsed) + (
            "\n\n¿Lo anoto? _(sí / no, o decime qué corregir)_"
            if generator.sin_planilla(parsed.get('activity') or '')
            else "\n\n¿Genero la planilla? _(sí / no, o decime qué corregir)_"),
        parse_mode='Markdown'
    )


def _resolve_without_date(upd: dict) -> dict:
    """Si una modificación no dice la fecha pero sí el guía/reserva, busca en las próximas salidas."""
    if upd.get('date') or not upd.get('identifier'):
        return upd
    ident = upd['identifier'].lower()
    hits = [e for e in db.get_upcoming(days=90)
            if ident in (e.get('guide') or '').lower() or ident in (e.get('client') or '').lower()]
    if len(hits) == 1:
        upd = {**upd, 'date': date.fromisoformat(hits[0]['date'])}
    return upd


def _fill_known_guide(parsed: dict, text: str) -> dict:
    """Si no se detectó guía pero el texto nombra a uno ya conocido ("con rodri"), lo completa."""
    if parsed.get('guide') or parsed.get('ayudante'):
        return parsed
    for g in db.known_guides():
        g = g.split(' - ')[0]             # sin el ayudante de aquella salida
        first = g.split()[0]
        if len(first) >= 3 and re.search(rf'\b{re.escape(first.lower())}\b', text.lower()):
            return {**parsed, 'guide': g}
    return parsed


GREETING = re.compile(r'^(hola|buenas|buen[oa]s?\s+(d[ií]as?|tardes?|noches?)|gracias|genial|joya|perfecto|ok gracias|ayuda|help)\b[\s!.,?¿¡a-záéíóúñ]*$', re.I)


ETIQUETAS = {
    'client': 'Nombre', 'agency': 'Agencia', 'hotel': 'Hotel', 'driver': 'Transporte',
    'guide': 'Guía', 'hora': 'Horario', 'wetsuit': 'Talles', 'pax': 'Pax',
    'personal': 'Personal', 'site': 'Sitio', 'dietary_restrictions': 'Restricciones',
    'observaciones': 'Observaciones',
}


# Modificaciones que solo cambian un dato de la salida
CAMPO_DE_ACCION = {
    'update_personal': 'personal', 'update_driver': 'driver', 'update_agency': 'agency',
    'update_client': 'client', 'update_wetsuit': 'wetsuit',
}


def _nombra_otra_salida(text: str) -> bool:
    """"cambiá el horario de Julián a las 10" habla de esa salida, no de la última cargada."""
    upd = msg_parser.parse_update(text)
    if not upd or upd['action'] not in ('update_hora', 'update_personal', 'update_driver'):
        return False
    if upd['action'] == 'update_driver' and not re.search(
            msg_parser.VERBOS_MODIFICACION, msg_parser._sin_tildes(text)):
        return False
    return bool(upd.get('date') or (upd['action'] == 'update_hora' and upd.get('identifier')))


async def _aplicar_campos(update: Update, exc_id: int, exc: dict, campos: dict):
    """Completa varios datos de una salida ya cargada y reenvía la planilla."""
    aplicados = []
    campos = dict(campos)
    ayudante = campos.pop('ayudante', None)
    if ayudante:
        guia = campos.get('guide') or exc.get('guide')
        if guia:
            campos['guide'] = msg_parser.con_ayudante(guia, ayudante)
        else:
            campos['observaciones'] = ' · '.join(
                x for x in (campos.get('observaciones') or exc.get('observaciones'),
                            f"ayudante {ayudante}") if x)
    for campo, valor in campos.items():
        db.update_excursion(exc_id, campo, valor)
        aplicados.append(f"{ETIQUETAS.get(campo, campo)}: {valor}")
    fecha = date.fromisoformat(exc['date']).strftime('%d/%m') if isinstance(exc['date'], str) else exc['date'].strftime('%d/%m')

    despacho = await _sincronizar_despacho(exc_id)
    aviso = ""
    if despacho and not despacho.get('ok'):
        aviso = f"\n⚠️ En DESPACHOS no pude actualizarla: {despacho.get('error')}"
    elif despacho and despacho.get('ok'):
        aviso = f"\n📊 También lo actualicé en DESPACHOS (fila {despacho['fila']})."

    await update.message.reply_text(
        "✅ Lo sumé a *{}* del {} (guía {}):\n• {}{}".format(
            exc.get('activity'), fecha, exc.get('guide') or '—', '\n• '.join(aplicados), aviso),
        parse_mode='Markdown')
    await _send_planilla(update, exc_id, "📋 Planilla actualizada")


async def _handle_nota(update: Update, nota: dict):
    """Anota algo suelto en el Calendar, en DESPACHOS o en los dos."""
    if not nota.get('texto'):
        await update.message.reply_text(
            "¿Qué anoto? Decime qué va, por ejemplo: "
            "_\"agregar al calendar entregar orden el 5/12\"_",
            parse_mode='Markdown')
        return

    fecha = nota['fecha']
    destino = nota['destino']
    va_cal = destino in ('calendar', 'ambos')
    va_desp = destino in ('despachos', 'ambos')
    lineas, event_id, fila = [], None, None

    if va_cal:
        try:
            event_id, link = await asyncio.get_event_loop().run_in_executor(
                None, lambda: calendar_service.add_nota(
                    fecha, nota['texto'], nota.get('pax'), nota.get('guide')))
        except Exception as e:
            logger.error(f"[Calendar] Error al anotar: {e}")
            event_id, link = None, None
        lineas.append(f"📆 [En el Calendar]({link})" if link else
                      "⚠️ No pude anotarlo en el Calendar")

    if va_desp:
        res = await asyncio.get_event_loop().run_in_executor(
            None, lambda: sheets_service.agregar_nota(
                fecha, nota['texto'], nota.get('pax'), nota.get('guide'),
                nota.get('hora_entrega')))
        if res.get('ok'):
            fila = res['fila']
            lineas.append(f"📄 En DESPACHOS, fila {fila}" +
                          (" (día nuevo)" if res.get('dia_nuevo') else ''))
        else:
            lineas.append(f"⚠️ En DESPACHOS no pude: {res.get('error')}")

    nota_id = db.save_nota({**nota, 'date': fecha,
                            'calendar_event_id': event_id, 'despacho_fila': fila})

    extra = ''
    if nota.get('pax'):
        extra += f" · {nota['pax']} pax"
    if nota.get('guide'):
        extra += f" · guía {nota['guide']}"
    await update.message.reply_text(
        f"✅ Anotado para el *{fecha.strftime('%d/%m/%Y')}*:\n"
        f"📝 {nota['texto']}{extra}\n" + '\n'.join(lineas) +
        f"\n\n_Para sacarlo: \"borrá la nota {nota_id}\"._",
        parse_mode='Markdown', disable_web_page_preview=True)


async def _handle_bl_personal(update: Update, bl: dict):
    """
    Despacho de box lunch solo para el personal: a DESPACHOS y al Calendar,
    sin planilla. Se guarda como nota, así se borra igual: "borrá la nota 7".
    """
    if not bl.get('cantidad'):
        await update.message.reply_text(
            "¿Cuántos box lunch de personal? Mandámelo con el número, por ejemplo: "
            "_\"despacho 3 box lunch de personal el 20/12 entrega 7hs\"_",
            parse_mode='Markdown')
        return

    fecha = bl['fecha']
    actividad = sheets_service.bl_personal_actividad(bl.get('nombre'), bl.get('pax'))
    lineas, event_id, fila = [], None, None

    if bl['destino'] in ('calendar', 'ambos'):
        try:
            event_id, link = await asyncio.get_event_loop().run_in_executor(
                None, lambda: calendar_service.add_bl_personal(
                    fecha, bl['cantidad'], bl.get('nombre'), bl.get('guide'),
                    bl.get('hora_entrega'), bl.get('pax')))
        except Exception as e:
            logger.error(f"[Calendar] Error con el box lunch de personal: {e}")
            event_id, link = None, None
        lineas.append(f"📆 [En el Calendar]({link})" if link else
                      "⚠️ No pude anotarlo en el Calendar")

    if bl['destino'] in ('despachos', 'ambos'):
        res = await asyncio.get_event_loop().run_in_executor(
            None, lambda: sheets_service.agregar_bl_personal(
                fecha, bl['cantidad'], bl.get('nombre'), bl.get('guide'),
                bl.get('hora_entrega'), bl.get('pax')))
        if res.get('ok'):
            fila = res['fila']
            lineas.append(f"📄 En DESPACHOS, fila {fila}" +
                          (" (día nuevo)" if res.get('dia_nuevo') else ''))
        else:
            lineas.append(f"⚠️ En DESPACHOS no pude: {res.get('error')}")

    nota_id = db.save_nota({'date': fecha, 'texto': actividad, 'destino': bl['destino'],
                            'pax': bl['cantidad'], 'guide': bl.get('guide'),
                            'hora_entrega': bl.get('hora_entrega'),
                            'calendar_event_id': event_id, 'despacho_fila': fila})

    detalle = sheets_service.bl_despacho_texto(bl['cantidad'], bl.get('pax'))
    if bl.get('hora_entrega'):
        detalle += f" · entrega {bl['hora_entrega']}"
    if bl.get('guide'):
        detalle += f" · guía {bl['guide']}"
    await update.message.reply_text(
        f"✅ Box lunch {'del servicio y ' if bl.get('pax') else ''}de personal para el "
        f"*{fecha.strftime('%d/%m/%Y')}*:\n"
        f"🥪 {actividad} · {detalle}\n" + '\n'.join(lineas) +
        f"\n\n_Sin planilla. Para sacarlo: \"borrá la nota {nota_id}\"._",
        parse_mode='Markdown', disable_web_page_preview=True)


async def _handle_borrar_nota(update: Update, nota_id: int):
    """Saca una nota del Calendar y de DESPACHOS."""
    nota = db.get_nota(nota_id)
    if not nota:
        await update.message.reply_text(f"No encontré la nota {nota_id}.")
        return
    problemas = []
    if nota.get('calendar_event_id'):
        try:
            calendar_service.delete_excursion(nota['calendar_event_id'])
        except Exception as e:
            logger.error(f"[Calendar] No pude borrar la nota: {e}")
            problemas.append("el Calendar")
    if nota.get('despacho_fila'):
        res = await asyncio.get_event_loop().run_in_executor(
            None, lambda: sheets_service.borrar_nota(nota['date'], nota['texto']))
        if not res.get('ok'):
            problemas.append("DESPACHOS")
    db.delete_nota(nota_id)
    aviso = f"\n⚠️ No pude sacarla de {' ni de '.join(problemas)}." if problemas else ''
    await update.message.reply_text(f"🗑️ Borré la nota: _{nota['texto']}_{aviso}",
                                    parse_mode='Markdown')


async def _espejar_backroads(s: dict) -> str:
    """
    Lleva al Calendar y a DESPACHOS el servicio de Backroads que se pidió por Telegram.
    La hora de entrega es solo la que se mandó en el mensaje (o en uno anterior para
    ese mismo servicio). Sin hora va a DESPACHOS con la hora vacía y no va al Calendar.
    Si ya lo había puesto antes, lo actualiza en vez de duplicarlo.
    Devuelve las líneas para sumarle a la respuesta.
    """
    clave = db.backroads_clave(s)
    guardado = dict(db.get_backroads_sync(clave) or {})
    lineas = []
    s = dict(s)
    s['hora_entrega'] = s.get('hora_entrega') or guardado.get('hora_entrega')
    for campo in ('pax', 'personal'):
        if s.get(campo) is None:
            s[campo] = guardado.get(campo)

    res = await asyncio.get_event_loop().run_in_executor(
        None, lambda: sheets_service.backroads_a_despachos(s))

    event_id = None
    if s['hora_entrega']:
        if not guardado.get('calendar_event_id'):
            try:
                eventos = await asyncio.get_event_loop().run_in_executor(
                    None, lambda: calendar_service.backroads_eventos(s['fecha']))
                guardado['calendar_event_id'] = calendar_service.backroads_buscar(eventos, s)
            except Exception as e:
                logger.warning(f"[Backroads] No pude buscar el evento que ya había: {e}")
        event_id, link = await asyncio.get_event_loop().run_in_executor(
            None, lambda: calendar_service.guardar_backroads(
                s, guardado.get('calendar_event_id')))
        if event_id:
            ya_estaba = bool(guardado.get('calendar_event_id'))
            cuando = s['hora_entrega']
            lineas.append(f"📆 [{'Actualizado' if ya_estaba else 'Agregado'} en el Calendar]({link}), "
                          f"{cuando}" if link else f"📆 Guardado en el Calendar, {cuando}")
        else:
            lineas.append("⚠️ No pude guardarlo en el Calendar")
    else:
        lineas.append("📆 Sin hora de entrega: no lo puse en el Calendar. "
                      "Mandame la hora y lo agrego.")

    fila = None
    if res.get('omitida'):
        lineas.append("📄 Sin servicio, pax ni personal: no lo pasé a DESPACHOS")
    elif res.get('ok'):
        fila = res['fila']
        lineas.append(f"📄 {'Actualizado' if res.get('actualizada') else 'Agregado'} "
                      f"en DESPACHOS, fila {fila}" +
                      (" (día nuevo)" if res.get('dia_nuevo') else ''))
    else:
        lineas.append(f"⚠️ En DESPACHOS no pude: {res.get('error')}")

    db.set_backroads_sync(clave, event_id, fila, s.get('hora_entrega'),
                          s.get('pax'), s.get('personal'))
    return '\n' + '\n'.join(lineas)


async def _handle_backroads(update: Update, datos: dict):
    """Completa un servicio en la planilla de Backroads."""
    if not sheets_service.backroads_disponible():
        await update.message.reply_text(
            "La planilla de Backroads no está configurada todavía (falta BACKROADS_SHEET_ID).")
        return
    if not datos.get('fecha'):
        await update.message.reply_text(
            "¿De qué fecha? Ej: _\"Backroads Multi Adventure del 9/12, 12 pax, 2 veggie\"_",
            parse_mode='Markdown')
        return
    if (datos.get('pax') is None and datos.get('personal') is None
            and not datos.get('dietas') and not datos.get('opciones')
            and not datos.get('hora_entrega')):
        await update.message.reply_text(
            "¿Qué completo? Decime los pax, el personal, la hora de entrega, "
            "las opciones o las restricciones.\n"
            "• Hora: _\"Backroads 17/12 huinca, entrega 7:30\"_\n"
            "• BLT: _\"Backroads 27/11 cerro goye, 13 pax, 4 perso, 2 A, 2 B, 1 C, 5 D, 3 E\"_\n"
            "• Curanto: _\"Backroads 22/11 valle encantado, 13 pax, 4 perso, "
            "1 veggie y 3 pescetarian\"_",
            parse_mode='Markdown')
        return

    resultado = await asyncio.get_event_loop().run_in_executor(
        None, lambda: sheets_service.backroads_completar(
            datos['fecha'], datos.get('grupo'), datos.get('actividad'),
            datos.get('pax'), datos.get('personal'), datos.get('dietas'),
            datos.get('servicio'), datos.get('opciones'), datos.get('hora_entrega')))

    if not resultado.get('ok'):
        texto = f"⚠️ {resultado.get('error')}"
        if resultado.get('opciones'):
            texto += "\n\n" + '\n'.join(f"• {o}" for o in resultado['opciones'])
            texto += "\n\n_Decime cuál agregando el grupo, la actividad o el servicio._"
        await update.message.reply_text(texto, parse_mode='Markdown')
        return

    s = dict(resultado['servicio'])
    # La hora, los pax y el personal son solo los del mensaje (o de un mensaje
    # anterior para ese servicio): los de la planilla de Backroads no se usan.
    s['hora_entrega'] = datos.get('hora_entrega')
    s['pax'] = datos.get('pax')
    s['personal'] = datos.get('personal')
    partes = []
    if datos.get('pax') is not None:
        partes.append(f"{datos['pax']} pax")
    if datos.get('personal') is not None:
        partes.append(f"{datos['personal']} perso")
    if datos.get('hora_entrega'):
        partes.append(f"entrega {datos['hora_entrega']}")
    if resultado.get('acepta') == 'dietas':
        for dieta, valor in (datos.get('dietas') or {}).items():
            partes.append(f"{valor} {dieta}")
    if resultado.get('acepta') == 'opciones':
        for letra, valor in sorted((datos.get('opciones') or {}).items()):
            partes.append(f"{valor} opción {letra}")
    if resultado.get('aviso'):
        partes.append(f"_{resultado['aviso']}_")

    espejo = await _espejar_backroads(s)
    await update.message.reply_text(
        f"✅ Completé *{s['grupo']} · {s['actividad'] or 'sin actividad'}* "
        f"del {s['fecha'].strftime('%d/%m/%Y')} ({s['servicio']}):\n• " + '\n• '.join(partes)
        + espejo,
        parse_mode='Markdown')


async def cmd_backroads(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """La reconfirmación de Backroads de mañana, o de la fecha que pidan."""
    fecha = _fecha_pedida(ctx)
    texto = await asyncio.get_event_loop().run_in_executor(
        None, lambda: sheets_service.backroads_reconfirmacion(fecha))
    await update.message.reply_text(
        texto or f"No hay servicios de Backroads {_como_se_dice(fecha)}.", parse_mode='Markdown')


# ── Borrar un servicio, un día o un box lunch ─────────────────────────────────

def _armar_borrado(pedido: dict) -> dict:
    """
    Lee DESPACHOS y el Calendar del día y arma la lista de lo que se borraría:
    las filas, sus eventos y lo que el bot tiene guardado de cada una
    (salidas, notas y servicios de Backroads), para olvidarlo también.
    """
    fecha = pedido['fecha']
    filas, valores, bloques = sheets_service.filas_del_dia(fecha)
    try:
        eventos = calendar_service.eventos_del_dia(fecha)
        cal_error = None
    except Exception as e:
        logger.error(f"[Borrar] No pude leer el Calendar: {e}")
        eventos, cal_error = [], str(e)[:200]

    # Qué tiene guardado el bot de cada fila
    ligados, salidas, notas, backroads = {}, {}, {}, {}
    for exc in db.get_excursions_for_date(fecha):
        try:
            nro = sheets_service._buscar_fila(valores, bloques, fecha, exc)
        except Exception:
            nro = None
        if nro:
            salidas.setdefault(nro, []).append(exc['id'])
            if exc.get('calendar_event_id'):
                ligados.setdefault(nro, []).append(exc['calendar_event_id'])
    notas_sin_fila = []
    for nota in db.get_notas_for_date(fecha):
        texto = msg_parser._sin_tildes(nota.get('texto') or '').strip()
        fila = next((f for f in filas if msg_parser._sin_tildes(f['celdas'][4]).strip() == texto
                     and f['fila'] not in notas), None)
        if fila:
            notas.setdefault(fila['fila'], []).append(nota['id'])
            if nota.get('calendar_event_id'):
                ligados.setdefault(fila['fila'], []).append(nota['calendar_event_id'])
        else:
            notas_sin_fila.append(nota)
    for sync in db.backroads_sync_del_dia(fecha):
        _, grupo, actividad, _ = (sync['clave'].split('|') + ['', '', '', ''])[:4]
        cliente = sheets_service.backroads_cliente({'grupo': grupo})
        act = sheets_service.backroads_actividad_despachos(actividad)
        fila = next((f for f in filas if f['celdas'][1] == cliente and f['celdas'][4] == act), None)
        if fila:
            backroads.setdefault(fila['fila'], []).append(sync['clave'])
            if sync.get('calendar_event_id'):
                ligados.setdefault(fila['fila'], []).append(sync['calendar_event_id'])

    elegidas = borrado.elegir_filas(filas, pedido)
    elegidos_ev = borrado.elegir_eventos(elegidas, eventos, pedido, ligados)

    # Notas o box lunch que fueron solo al Calendar (sin fila en DESPACHOS)
    notas_solo_cal = []
    for nota in notas_sin_fila:
        celdas = ['', '', '', '', nota.get('texto') or '', '', '', '', '']
        if pedido['tipo'] == 'dia' or (
                pedido['tipo'] in ('bl', 'servicio') and borrado._coincide(celdas, pedido)
                and (pedido['tipo'] != 'bl' or borrado.es_fila_bl(celdas))
                and (pedido.get('palabras') or pedido.get('nombre') or pedido['tipo'] == 'bl')):
            notas_solo_cal.append(nota['id'])
            ev = next((e for e in eventos if e['id'] == nota.get('calendar_event_id')), None)
            if ev and ev not in elegidos_ev:
                elegidos_ev.append(ev)

    return {
        'pedido': pedido, 'fecha': fecha, 'todas': filas, 'filas': elegidas,
        'eventos': elegidos_ev, 'ligados': ligados, 'todos_eventos': eventos,
        'salidas': salidas, 'notas': notas, 'backroads': backroads,
        'notas_solo_cal': notas_solo_cal, 'cal_error': cal_error,
    }


def _md(texto: str) -> str:
    """Lo que viene de la planilla o del Calendar, sin romper el formato de Telegram."""
    return re.sub(r'([_*`\[])', r'\\\1', str(texto or ''))


def _texto_vista_previa(plan: dict) -> str:
    fecha = plan['fecha'].strftime('%d/%m/%Y')
    pedido = plan['pedido']
    lineas = [f"🗑 Esto es lo que borraría del *{fecha}*:", '', f"*DESPACHOS* ({len(plan['filas'])}):"]
    lineas += [_md(borrado.linea_fila(i, f['celdas']))
               for i, f in enumerate(plan['filas'], 1)] or ['• nada']
    lineas += ['', f"*Calendar* ({len(plan['eventos'])}):"]
    lineas += [f"• {ev['hora'] + ' · ' if ev.get('hora') else ''}{_md(ev['summary'])}"
               for ev in plan['eventos']] or ['• nada']
    if plan.get('cal_error'):
        lineas.append(f"⚠️ No pude leer el Calendar ({plan['cal_error']}): solo borraría DESPACHOS.")
    lineas.append('')
    if borrado.necesita_numero(pedido, plan['filas']):
        lineas.append("Son todas las de ese día. Para borrar una sola mandá *confirmar* y el "
                      "número, por ejemplo _confirmar 2_. Con *confirmar* solo, se van todas.")
    elif len(plan['filas']) > 1:
        lineas.append("Para borrar todo esto mandá *confirmar*. Para una sola, _confirmar 2_.")
    else:
        lineas.append("Para borrarlo mandá *confirmar*.")
    lineas.append("Si no es esto, mandá _no_ y no toco nada. La fecha queda en DESPACHOS.")
    return '\n'.join(lineas)


async def _handle_borrar(update: Update, key, pedido: dict):
    """Primero muestra qué se borraría; borra recién con "confirmar"."""
    if not pedido.get('fecha'):
        await update.message.reply_text(
            "¿De qué día? Por ejemplo: _\"borrar el kayak del 23/12\"_, "
            "_\"borrar el día 23/12\"_ o _\"borrar el box lunch de personal del 20/12\"_.",
            parse_mode='Markdown')
        return
    if not sheets_service.disponible():
        await update.message.reply_text("La planilla DESPACHOS no está configurada.")
        return
    try:
        plan = await asyncio.get_event_loop().run_in_executor(None, lambda: _armar_borrado(pedido))
    except Exception as e:
        logger.error(f"[Borrar] No pude armar la lista: {e}")
        await update.message.reply_text(f"⚠️ No pude leer DESPACHOS: {str(e)[:200]}")
        return
    if not plan['filas'] and not plan['eventos']:
        PENDING_BORRADO.pop(key, None)
        fecha = pedido['fecha'].strftime('%d/%m/%Y')
        if plan['todas']:
            opciones = '\n'.join(borrado.linea_fila(i, f['celdas'])
                                 for i, f in enumerate(plan['todas'], 1))
            await update.message.reply_text(
                f"No encontré eso el {fecha}. Lo que hay ese día:\n{opciones}\n\n"
                "Pedímelo con alguna palabra de la fila, por ejemplo el cliente o la actividad.")
        else:
            await update.message.reply_text(f"El {fecha} no tiene nada cargado en DESPACHOS "
                                            "ni eventos del Calendar para borrar.")
        return
    plan['vence'] = datetime.now() + timedelta(minutes=BORRADO_VENCE_MIN)
    PENDING_BORRADO[key] = plan
    texto = _texto_vista_previa(plan)
    for i in range(0, len(texto), 4000):
        await update.message.reply_text(texto[i:i + 4000], parse_mode='Markdown')


async def _confirmar_borrado(update: Update, key, texto: str):
    plan = PENDING_BORRADO.pop(key, None)
    if not plan or plan['vence'] < datetime.now():
        await update.message.reply_text(
            "No tengo ningún borrado esperando (o pasaron más de "
            f"{BORRADO_VENCE_MIN} minutos). Pedímelo de nuevo y te muestro qué borraría.")
        return
    filas, eventos = plan['filas'], plan['eventos']
    nums = borrado.numeros_elegidos(texto, len(filas))
    if nums is not None:
        if not nums:
            PENDING_BORRADO[key] = plan
            await update.message.reply_text(
                f"Ese número no está en la lista (van del 1 al {len(filas)}).")
            return
        filas = [filas[n - 1] for n in nums]
        eventos = borrado.elegir_eventos(filas, plan['todos_eventos'],
                                         {**plan['pedido'], 'tipo': 'servicio'}, plan['ligados'])

    loop = asyncio.get_event_loop()
    res = await loop.run_in_executor(
        None, lambda: sheets_service.borrar_filas_iguales(plan['fecha'], [f['celdas'] for f in filas]))
    borrados = await loop.run_in_executor(
        None, lambda: calendar_service.borrar_eventos([ev['id'] for ev in eventos]))

    # Que el bot también lo olvide, así no vuelve a aparecer en avisos ni resúmenes
    nros = {f['fila'] for f in filas}
    for nro in nros:
        for exc_id in plan['salidas'].get(nro, []):
            db.cancel_excursion(exc_id)
        for nota_id in plan['notas'].get(nro, []):
            db.delete_nota(nota_id)
    if nums is None:
        for nota_id in plan['notas_solo_cal']:
            db.delete_nota(nota_id)
    db.olvidar_backroads([c for nro in nros for c in plan['backroads'].get(nro, [])])
    db.olvidar_eventos_backroads(borrados)

    lineas = [f"🗑 Listo, del {plan['fecha'].strftime('%d/%m/%Y')}:"]
    if res.get('ok'):
        lineas.append(f"📄 DESPACHOS: saqué {res['borradas']} fila{'s' if res['borradas'] != 1 else ''}.")
        if res.get('faltaron'):
            lineas.append(f"⚠️ {res['faltaron']} ya no estaba igual en la planilla y no la toqué.")
    else:
        lineas.append(f"⚠️ En DESPACHOS no pude: {res.get('error')}")
    lineas.append(f"📆 Calendar: borré {len(borrados)} de {len(eventos)} evento"
                  f"{'s' if len(eventos) != 1 else ''}.")
    if len(borrados) < len(eventos):
        lineas.append("⚠️ Los que faltan revisalos a mano en el Calendar.")
    await update.message.reply_text('\n'.join(lineas))


async def cmd_borrar(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """/borrar 23/12 kayak · /borrar día 23/12 · /borrar confirmar"""
    key = (update.effective_chat.id, update.effective_user.id if update.effective_user else 0)
    resto = ' '.join(ctx.args or [])
    if re.match(r'^\s*confirm\w*', resto, re.IGNORECASE):
        await _confirmar_borrado(update, key, resto)
        return
    pedido = borrado.parse_borrar('borrar ' + resto)
    if not pedido:
        await update.message.reply_text(
            "Decime qué borro y de qué día, por ejemplo:\n"
            "• _/borrar kayak 23/12_\n• _/borrar día 23/12_\n• _/borrar box lunch personal 20/12_",
            parse_mode='Markdown')
        return
    await _handle_borrar(update, key, pedido)



async def cmd_borrarbackroads(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """
    Saca de DESPACHOS y del Calendar solo lo que cargó la sincronización de Backroads
    del 17/12 sin que se pidiera por Telegram (la lista está en backroads_lote.py).
    Primero muestra qué borraría; borra solo con "/borrarbackroads confirmar".
    """
    confirmar = any(a.lower() == 'confirmar' for a in (ctx.args or []))
    loop = asyncio.get_event_loop()
    filas = await loop.run_in_executor(
        None, lambda: sheets_service.backroads_lote_en_despachos(backroads_lote.FILAS))
    eventos = await loop.run_in_executor(
        None, lambda: calendar_service.backroads_creados_entre(
            backroads_lote.DESDE, backroads_lote.CREADOS_DESDE, backroads_lote.CREADOS_HASTA))
    if not filas and not eventos:
        await update.message.reply_text(
            "Ya no queda nada de lo que cargó la sincronización de Backroads del 17/12.")
        return

    if not confirmar:
        lineas = [f"• {f['fecha'].strftime('%d/%m')} · {f['cliente'][10:]} · "
                  f"{f['actividad']} · {f['detalles']}" for f in filas]
        lineas_cal = [f"• {ev['dia'].strftime('%d/%m')} · {ev['summary']}" for ev in eventos]
        texto = ("Esto cargó la sincronización de Backroads del 17/12 (cerca de las 13:15) "
                 "sin que se pidiera por Telegram:\n\n"
                 f"DESPACHOS, {len(filas)} filas:\n" + '\n'.join(lineas) +
                 f"\n\nCalendar, {len(eventos)} eventos:\n" +
                 ('\n'.join(lineas_cal) if lineas_cal else '• ninguno') +
                 "\n\nNo toco nada más. Para borrar solo esto mandá: /borrarbackroads confirmar")
        # Telegram corta los mensajes de más de 4096 caracteres
        for i in range(0, len(texto), 4000):
            await update.message.reply_text(texto[i:i + 4000])
        return

    res = await loop.run_in_executor(
        None, lambda: sheets_service.borrar_filas_despachos([f['fila'] for f in filas]))
    borrados = await loop.run_in_executor(
        None, lambda: calendar_service.borrar_eventos([ev['id'] for ev in eventos]))
    db.olvidar_eventos_backroads(borrados)
    texto = f"🗑 Listo. Calendar: borré {len(borrados)} de {len(eventos)} eventos."
    if res.get('ok'):
        texto += f"\nDESPACHOS: saqué {res['borradas']} filas."
    else:
        texto += f"\n⚠️ En DESPACHOS no pude: {res.get('error')}"
    texto += "\n\nLo demás quedó como estaba."
    await update.message.reply_text(texto)


async def cmd_backroadssinhora(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """
    Lista los eventos de Backroads del Calendar, de hoy en adelante, que todavía no
    tienen la hora de entrega: los de día entero y los que dicen "hora a confirmar".
    No cambia nada. Para pasarlos a tarea con horario alcanza con mandar la hora por
    Telegram ("Backroads 18/12 pampa linda 7:15"): el bot corrige ese mismo evento.
    """
    loop = asyncio.get_event_loop()
    try:
        eventos = await loop.run_in_executor(
            None, lambda: calendar_service.backroads_eventos(date.today()))
    except Exception as e:
        await update.message.reply_text(f"⚠️ No pude leer el Calendar: {e}")
        return
    del_lote = await loop.run_in_executor(
        None, lambda: calendar_service.backroads_creados_entre(
            backroads_lote.DESDE, backroads_lote.CREADOS_DESDE, backroads_lote.CREADOS_HASTA))
    lote = {ev['id'] for ev in del_lote}
    sin_hora = [ev for ev in eventos if ev['id'] not in lote and
                (ev['dia_entero'] or 'hora a confirmar' in ev['summary'].lower())]
    if not sin_hora:
        await update.message.reply_text(
            "Todos los eventos de Backroads de hoy en adelante ya tienen su hora de entrega.")
        return
    lineas = [f"• {ev['dia'].strftime('%d/%m')} · {ev['summary']}"
              + (" (día entero)" if ev['dia_entero'] else '') for ev in sin_hora]
    texto = (f"Eventos de Backroads sin hora de entrega ({len(sin_hora)}):\n"
             + '\n'.join(lineas)
             + "\n\nMandame la hora de cada uno, por ejemplo: Backroads 18/12 pampa linda 7:15, "
               "y lo paso a tarea a esa hora. No toqué nada.")
    for i in range(0, len(texto), 4000):
        await update.message.reply_text(texto[i:i + 4000])


async def cmd_testbackroads(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("🔎 Probando la planilla de Backroads...")
    try:
        lineas = await asyncio.get_event_loop().run_in_executor(None, sheets_service.backroads_check)
    except Exception as e:
        lineas = [f"❌ Error inesperado: {e}"]
    await update.message.reply_text('\n'.join(lineas), parse_mode='Markdown')


async def _via_ai(update: Update, key, text: str) -> bool:
    """Le pasa el mensaje a la IA. Devuelve True si lo resolvió."""
    if not ai_parser.available():
        return False
    pending = PENDING_PLANILLAS.get(key)
    pending_clean = {k: v for k, v in pending.items() if k != '_complete'} if pending else None
    result = ai_parser.interpret(text, upcoming=db.get_upcoming(), pending=pending_clean)
    if not result:
        return False
    db.incr_counter('ia')
    intent = result['intent']
    if intent == 'create_batch':
        await _mostrar_lote(update, key, result['data'])
    elif intent == 'create':
        await _handle_create(update, key, result['data'])
    elif intent == 'query':
        await handle_date_query(update, result['date'])
    elif intent == 'update':
        await handle_update_request(update, result['data'])
    else:
        await update.message.reply_text(
            result.get('reply') or
            "No entendí el pedido. Probá con algo como:\n_\"Kayak mascardi 4 pax 14/4 guía Julián\"_",
            parse_mode='Markdown'
        )
    return True


async def handle_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """
    Modelo mixto: primero reglas (gratis, instantáneo). Solo si las reglas
    no están seguras, el mensaje pasa a la IA. Sin IA configurada, las reglas
    hacen todo lo que pueden y piden aclaración.
    """
    text = update.message.text or ''
    t = text.lower().strip()
    key = (update.effective_chat.id, update.effective_user.id if update.effective_user else 0)
    pending = PENDING_PLANILLAS.get(key)

    # 0. Filas pegadas del Excel ───────────────────────────────────────────────
    if _junta_excel(key, text):
        await _recibir_excel(update, key, text)
        return

    # Si nadie mandó /start todavía, los avisos diarios van a este chat
    if not db.get_setting('chat_id'):
        db.save_setting('chat_id', str(update.effective_chat.id))
        logger.info(f"Chat de avisos fijado automáticamente en {update.effective_chat.id}.")

    # 0. Borrado que espera confirmación ──────────────────────────────────────
    if PENDING_BORRADO.get(key):
        if re.search(r'^(?:s[ií][,!\s]*)?confirm\w*\b[\d\s,y]*$', t):
            db.incr_counter('reglas')
            await _confirmar_borrado(update, key, t)
            return
        if re.search(r'^no$|^cancel\w*$|^nop[eo]?$|^dej[aá]\w*$|^no\s+borr\w*', t):
            PENDING_BORRADO.pop(key, None)
            await update.message.reply_text("Listo, no borré nada.")
            return
    elif re.search(r'^confirmar\b[\d\s,y]*$', t) and any(
            k[0] == key[0] for k in PENDING_BORRADO):
        await update.message.reply_text(
            "Ese borrado lo pidió otra persona del grupo: la confirmación la tiene que mandar ella.")
        return

    # 1. Confirmación / cancelación del borrador ───────────────────────────────
    if re.search(r'^s[ií]!*$|^dale$|^ok$|^generar?(la)?s?$|^confirm[ao]$|^anda$|^va$|^de una$|^todas?$', t):
        lote = PENDING_BATCH.get(key)
        if lote:
            if any(msg_parser.format_missing(p) for p in lote):
                await _mostrar_lote(update, key, lote)
                return
            PENDING_BATCH.pop(key, None)
            db.incr_counter('reglas')
            await _generar_lote(update, lote)
            return
        if pending and pending.get('_complete'):
            PENDING_PLANILLAS.pop(key, None)
            await _generate_and_send(update, {k: v for k, v in pending.items() if k != '_complete'})
            return
    if re.search(r'^no$|^cancel[ao]$|^nop[eo]?$|^dej[aá]$', t):
        if PENDING_BATCH.pop(key, None):
            await update.message.reply_text("Cancelado, no generé ninguna.")
            return
        if PENDING_PLANILLAS.pop(key, None):
            await update.message.reply_text("Cancelado. Podés mandarme el pedido de nuevo cuando quieras.")
            return

    # 1bis. Nota suelta al Calendar y/o a DESPACHOS ───────────────────────────
    mb = re.search(r'\b(?:borr[aá]|borrar|saca|sac[aá]|elimin[aá]\w*|quit[aá]\w*)\s+'
                   r'(?:la\s+)?nota\s*#?\s*(\d+)', t)
    if mb:
        db.incr_counter('reglas')
        await _handle_borrar_nota(update, int(mb.group(1)))
        return

    # Borrar un servicio, un día o un box lunch (muestra antes de borrar)
    pedido_borrar = borrado.parse_borrar(text)
    if pedido_borrar:
        db.incr_counter('reglas')
        await _handle_borrar(update, key, pedido_borrar)
        return

    # Box lunch solo para el personal, sin salida: antes que la nota suelta
    bl = msg_parser.parse_bl_personal(text)
    if bl:
        db.incr_counter('reglas')
        await _handle_bl_personal(update, bl)
        return

    nota = msg_parser.parse_nota(text)
    if nota:
        db.incr_counter('reglas')
        await _handle_nota(update, nota)
        return

    # 2. Corregir una salida del lote pendiente ("en la 2 el guía es Fede") ────
    lote = PENDING_BATCH.get(key)
    if lote:
        ref = msg_parser.parse_correccion_lote(text, len(lote))
        if ref:
            idx, resto = ref
            merged = msg_parser.merge_followup(resto, lote[idx]) if resto else None
            if merged:
                lote[idx] = merged
                db.incr_counter('reglas')
                await _mostrar_lote(update, key, lote)
                return
            await update.message.reply_text(
                f"No entendí qué cambiar en la {idx + 1}. Probá: _\"en la {idx + 1} son 5 pax\"_",
                parse_mode='Markdown')
            return
        if msg_parser.mentions_activity(text) or msg_parser.parse_reservas(text):
            PENDING_BATCH.pop(key, None)      # pedido nuevo: se descarta el lote anterior

    # 3. Completar / corregir el borrador pendiente ────────────────────────────
    if pending:
        clean = {k: v for k, v in pending.items() if k != '_complete'}
        merged = msg_parser.merge_followup(text, clean)
        if merged and merged.get('dietary_restrictions') != clean.get('dietary_restrictions'):
            nuevas = await _con_ayuda_en_restricciones(text, {'pax': merged.get('pax')})
            if nuevas.get('_restricciones_ia'):
                merged['dietary_restrictions'] = (
                    nuevas['dietary_restrictions'] if re.search(r'restricci|dietas?', t)
                    else msg_parser.combinar_restricciones(clean.get('dietary_restrictions'),
                                                           nuevas['dietary_restrictions'], sumar=False))
        if not merged and not clean.get('guide') and len(text.split()) <= 3:
            filled = _fill_known_guide(clean, text)
            merged = filled if filled is not clean else None
        if merged:
            db.incr_counter('reglas')
            await _handle_create(update, key, merged)
            return

    # Datos sueltos que completan la última salida cargada
    #    ("Nombre: oram david / Agencia: aliwen / Hotel: peninsula petit")
    if not msg_parser.mentions_activity(text) and not _nombra_otra_salida(text):
        sueltos = msg_parser.campos_sueltos(text)
        if sueltos and LAST_EXCURSION.get(key):
            exc_id = LAST_EXCURSION[key]
            exc = db.get_excursion(exc_id)
            if exc and not exc.get('cancelled'):
                db.incr_counter('reglas')
                await _aplicar_campos(update, exc_id, exc, sueltos)
                return

    # Backroads: completar un servicio ya cargado en su planilla
    br = msg_parser.parse_backroads(text)
    if br:
        db.incr_counter('reglas')
        await _handle_backroads(update, br)
        return

    # 4. Consulta de fecha ("qué hay el viernes") ──────────────────────────────
    query_date = msg_parser.parse_date_query(text)
    if query_date:
        db.incr_counter('reglas')
        await handle_date_query(update, query_date)
        return

    # 5. Modificación de una salida existente ──────────────────────────────────
    upd = msg_parser.parse_update(text)
    if upd:
        upd = _resolve_without_date(upd)
        if msg_parser.update_is_complete(upd):
            db.incr_counter('reglas')
            await handle_update_request(update, upd)
            return
        if await _via_ai(update, key, text):
            return
        if upd.get('date'):
            await handle_update_request(update, upd)   # pide el dato que falta
        else:
            await update.message.reply_text(
                "¿De qué salida? Decime la fecha y el guía (ej: _\"del 20/6 guía Lark\"_).",
                parse_mode='Markdown')
        return

    # 6. Varias reservas en un mismo mensaje ───────────────────────────────────
    lista = msg_parser.parse_reservas(text)
    if len(lista) >= 2:
        db.incr_counter('reglas')
        await _mostrar_lote(update, key, lista)
        return

    # 7. Pedido de planilla nueva ──────────────────────────────────────────────
    if msg_parser.mentions_activity(text):
        parsed = _fill_known_guide(msg_parser.parse_message(text), text)
        parsed = await _con_ayuda_en_restricciones(text, parsed)
        parsed.pop('_restricciones_ia', None)
        if not msg_parser.format_missing(parsed):
            db.incr_counter('reglas')
            await _handle_create(update, key, parsed)   # siempre pide confirmación
            return
        db.incr_counter('reglas')
        await _handle_create(update, key, parsed)       # pide lo que falta (sin gastar IA)
        return

    # 8. Saludos / ayuda: respuesta fija, sin IA ───────────────────────────────
    if len(t) < 40 and GREETING.match(t):
        await update.message.reply_text(
            "👋 Mandame una salida y te armo la planilla, ej:\n"
            "_\"Kayak mascardi 4 pax 20/6 guía Lark\"_\n"
            "O preguntame _\"qué hay mañana\"_.",
            parse_mode='Markdown')
        return

    # 9. Nada claro: IA, o mensaje de ayuda ────────────────────────────────────
    if await _via_ai(update, key, text):
        return
    await update.message.reply_text(
        "No entendí el pedido. Intentá con algo como:\n"
        "_\"Kayak mascardi 4 pax 14/4 guía Julián\"_",
        parse_mode='Markdown'
    )


VERSION = "v32 — 30/12/2026"
NOVEDADES = [
    "Mensajes largos con todos los datos juntos",
    "Varias reservas en un mismo mensaje",
    "Agencia, conductor, talles y personal",
    "Extras de día frío (infusiones y sopa)",
    "Editar ítems de la planilla por chat",
    "Reconfirmación de gastronomía con códigos (AC, BLG, EEPP…)",
    "Planillas con nombre tipo «21-11 Valle Encantado Asado x2»",
    "Códigos de gastronomía unificados (AC, BLG, BLT, EEPP, EPP, snacks)",
    "Backup diario de la base a Drive",
    "Aviso de salidas sin guía asignado",
    "/gastro y /guias de cualquier fecha",
    "Escribe cada reserva en la planilla DESPACHOS",
    "Completa la planilla de Backroads y reconfirma el día anterior",
    "Borrar un servicio, un día o un box lunch por Telegram, con confirmación",
    "Lee los box lunch del servicio junto con los del personal",
    "Cambios de horario, personal y transporte en salidas ya cargadas",
    "La hora de retiro también va a DESPACHOS",
    "Bariloche Hiking con almuerzo campestre (mobiliario y comida del kayak)",
    "Ayudante, junto al guía",
    "Lee las filas pegadas del Excel de reservas",
    "Las observaciones salen en la planilla",
    "Avisos automáticos de las 11 y las 16 arreglados",
]


async def cmd_version(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        f"🤖 *Bot de Logística {VERSION}*\n"
        f"Salidas cargadas: {len(generator.TEMPLATES)}\n"
        f"Interpretación con IA: {'activada' if ai_parser.available() else 'desactivada'}\n\n"
        "Incluye:\n• " + '\n• '.join(NOVEDADES),
        parse_mode='Markdown')


async def cmd_avisos(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Diagnóstico de los avisos diarios: a dónde van y cuándo salen."""
    from datetime import datetime
    aqui = update.effective_chat.id
    arg = (ctx.args[0].lower() if getattr(ctx, 'args', None) else '')
    if arg in ('aca', 'acá', 'aqui', 'aquí'):
        db.save_setting('chat_id', str(aqui))
        await update.message.reply_text("✅ Desde ahora los avisos diarios llegan a este chat.")
        return

    destino = db.get_setting('chat_id')
    ahora = datetime.now(sched_module.TZ)
    lineas = [f"🕐 Hora del bot: {ahora.strftime('%d/%m %H:%M')} (hora de Argentina)"]
    if not destino:
        lineas.append("⚠️ *No hay chat configurado*: por eso no llegan los avisos.\n"
                      "Mandá `/avisos aca` en el chat donde los querés recibir.")
    elif str(aqui) == destino:
        lineas.append("📬 Los avisos llegan *a este chat*.")
    else:
        lineas.append(f"📬 Los avisos llegan a *otro chat* (id {destino}).\n"
                      "Si los querés acá, mandá `/avisos aca`.")

    sched = getattr(sched_module, 'SCHEDULER', None)
    if sched:
        for job in sched.get_jobs():
            nombre = {'gastro_summary': 'Gastronomía (11 hs)',
                      'guide_messages': 'Guías (16 hs)',
                      'backroads': 'Backroads (10:45)',
                      'backup_db': 'Backup de la base (3:30)'}.get(job.id, job.id)
            prox = job.next_run_time.strftime('%d/%m %H:%M') if job.next_run_time else '—'
            lineas.append(f"• {nombre}: próximo envío {prox}")
    else:
        lineas.append("⚠️ El programador de avisos no está corriendo. Reiniciá el bot en Railway.")

    lineas.append("\n_Para probar el contenido ahora mismo: /gastro y /guias._")
    await update.message.reply_text('\n'.join(lineas), parse_mode='Markdown')


async def cmd_uso(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    reglas = db.get_counter('reglas')
    ia = db.get_counter('ia')
    total = reglas + ia
    pct = f" ({ia * 100 // total}% con IA)" if total else ''
    costo = ia * 0.0003
    await update.message.reply_text(
        f"📊 Mensajes interpretados este mes: {total}{pct}\n"
        f"• Por reglas (gratis): {reglas}\n"
        f"• Por IA: {ia} — costo estimado ≈ US$ {costo:.2f}\n"
        f"IA {'activada' if ai_parser.available() else 'desactivada'}."
    )


# ── Entry point ───────────────────────────────────────────────────────────────

def main():
    db.init_db()

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start",    cmd_start))
    app.add_handler(CommandHandler("proximas", cmd_proximas))
    app.add_handler(CommandHandler("gastro",   cmd_gastro))
    app.add_handler(CommandHandler("guias",    cmd_guias))
    app.add_handler(CommandHandler("uso",       cmd_uso))
    app.add_handler(CommandHandler("avisos",    cmd_avisos))
    app.add_handler(CommandHandler("version",   cmd_version))
    app.add_handler(CommandHandler("cuenta",    cmd_cuenta))
    app.add_handler(CommandHandler("testdespachos", cmd_testdespachos))
    app.add_handler(CommandHandler("arreglarfechas", cmd_arreglarfechas))
    app.add_handler(CommandHandler("backroads",     cmd_backroads))
    app.add_handler(CommandHandler("backroadssinhora", cmd_backroadssinhora))
    app.add_handler(CommandHandler("borrarbackroads", cmd_borrarbackroads))
    app.add_handler(CommandHandler("borrar",        cmd_borrar))
    app.add_handler(CommandHandler("testbackroads", cmd_testbackroads))
    app.add_handler(CommandHandler("testcal",   cmd_testcal))
    app.add_handler(CommandHandler("actualizarcalendario", cmd_actualizarcalendario))
    app.add_handler(CommandHandler("testdrive", cmd_testdrive))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    app.add_handler(MessageHandler(filters.Document.ALL, handle_document))

    # Iniciar scheduler después de que el event loop esté corriendo
    async def post_init(app):
        # El scheduler arranca siempre; el chat de destino se lee en cada aviso,
        # así que funciona aunque /start se mande después de iniciar el bot.
        sched_module.setup_scheduler(app.bot)
        if not db.get_setting('chat_id'):
            logger.warning("chat_id no configurado aún. Enviá /start al bot para activar los recordatorios.")

    app.post_init = post_init

    logger.info(f"Bot iniciado — {VERSION}. Interpretación con IA: {'activada' if ai_parser.available() else 'desactivada (falta ANTHROPIC_API_KEY)'}")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == '__main__':
    main()
