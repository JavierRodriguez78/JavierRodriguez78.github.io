---
title: "xTaskJS (VIII): testing, the in-memory runtime and DI overrides"
description: "The eighth article in the xTaskJS series: how to test services in an isolated in-memory container, replace dependencies and verify lifecycle hooks without starting the application."
date: 2027-01-01
author: "Xavi Rodríguez"
tags: ["xtaskjs", "typescript", "nodejs", "testing", "di", "dependency-injection", "tdd"]
categories: ["Projects", "xTaskJS"]
series: ["xTaskJS"]
cover:
  image: "img/xtaskjs/xtaskjs-logo.png"
  alt: "xTaskJS logo"
  relative: false
draft: false
---

In the [previous article]({{< ref "2026-12-29-xtaskjs-07-seguridad-jwt-jwe-guards-throttling.en.md" >}}), I protected the orders dashboard with JWT, roles and a rate limit. The summary is no longer calculated on every request: I have a persisted projection updated in the background. Now I want to test what happens when I read it, whether it contains data, is empty or the read fails.

I could start PostgreSQL, Redis, RabbitMQ and the HTTP server every time I run a test. But to check that the service requests the summary for the right day and does not mistake a failure for a total of zero euros, I need none of that. Nor do I want a special production route just to make testing easier. In xTaskJS I use `@xtaskjs/testing` to assemble only the pieces I need and replace external dependencies.

![The application uses the real projection reader; the testing runtime resolves the same service with a replacement reader, without starting a server.](/img/xtaskjs/xtaskjs-testing-runtime.en.svg)

## The in-memory runtime is not another HTTP application

`Test.createTestingModule()` takes a class decorated with `@Module` from `@xtaskjs/testing`, or an object containing `imports` and `providers`. Calling `compile()` traverses the imports, registers providers and applies overrides in a new container. Instances are created on demand when tokens are resolved; compiling does not mean every constructor has run.

I do not call `CreateApplication()`. The testing runtime does not itself start an Express, Fastify or Node HTTP adapter, start the scheduler or connect queue transports. It reuses xTaskJS DI metadata, including constructor parameters, `@Qualifier` and `@AutoWired`. A provider that performs network operations in its constructor or a hook could still open a connection: isolation is not a security sandbox.

In this example I separate the projection reader from the dashboard service. I use cents to avoid introducing decimal amounts again, and a fixed UTC date so the result does not depend on the time I run the test.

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

`SummaryReader` is a contract in my application, not an xTaskJS API. In production I would bind that token to the real projection reader from articles V and VI. Here I register a factory that fails if somebody forgets to replace it: there is no database hidden behind the test. I use strings as tokens for parameters decorated with `@Qualifier`, which takes a string in the current core.

The root module imports the projection module and declares the service. In this version of the runtime, imported providers are registered before root-module providers in the same container, with overrides registered last. Metadata has an `exports` field, but the current runtime does not enforce it as a visibility boundary; I would not assume production encapsulation has been tested merely because this module compiles. Nor would I use two different providers with the same key without knowing which replaces the other.

## useValue: replacing a dependency without replacing the service

What I want to test is `SummaryService`, not write another service that always returns the expected result. I replace only the reader. As well as checking the data, I record which day it asks the repository for, because a test that checks only the total might pass even if the wrong date is being queried.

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

The first test returns one confirmed order for €25.90. The second simulates a projection outage. I do not want a failure to become a summary with zero orders: those zeroes would communicate a business state I have not been able to verify. I let the error propagate to the layer responsible for deciding how to respond.

`useValue` registers the object as it is. It does not clone it or automatically create a mock. The calls array acts as a small spy; if I need to verify more elaborate invocations I can use my runner's mocking tool. I would create a new object for each test if it has mutable state. Sharing the same reference between two modules would undermine some of the isolation I have just gained.

## useClass: a double with state and a lifecycle

For a slightly more involved case I use a class implementing the same contract. This allows me to test how two modules behave and check xTaskJS lifecycle hooks without depending on a real clock, process or connection.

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

I have compiled two modules from the same definition. Both resolve `READER`, but each obtains its own `EmptySummaryReader` instance. A query in the first does not change the second's counter. Within one module, two calls to `get` for the same singleton provider return the same instance; if I use `@Service({ scope: "transient" })` or the provider's transient scope, each direct resolution creates another.

