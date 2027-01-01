---
title: "xTaskJS (VIII): testing, el runtime en memoria y los overrides de DI"
description: "Octavo artículo de la serie sobre xTaskJS: cómo probar servicios con un contenedor aislado en memoria, sustituir dependencias y verificar el ciclo de vida sin arrancar la aplicación."
date: 2027-01-01
author: "Xavi Rodríguez"
tags: ["xtaskjs", "typescript", "nodejs", "testing", "di", "inyeccion-de-dependencias", "tdd"]
categories: ["Proyectos", "xTaskJS"]
series: ["xTaskJS"]
cover:
  image: "img/xtaskjs/xtaskjs-logo.png"
  alt: "Logo de xTaskJS"
  relative: false
draft: false
---

En el [artículo anterior]({{< ref "2026-12-29-xtaskjs-07-seguridad-jwt-jwe-guards-throttling.md" >}}) protegí el panel de pedidos con JWT, roles y un límite de peticiones. El resumen ya no se calcula en cada consulta: tengo una proyección persistida que se actualiza en segundo plano. Ahora quiero probar qué ocurre cuando la consulto, tanto si contiene datos como si está vacía o falla la lectura.

Podría levantar PostgreSQL, Redis, RabbitMQ y el servidor HTTP cada vez que ejecuto una prueba. Pero para comprobar que el servicio pide el resumen del día correcto y no confunde un fallo con un total de cero euros, no necesito nada de eso. Tampoco quiero crear una ruta especial en producción para facilitarme los tests. En xTaskJS utilizo `@xtaskjs/testing` para montar únicamente las piezas que necesito y cambiar las dependencias externas.

![La aplicación usa el lector real de la proyección; el runtime de testing resuelve el mismo servicio con un lector sustituido, sin arrancar un servidor.](/img/xtaskjs/xtaskjs-testing-runtime.svg)

## El runtime en memoria no es otra aplicación HTTP

`Test.createTestingModule()` recibe una clase decorada con `@Module` de `@xtaskjs/testing`, o directamente un objeto con `imports` y `providers`. Al llamar a `compile()` recorre las importaciones, registra los proveedores y aplica los overrides en un contenedor nuevo. Las instancias se crean bajo demanda al resolver los tokens; compilar no significa que se hayan ejecutado todos los constructores.

No llamo a `CreateApplication()`. El runtime de testing no levanta por sí mismo un adaptador Express, Fastify o Node HTTP, ni arranca el scheduler o conecta los transportes de colas. Reutiliza metadatos de DI de xTaskJS, incluyendo los parámetros del constructor, `@Qualifier` y `@AutoWired`. Si un proveedor ejecuta código de red en su constructor o en un hook, sí podría abrir una conexión: el aislamiento no es una caja de seguridad.

En este ejemplo separo el lector de la proyección del servicio del panel. Uso céntimos para no volver a introducir decimales en los importes, y una fecha UTC fija para que el resultado no dependa de la hora a la que ejecute el test.

```typescript
import "reflect-metadata";
import assert from "node:assert/strict";
import { test } from "node:test";
import { Service, Qualifier, PostConstruct, PreDestroy } from "@xtaskjs/core";
import { Module, Test } from "@xtaskjs/testing";

type Summary = { confirmed: number; totalCents: number };
interface SummaryReader {
  read(day: string): Promise<Summary>;
}

const READER = "orders.summary.reader";
const DAY = "orders.summary.day";

@Service()
class SummaryService {
  constructor(
    @Qualifier(READER) private readonly reader: SummaryReader,
    @Qualifier(DAY) private readonly day: string,
  ) {}

  async execute(): Promise<Summary> {
    return this.reader.read(this.day);
  }
}

@Module({
  providers: [
    {
      provide: READER,
      useFactory: () => {
        throw new Error("Override the projection reader in tests");
      },
    },
  ],
})
class ProjectionTestModule {}

@Module({
  imports: [ProjectionTestModule],
  providers: [
    SummaryService,
    { provide: DAY, useValue: "2026-12-19" },
  ],
})
class OrdersTestModule {}
```

