---
title: "xTaskJS (II): the dependency container"
description: "Second article in the xTaskJS series: how the dependency injection container works internally, with decorators, metadata, stereotypes and lifecycle."
date: 2026-11-20
author: "Xavi Rodríguez"
tags: ["xtaskjs", "typescript", "nodejs", "framework", "dependency-injection", "decorators", "open-source"]
categories: ["Projects", "xTaskJS"]
series: ["xTaskJS"]
cover:
  image: "img/xtaskjs/xtaskjs-logo.png"
  alt: "xTaskJS logo"
  relative: false
draft: false
---
In the [previous article]({{< ref "2026-11-15-xtaskjs-01-por-que-un-framework-propio.en.md" >}}) I explained why I decided to write my own framework. I said I wanted to really understand what lies beneath an `@Controller()`. Today it's time to look under the bonnet.

Let's start with the heart of it: **the dependency container**. Almost everything else in xTaskJS (controllers, queues, CQRS, bots...) relies on it. The good thing is that it isn't as big as it seems: roughly 850 lines spread across a few files in `packages/core/src/di`.

| File | What it does |
|---|---|
| `component.ts` | The base `@Component` decorator and reading its metadata |
| `stereotypes.ts` | `@Service`, `@Controller` and `@Repository` |
| `autowired.ts` | `@AutoWired` for property injection |
| `qualifier.ts` | `@Qualifier` to choose a dependency by name |
| `lifecycle.ts` | `@PostConstruct` and `@PreDestroy` |
| `container.ts` | The container: registration, resolution and destruction |

## A decorator isn't magic; it just leaves a note

The first thing to get out of your head is that `@Service()` "does something". It does not register anything or create an instance. All it does is **leave a note attached to the class**, using `reflect-metadata`:

```typescript
const COMPONENT_KEY = Symbol("xtaskjs:component");

export function Component(options: ComponentOptions = {}) {
  return function (target: any) {
    Reflect.defineMetadata(COMPONENT_KEY, options, target);
  };
}
```

That's it. The class is marked with its options (`scope`, `name`, `type`...) and later the container reads that note and decides what to do with it. Separating *marking* from *acting* is the most important idea in the article: decorators just declare; the container is in charge.

There's a second trick, provided by the compiler. With `emitDecoratorMetadata` enabled in `tsconfig`, TypeScript automatically records the type of each constructor parameter on every decorated class. Thanks to that, the container knows, without you telling it, that this service needs an `ApiClient`:

```typescript
@Service()
class UserService {
  constructor(private readonly apiClient: ApiClient) {}
}
```

If you don't enable `experimentalDecorators` and `emitDecoratorMetadata`, this won't work. Later I'll tell you why that makes me slightly uneasy.

## Stereotypes: Service, Controller and Repository

All three are syntactic sugar over `@Component`. The only thing they add is a `type` label:

```typescript
export const Service = (options = {}) =>
  Component({ ...options, type: "service" });

export const Controller = (options = {}) =>
  Component({ ...options, type: "controller" });

export const Repository = (options = {}) =>
  Component({ ...options, type: "repository" });
```

I come from Spring and Symfony, where this distinction communicates the intention of the code: a `@Repository` interacts with data, a `@Service` contains business logic.

But let me be completely honest: **today the container treats all three exactly the same**. The `type` is a label for people reading the code and for other packages. What makes a controller special is the routing metadata from `@xtaskjs/common`, which is collected by the HTTP server rather than the container.

## How a class is registered and constructed

When the container registers a class, **it does not instantiate it**. It stores a *provider*: a function that knows how to construct it when somebody asks for it. When it is requested, the following happens:

1. Check that the class is not already being constructed. If it is, there is a circular dependency and an error is thrown with the complete chain, such as `Circular dependency detected: A -> B -> A`.
2. Read the constructor types and resolve each dependency.
3. Call `new` with everything it needs.
4. Inject the properties marked with `@AutoWired`.
5. Run `@PostConstruct`, if present.
6. If there is a `@PreDestroy`, record the instance so it can be called when the application shuts down.

### Singleton or transient

