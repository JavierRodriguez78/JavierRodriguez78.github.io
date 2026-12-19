---
title: "xTaskJS (VI): colas, scheduler y caché"
description: "Sexto artículo de la serie sobre xTaskJS: cómo preparar un resumen de pedidos en segundo plano con el scheduler, colas en memoria o RabbitMQ y una caché en memoria o Redis."
date: 2026-12-19
author: "Xavi Rodríguez"
tags: ["xtaskjs", "typescript", "nodejs", "colas", "scheduler", "cache", "rabbitmq", "redis"]
categories: ["Proyectos", "xTaskJS"]
series: ["xTaskJS"]
cover:
  image: "img/xtaskjs/xtaskjs-logo.png"
  alt: "Logo de xTaskJS"
  relative: false
draft: false
---

En el [artículo anterior]({{< ref "2026-12-12-xtaskjs-05-value-objects-cqrs-event-sourcing.md" >}}) confirmé un pedido de 25,90 € y dejé su estado en un modelo de lectura. Hoy quiero añadir un panel que muestre cuántos pedidos se han confirmado y cuánto suman. La primera idea es hacer dos consultas cada vez que alguien abre el panel. Si hay poco tráfico y la consulta es barata, probablemente lo dejaría así.

Pero supón que el cálculo empieza a pesar, varios usuarios abren el panel a la vez y nos vale con que el dato se actualice cada pocos minutos. Ahí aparecen tres preguntas distintas: ¿cuándo recalculo?, ¿quién se queda con el trabajo si la web está ocupada? y ¿qué puedo reutilizar en la próxima lectura? En xTaskJS las responden tres paquetes distintos.

![El scheduler publica un trabajo de recálculo. Un consumidor actualiza el resumen en la base de datos e invalida la caché. El panel consulta la caché y, si no hay valor, lee el resumen persistido.](/img/xtaskjs/xtaskjs-colas-scheduler-cache.svg)

## El scheduler decide cuándo, no quién

Pongo un cron cada cinco minutos. No le pido al cron que calcule nada: solo que publique el día que quiero recalcular. El código muestra las APIs del framework; dejo fuera el controlador, el arranque y el SQL para que se vea el recorrido.

```typescript
import { Service } from "@xtaskjs/core";
import { Cron } from "@xtaskjs/scheduler";
import { InjectQueueService, QueueService } from "@xtaskjs/queues";

const COLA = "pedidos.resumen.recalcular";
const TRANSPORTE = "pedidos";

type RecalcularResumen = { diaUtc: string };

@Service()
class ProgramadorDeResumenes {
  constructor(@InjectQueueService() private readonly colas: QueueService) {}

  @Cron("0 */5 * * * *", {
    name: "pedidos.programar-resumen",
    timeZone: "UTC",
    allowOverlap: false,
  })
  async programar(): Promise<void> {
    const diaUtc = new Date().toISOString().slice(0, 10);
    await this.colas.publish<RecalcularResumen>(COLA, { diaUtc }, {
      transportName: TRANSPORTE,
      persistent: true,
    });
  }
}
```

El primer `0` es el campo de segundos: se ejecuta en el segundo cero de los minutos 00, 05, 10 y así sucesivamente. Uso UTC también al calcular la clave para no mezclar días. Si el informe fuera del día comercial de Valencia, tendría que calcular ambos límites en `Europe/Madrid`, con su cambio de hora, no solo cambiar la zona del cron.

`allowOverlap: false` evita que dos ejecuciones de este trabajo se pisen dentro del mismo proceso. Si levanto tres réplicas que cargan esta clase, tendré tres crons. Para este ejemplo desplegaría el programador por separado, en una sola instancia. Y si perder una ventana al reiniciar fuese inaceptable, guardaría los trabajos pendientes en la base de datos para poder retomarlos: este scheduler no recupera por sí solo las ejecuciones que no llegaron a dispararse.