`SummaryReader` es un contrato de mi aplicación, no una API de xTaskJS. En producción enlazaría ese token al lector real de la proyección que utilicé en los artículos V y VI. Aquí lo registro con una factory que falla si alguien olvida sustituirla: no hay una base de datos escondida detrás de la prueba. Uso cadenas como tokens para los parámetros decorados con `@Qualifier`, que recibe una cadena en el core actual.

El módulo raíz importa el módulo de la proyección y declara el servicio. En esta versión del runtime, los proveedores importados se registran antes de los del módulo raíz en el mismo contenedor, y los overrides se registran al final. Hay un campo `exports` en los metadatos, pero no se aplica como una frontera de visibilidad en el runtime actual; no daría por probado el encapsulamiento de producción simplemente porque este módulo compile. Tampoco usaría dos proveedores distintos con la misma clave sin saber cuál la sustituye.

## useValue: sustituir una dependencia sin sustituir el servicio

Lo que me interesa probar es `SummaryService`, no escribir otro servicio que devuelva siempre el resultado esperado. Sustituyo únicamente el lector. Además de comprobar los datos, registro qué día le pide al repositorio, porque un test que valide solo el total podría pasar aunque esté consultando la fecha equivocada.

```typescript
test("reads the daily summary from the projection", async () => {
  const calls: string[] = [];
  const reader: SummaryReader = {
    async read(day) {
      calls.push(day);
      return { confirmed: 1, totalCents: 2590 };
    },
  };

  const moduleRef = await Test.createTestingModule(OrdersTestModule)
    .overrideProvider(READER).useValue(reader)
    .compile();

  try {
    const service = moduleRef.get(SummaryService);
    assert.deepEqual(await service.execute(), {
      confirmed: 1, totalCents: 2590,
    });
    assert.deepEqual(calls, ["2026-12-19"]);
  } finally {
    await moduleRef.close();
  }
});

test("does not turn a failed projection into an empty summary", async () => {
  const reader: SummaryReader = {
    async read() {
      throw new Error("Projection unavailable");
    },
  };
  const moduleRef = await Test.createTestingModule(OrdersTestModule)
    .overrideProvider(READER).useValue(reader)
    .compile();

  try {
    await assert.rejects(
      () => moduleRef.get(SummaryService).execute(),
      /Projection unavailable/,
    );
  } finally {
    await moduleRef.close();
  }
});
```

La primera prueba devuelve un pedido confirmado por 25,90 €. La segunda simula una caída de la proyección. No quiero que un fallo se convierta en un resumen con cero pedidos: esos ceros comunicarían un estado de negocio que no he podido comprobar. Dejo que el error se propague hasta la capa que deba decidir cómo responder.

`useValue` registra el objeto tal cual. No lo clona ni crea un mock automáticamente. El array de llamadas hace de pequeño spy; si necesito verificar invocaciones más complejas puedo emplear la herramienta de mocks de mi runner. Crearía un objeto nuevo en cada prueba si tiene estado mutable. Compartir la misma referencia entre dos módulos anularía parte del aislamiento que acabo de ganar.

## useClass: un doble con estado y ciclo de vida

Para un caso algo más completo utilizo una clase que implementa el mismo contrato. Así puedo probar cómo se comportan dos módulos y comprobar los hooks de xTaskJS sin depender de un reloj, un proceso o una conexión reales.

