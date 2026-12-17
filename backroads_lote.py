"""
Lo que cargó en DESPACHOS y en el Calendar la sincronización de Backroads del
17/12/2026 (corrió cerca de las 13:15, hora de Bariloche), sin que nadie
lo pidiera por Telegram. /borrarbackroads saca solo esto.

Las filas salen de una copia de DESPACHOS de ese mismo día. Cada una coincide con un
servicio de la planilla de Backroads tal como lo escribe la sincronización.
"""
from datetime import date, datetime, timezone

DESDE = date(2026, 12, 17)
# Ventana en la que la sincronización creó los eventos del Calendar (UTC)
CREADOS_DESDE = datetime(2026, 12, 17, 16, 10, tzinfo=timezone.utc)
CREADOS_HASTA = datetime(2026, 12, 17, 16, 25, tzinfo=timezone.utc)

# (fecha, Cliente, Actividad, Detalles) tal cual quedaron en DESPACHOS
FILAS = [
    ('2026-12-17', 'Backroads ARL-M-HC-R-~~-037:2026-12-15.', 'TREKKING CERRO HUINCA', '10 BLT + 2 perso'),
    ('2026-12-18', 'Backroads ARL-M-HC-R-~~-037:2026-12-15.', 'TREKKING PAMPA LINDA', '10 BLT + 3 perso'),
    ('2026-12-20', 'Backroads ARL-M-HC-R-~~-037:2026-12-15.', 'MTB', '1 choferes'),
    ('2026-12-21', 'Backroads ARL-M-HC-R-~~-037:2026-12-21.', 'TREKKING CERRO CENTINELA', '3 BL perso'),
    ('2026-12-23', 'Backroads ARL-M-HC-T-~~-037:2026-12-23.', 'TREKKING CERRO CENTINELA', '3 BL perso'),
    ('2026-12-24', 'Backroads ARL-M-HC-R-~~-037:2026-12-21.', 'TREKKING PAMPA LINDA', '12 BLT + 4 perso'),
    ('2026-12-25', 'Backroads ARL-M-HC-R-~~-037:2026-12-21.', 'HIKING CERRO LLAO LLAO', '12 BLT + 3 perso'),
    ('2026-12-25', 'Backroads ARL-M-HC-T-~~-037:2026-12-23.', 'TREKKING CERRO HUINCA', '23 BLT + 4 perso'),
    ('2026-12-25', 'Backroads ARL-M-HC-T-~~-037:2026-12-25.', 'TREKKING CERRO CENTINELA', '3 BL perso'),
    ('2026-12-26', 'Backroads ARL-M-HC-R-~~-037:2026-12-21.', 'MTB', '2 choferes'),
    ('2026-12-26', 'Backroads ARL-M-HC-T-~~-037:2026-12-23.', 'TREKKING PAMPA LINDA', '23 BLT + 4 perso'),
    ('2026-12-27', 'Backroads ARL-M-HC-T-~~-037:2026-12-25.', 'TREKKING CERRO HUINCA', '23 BLT + 4 perso'),
    ('2026-12-27', 'Backroads ARL-M-HC-T-~~-037:2026-12-27.', 'TREKKING CERRO CENTINELA', '3 BL perso'),
    ('2026-12-28', 'Backroads ARL-M-HC-T-~~-037:2026-12-23.', 'MTB', '3 choferes'),
    ('2026-12-29', 'Backroads ARL-M-HC-T-~~-037:2026-12-27.', 'TREKKING CERRO HUINCA', '20 BLT + 4 perso'),
    ('2026-12-29', 'Backroads ARL-M-HC-T-~~-037:2026-12-29.', 'TREKKING CERRO CENTINELA', '3 BL perso'),
    ('2026-12-30', 'Backroads ARL-M-HC-T-~~-037:2026-12-25.', 'MTB', '3 choferes'),
    ('2026-12-30', 'Backroads ARL-M-HC-T-~~-037:2026-12-27.', 'TREKKING PAMPA LINDA', '20 BLT + 4 perso'),
    ('2026-12-31', 'Backroads ARL-M-HC-T-~~-037:2026-12-29.', 'TREKKING CERRO HUINCA', '24 BLT + 4 perso'),
    ('2027-01-01', 'Backroads ARL-M-HC-T-~~-037:2026-12-27.', 'MTB', '2 choferes'),
    ('2027-01-01', 'Backroads ARL-M-HC-T-~~-037:2026-12-29.', 'TREKKING PAMPA LINDA', '24 BLT + 4 perso'),
    ('2027-01-03', 'Backroads ARL-M-HC-T-~~-037:2026-12-29.', 'MTB', '2 choferes'),
    ('2027-01-10', 'Backroads ARL-W-HP-R-~~-036:2027-01-10.', 'VALLE ENCANTADO', '16 EEPP + CURANTO + 4 perso'),
    ('2027-01-11', 'Backroads ARL-M-HC-R-~~-037:2027-01-11.', 'TREKKING CERRO CENTINELA', '3 BL perso'),
    ('2027-01-13', 'Backroads ARL-M-HC-R-~~-037:2027-01-11.', 'TREKKING CERRO HUINCA', '17 BLT + 4 perso'),
    ('2027-01-14', 'Backroads ARL-M-HC-R-~~-037:2027-01-11.', 'TREKKING PAMPA LINDA', '17 BLT + 4 perso'),
    ('2027-01-14', 'Backroads ARL-W-HP-R-~~-036:2027-01-10.', 'HIKING CERRO OTTO', '2 choferes'),
    ('2027-01-15', 'Backroads ARL-W-HP-R-~~-036:2027-01-10.', 'TREKKING CERRO GOYE', '16 BLT + 2 perso'),
    ('2027-01-16', 'Backroads ARL-M-HC-R-~~-037:2027-01-11.', 'MTB', '2 choferes'),
    ('2027-02-02', 'Backroads Regular', 'VALLE ENCANTADO', 'EEPP + CURANTO'),
    ('2027-02-06', 'Backroads Regular', 'HIKING CERRO OTTO', 'Choferes'),
    ('2027-02-07', 'Backroads Regular', 'TREKKING CERRO GOYE', 'BLT'),
    ('2027-02-07', 'Backroads Regular', 'VALLE ENCANTADO', 'EEPP + CURANTO'),
    ('2027-02-10', 'Backroads Multi Adventure', 'TREKKING CERRO HUINCA', 'BLT'),
    ('2027-02-11', 'Backroads Multi Adventure', 'TREKKING PAMPA LINDA', 'BLT'),
    ('2027-02-11', 'Backroads Regular', 'HIKING CERRO OTTO', 'Choferes'),
    ('2027-02-12', 'Backroads Regular', 'TREKKING CERRO GOYE', 'BLT'),
    ('2027-02-13', 'Backroads Multi Adventure', 'MTB', 'Choferes'),
    ('2027-02-14', 'Backroads Easygoing', 'VALLE ENCANTADO', 'EEPP + CURANTO'),
    ('2027-02-16', 'Backroads Regular', 'VALLE ENCANTADO', 'EEPP + CURANTO'),
    ('2027-02-17', 'Backroads Multi Adventure', 'TREKKING CERRO HUINCA', 'BLT'),
    ('2027-02-21', 'Backroads Regular', 'TREKKING CERRO GOYE', 'BLT'),
    ('2027-02-24', 'Backroads Multi Adventure', 'TREKKING CERRO HUINCA', 'BLT'),
    ('2027-02-25', 'Backroads Multi Adventure', 'TREKKING PAMPA LINDA', 'BLT'),
    ('2027-02-25', 'Backroads Regular', 'HIKING CERRO OTTO', 'Choferes'),
    ('2027-02-26', 'Backroads Regular', 'TREKKING CERRO GOYE', 'BLT'),
    ('2027-02-27', 'Backroads Multi Adventure', 'MTB', 'Choferes'),
    ('2027-02-28', 'Backroads Regular', 'VALLE ENCANTADO', 'EEPP + CURANTO'),
    ('2027-03-03', 'Backroads Multi Adventure', 'TREKKING CERRO HUINCA', 'BLT'),
    ('2027-03-04', 'Backroads Multi Adventure', 'TREKKING PAMPA LINDA', 'BLT'),
    ('2027-03-04', 'Backroads Regular', 'HIKING CERRO OTTO', 'Choferes'),
    ('2027-03-05', 'Backroads Regular', 'TREKKING CERRO GOYE', 'BLT'),
    ('2027-03-06', 'Backroads Multi Adventure', 'MTB', 'Choferes'),
    ('2027-03-07', 'Backroads Regular', 'VALLE ENCANTADO', 'EEPP + CURANTO'),
    ('2027-03-26', 'Backroads Regular', 'TREKKING CERRO GOYE', 'BLT'),
    ('2027-03-28', 'Backroads Regular', 'VALLE ENCANTADO', 'EEPP + CURANTO'),
    ('2027-04-01', 'Backroads Regular', 'HIKING CERRO OTTO', 'Choferes'),
    ('2027-04-02', 'Backroads Regular', 'TREKKING CERRO GOYE', 'BLT'),
]
