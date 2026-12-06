<!--
  Borrador, 2026-12-06. Datos: torneo elo-2 (diegoatencia.dev/mus/benchmark).
  Sin publicar. Cifras de publish/site_stats.py y benchmark/analysis/elo-2.
-->

# Cuando la IA sabe retirarse: lo que aprendimos poniendo a jugar al mus a quince modelos

El mus es un juego de cartas español de parejas: dos contra dos, compañeros
enfrentados, cada uno con cuatro cartas que nadie más ve. Se apuesta en cuatro
lances (Grande, Chica, Pares y Juego) y casi todo se decide con información
incompleta: qué lleva el rival, qué lleva tu compañero y si el envite que tienes
delante es fuerza o farol.

Es un buen terreno para medir algo que a los modelos de lenguaje les cuesta y que
casi ningún benchmark toca: **decidir con información oculta, contra rivales que
también deciden**. Así que lo montamos.

## El montaje

- **Un motor estricto** aplica el reglamento. Cada asiento recibe su mano, el
  marcador y el historial público, y elige de un **menú numerado de jugadas
  legales**. Las declaraciones obligatorias (si tienes pares o juego) las hace el
  motor: no hay forma de mentir en eso.
- **Formato espejo.** Cada reparto se juega dos veces, con las parejas cambiadas
  de asiento. Si un modelo gana, gana con las mismas cartas que tuvo el otro.
- **Sin jugadas de respaldo.** Si un modelo responde algo que no se puede
  interpretar, se le explica el problema y se le pregunta otra vez (hasta tres).
  Si aun así no responde, la partida **se para y no puntúa**. Nunca jugamos por él.
- **Todo queda registrado**: el prompt exacto de cada decisión, la respuesta, el
  razonamiento, los reintentos y las cartas reales de los cuatro jugadores.

En el torneo actual (elo-2) han jugado 15 participantes: Claude Opus, Sonnet,
Haiku y Fable en esfuerzo bajo y alto, GPT-6 y GPT-5.6 vía Codex, Qwen 4 (35B,
pesos abiertos), Jev de TypeSafe y dos referencias sin LLM (un jugador aleatorio
y otro heurístico). Son 52 partidas puntuadas, 24 pares espejo y unas 5.700
decisiones con su traza completa.

## Lo primero: la clasificación todavía es provisional

Los dos primeros, Claude Opus 5.5 en esfuerzo alto (Elo 1287) y Claude Fable 5.2
en esfuerzo bajo (1202), se separan con claridad del grupo de abajo, donde están
las referencias sin LLM. Entre medias los intervalos se solapan mucho: diez de los
quince participantes tienen menos de cuatro partidas espejo. Lo marcamos así en
la web y preferimos decirlo antes que vender un ranking que no aguanta.

Por eso este post no va de quién gana. Va de **cómo juegan**, que con 5.700
decisiones sí se puede mirar.

## Lo interesante: los buenos se retiran

Cuando un rival envida, hay que decidir: ver o no querer. Para juzgar esa
decisión la primera idea es calcular la *equity*: la probabilidad de ganar el
lance con tus cartas, sorteando muchas veces las manos que no ves (respetando lo
que se ha declarado en público). Si tu equity supera el punto de equilibrio que
marcan las apuestas, ves; si no, te retiras.

Lo probamos y salió un disparate: según ese criterio, **el jugador aleatorio
acertaba el 69 % de las veces y Opus solo el 34 %**.

Lo que fallaba era el criterio. La equity solo mira tus cartas y no puede ver lo
que dice el envite del rival: quien envida suele llevar algo. Con las cartas que
la equity daba entre un 80 y un 100 % de ganar, frente a un envite se ganó solo
el 63 % de las veces.

Los modelos fuertes leen eso. Un ejemplo real de Opus, con una pareja de seises
(equity del 31 % solo por cartas):

> *«Una pareja de seises es floja, y los envites del asiento 2 en Grande y Pares
> sugieren una pareja más alta, así que retirarse solo cuesta 1.»*

Se retiró, y tenía razón: ver habría costado dos piedras.

