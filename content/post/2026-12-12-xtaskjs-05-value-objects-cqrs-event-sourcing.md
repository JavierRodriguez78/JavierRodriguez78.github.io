---
title: "xTaskJS (V): value objects, CQRS y event sourcing"
description: "Quinto artículo de la serie sobre xTaskJS: seguimos un pedido desde la validación del importe hasta su historial de eventos y el modelo de lectura."
date: 2026-12-12
author: "Xavi Rodríguez"
tags: ["xtaskjs", "typescript", "nodejs", "ddd", "value-objects", "cqrs", "event-sourcing"]
categories: ["Proyectos", "xTaskJS"]
series: ["xTaskJS"]
cover:
  image: "img/xtaskjs/xtaskjs-logo.png"
  alt: "Logo de xTaskJS"
  relative: false
draft: false
---

En el [artículo anterior]({{< ref "2026-12-04-xtaskjs-04-un-nucleo-tres-servidores.md" >}}) seguí una petición hasta el controlador. Hoy me interesa lo que pasa después. Supón que tienes un pedido en borrador y que el cliente pulsa **Confirmar**. ¿Dónde compruebas el importe? ¿Quién decide si se puede confirmar? Y cuando vuelves a abrir el pedido, ¿de dónde sale lo que ves?

Voy a seguir el mismo pedido hasta el final. El ejemplo usa las APIs de xTaskJS, pero he quitado el controlador, el arranque y la base de datos de lectura para que se vea qué hace cada pieza.

## El importe: ponle nombre a la regla

En el JSON del pedido aparece `totalCentimos: 2590`. Con `number` puedes pasarte ese dato de un lado a otro, pero TypeScript te deja hacer exactamente lo mismo con `-1` o `2.5`. En este ejemplo todos los pedidos se cobran en euros y el total tiene que ser un número entero de céntimos, mayor que cero.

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

Los dos objetos representan el mismo importe, aunque sean instancias distintas. Fíjate también en la frontera: el dominio recibe un `TotalPedido`, pero el evento puede guardar un número. La comprobación de que el JSON de entrada tiene el tipo esperado sigue correspondiendo al borde de la aplicación. Si mañana aceptara varias divisas, la moneda tendría que formar parte del valor y de su igualdad.

## El pedido recuerda cómo llegó hasta aquí

Podría guardar una fila con estado `confirmado` y resolver el caso de uso. Si necesito que el historial sea la fuente de verdad, guardo en cambio dos hechos: `PedidoCreado` y `PedidoConfirmado`. Una consulta que devuelve el estado actual podrá apoyarse en una tabla, pero el agregado recupera su estado aplicando esos hechos en orden.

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

Para abrir el borrador usaría `pedidos.create(id)`, llamaría a `crear(new TotalPedido(2590))` y terminaría con `pedidos.save(pedido)`. Para confirmarlo más tarde, el repositorio carga el historial. En ese momento se ejecutan los métodos `@ApplyEvent`, no `crear()` ni `confirmar()`. Por eso no pondría en esos métodos ningún correo, cobro ni llamada a otra API: volver a leer el pedido no debería repetir nada de eso.

## CQRS: confirmar y consultar tienen trabajos distintos

`ConfirmarPedido` expresa una intención que el dominio puede rechazar. `PedidoConfirmado` es el hecho que guardo si la operación sale bien. `ObtenerResumenPedido`, en cambio, solo necesita responder qué estado y qué total tiene el pedido. Esa es la separación que me interesa de CQRS. Puedo usar dos manejadores y una sola base de datos; no necesito empezar con dos servicios ni dos servidores.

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

El controlador entrega el comando al `CommandBus`. El manejador sabe dónde cargar y guardar el pedido, pero la regla de confirmación sigue en el agregado. Al guardar, el repositorio usa la versión que se cargó como versión esperada. Si dos peticiones leen la misma versión y las dos intentan confirmar, la segunda escritura no debe reemplazar la primera: el almacén detecta el conflicto. Ante ese conflicto, volvería a leer antes de decidir qué devolver al cliente.

Para la lectura, un `@EventSourceSubscriber` puede mantener una proyección `resumen_pedido`: con `PedidoCreado` guarda el importe y el estado borrador; con `PedidoConfirmado` cambia el estado. Un `@QueryHandler(ObtenerResumenPedido)` lee esa proyección, sin reconstruir el agregado cada vez. Si actualizas la proyección en segundo plano, tras confirmar puede que una consulta inmediata aún vea el borrador. Conviene decidir qué muestra la interfaz durante ese intervalo.

![Flujo de un pedido: el comando modifica el agregado, el evento se guarda en el historial y un suscriptor actualiza el resumen que lee la consulta.](/img/xtaskjs/xtaskjs-pedido-cqrs-event-sourcing.svg)

## Lo que comprobaría antes de llevarlo a producción

- **Persistencia.** El almacén por defecto de `@xtaskjs/event-source` vive en memoria. Para que el historial sobreviva a un reinicio, configuraría un almacén persistente, por ejemplo `createTypeOrmEventStore`.
- **Publicación.** En el repositorio actual, primero se guardan los eventos y después se publican. Si falla la publicación, el pedido puede haber quedado confirmado igualmente. Si la entrega es crítica, diseñaría una recuperación (por ejemplo, un *outbox* transaccional) y haría que la proyección tolere duplicados por ID de evento.
- **Reproducción.** Probaría que pedido creado más pedido confirmado reconstruye el estado correcto; que confirmar dos veces no añade un segundo evento; y que puedo reconstruir el resumen sin disparar efectos externos. Si cambio el formato de un evento o las reglas de validación que aplica al reconstruir, los historiales anteriores tienen que seguir siendo legibles.

Si solo quiero evitar importes inválidos, me quedo con el value object. Si las pantallas empiezan a pedir datos distintos de los que necesito para escribir, separo comandos y consultas. Me planteo event sourcing cuando poder reconstruir lo que pasó justifica mantener y evolucionar ese historial. Para un CRUD que solo necesita el estado actual, empezaría con una tabla.

Puedes seguir las piezas en los repositorios de [value objects](https://github.com/xtaskjs/xtask/tree/main/packages/value-objects), [CQRS](https://github.com/xtaskjs/xtask/tree/main/packages/cqrs) y [event sourcing](https://github.com/xtaskjs/xtask/tree/main/packages/event-source). Todos los artículos están en la [serie xTaskJS](/series/xtaskjs/).