## La cola se queda con el trabajo

El productor no necesita saber quién consume el mensaje. En desarrollo registro una cola en memoria. Para probar dos procesos o separar la web de los trabajadores, registro RabbitMQ con el mismo nombre de transporte. Ambos se configuran antes de `CreateApplication()`.

```typescript
import {
  createRabbitMqTransport,
  registerInMemoryQueueTransport,
  registerQueueTransport,
} from "@xtaskjs/queues";

const amqpUrl = process.env.AMQP_URL;

if (amqpUrl) {
  registerQueueTransport({
    name: TRANSPORTE,
    kind: "rabbitmq",
    transport: createRabbitMqTransport({
      transportName: TRANSPORTE,
      url: amqpUrl,
      qos: 5,
    }),
  });
} else {
  registerInMemoryQueueTransport({ name: TRANSPORTE });
}
```

La cola en memoria es útil para probar el recorrido en un proceso. Si el productor y el consumidor arrancan por separado, **no comparten esa memoria**. Para ese despliegue configuraría RabbitMQ explícitamente y haría fallar el arranque si falta `AMQP_URL`, en vez de caer en memoria sin querer.

El consumidor usa `@QueueHandler` sobre el mismo nombre de cola. `recalcularYGuardarResumen` lee los pedidos confirmados y escribe el total absoluto del día en la proyección persistida. No suma sobre el último resumen guardado: repetir el trabajo no debe duplicar el importe.

```typescript
import { CacheRepository, InjectCacheRepository } from "@xtaskjs/cache";
import { QueueHandler } from "@xtaskjs/queues";
// ResumenPedidosCache y ResumenDia se definen en el bloque de caché.
// recalcularYGuardarResumen pertenece a la aplicación, no al framework.

@Service()
class RecalcularResumenDePedidos {
  constructor(
    @InjectCacheRepository(ResumenPedidosCache)
    private readonly cache: CacheRepository<ResumenDia>,
  ) {}

  @QueueHandler(COLA, {
    transportName: TRANSPORTE,
    maxRetries: 3,
    retryDelay: "5s",
    retryStrategy: "exponential",
    deadLetterQueue: "pedidos.resumen.fallidos",
  })
  async ejecutar({ diaUtc }: RecalcularResumen): Promise<void> {
    await recalcularYGuardarResumen(diaUtc);
    await this.cache.delete(diaUtc);
  }
}
```

El orden me importa: primero actualizo la proyección y luego invalido la caché. Si la invalidación falla, el manejador puede reintentarse sin volver a sumar el pedido. Si permito que varios trabajadores recalculen el mismo día a la vez, también protegería la escritura por versión o serializaría por día, para que un cálculo antiguo no sobrescriba otro más reciente.