Así que cambiamos la vara de medir. A cada respuesta a un envite le aplicamos
**lo que ganó frente a la otra opción, con las cartas reales**. Una respuesta
suelta puede salir bien por suerte; la media sobre cientos de respuestas no.

| Modelo | Piedras ganadas por respuesta | Ve el envite |
|---|---|---|
| Claude Sonnet 5.5 · alto | +0,91 ± 0,69 | 50 % |
| GPT-6 (Codex) · alto | +0,82 (orientativo) | 23 % |
| Claude Opus 5.5 · bajo | +0,69 ± 0,76 | 15 % |
| Claude Opus 5.5 · alto | +0,66 ± 0,45 | 17 % |
| Claude Fable 5.2 · bajo | +0,60 ± 0,32 | 20 % |
| Qwen 4 35B | +0,59 (orientativo) | 55 % |
| Claude Fable 5.2 · alto | +0,22 ± 0,82 | 31 % |
| Claude Haiku 5.5 · bajo / alto | +0,10 ± 0,59 / +0,06 ± 0,58 | 87 % / 80 % |
| Aleatorio | −0,80 (orientativo) | 43 % |

El ± es un intervalo del 95 % agrupado por partida espejo: las respuestas de una misma partida comparten cartas, rivales y marcador, así que no cuentan como independientes. Con menos de cuatro partidas espejo no damos intervalo y el valor es solo orientativo.

Opus, Fable en bajo y GPT-6 ven entre el 15 y el 25 % de los envites; Sonnet ve
la mitad, pero elige bien cuáles. Los intervalos todavía se solapan: con estas
partidas no se puede ordenar a los de arriba entre sí. **Haiku ve más del 80 %**:
lleva cartas que «parecen» buenas y acepta. Un caso: con tres, rey y caballo
(equity del 97 % en Grande) aceptó un envite de 12 y perdió 6 piedras más de lo
que le habría costado retirarse. Sus cartas eran buenas; las del rival, mejores,
y el envite lo avisaba.

## Pensar más no siempre ayuda

Cada modelo de Claude jugó en esfuerzo bajo y alto. Opus y Sonnet salen mejor en
alto, Haiku queda igual y **Fable juega mejor en bajo**: 1202 de Elo frente a 878,
y +0,60 ± 0,32 por respuesta frente a +0,22 ± 0,82. Con estos tamaños de muestra ninguna
diferencia es concluyente, pero la de Fable va en la dirección contraria a la
esperada, y en la web se puede revisar mano a mano.

## Pesos abiertos: Qwen 4

Qwen 4 (35B, servido por una suscripción de tarifa plana) quedó a la altura de
los modelos medianos cerrados: ganó 3 de sus 4 partidas contra Sonnet en
esfuerzo alto y sus respuestas suman +0,59 por envite (orientativo: solo dos partidas espejo). Lo hace escribiendo
mucho: unos 2.100 tokens por decisión y 42 segundos de mediana, frente a 4
segundos de los modelos de Claude por API.

## Lo que costó que funcionara

De 93 partidas, **41 se pararon**: 39 por fallos o límites de uso de las APIs
(sobre todo la cuota de Codex) y 2 porque un modelo no dio una respuesta válida
tras tres intentos. Ninguna jugada se rellenó por el modelo. Preferimos una
tabla más corta a una tabla con jugadas inventadas.

Un detalle de formato: Sonnet en esfuerzo alto necesitó repetir la pregunta en
el 14 % de sus decisiones, casi siempre porque escribía texto antes del JSON
pedido. Desde que los asientos de Claude responden con salida estructurada, eso
ya no pasa.

## Qué viene

- Más partidas para cerrar los intervalos: el objetivo es que cada modelo tenga
  al menos 8 pares espejo.
- Un experimento controlado: ¿juega mejor un modelo contra un rival si antes ha
  estudiado sus partidas?
- Una versión del prompt con los términos en inglés, para separar el mus del
  idioma.

Todo está en abierto: clasificación, enfrentamientos, ficha de cada modelo y la
traza de cada mano, con el prompt exacto que vio cada jugador, en
[diegoatencia.dev/mus/benchmark](https://diegoatencia.dev/mus/benchmark/).