```typescript
@Service()
class EmptySummaryReader implements SummaryReader {
  reads = 0;
  started = false;
  stopped = false;

  @PostConstruct()
  start() { this.started = true; }

  @PreDestroy()
  stop() { this.stopped = true; }

  async read(): Promise<Summary> {
    this.reads++;
    return { confirmed: 0, totalCents: 0 };
  }
}

test("isolates two modules and runs their lifecycle hooks", async () => {
  const build = () => Test.createTestingModule(OrdersTestModule)
    .overrideProvider(READER).useClass(EmptySummaryReader)
    .compile();

  const first = await build();
  const second = await build();
  let a: EmptySummaryReader | undefined;
  let b: EmptySummaryReader | undefined;

  try {
    a = first.get<EmptySummaryReader>(READER);
    b = second.get<EmptySummaryReader>(READER);
    assert.equal(a.started, true);
    assert.equal(b.started, true);
    assert.notEqual(first.get(SummaryService), second.get(SummaryService));
    assert.notEqual(a, b);
    assert.equal(first.get(READER), a);
    assert.deepEqual(await first.get(SummaryService).execute(), {
      confirmed: 0, totalCents: 0,
    });
    assert.equal(a.reads, 1);
    assert.equal(b.reads, 0);
  } finally {
    try {
      await first.close();
    } finally {
      await second.close();
    }
  }

  assert.equal(a?.stopped, true);
  assert.equal(b?.stopped, true);
});
```

He compilado dos módulos a partir de la misma definición. Los dos resuelven `READER`, pero cada uno obtiene su propia instancia de `EmptySummaryReader`. Una consulta en el primero no cambia el contador del segundo. Dentro de un módulo, dos llamadas a `get` sobre el mismo proveedor singleton devuelven la misma instancia; si uso `@Service({ scope: "transient" })` o el ámbito transient del proveedor, cada resolución directa crea otra.

El runtime aplica `@PostConstruct` al instanciar una clase e incorpora su `@PreDestroy` a la lista de limpieza. `close()` recorre esas funciones en orden inverso al registro y limpia los mapas del contenedor. Los hooks de este ejemplo son síncronos: aunque `compile()` y `close()` devuelvan promesas, el runtime actual no espera el resultado de hooks asíncronos. Si un recurso requiere una limpieza asíncrona, la gestionaría de forma explícita en el test. Y no reutilizaría las referencias al módulo o sus instancias después de cerrarlo.

![Dos módulos de prueba usan la misma definición y el mismo token, pero resuelven lectores y contadores independientes.](/img/xtaskjs/xtaskjs-testing-isolation.svg)

## useFactory: construir el doble desde otras dependencias

A veces una clase o un objeto fijo se quedan cortos. Quiero preparar datos específicos para el test y construir el lector a partir de ellos, utilizando DI también para el doble. Para eso paso una factory y la lista de tokens que necesita.

```typescript
const FIXTURE = "orders.summary.fixture";

test("builds a reader from an injected fixture", async () => {
  const moduleRef = await Test.createTestingModule({
    imports: [OrdersTestModule],
    providers: [
      { provide: FIXTURE, useValue: { confirmed: 2, totalCents: 5180 } },
    ],
  })
    .overrideProvider(READER)
    .useFactory((fixture: Summary): SummaryReader => ({
      read: async () => ({ ...fixture }),
    }), [FIXTURE])
    .compile();

  try {
    const service = await moduleRef.resolve(SummaryService);
    assert.deepEqual(await service.execute(), {
      confirmed: 2, totalCents: 5180,
    });
  } finally {
    await moduleRef.close();
  }
});
```

La lista `[FIXTURE]` indica qué debe resolver el contenedor y en qué orden. La factory devuelve el lector de forma síncrona; su método `read` sí es asíncrono. No usaría una factory asíncrona esperando que el contenedor inyecte automáticamente su valor resuelto: en el runtime analizado la factory se invoca directamente. `resolve()` es una variante de `get()` que devuelve una promesa, no un mecanismo para inicializar de forma asíncrona todo el grafo.

| Override | Cuándo lo utilizaría |
|---|---|
| `useValue` | Un resultado concreto, un spy o un fallo controlado. |
| `useClass` | Un doble con comportamiento, estado o hooks propios. |
| `useFactory` | Construir el doble a partir de fixtures u otros tokens. |

Los tres sustituyen la dependencia que corresponda antes de construir el servicio. También se puede registrar un proveedor nuevo con un override; no es una comprobación de que el token existiese previamente. Por eso usaría el mismo token exportado por el código de la aplicación para evitar errores de escritura.

