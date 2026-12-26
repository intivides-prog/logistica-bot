# Bot de Logística — cómo se usa

Versión v16 — 30/11/2026

Le escribís por Telegram como le escribirías a un compañero. Con eso arma la planilla de la salida, la anota en la planilla **DESPACHOS** y le crea el evento en el **Calendar**. Lo usamos los tres, y cualquiera puede escribirle.

---

## 1. Pedir una planilla

Un solo mensaje con lo que sepas. No hace falta orden ni formato:

```
Kayak Mascardi 4 pax el 14/12, guía Julián, hotel Llao Llao,
nombre Familia Smith, agencia Say Hueque, 2 vegetarianos
```

Te muestra lo que entendió y te pregunta **¿Genero la planilla?** Respondé `sí` y te manda el Excel. Si algo quedó mal, en vez de decir sí corregilo:

```
el guía es Fede, y son 6 pax
```

### Lo mínimo que necesita

Actividad, cantidad de pax y fecha. Todo lo demás es opcional y se lo podés agregar después.

### Lo que entiende

| Dato | Cómo decirlo |
|---|---|
| Fecha | 14/12 · 14 de diciembre · mañana · el viernes |
| Pax | 4 pax · x4 · para 4 · cuatro pax |
| Guía | guía Julián · lo lleva Julián · va con Julián |
| Nombre del pasajero | nombre Familia Smith · el pax se llama Smith |
| Agencia | agencia Say Hueque · cliente Backroads |
| Hotel | hotel Llao Llao · alojados en Llao Llao |
| Transporte | transporte Julio Picabea H1 · va en la Amarok Kawen |
| Hora de retiro | a las 8 · 8:30 hs |
| Hora de entrega del despacho | entrega 7:30 · dejar 7 hs en pasillo |
| Personal | 2 perso · + 1 personal |
| Restricciones | 2 vegetarianos · 1 celíaco · 1 vegano |
| Talles de neoprene | talles 38, 40, 42 · botitas 2x40 1x43 |
| Día frío | sumale infusiones · agregá sopa de calabaza |

> **Los móviles con número:** escribilos completos. `SP Kawen 01` y `SP Kawen Vuole 02` son camionetas distintas, y el número importa.

---

## 2. Varias reservas en un mensaje

Una por línea. Te las numera y las carga todas juntas:

```
Kayak Mascardi x4 guía Rodri 20/12
Kayak Moreno x2 guía Lark 20/12
Lagos y Montañas x3 guía Fede 20/12
```

Si querés tocar una antes de confirmar, nombrala por su número:

```
en la 2 el guía es Fede
a la 3 agregale hotel Llao Llao y agencia Say Hueque
en la 3 ayudante Rodrigo García
```

---

### Pegar las filas del Excel

Copiá las filas completas de la planilla de reservas y pegalas en Telegram, las que quieras juntas. Conviene hacerlo **en el chat privado con el bot**, porque las filas traen pasaportes y teléfonos. El bot no los guarda.

De cada fila calcula solo:

- **Retiro:** media hora antes del pick up. En Villa La Angostura, 1 h 40 antes. En Colonia Suiza, 1 hora antes.
- **Personal:** 2, o 1 en los trekkings. En kayak van 3 si los pax son impares o son 5 o más.
- **Dietas y alergias:** con las mismas palabras de la fila. Revisalas siempre antes de confirmar.
- **Talles:** en número argentino. Si no dice si es hombre o mujer, muestra los dos.

Los traslados y los días libres los saltea. Te muestra todo antes de generar, y se corrige igual que siempre: *en la 2 ayudante Nico*.

---

## 3. Cambiar algo de una salida ya cargada

Decíselo y listo. Actualiza la planilla, DESPACHOS y el Calendar de una sola vez:

```
agencia Say Hueque y transporte Carlin GHO
cambiá el horario del kayak de Julián a las 10
son 1 perso, Valle Encantado Pollo del 24/12 guía Gabriela
agregá ayudante Rodrigo García al kayak del 24/12 guía Julián
cambiá el transporte del kayak del 24/12 guía Julián a SP Kawen 01 y Galooper / Inti
el de Rodri pasalo para el sábado
son 6 pax ahora, mtb del 20/12 guía Rodri
poné 4 vinos en el tronador de Rodri
sumale 2 termos al limay de mañana
```

Si hay más de una salida ese día, agregá el guía o la actividad para que sepa de cuál hablás.

### Cancelar

```
cancelá el kayak del 20/12 guía Lark
```

Lo borra del Calendar y lo marca **CANCELADO** en DESPACHOS.

### Borrar

Para que desaparezca del todo (la fila de DESPACHOS y su evento del Calendar), empezá el mensaje con *borrar* o *borrá*:

```
borrar el kayak de Julie del 23/12
borrá el centinela de Backroads del 25/12
borrá el día 23/12
borrá el box lunch de personal del 20/12
```