| Scope | What happens |
|---|---|
| `singleton` (the default) | A single instance is created and always reused |
| `transient` | A new instance is created every time it is requested |

```typescript
@Service({ scope: "transient" })
class RequestIdService {
  private readonly requestId = Math.random().toString(16).slice(2);

  value(): string {
    return this.requestId;
  }
}
```

### Lazy dependencies

This is a decision I'm quite happy with. By default (`resolutionStrategy: "lazy"`), the container does not construct constructor dependencies at that moment. It gives you a `Proxy` that **creates the actual dependency the first time you use it**.

That gives me two things:

- The application starts more quickly because the whole graph is not constructed at once. I'll discuss this in article 3.
- Many problems with the order in which classes are constructed are avoided.

If you prefer the traditional behaviour, `resolutionStrategy: "eager"` resolves everything immediately. The container also measures how long each component takes to instantiate (`getInstantiationMetrics()`), which is great for finding whatever slows down startup.

One deliberate exception: dependencies with `@Qualifier` are always resolved immediately, because a proxy is not `===` to the real instance and I want to preserve the reference.

## Two ways to inject

The first is constructor injection, which is what I recommend: dependencies are visible and the object is always created complete.

```typescript
@Service()
class ReportService {
  constructor(@Qualifier("logger") private readonly logger: ILogger) {}
}
```

The second is property injection with `@AutoWired`. It's convenient when you don't want a kilometre-long constructor:

```typescript
@Service()
class ReportService {
  @AutoWired()
  private readonly userService!: UserService;

  @AutoWired({ required: false })
  private readonly metrics?: MetricsService;
}
```

With `required: false`, if the dependency does not exist, the field stays empty and nothing happens. If it is required (normally the case), the error tells you exactly which property failed.

And `@Qualifier("nombre")` requests a specific component by the name with which it was registered (`@Service({ name: "..." })`) or an instance you've manually registered with `registerNamedInstance`. At present, `@Qualifier` is used on constructor parameters; on properties, use `@AutoWired({ qualifier: "..." })`.

## The lifecycle

I have two hooks based on the same idea as Spring:

```typescript
@Service()
class DatabaseService {
  @PostConstruct()
  connect() {
    // Se ejecuta cuando la instancia ya está lista
  }

  @PreDestroy()
  disconnect() {
    // Se ejecuta cuando la aplicación se apaga
  }
}
```

`@PostConstruct` runs immediately after constructing the class and injecting its properties, so you can already use your dependencies inside it. `@PreDestroy` runs when the application closes, **in reverse order of creation**: the last thing brought up is the first thing taken down. That's exactly what you want when connections depend on one another.

## What I'm still missing

While reviewing the code to write this article, I found some things I'd rather tell you about before you discover them yourself:

- **`primary` and `condition` exist in the options, but the container does not yet use them during resolution.** They are declared in the type, and `primary` is recorded internally, but they neither break ties nor activate anything conditionally. This is unfinished work, not a feature.
- **`@PreDestroy` on `transient` components:** each instance is recorded for destruction at the end, so in a long-lived application that creates many transient instances, the list will grow. I need to bound it.
- **`@PostConstruct` is synchronous.** If your initialisation is asynchronous, the container does not await it.
- **Only one `@PostConstruct` and one `@PreDestroy` are supported per class.**
- **The decorators are TypeScript's experimental ones** and depend on `reflect-metadata`. Standard TC39 decorators do not emit dependency types, so migrating to them will force me to rethink how the container discovers what each class needs. That's what I meant about feeling uneasy earlier.

I think telling you this adds more than it detracts: I'd rather show what's missing than pretend everything is finished.

## What's next

We've seen how a component is *registered* and *constructed*. But one important question remains: if you never register your classes manually, how does the container know they exist?

In the next article, **"Startup"**, I'll explain how the project is scanned, why I do it with *worker threads* and what tricks I use to reduce startup time.

In the meantime, the code is on [GitHub](https://github.com/xtaskjs/xtask) and the documentation at [xtaskjs.io](https://xtaskjs.io). If you try it and something doesn't match what I've described here, write to me: it's the best way for it to improve. And remember that all the articles are appearing in the [xTaskJS series](/en/series/xtaskjs/).
