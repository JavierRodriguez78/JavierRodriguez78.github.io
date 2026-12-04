---
title: "xTaskJS (IV): un núcleo, tres servidores"
description: "Cuarto artículo de la serie sobre xTaskJS: cómo el mismo controlador funciona con node:http, Express y Fastify, qué hace el adaptador y qué cambia al elegir servidor."
date: 2026-12-04
author: "Xavi Rodríguez"
tags: ["xtaskjs", "typescript", "nodejs", "framework", "http", "express", "fastify", "open-source"]
categories: ["Proyectos", "xTaskJS"]
series: ["xTaskJS"]
cover:
  image: "img/xtaskjs/xtaskjs-logo.png"
  alt: "Logo de xTaskJS"
  relative: false
draft: false
---

En el [artículo anterior]({{< ref "2026-11-28-xtaskjs-03-el-arranque-del-kernel-al-manifiesto-precompilado.md" >}}) vimos qué pasa desde que ejecutas `node` hasta que la aplicación empieza a escuchar. Me quedé justo en el momento en que `CreateApplication` crea el adaptador HTTP.

Hoy vamos a seguir una petición. La pregunta es bastante sencilla: si ya tengo un controlador funcionando con `node:http`, ¿qué tendría que tocar para servirlo con Express o con Fastify?

## Empezamos por lo que no cambia

Voy a recuperar el `/health` del [primer artículo]({{< ref "2026-11-15-xtaskjs-01-por-que-un-framework-propio.md" >}}), quitándole el logger y la fecha para que sea fácil comparar las respuestas:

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

Fíjate en lo que importa el controlador: dos decoradores de xTaskJS. No habla con `IncomingMessage`, no llama a `res.json()` ni usa `reply.send()`. Devuelve un objeto y alguien se encarga de mandarlo al cliente. Ahí está el truco.

## Qué hace el adaptador

El kernel descubre el controlador y el ciclo de vida registra sus rutas. Cuando se crea `XTaskHttpApplication`, esta le pasa al adaptador una función con `registerRequestHandler`. Es la función que debe llamar cuando le llegue una petición.

![Tres entradas HTTP (node:http, Express y Fastify) entregan método, ruta, petición y respuesta al mismo despachador de xTaskJS, que invoca el controlador.](/img/xtaskjs/xtaskjs-adaptadores-http.svg)

Para `GET /health`, el recorrido queda así:

1. El servidor recibe la petición. El adaptador obtiene el método y la ruta y presenta al núcleo los objetos de petición y respuesta en el formato que espera.
2. El núcleo busca la ruta registrada por los decoradores y ejecuta el controlador. Si hay *pipes* configurados, forman parte de ese recorrido, independientemente del servidor.
3. El controlador devuelve `{ status: "ok" }`. El núcleo decide que la respuesta es JSON y escribe a través del objeto de respuesta. Si ya se enviaron las cabeceras, no vuelve a escribir.

El contrato está en [`packages/core/src/http/types.ts`](https://github.com/xtaskjs/xtask/blob/main/packages/core/src/http/types.ts). Quitando las partes opcionales, tiene tres operaciones:

```typescript
interface HttpAdapter {
  readonly type: HttpAdapterType;
  registerRequestHandler(handler: HttpRequestHandler): void;
  listen(options: Required<HttpServerOptions>): Promise<void>;
  close(): Promise<void>;
}
```

El manejador recibe `(method, path, req, res)`. El adaptador conoce el servidor y cómo abrirlo y cerrarlo; el manejador conoce las rutas y cómo invocar un controlador. Para ver dónde se juntan las dos cosas, el fichero es [`application.ts`](https://github.com/xtaskjs/xtask/blob/main/packages/core/src/http/application.ts).

## El mismo controlador con tres arranques

Los tres ejemplos son alternativas para el mismo `src/main.ts` de un proyecto xTaskJS. Prueba uno cada vez desde la raíz del proyecto: todos usan el puerto 3000.

### 1. `node:http`: el que viene con el núcleo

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

Es el adaptador por defecto y vive en `@xtaskjs/core`. Usa `createServer` de Node, prepara la ruta, la *query* y el cuerpo de la petición y llama al manejador. No hay que instalar Express ni Fastify. Yo empezaría por aquí si lo que quiero es levantar una API pequeña y probar los controladores.

### 2. Express: si ya tienes middleware

Instala `npm install express @xtaskjs/express-http` (y `npm install -D @types/express` si tu proyecto aún no tiene los tipos).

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

El adaptador monta su entrada al núcleo como middleware con `app.use()`; la posición en la cadena importa. Si ya usas Express y quieres aprovechar parte de lo que tienes, este es el primero que probaría. También puedes usar el atajo `adapter: "express"` junto con `adapterInstance: server`.

### 3. Fastify: si quieres aprovechar sus plugins y hooks

Instala `npm install fastify @xtaskjs/fastify-http`.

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

Aquí el adaptador monta **una ruta comodín** para los métodos que registra y envuelve `reply` para que el núcleo pueda escribir la respuesta. Fastify recibe la petición, pero la búsqueda del `@Get("/health")` la sigue haciendo xTaskJS. Es un detalle importante: no se registra una ruta nativa de Fastify por cada decorador. El atajo, igual que con Express, es `adapter: "fastify"` con `adapterInstance: server`.

Y la prueba es la misma en los tres casos:

```bash
curl -i http://127.0.0.1:3000/health
```

Quédate con el código **200** y el cuerpo **`{"status":"ok"}`**. No hace falta que coincidan todas las cabeceras para que el contrato de ese endpoint sea el mismo.

## Cuándo deja de ser cambiar una línea

En el primer artículo dije que cambiar de servidor era cambiar una línea. Para un controlador como el de arriba, la idea se cumple: no lo tocas. En el arranque sí cambian la dependencia y la instancia que pasas. Y a poco que la aplicación crezca, aparecen diferencias que conviene probar:

| Si tu aplicación usa… | Qué revisaría al cambiar |
|---|---|
| Middleware de Express o plugins de Fastify | Dónde se registran y en qué orden actúan. Los dejaría en el arranque, fuera del controlador. |
| Cuerpos de petición y errores | Que los formatos que acepta tu API, los límites de tamaño y los códigos de error que ven los clientes sigan siendo los que esperas. |
| Vistas o ficheros estáticos | Qué ofrece tu adaptador y con qué configuración. El contrato de vistas es opcional; el adaptador de `node:http` no renderiza `view(...)`. |

Y con Fastify hay otra tentación: utilizar su nombre como si ya fuera un resultado de rendimiento. La ruta comodín sigue pasando por el despachador de xTaskJS. Si tuviera que elegir por rendimiento, mediría la misma ruta, con el mismo cuerpo y la misma carga, y miraría la latencia p95 y los errores, además de las peticiones por segundo. Un `/health` que responde solo demuestra que el cableado funciona.

## Lo que viene

Ya tenemos un controlador que puede vivir al margen del servidor. En el siguiente artículo me voy al otro lado de esa frontera: **value objects, CQRS y event sourcing**, y qué pinta tiene cada uno cuando los usas desde una aplicación.

Mientras tanto, tienes el código en [GitHub](https://github.com/xtaskjs/xtask) y la documentación en [xtaskjs.io](https://xtaskjs.io). Si pruebas el mismo endpoint con los tres servidores y encuentras alguna diferencia que te sorprenda, cuéntamela. Todos los artículos están en la [serie xTaskJS](/series/xtaskjs/).