The runtime applies `@PostConstruct` when instantiating a class and adds its `@PreDestroy` hook to the cleanup list. `close()` traverses those functions in reverse registration order and clears the container's maps. The hooks in this example are synchronous: although `compile()` and `close()` return promises, the current runtime does not await asynchronous hooks. If a resource requires asynchronous cleanup, I would manage it explicitly in the test. I would also avoid reusing references to the module or its instances after closing it.

![Two testing modules use the same definition and token, but resolve independent readers and counters.](/img/xtaskjs/xtaskjs-testing-isolation.en.svg)

## useFactory: building the double from other dependencies

Sometimes a class or fixed object is not quite enough. I want to prepare specific test data and build the reader from it, using DI for the double as well. To do that I supply a factory and a list of the tokens it needs.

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

The list `[FIXTURE]` tells the container what to resolve and in which order. The factory returns the reader synchronously; its `read` method is asynchronous. I would not use an asynchronous factory expecting the container to inject its resolved value automatically: in the runtime examined, the factory is called directly. `resolve()` is a promise-returning variant of `get()`, not a mechanism for asynchronously initialising the entire graph.

| Override | When I would use it |
|---|---|
| `useValue` | A particular result, a spy or a controlled failure. |
| `useClass` | A double with behaviour, state or its own hooks. |
| `useFactory` | Building the double from fixtures or other tokens. |

All three replace the relevant dependency before the service is constructed. An override can also register a new provider; it does not check whether the token previously existed. I would therefore use the same token exported by the application code to avoid typing mistakes.

## Running the tests

To reproduce the example in an empty directory I used these published versions of xTaskJS and the TypeScript tools that support decorators and their metadata. In a project already using xTaskJS, I would retain the project's compatible versions.

```bash
npm init -y
npm install @xtaskjs/core@1.1.0 @xtaskjs/testing@1.0.19 reflect-metadata@0.2.2
npm install -D typescript@5.9.3 ts-node@10.9.2 @types/node@22
```

I create a `tsconfig.json` with TypeScript decorators enabled:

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

I save the four TypeScript blocks above together, in the order they appear, in `orders-summary.spec.ts`. I use `node:test` and `node:assert/strict`; the xTaskJS runtime takes care of DI without requiring a particular test runner.

```bash
npx ts-node orders-summary.spec.ts
```

I ran that file using Node.js 24.24.0, `@xtaskjs/core` 1.1.0 and `@xtaskjs/testing` 1.0.19: four tests passed and none failed. The following figure shows the measured result, not a fabricated screenshot.

![Execution result: four tests passed, with no failures, skips or cancellations.](/img/xtaskjs/xtaskjs-testing-result.en.svg)

## What I would test outside the in-memory runtime

These tests need neither a port nor database passwords. That lets me run them frequently, but it does not tell me whether the complete application is configured correctly. I would separate the levels like this:

| What I want to check | How I would test it |
|---|---|
| The service's date, response, errors and DI | In-memory runtime with overrides. |
| SQL queries, transactions and the persisted projection | Integration with a test database. |
| Queue publishing and retries, real invalidation and TTL | Integration with RabbitMQ or Redis, depending on the adapter. |
| JWT/JWE, guards, roles and article VII's 429 response | Running application with its HTTP adapter and real requests. |
| Deployment of the entire dashboard flow | End-to-end test in an isolated environment. |

In particular, calling `moduleRef.get(OrdersController).summary()` directly does not automatically execute xTaskJS guards or the HTTP pipeline. Such a test does not demonstrate that a user without permission receives 403. To demonstrate that I need to test the route through the pipeline or through a server started in a test environment.

The repository contains [25-testing_app](https://github.com/xtaskjs/xtask/tree/main/samples/25-testing_app), with more examples of property injection, qualifiers, scopes and lifecycle hooks. There are also [the package's own tests](https://github.com/xtaskjs/xtask/tree/main/packages/testing/test). I checked the APIs and runtime details against [the xTaskJS testing source](https://github.com/xtaskjs/xtask/tree/7b050a230d178bad8a25f06b90dbf670cc0db43c/packages/testing).

The idea I take away is that **I want to replace access to the outside world, not the code I am trying to test**. I can now check how the orders reader responds without configuring the entire system. And when I change how the projection is persisted, I should be able to keep the service tests and add integration tests for the new adapter.

You can find the code on [GitHub](https://github.com/xtaskjs/xtask), the documentation at [xtaskjs.io](https://xtaskjs.io) and the remaining articles in the [xTaskJS series](/en/series/xtaskjs/).
