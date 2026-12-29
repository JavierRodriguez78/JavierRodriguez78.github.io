---
title: "xTaskJS (VI): queues, scheduler and caching"
description: "Sixth article in the xTaskJS series: how to prepare an order summary in the background using the scheduler, in-memory queues or RabbitMQ, and an in-memory cache or Redis."
date: 2026-12-19
author: "Xavi Rodríguez"
tags: ["xtaskjs", "typescript", "nodejs", "queues", "scheduler", "cache", "rabbitmq", "redis"]
categories: ["Projects", "xTaskJS"]
series: ["xTaskJS"]
cover:
  image: "img/xtaskjs/xtaskjs-logo.png"
  alt: "xTaskJS logo"
  relative: false
draft: false
---
In the [previous article]({{< ref "2026-12-12-xtaskjs-05-value-objects-cqrs-event-sourcing.en.md" >}}) I confirmed a €25.90 order and left its state in a read model. Today I want to add a dashboard that shows how many orders have been confirmed and how much they add up to. The first idea is to run two queries every time someone opens the dashboard. If traffic is low and the query is cheap, I'd probably leave it that way.

But suppose the calculation becomes expensive, several users open the dashboard simultaneously, and updating the data every few minutes is good enough. Three distinct questions arise: when do I recalculate? Who takes the work if the website is busy? What can I reuse on the next read? In xTaskJS, three different packages answer them.

![The scheduler publishes a recalculation job. A consumer updates the summary in the database and invalidates the cache. The dashboard reads the cache and, on a cache miss, reads the persisted summary.](/img/xtaskjs/xtaskjs-colas-scheduler-cache.en.svg)

## The scheduler decides when, not who

I schedule a cron job every five minutes. I don't ask it to calculate anything: only to publish the day I want to recalculate. The code shows the framework APIs; I've left out the controller, bootstrap and SQL so the journey is clear.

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

The first `0` is the seconds field: it runs at second zero of minutes 00, 05, 10 and so on. I use UTC when calculating the key too, to avoid mixing dates. If the report were for the business day in Valencia, I would have to calculate both boundaries in `Europe/Madrid`, accounting for its clock changes, rather than only changing the cron time zone.

`allowOverlap: false` prevents two executions of this job from overlapping within the same process. If I start three replicas that load this class, I'll have three cron jobs. For this example I'd deploy the scheduler separately, as a single instance. And if missing a window during a restart were unacceptable, I'd store pending jobs in the database so they can be resumed: this scheduler doesn't automatically recover executions that never fired.

## The queue takes care of the job

The producer does not need to know who consumes the message. In development I register an in-memory queue. To test two processes or separate the web application from workers, I register RabbitMQ under the same transport name. Both are configured before `CreateApplication()`.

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

The in-memory queue is useful for testing the journey within one process. If the producer and consumer start separately, **they do not share that memory**. For that deployment I'd explicitly configure RabbitMQ and fail startup if `AMQP_URL` is missing, rather than accidentally falling back to memory.

The consumer uses `@QueueHandler` on the same queue name. `recalcularYGuardarResumen` reads confirmed orders and writes the absolute total for the day into the persisted projection. It doesn't add to the last saved summary: repeating the job must not duplicate the amount.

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

The order matters to me: first update the projection, then invalidate the cache. If invalidation fails, the handler can be retried without adding the order again. If I allow several workers to recalculate the same day simultaneously, I'd also protect the write by version or serialise by day so an old calculation can't overwrite a more recent one.

There's another distinction that would spare me a few headaches: **a publisher confirmation is not a consumer acknowledgement**. `persistent: true` marks the message as persistent; it doesn't turn `await colas.publish(...)` into proof that the consumer received it or that the broker confirmed the write. In the repository's [RabbitMQ helper](https://github.com/xtaskjs/xtask/blob/main/packages/queues/src/broker-transports.ts), publishing returns the channel operation without waiting for confirmation of that message. For a job that must not be lost, I'd design an *outbox*, validate producer confirmations and routing, and keep the consumer idempotent.

## The cache avoids repeated reads; it does not store history

The dashboard reads the persisted projection rather than reconstructing all the orders. Even so, I can reuse the summary for a minute. I switch between memory and Redis when configuring the package; the reader uses the same repository.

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

`remember` looks up the key. If it is missing, it calls `leerResumenPersistido` and saves the result with the model's TTL. It doesn't place a lock around the read: two processes can find the same key empty and recalculate at the same time. An in-progress read may also reinsert old data just after the key is invalidated. For the example dashboard I accept that margin; if it were unacceptable, I'd use a key versioned by the projection or a stronger invalidation strategy. The TTL limits how long an entry lasts from the time it's written, not how long the report takes to catch up.

With an in-memory cache, each process keeps its own copy; invalidating it in the worker doesn't clear the web application's copy. With Redis, they share the key if both use the same namespace and connect to the same Redis instance. If Redis goes down, I'd decide how to degrade reads to SQL and which cache exceptions to catch, without hiding errors in the query itself.

## What I would test before deploying

| Test | What I want to see |
|---|---|
| Deliver the same day twice | Same total in the projection, without counting orders twice. |
| Permanently fail during recalculation | Bounded retries, work sent to the failed queue and an alert that enables investigation. |
| Restart the worker with pending jobs | Verify which messages are recovered with RabbitMQ and that repeating a job is safe. In memory, I don't expect them to survive. |
| Start two scheduler instances | Confirm that they do not publish duplicate jobs, or that the job tolerates duplicates. |
| Read from two processes and invalidate from the worker | Both go back to the projection when using shared Redis. I'd also test that the website continues working when Redis is unavailable. |

To test the pieces separately, the repository contains examples of the [scheduler](https://github.com/xtaskjs/xtask/tree/main/samples/11-scheduler_app), [in-memory queues](https://github.com/xtaskjs/xtask/tree/main/samples/16-queues_memory_app), [RabbitMQ](https://github.com/xtaskjs/xtask/tree/main/samples/17-queues_rabbitmq_app) and [Redis](https://github.com/xtaskjs/xtask/tree/main/samples/13-cache_redis_app). The RabbitMQ helper uses `amqplib`; the Redis adapter uses `redis`. Configure the adapters before starting the application, and close it using `app.close()` so the framework stops jobs and releases the connections it manages.

I'd start in memory to validate the design. I'd move to RabbitMQ when the job needs to cross processes or survive them, and to Redis when multiple instances need to share a cache. What I wouldn't change is the source of truth: if I clear Redis and reopen the dashboard, it may take a little longer, but I'm still reading a summary held in the database.

The code is on [GitHub](https://github.com/xtaskjs/xtask), the documentation at [xtaskjs.io](https://xtaskjs.io) and the remaining articles in the [xTaskJS series](/en/series/xtaskjs/).
