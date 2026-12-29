---
title: "xTaskJS (IV): one core, three servers"
description: "Fourth article in the xTaskJS series: how the same controller works with node:http, Express and Fastify, what the adapter does and what changes when choosing a server."
date: 2026-12-04
author: "Xavi Rodríguez"
tags: ["xtaskjs", "typescript", "nodejs", "framework", "http", "express", "fastify", "open-source"]
categories: ["Projects", "xTaskJS"]
series: ["xTaskJS"]
cover:
  image: "img/xtaskjs/xtaskjs-logo.png"
  alt: "xTaskJS logo"
  relative: false
draft: false
---
In the [previous article]({{< ref "2026-11-28-xtaskjs-03-el-arranque-del-kernel-al-manifiesto-precompilado.en.md" >}}) we saw what happens between running `node` and the application starting to listen. I stopped at exactly the point where `CreateApplication` creates the HTTP adapter.

Today we'll follow a request. The question is quite simple: if I already have a controller working with `node:http`, what would I need to change to serve it with Express or Fastify?

## Let's start with what does not change

I'll bring back `/health` from the [first article]({{< ref "2026-11-15-xtaskjs-01-por-que-un-framework-propio.en.md" >}}), removing the logger and the date so the responses are easy to compare:

```typescript
// src/health.controller.ts
import { Controller, Get } from "@xtaskjs/common";

@Controller("/")
export class HealthController {
  @Get("/health")
  check() {
    return { status: "ok" };
  }
}
```

Notice what the controller imports: two xTaskJS decorators. It doesn't talk to `IncomingMessage`, call `res.json()` or use `reply.send()`. It returns an object and someone takes care of sending it to the client. That's the trick.

## What the adapter does

The kernel discovers the controller and the lifecycle registers its routes. When `XTaskHttpApplication` is created, it passes the adapter a function via `registerRequestHandler`. This is the function the adapter must call when a request arrives.

![Three HTTP inputs (node:http, Express and Fastify) pass method, route, request and response to the same xTaskJS dispatcher, which invokes the controller.](/img/xtaskjs/xtaskjs-adaptadores-http.en.svg)

For `GET /health`, the journey looks like this:

1. The server receives the request. The adapter obtains the method and route and presents the request and response objects to the core in the format it expects.
2. The core looks up the route registered by the decorators and executes the controller. If any *pipes* are configured, they are part of that journey regardless of the server.
3. The controller returns `{ status: "ok" }`. The core decides that the response is JSON and writes through the response object. If headers have already been sent, it does not write again.

The contract is in [`packages/core/src/http/types.ts`](https://github.com/xtaskjs/xtask/blob/main/packages/core/src/http/types.ts). Removing the optional parts leaves three operations:

```typescript
interface HttpAdapter {
  readonly type: HttpAdapterType;
  registerRequestHandler(handler: HttpRequestHandler): void;
  listen(options: Required<HttpServerOptions>): Promise<void>;
  close(): Promise<void>;
}
```

The handler receives `(method, path, req, res)`. The adapter knows the server and how to open and close it; the handler knows the routes and how to invoke a controller. To see where the two meet, look at [`application.ts`](https://github.com/xtaskjs/xtask/blob/main/packages/core/src/http/application.ts).

## The same controller with three bootstrap configurations

The three examples are alternatives for the same `src/main.ts` in an xTaskJS project. Try them one at a time from the project root: they all use port 3000.

### 1. `node:http`: the one included in the core

```typescript
import { CreateApplication } from "@xtaskjs/core";

async function main() {
  await CreateApplication({
    adapter: "node-http",
    autoListen: true,
    server: { host: "127.0.0.1", port: 3000 },
  });
}

main().catch(console.error);
```

It's the default adapter and lives in `@xtaskjs/core`. It uses Node's `createServer`, prepares the route, query and request body, and calls the handler. There is no need to install Express or Fastify. I'd start here if I wanted to set up a small API and try the controllers.

### 2. Express: if you already have middleware

Install `npm install express @xtaskjs/express-http` (and `npm install -D @types/express` if your project does not already have the types).

```typescript
import express from "express";
import { CreateApplication } from "@xtaskjs/core";
import { ExpressAdapter } from "@xtaskjs/express-http";

async function main() {
  const server = express();
  // Si tienes middleware propio, puedes registrarlo aquí.
  await CreateApplication({
    adapter: new ExpressAdapter(server),
    autoListen: true,
    server: { host: "127.0.0.1", port: 3000 },
  });
}

main().catch(console.error);
```

The adapter mounts its entry point to the core as middleware using `app.use()`; its position in the chain matters. If you already use Express and want to reuse some of what you have, this is the one I'd try first. You can also use the shorthand `adapter: "express"` together with `adapterInstance: server`.

### 3. Fastify: if you want to make use of its plugins and hooks

Install `npm install fastify @xtaskjs/fastify-http`.

```typescript
import fastify from "fastify";
import { CreateApplication } from "@xtaskjs/core";
import { FastifyAdapter } from "@xtaskjs/fastify-http";

async function main() {
  const server = fastify();
  // Si tienes plugins o hooks propios, este es el sitio para configurarlos.
  await CreateApplication({
    adapter: new FastifyAdapter(server),
    autoListen: true,
    server: { host: "127.0.0.1", port: 3000 },
  });
}

main().catch(console.error);
```

Here the adapter mounts **a wildcard route** for the methods it registers and wraps `reply` so the core can write the response. Fastify receives the request, but xTaskJS still looks up `@Get("/health")`. This is an important detail: a native Fastify route is not registered for each decorator. As with Express, the shorthand is `adapter: "fastify"` with `adapterInstance: server`.

The test is the same in all three cases:

```bash
curl -i http://127.0.0.1:3000/health
```

Keep an eye on status code **200** and body **`{"status":"ok"}`**. Not all the headers need to match for the endpoint contract to be the same.

## When it stops being a one-line change

In the first article I said switching server meant changing one line. For a controller like the one above, that holds true: you don't touch it. In the bootstrap, the dependency and the instance you pass in do change. And as the application grows, differences emerge that are worth testing:

| If your application uses… | What I would review when switching |
|---|---|
| Express middleware or Fastify plugins | Where they are registered and their order of execution. I'd keep them in the bootstrap, outside the controller. |
| Request bodies and errors | That the formats your API accepts, size limits and error codes clients see remain as expected. |
| Views or static files | What the adapter offers and with what configuration. The views contract is optional; the `node:http` adapter does not render `view(...)`. |

With Fastify there's another temptation: treating its name as though it were already a performance result. The wildcard route still passes through the xTaskJS dispatcher. If choosing on performance grounds, I would measure the same route, with the same body and load, and look at p95 latency and errors as well as requests per second. A `/health` endpoint that responds only demonstrates that the wiring works.

## What's next

We now have a controller that can live independently of the server. In the next article I'll go to the other side of that boundary: **value objects, CQRS and event sourcing**, and what each looks like when used from an application.

In the meantime, the code is on [GitHub](https://github.com/xtaskjs/xtask) and the documentation at [xtaskjs.io](https://xtaskjs.io). If you test the same endpoint with all three servers and find a difference that surprises you, let me know. All the articles are in the [xTaskJS series](/en/series/xtaskjs/).