Hay otra distinción que me ahorraría algún disgusto: **la confirmación de publicación no es el acuse del consumidor**. `persistent: true` marca el mensaje como persistente; no convierte `await colas.publish(...)` en prueba de que el consumidor lo recibió, ni de que el broker confirmó la escritura. En el [helper RabbitMQ del repositorio](https://github.com/xtaskjs/xtask/blob/main/packages/queues/src/broker-transports.ts), la publicación devuelve la operación del canal, sin esperar una confirmación por ese mensaje. Para un trabajo que no pueda perder diseñaría un *outbox*, validaría las confirmaciones y el enrutado del productor y mantendría idempotente al consumidor.

## La caché evita lecturas repetidas, no guarda el historial

El panel lee la proyección persistida, no reconstruye todos los pedidos. Aun así, puedo reutilizar ese resumen durante un minuto. Cambio entre memoria y Redis al configurar el paquete; el lector usa el mismo repositorio.

```typescript
import {
  CacheModel,
  CacheRepository,
  InjectCacheRepository,
  configureCache,
} from "@xtaskjs/cache";

const redisUrl = process.env.REDIS_URL;
configureCache({
  namespace: "pedidos",
  defaultDriver: redisUrl ? "redis" : "memory",
  defaultTtl: "1m",
  ...(redisUrl ? { redis: { url: redisUrl } } : {}),
});

type ResumenDia = { confirmados: number; totalCentimos: number };

@CacheModel({ name: "resumen-diario" })
class ResumenPedidosCache {}

@Service()
class LeerResumenDePedidos {
  constructor(
    @InjectCacheRepository(ResumenPedidosCache)
    private readonly cache: CacheRepository<ResumenDia>,
  ) {}

  async ejecutar(diaUtc: string): Promise<ResumenDia> {
    return this.cache.remember(diaUtc, () => leerResumenPersistido(diaUtc));
  }
}
```

`remember` busca la clave. Si falta, llama a `leerResumenPersistido` y guarda el resultado con el TTL del modelo. No pone un candado alrededor de la lectura: dos procesos pueden encontrar la misma clave vacía y recalcularla a la vez. Y una lectura en curso puede volver a meter un dato antiguo justo después de invalidar la clave. Para el panel del ejemplo acepto ese margen; si no fuese admisible, usaría una clave versionada por la proyección o una estrategia de invalidación más fuerte. El TTL limita cuánto dura una entrada desde que se escribe, no cuánto tarda en ponerse al día el informe.

Con caché en memoria cada proceso conserva su propia copia; invalidarla en el trabajador no borra la de la web. Con Redis comparten la misma clave si ambos usan el mismo espacio de nombres y conectan al mismo Redis. Si Redis se cae, decidiría cómo degradar la lectura a SQL y qué excepciones de caché capturar, sin ocultar errores de la propia consulta.

## Qué probaría antes de desplegar

| Prueba | Lo que quiero ver |
|---|---|
| Entregar dos veces el mismo día | Mismo total en la proyección, sin pedidos contados dos veces. |
| Fallar permanentemente al recalcular | Reintentos acotados, trabajo en la cola de fallidos y una alerta que permita investigarlo. |
| Reiniciar el trabajador con tareas pendientes | Verificar qué mensajes se recuperan con RabbitMQ y que un trabajo repetido es seguro. En memoria no espero que sobrevivan. |
| Arrancar dos instancias que programan | Confirmar que no publican trabajos duplicados o que el trabajo los tolera. |
| Leer desde dos procesos e invalidar desde el trabajador | Que ambos vuelvan a la proyección con Redis compartido. También probaría que la web sigue funcionando si Redis no está disponible. |

Para probar las piezas por separado, en el repositorio están los ejemplos de [scheduler](https://github.com/xtaskjs/xtask/tree/main/samples/11-scheduler_app), [colas en memoria](https://github.com/xtaskjs/xtask/tree/main/samples/16-queues_memory_app), [RabbitMQ](https://github.com/xtaskjs/xtask/tree/main/samples/17-queues_rabbitmq_app) y [Redis](https://github.com/xtaskjs/xtask/tree/main/samples/13-cache_redis_app). El helper RabbitMQ usa `amqplib`; el adaptador de Redis usa `redis`. Configura los adaptadores antes de arrancar la app y ciérrala con `app.close()` para que el framework pare los trabajos y libere las conexiones que gestiona.

Yo empezaría en memoria para comprobar el diseño. Pasaría a RabbitMQ cuando el trabajo deba cruzar procesos o sobrevivir a ellos, y a Redis cuando varias instancias necesiten compartir una caché. Lo que no cambiaría es la fuente de verdad: si borro Redis y vuelvo a abrir el panel, puedo tardar un poco más, pero sigo leyendo un resumen que está en la base de datos.

Tienes el código en [GitHub](https://github.com/xtaskjs/xtask), la documentación en [xtaskjs.io](https://xtaskjs.io) y el resto de artículos en la [serie xTaskJS](/series/xtaskjs/).