Primero el bot te muestra exactamente qué filas y qué eventos borraría, y no toca nada. Si está bien, contestale **confirmar**. Si la lista tiene varias y querés una sola, **confirmar 2** (el número de la lista). Con **no** se cancela. La espera dura 15 minutos y la confirmación la tiene que mandar quien hizo el pedido.

- *Un servicio*: busca en ese día las filas que tengan todas las palabras que pusiste (cliente, actividad, guía, hotel). Si no ponés ninguna, te muestra todas las del día para que elijas el número.
- *Un día*: todas las filas de ese día y los eventos que puso el bot ese día. La fila de la fecha queda.
- *Un box lunch*: los despachos de box lunch de ese día (por ejemplo *BOX LUNCH PERSONAL* o *3 BL perso*). Si le ponés el nombre entre comillas, solo ese.

También sirve el comando: `/borrar kayak 23/12`, `/borrar día 23/12` y `/borrar confirmar`.

---

## 4. Cosas que no llevan planilla

### Bariloche Discover

Es un box de bienvenida: no hay nada que cargar, así que no genera Excel. Va al Calendar como evento de día entero (en amarillo) y a DESPACHOS con el texto *Box de bienvenida*, los pax y el guía. No lleva horario.

```
Bariloche Discover 4 pax el 12/12 guía Nico
```

### Notas sueltas

Cualquier cosa para acordarse. Tenés que decir **dónde** va: calendar, despachos, o los dos.

```
agregar al calendar entregar orden
anotá en despachos comprar hielo el 5/12
poné en el calendario y en despachos reunión de equipo mañana
```

Si no decís fecha, lo anota para hoy. En el Calendar queda en gris y en DESPACHOS el texto va en la columna Actividad. Cada nota tiene número, y el bot te lo dice al crearla:

```
borrá la nota 3
```

---

## 5. Preguntarle qué hay

```
qué hay mañana
qué salidas hay el 20/12
```

Te lista las salidas de ese día con hora, pax, guía y hotel, y al final las notas que haya.

---

## 6. Los avisos que llegan solos

| Hora | Qué llega |
|---|---|
| 10:45 | Los servicios de Backroads de mañana, listos para reconfirmar |
| 11:00 | La gastronomía de mañana, para la cocina |
| 16:00 | Los mensajes para mandarles a los guías, uno por salida |
| 03:30 | Backup de la base (no te llega nada, pasa solo) |

A las 16 hs, antes de los mensajes para los guías, te avisa si hay alguna salida de mañana **sin guía asignado**.

El aviso de gastronomía de las 11 se ve así:

```
2 AC + 2 perso - Winebar
4 EPP (2 vegetariano) + 2 perso - Cintia
6 AC + 2 perso - Lark + infusiones/café

Totales (con personal): AC 10 · EPP 6
```

---

## 7. Comandos

| Comando | Para qué |
|---|---|
| `/proximas` | Las salidas de los próximos 7 días |
| `/gastro` | La gastronomía de mañana. O de otro día: `/gastro 25/12` |
| `/guias` | Los mensajes para los guías de mañana. O `/guias 25/12` |
| `/backroads` | Los servicios de Backroads de mañana |
| `/avisos` | Ver a qué chat llegan los avisos diarios. `/avisos aca` los trae a este |
| `/arreglarfechas` | Igualar el formato de las filas de fecha en DESPACHOS |
| `/version` | Qué versión está corriendo (sirve para saber si el deploy entró) |
| `/uso` | Cuántos mensajes necesitaron IA este mes y cuánto costó |
| `/cuenta` | La dirección del bot, para compartirle una planilla de Drive |

Para revisar que las conexiones estén bien: `/testdespachos`, `/testbackroads`, `/testcal`, `/testdrive`.

---

## 8. Si algo no sale bien

**No entendió el mensaje.** Primero intenta con reglas, que son gratis e instantáneas. Si no está seguro, el mensaje pasa a la IA. Si tampoco así, te pide que lo digas de otra forma. Lo que más ayuda: nombrar la actividad, los pax y la fecha de manera clara.

**Mezcló dos salidas o le erró a cuál.** Agregale el guía y la fecha a lo que le pedís. Con eso no se confunde.

**No anotó en DESPACHOS.** Probá `/testdespachos`. Si la cuenta del bot perdió el permiso, sacá su dirección con `/cuenta` y compartile la planilla otra vez como **Editor**.

**Tocaste algo del código y querés saber si subió.** Mandale `/version`. Si no dice la versión nueva, el deploy todavía no entró.

> **Las planillas editadas a mano.** Si bajás un Excel, lo modificás y se lo reenviás al bot, se queda con esa versión para esa salida y de ahí en más reenvía la tuya. Igual, para cambiar datos es más rápido decírselo por chat: así lo pasa también a DESPACHOS y al Calendar, que el Excel por sí solo no toca.

---

*Si algo queda raro, anotá el mensaje exacto que le mandaste: con eso se arregla rápido.*
