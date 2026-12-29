---
title: "xTaskJS (III): startup, from the kernel to the prebuilt manifest"
description: "Third article in the xTaskJS series: how the application starts, finds your classes without manual registration, and how I make startup fast using worker threads, lazy resolution and a prebuilt manifest."
date: 2026-11-28
author: "Xavi Rodríguez"
tags: ["xtaskjs", "typescript", "nodejs", "framework", "worker-threads", "performance", "open-source"]
categories: ["Projects", "xTaskJS"]
series: ["xTaskJS"]
cover:
  image: "img/xtaskjs/xtaskjs-logo.png"
  alt: "xTaskJS logo"
  relative: false
  draft: false
---
In the [previous article]({{< ref "2026-11-20-xtaskjs-02-el-contenedor-de-dependencias.en.md" >}}) we saw how the container registers and constructs a class. But I left a question hanging: if you never register your classes manually, how does the container know they exist?

Today I'll answer that. I'll explain what happens between running `node` and the application starting to listen for requests: the kernel, class scanning, worker threads, lazy resolution and the prebuilt manifest.

## What happens when you call `CreateApplication`

Remember the bootstrap file from the first article: a call to `CreateApplication` and little else. Internally, that function does the following, in this order:

- Creates the application lifecycle and sets up a global validation pipeline.
- Creates the Kernel with the options you pass in.
- Registers lifecycle events (`starting`, `ready`...).
- Boots the kernel (`kernel.boot`) and, when it finishes, makes the container accessible to the rest of the framework.
- Creates the HTTP adapter (`node:http`, Express or Fastify) and, if requested via `autoListen`, starts listening.

Here's the complete startup map. We'll go through it piece by piece throughout the article:

![Diagram of the xTaskJS startup process: CreateApplication, kernel.boot, manifest sources, autoloadFiles and HTTP adapter](/img/xtaskjs/xtaskjs-arranque.en.svg)

The kernel is the conductor of the startup orchestra. Its job is to construct the container and make sure it knows which classes exist. Everything else (routes, queues, bots) comes later, once the container is populated.

## How it finds your classes

The `Kernel.boot` method searches three places, provided they exist: your project's `src` and `packages` directories, and the code of the `common` package. In those directories, it performs two steps:

- Walk the directories and retain the `.ts` and `.js` files. It ignores `node_modules`, `.git`, `coverage`, `dist`, `build` and `out`, as well as `index`, `app`, `main`, `.d.ts` and `.test` / `.spec` files.
- Import each candidate file, see which classes it exports and, if any bears the note left by `@Service()`, `@Controller()` and friends (remember the previous article?), register it in the container.

That's the simple trick behind "nothing needs registering". The problem is the cost: importing a file is expensive because Node loads it, compiles it if necessary and executes everything inside it. If your project has 300 files and only 40 are components, importing all 300 is a waste of startup time.

## First optimisation: don't import what you don't need

Before importing anything, the container makes a cheap pass: read each file as text and look for markers like `@Service`, `@Controller`, `Component(`... If none appears, the file isn't imported at all.

I distribute these file reads across worker threads. It works like this:

- The file list is split into chunks, distributed in rounds among the workers.
- There is one worker per core (`availableParallelism()`), and you can change this with the `XTASK_SCAN_WORKERS` variable.
- Each worker reads its files, applies a regular expression and returns those that look like components.
- If a worker takes longer than five seconds or fails, the container doesn't complain: it returns to the usual behaviour and retains the original list.

That's a deliberate plan B. An optimisation that can break startup is not an optimisation.

Once the list is trimmed comes the second part: importing the remaining files. Here I don't use an unrestricted `Promise.all`, but a semaphore limiting the number of simultaneous imports (10 by default, or whatever you set in `XTASK_IMPORT_CONCURRENCY`). More parallelism is not always faster: in a small container or CI environment, too many imports at once saturate the disk and worsen the result.

One detail I like: imports happen in parallel, but registration takes place afterwards, in order, one at a time. The order of classes in the container does not depend on which file finished first, so startup is deterministic.

## Second optimisation: lazy resolution

We saw this in the previous article, but this is where it makes sense. With `resolutionStrategy: "lazy"` (the default), when the container constructs a class, it does not construct its dependencies: it gives it proxies that create them the first time they are used.

That does not mean nothing is instantiated at startup. Controllers, event handlers and runners are instantiated at startup because their routes and events need registering. What isn't constructed until required is everything hanging off them. In an application with many services used only on specific routes, the difference is noticeable.

