---
title: "xTaskJS (I): why I wrote my own Node.js framework"
description: "First article in the xTaskJS series: where it came from, what problem it aims to solve and what a minimal application looks like."
date: 2026-11-15
author: "Xavi Rodríguez"
tags: ["xtaskjs", "typescript", "nodejs", "framework", "dependency-injection", "open-source"]
categories: ["Projects", "xTaskJS"]
series: ["xTaskJS"]
cover:
  image: "img/xtaskjs/xtaskjs-logo.png"
  alt: "xTaskJS logo"
  relative: false
draft: false
---
In 2021 I published an [application skeleton with TypeScript, Inversify and TypeORM]({{< ref "2021-12-11-Skeletor-typescript-DDD.en.md" >}}) on this blog and ended the article by saying I would like to update it and help it grow.

Four years later, that idea has become something much bigger: **xTaskJS**, a Node.js framework written in TypeScript, with its own dependency injection container, 21 packages published on npm, a CLI and nearly thirty sample applications.

This article starts a series in which I'll explain how it works internally, the decisions I've made and what I've learnt along the way.

## Why another framework?

- First, I wanted to understand how frameworks like NestJS, Symfony and Spring Boot work internally.
- Second, after trying different frameworks in different languages, I wanted to bring the best of each together in my own framework, allowing me to build applications with the benefits each offers.
- Finally, xTaskJS is a play on words: Task for all the tasks you can build, and JS for its Node.js foundations.

The short answer is that I wanted to really understand what lies beneath an `@Controller()`.

I've worked with dependency containers for years, in both PHP and Node.js, always from the user's side: declare a class, add a decorator and it "magically" appears instantiated wherever you need it. Writing the container, class scanner and application lifecycle is the best way I know to make that magic stop being magic.

The longer answer has to do with the things I missed:

- A component model close to Spring's: `@Service()`, `@Repository()`, `@Controller()`, `@AutoWired()`, `@Qualifier()`, `@PostConstruct()` and `@PreDestroy()`.
- Automatic class discovery, without manually registering every provider in a module.
- Freedom to choose the HTTP server: bare `node:http`, Express or Fastify, by changing one line.
- Architectural building blocks such as CQRS, event sourcing and value objects available as official packages rather than things each project reinvents.

## What it looks like

This is a complete application. A bootstrap file:

```typescript
import { CreateApplication } from "@xtaskjs/core";

async function main() {
  await CreateApplication({
    adapter: "node-http",
    autoListen: true,
    server: { host: "127.0.0.1", port: 3000 },
  });
}

main().catch((err) => {
  console.error("Error starting the application:", err);
});
```

And a controller:

```typescript
import { Controller, Get, Logger } from "@xtaskjs/common";

@Controller("/")
export class HealthController {
  constructor(private logger: Logger) {}

  @Get("/health")
  check() {
    this.logger.info("Health check endpoint called");
    return { status: "ok", timestamp: new Date().toISOString() };
  }
}
```

There's nowhere that registers `HealthController` or specifies where `Logger` comes from. The framework scans the project, finds the decorated classes, builds the dependency graph and mounts the routes.

Exactly how it does this is the subject of the next article.

## The ecosystem

xTaskJS is not a single repository, but four pieces:

| Project | What it is |
|---|---|
| [xtask](https://github.com/xtaskjs/xtask) | Monorepo with the runtime, official packages and examples |
| `@xtaskjs/cli` | CLI with `create`, `generate`, `add` and `cache` |
| `typescript-starter` | Template downloaded by `xtask create` |
| [xtaskjs.io](https://xtaskjs.io) | Documentation website, built with the framework itself |

Within the monorepo, packages are grouped more or less like this:

| Area | Packages |
|---|---|
| Core | `core`, `common`, `config` |
| HTTP | `express-http`, `fastify-http`, `validation`, `throttler`, `socket-io` |
| Data | `typeorm`, `cache` |
| Architecture | `value-objects`, `cqrs`, `event-source` |
| Infrastructure | `queues`, `scheduler`, `mailer`, `security`, `internationalization` |
| Integrations | `bots`, `mcp` |
| Quality | `testing` |

Everything is managed with `pnpm` and `turbo`, and published under an MIT licence.

## How it has grown

The first commit was on 27 December 2025. Since then, the order in which the pieces have appeared says quite a lot about how a framework is built:

- **December 2025**: monorepo structure and first releases.
- **February 2026**: HTTP controllers and decorators.
- **March 2026**: the busiest month. Express and Fastify adapters, JWT and JWE security, mailer, validation, internationalisation, scheduler, cache, queues, value objects and CQRS.
- **April 2026**: event sourcing, Socket.IO and throttling.
- **May 2026**: startup performance (parallel scanning with worker threads, lazy container resolution and prebuilt production manifest), configurable logger, migrations, bots, CI and the validation package.
- **June 2026**: MCP server with decorators.

First, the things needed to respond to a request; then everything a real application needs around it; and only when there was enough code for it to be noticeable, performance.

<!-- TODO Xavi: an anecdote would fit here: which package was hardest, what you had to rewrite, what you would do differently. -->

## What's coming in the series

All articles will appear together in the [xTaskJS series](/en/series/xtaskjs/). Here's the plan, which will probably change along the way:

1. **Why write my own framework** (this article).
2. **The dependency container**: decorators, metadata, stereotypes and lifecycle.
3. **Startup**: kernel, class scanning and how to reduce startup time with worker threads, lazy resolution and a prebuilt manifest.
4. **One core, three servers**: the adapters for `node:http`, Express and Fastify.
5. **Value objects, CQRS and event sourcing** as framework packages.
6. **Queues, scheduler and caching**: memory, RabbitMQ and Redis.
7. **Security**: JWT, JWE, guards and throttling.
8. **Testing**: an in-memory runtime for overriding dependencies.
9. **Bots and MCP**: Telegram, Slack, WhatsApp and MCP servers with decorators.
10. **Maintaining 21 packages as one person**: monorepo, versioning, npm publishing and CI.

If you'd like to try it in the meantime, the code is on [GitHub](https://github.com/xtaskjs/xtask) and the documentation is at [xtaskjs.io](https://xtaskjs.io).
