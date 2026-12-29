---
title: "xTaskJS (V): value objects, CQRS and event sourcing"
description: "Fifth article in the xTaskJS series: we follow an order from amount validation through its event history and read model."
date: 2026-12-12
author: "Xavi Rodríguez"
tags: ["xtaskjs", "typescript", "nodejs", "ddd", "value-objects", "cqrs", "event-sourcing"]
categories: ["Projects", "xTaskJS"]
series: ["xTaskJS"]
cover:
  image: "img/xtaskjs/xtaskjs-logo.png"
  alt: "xTaskJS logo"
  relative: false
draft: false
---
In the [previous article]({{< ref "2026-12-04-xtaskjs-04-un-nucleo-tres-servidores.en.md" >}}) I followed a request as far as the controller. Today I'm interested in what happens afterwards. Suppose you have a draft order and the customer clicks **Confirm**. Where do you check the amount? Who decides whether it can be confirmed? And when you reopen the order, where does the information you see come from?

I'll follow the same order all the way through. The example uses xTaskJS APIs, but I've removed the controller, bootstrap and read database to show what each piece does.

## The amount: give the rule a name

The order JSON contains `totalCentimos: 2590`. With `number` you can pass the data around, but TypeScript lets you do exactly the same with `-1` or `2.5`. In this example all orders are charged in euros, and the total must be a positive whole number of cents.

```typescript
import { NumberValueObject } from "@xtaskjs/value-objects";

class TotalPedido extends NumberValueObject {
  constructor(centimos: number) {
    if (!Number.isSafeInteger(centimos) || centimos <= 0) {
      throw new Error("El total debe ser un entero positivo de céntimos");
    }
    super(centimos);
  }
}

new TotalPedido(2590).equals(new TotalPedido(2590)); // true
new TotalPedido(2590).toJSON(); // 2590
```

The two objects represent the same amount even though they are different instances. Notice the boundary too: the domain receives a `TotalPedido`, but the event can store a number. Checking that the incoming JSON is of the expected type remains the responsibility of the edge of the application. If I were to accept multiple currencies tomorrow, the currency would need to be part of the value and its equality.

## The order remembers how it got here

I could save a row with status `confirmado` and solve the use case. If I need the history to be the source of truth, I instead store two facts: `PedidoCreado` and `PedidoConfirmado`. A query returning the current state can rely on a table, but the aggregate recovers its state by applying those facts in order.

```typescript
import {
  ApplyEvent,
  EventSourcedAggregate,
  EventSourcedAggregateRoot,
} from "@xtaskjs/event-source";

class PedidoCreado {
  constructor(public readonly totalCentimos: number) {}
}

class PedidoConfirmado {
  constructor(public readonly pedidoId: string) {}
}

@EventSourcedAggregate({ stream: "pedidos" })
class Pedido extends EventSourcedAggregateRoot {
  private total?: TotalPedido;
  private confirmado = false;

  crear(total: TotalPedido) {
    if (this.total) throw new Error("El pedido ya existe");
    this.raiseEvent(new PedidoCreado(total.toJSON()));
  }

  confirmar() {
    const id = this.getStreamId();
    if (!id || !this.total) throw new Error("El pedido aún no existe");
    if (this.confirmado) throw new Error("El pedido ya está confirmado");
    this.raiseEvent(new PedidoConfirmado(id));
  }

  @ApplyEvent(PedidoCreado)
  aplicarCreacion(evento: PedidoCreado) {
    this.total = new TotalPedido(evento.totalCentimos);
  }

  @ApplyEvent(PedidoConfirmado)
  aplicarConfirmacion() {
    this.confirmado = true;
  }
}
```

To open the draft, I'd use `pedidos.create(id)`, call `crear(new TotalPedido(2590))` and finish with `pedidos.save(pedido)`. To confirm it later, the repository loads the history. At that moment the `@ApplyEvent` methods are executed, not `crear()` or `confirmar()`. That's why I wouldn't put any email, payment collection or call to another API in those methods: reading the order again should not repeat any of those things.

## CQRS: confirming and querying have different jobs

`ConfirmarPedido` expresses an intention that the domain can reject. `PedidoConfirmado` is the fact I store if the operation succeeds. By contrast, `ObtenerResumenPedido` only needs to answer what state and total the order has. That's the CQRS separation I'm interested in. I can use two handlers and a single database; I don't need to start with two services or two servers.

```typescript
import { Service } from "@xtaskjs/core";
import { CommandHandler, type ICommandHandler } from "@xtaskjs/cqrs";
import {
  InjectEventSourceRepository,
  type EventSourceRepository,
} from "@xtaskjs/event-source";

class ConfirmarPedido {
  constructor(public readonly id: string) {}
}

@Service()
@CommandHandler(ConfirmarPedido)
class ConfirmarPedidoHandler
  implements ICommandHandler<ConfirmarPedido, void> {
  constructor(
    @InjectEventSourceRepository(Pedido)
    private readonly pedidos: EventSourceRepository<Pedido>,
  ) {}

  async execute({ id }: ConfirmarPedido): Promise<void> {
    const pedido = await this.pedidos.load(id);
    pedido.confirmar();
    await this.pedidos.save(pedido);
  }
}
```

The controller hands the command to the `CommandBus`. The handler knows where to load and save the order, but the confirmation rule remains in the aggregate. When saving, the repository uses the version that was loaded as the expected version. If two requests read the same version and both attempt to confirm it, the second write should not replace the first: the store detects the conflict. Faced with that conflict, I would read again before deciding what to return to the client.

For reading, an `@EventSourceSubscriber` can maintain a `resumen_pedido` projection: on `PedidoCreado` it stores the amount and draft status; on `PedidoConfirmado` it changes the status. An `@QueryHandler(ObtenerResumenPedido)` reads this projection, without reconstructing the aggregate every time. If you update the projection in the background, an immediate query after confirmation may still see the draft. It's worth deciding what the interface displays during that interval.

![Order flow: the command changes the aggregate, the event is saved in the history and a subscriber updates the summary that the query reads.](/img/xtaskjs/xtaskjs-pedido-cqrs-event-sourcing.en.svg)

## What I would check before taking it to production

- **Persistence.** The default store in `@xtaskjs/event-source` lives in memory. For the history to survive a restart, I would configure a persistent store, for example `createTypeOrmEventStore`.
- **Publication.** In the current repository, events are stored first and then published. If publication fails, the order may have been confirmed anyway. If delivery is critical, I would design a recovery mechanism (for example a transactional *outbox*) and make the projection tolerate duplicates by event ID.
- **Replay.** I would test that order created plus order confirmed reconstructs the correct state; that confirming twice does not add a second event; and that I can rebuild the summary without triggering external effects. If I change an event's format or the validation rules applied during reconstruction, previous histories must remain readable.

If I only want to avoid invalid amounts, I stick with the value object. If screens start asking for data different from what I need to write, I separate commands and queries. I consider event sourcing when being able to reconstruct what happened justifies maintaining and evolving that history. For a CRUD application that only needs the current state, I would start with a table.

You can follow the pieces in the [value objects](https://github.com/xtaskjs/xtask/tree/main/packages/value-objects), [CQRS](https://github.com/xtaskjs/xtask/tree/main/packages/cqrs) and [event sourcing](https://github.com/xtaskjs/xtask/tree/main/packages/event-source) repositories. All articles are in the [xTaskJS series](/en/series/xtaskjs/).