## Ejecutar las pruebas

Para reproducir el ejemplo en una carpeta vacía he usado estas versiones publicadas de xTaskJS y las herramientas TypeScript que soportan los decoradores y sus metadatos. En un proyecto que ya utiliza xTaskJS, conservaría las versiones compatibles del proyecto.

```bash
npm init -y
npm install @xtaskjs/core@1.1.0 @xtaskjs/testing@1.0.19 reflect-metadata@0.2.2
npm install -D typescript@5.9.3 ts-node@10.9.2 @types/node@22
```

Creo un `tsconfig.json` con los decoradores de TypeScript habilitados:

```json
{
  "compilerOptions": {
    "target": "ES2022",
    "module": "CommonJS",
    "esModuleInterop": true,
    "experimentalDecorators": true,
    "emitDecoratorMetadata": true,
    "strict": true
  }
}
```

Guardo juntos los cuatro bloques TypeScript anteriores, en el orden en que aparecen, en `orders-summary.spec.ts`. Uso `node:test` y `node:assert/strict`; el runtime de xTaskJS se ocupa de la DI y no obliga a utilizar un runner concreto.

```bash
npx ts-node orders-summary.spec.ts
```

He ejecutado ese fichero con Node.js 24.24.0, `@xtaskjs/core` 1.1.0 y `@xtaskjs/testing` 1.0.19: cuatro pruebas superadas y ningún fallo. La siguiente figura muestra el resultado medido, no una captura inventada.

![Resultado de la ejecución: cuatro pruebas superadas, sin fallos, saltos ni cancelaciones.](/img/xtaskjs/xtaskjs-testing-result.svg)

## Qué probaría fuera del runtime en memoria

Estas pruebas no necesitan un puerto ni las contraseñas de las bases de datos. Eso me permite ejecutarlas con frecuencia, pero no me dice si la aplicación completa está bien configurada. Yo separaría los niveles de esta forma:

| Qué quiero comprobar | Cómo lo probaría |
|---|---|
| Fecha, respuesta, errores y DI del servicio | Runtime en memoria con overrides. |
| Consulta SQL, transacciones y proyección persistida | Integración con una base de datos de pruebas. |
| Publicación y reintentos de colas, invalidación y TTL reales | Integración con RabbitMQ o Redis, según el adaptador. |
| JWT/JWE, guards, roles y respuesta 429 del artículo VII | Aplicación arrancada con su adaptador HTTP y peticiones reales. |
| Despliegue de la cadena completa del panel | Prueba de extremo a extremo con un entorno aislado. |

En particular, llamar directamente a `moduleRef.get(OrdersController).summary()` no ejecuta automáticamente los guards o el pipeline HTTP de xTaskJS. Una prueba así no demuestra que un usuario sin permisos reciba 403. Para demostrarlo debo probar la ruta a través del pipeline o de un servidor levantado en un entorno de pruebas.

En el repositorio está [25-testing_app](https://github.com/xtaskjs/xtask/tree/main/samples/25-testing_app), con otros ejemplos de inyección por propiedades, qualifiers, scopes y ciclo de vida. También están las [pruebas del propio paquete](https://github.com/xtaskjs/xtask/tree/main/packages/testing/test). He contrastado las APIs y los detalles del runtime con [el código de testing de xTaskJS](https://github.com/xtaskjs/xtask/tree/7b050a230d178bad8a25f06b90dbf670cc0db43c/packages/testing).

Me quedo con una idea: **quiero sustituir el acceso al exterior, no el código que estoy intentando probar**. Ahora puedo comprobar cómo responde el lector de pedidos sin configurar todo el sistema. Y cuando cambie la forma de persistir la proyección, debería poder mantener las pruebas del servicio y añadir las de integración del nuevo adaptador.

Tienes el código en [GitHub](https://github.com/xtaskjs/xtask), la documentación en [xtaskjs.io](https://xtaskjs.io) y el resto de artículos en la [serie xTaskJS](/series/xtaskjs/).