The container also measures how long each component takes to instantiate. You can query it like this:

```typescript
const app = await CreateApplication({ autoListen: false });
const container = await app.getKernel().getContainer();

console.table(container.getInstantiationMetrics());
```

It returns, for each component, the number of instances created and how long they took on average and in total, sorted from slowest to fastest. If startup is slow, there's your culprit.

## Third optimisation: the manifest

However well you scan, the fastest option is not to scan at all. That's the idea of the manifest: a JSON file listing the project files, avoiding the need to walk directories every time the application starts.

The kernel looks for the list in this order:

| Order | Source | When used |
|---|---|---|
| 1 | `.xtask-manifest.prebuilt.json` (prebuilt) | By default with `NODE_ENV=production` |
| 2 | `.xtask-manifest.json` (cache) | If no prebuilt manifest exists |
| 3 | Full scan | If neither exists or they are invalid |

If a full scan is needed, it writes the cache when finished, so the next startup does not need it. If a manifest fails to load (for example because a file was deleted), the kernel treats it as invalid, warns through an event (`manifestCacheInvalid`) and tries the next option. The `manifestCacheHit`, `manifestCacheMiss` and `manifestCacheRebuilt` events let you see what happened.

To generate the prebuilt manifest during the build phase:

```typescript
import { prebuildManifest } from "@xtaskjs/core";

await prebuildManifest({ projectRoot: process.cwd() });
```

And if you want to force it (or disable it) independently of `NODE_ENV`:

```typescript
await CreateApplication({
  prebuiltManifest: { enabled: true },
});
```

A practical detail: the manifest is only valid if the scanning directories used to generate it match those used during startup exactly. Otherwise the kernel silently ignores it and falls back to scanning. This is why it's best generated from the project root.

## And in development: reload without restarting

In development (`NODE_ENV=development`), a watcher monitors your directories. When you change a file, only that file is re-imported and its classes registered again, without repeating the full scan or restarting the process. To bypass Node's module cache, the import includes a time parameter (`?xtaskHot=...`). A short 60 ms delay groups changes together, and the watcher emits events with metrics (`hotManifestUpdated`, `hotManifestReloadError`...).

<!-- TODO Xavi: real measurements would fit here. Run `XTASKJS_BENCH_WARMUP=5 XTASKJS_BENCH_ITERATIONS=20 XTASKJS_BENCH_NODE_ENV=production pnpm -C packages/core benchmark:startup` at the monorepo root, with and without a manifest, and add the table (mean, p50, p95). -->

## What I'm still missing

As in the previous article, while reviewing the code to write this I found things I'd rather tell you about myself:

- The component detector has gaps. The regular expression looks for `@Service`, `@Component`, `@Controller` and their calls, but it does not include `@Repository`: a file containing only a repository would not be detected. Nor does it recognise compiled JavaScript, where a decorator becomes something like `(0, core_1.Service)()` and matches none of the patterns (I checked by compiling a test class). If no files match, plan B imports them all and works; but if you scan compiled JavaScript and some files match for other reasons, classes could be missed. It's a real bug I need to fix.
- The manifest stores all `.ts` and `.js` files, not just components. That saves walking directories, but not discovery or imports, which still happen on each startup. The next logical step is to store only the files I already know contain components. (The prebuild result calls them `componentFiles`, and right now the name is misleading.)
- The `.xtask-manifest.json` cache doesn't notice new files. If you add a component and it doesn't appear, delete that file. This doesn't happen in development because the watcher updates it, and production uses the prebuilt manifest, regenerated on each build.
- I haven't yet seriously measured how much worker threads pay off. Starting workers also costs time, and in small projects it might not be worthwhile. There is a startup benchmark in the repository precisely to answer this with data rather than intuition.

I'd rather tell you this than give you a pretty table of improvements I haven't verified.

## What's next

We know how the application starts and how the container is populated. In the next article, "One core, three servers", we'll see how the same code works with `node:http`, Express and Fastify, and what it takes to make switching server a one-line change.

In the meantime, the code is on GitHub and the documentation at xtaskjs.io. If you try the benchmark on your machine, let me know what numbers you get. Remember that all the articles are being collected in the xTaskJS series.

What's next

We know how the application starts and how the container is populated. In the next article, "One core, three servers", we'll see how the same code works with `node:http`, Express and Fastify, and what it takes to make switching server a one-line change.

In the meantime, the code is on GitHub and the documentation at xtaskjs.io. If you try the benchmark on your machine, let me know what numbers you get. Remember that all the articles are being collected in the xTaskJS series.
