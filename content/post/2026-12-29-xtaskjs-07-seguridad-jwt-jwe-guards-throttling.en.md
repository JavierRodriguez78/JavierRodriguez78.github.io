---
title: "xTaskJS (VII): security with JWT, JWE, guards and throttling"
description: "The seventh article in the xTaskJS series: JWT and JWE authentication, authorisation with guards and roles, and request rate limits using memory or Redis."
date: 2026-12-29
author: "Xavi Rodríguez"
tags: ["xtaskjs", "typescript", "nodejs", "security", "jwt", "jwe", "guards", "throttling", "redis"]
categories: ["Projects", "xTaskJS"]
series: ["xTaskJS"]
cover:
  image: "img/xtaskjs/xtaskjs-logo.png"
  alt: "xTaskJS logo"
  relative: false
draft: false
---

In the [previous article]({{< ref "2026-12-19-xtaskjs-06-colas-scheduler-cache.en.md" >}}), I left a dashboard that reads the daily orders summary without recalculating it on every request. Now I want only people with permission to see that dashboard, and I want to stop an application stuck retrying from overwhelming the service.

Adding a token to a request header looks sufficient until I ask three questions: who issued that token, is its user allowed to view this report, and how often will I let them do it? These are different problems. In xTaskJS I separate them using two packages: `@xtaskjs/security` and `@xtaskjs/throttler`.

![Three request controls in xTaskJS: authentication, authorisation and rate limiting. Each can prevent the controller from running.](/img/xtaskjs/xtaskjs-seguridad.en.svg)

## JWT and JWE: signing is not the same as encrypting

When I talk about JWT in the first case, I mean a signed JWT (JWS). Its compact representation has three parts: header, payload and signature or MAC. The payload is Base64URL-encoded, not encrypted. Anyone holding the token can read it, although they should not be able to modify it and still pass verification. I would therefore not put passwords, unnecessary personal data or order details inside it.

A JWE encrypts the payload and protects its integrity. Its compact representation has five parts; the protected header remains readable. In xTaskJS the JWE strategy I reviewed supports `alg: dir` and `enc: A256GCM`: direct encryption using a 32-byte symmetric key, with an empty encrypted-key segment. It is not an adapter for every JOSE algorithm.

![Comparison of a signed JWT with three segments and a readable header and payload, and a compact JWE with five segments and encrypted content.](/img/xtaskjs/xtaskjs-jwt-jwe.en.svg)

| | Signed JWT (JWS) | Encrypted JWT (JWE) |
|---|---|---|
| Payload | Readable | Encrypted |
| Protection | Integrity and authenticity according to the key | Confidentiality and integrity through authenticated encryption |
| In this example | HS256 | dir / A256GCM |
| Use | Dashboard access | Access to an endpoint requiring an encrypted token |

In either case, a stolen bearer token can be reused while it remains valid. JWE does not prevent that or replace HTTPS. Nor does it solve revocation on its own. With symmetric cryptography, anyone who knows the key can create tokens; I would share it only with trusted services that need it. If I need a consumer to verify without being able to issue, I would choose a JWT strategy with an asymmetric signature and an explicitly allowed algorithm.

## Registering the strategies in xTaskJS

`@xtaskjs/security` integrates strategies with Passport and the xTaskJS lifecycle. I register both before `CreateApplication()`. The identity issuer, which I will not implement here, authenticates the user and issues short-lived tokens intended for this API. In the example I use a fictional issuer and two separate, randomly generated keys supplied from a secrets manager. There are no default values.

```typescript
import { registerJwtStrategy, registerJweStrategy } from "@xtaskjs/security";
import type { SecurityValidationContext } from "@xtaskjs/security";
import { UserDirectoryService } from "./user-directory.service";

function readKey(name: string): Buffer {
  const value = process.env[name];
  if (!value || !/^[0-9a-f]{64}$/i.test(value)) {
    throw new Error(name + " must contain 32 random bytes in hex");
  }
  return Buffer.from(value, "hex");
}

const jwtKey = readKey("JWT_KEY_HEX");
const jweKey = readKey("JWE_KEY_HEX");
if (jwtKey.equals(jweKey)) throw new Error("Use different keys");

const issuer = "https://auth.example.invalid";
const audience = "orders-api";

async function validate(
  payload: Record<string, any>,
  context: SecurityValidationContext,
) {
  if (
    typeof payload.sub !== "string" || !payload.sub ||
    typeof payload.exp !== "number" || !Number.isFinite(payload.exp) ||
    payload.exp <= Date.now() / 1000 ||
    payload.tenant !== "orders"
  ) return false;

  const directory = context.container?.get(UserDirectoryService);
  const user = await directory?.findActiveUser(payload.sub);
  if (!user) return false;

  return { sub: user.id, roles: user.roles };
}

registerJwtStrategy({
  name: "default",
  default: true,
  secretOrKey: jwtKey,
  algorithms: ["HS256"],
  issuer,
  audience,
  validate,
});

registerJweStrategy({
  name: "encrypted",
  decryptionKey: jweKey,
  issuer,
  audience,
  validate,
});
```

`UserDirectoryService` is a service in my application, registered in the container (it can follow the framework's `@Service()` pattern). Its method returns only active users of the dashboard's organisation and their current roles. It is not a class supplied by xTaskJS. If the directory fails, I would rather not grant access; I also need to monitor that dependency. I have left its implementation and the login process out to focus on the request flow.

I pin the permitted JWT algorithms and verify the issuer (`iss`) and audience (`aud`). The strategy checks expiry when it is present, so I additionally require a numeric, unexpired `exp` in `validate`, including for JWE. The callback checks the user identifier and expected tenant, and returns current roles from the directory rather than the roles the client claims to have. If an account is disabled or its role changes, the next authentication should reflect that. For a multi-tenant API I would also check tenant membership and filter queries by tenant.

The format and validation guidance are described in [RFC 7519](https://www.rfc-editor.org/rfc/rfc7519), [RFC 7516](https://www.rfc-editor.org/rfc/rfc7516) and [RFC 8725](https://www.rfc-editor.org/rfc/rfc8725). I would consult those recommendations before extending the strategies; I would not implement my own cryptography to issue production tokens.

## Guards protect the controller

The controller does not need to verify the signature in every method. xTaskJS security decorators register guards with `UseGuards`; the framework runs them before the route handler. I use class-level authentication and roles on methods that need them. In this fictional dashboard, all authorised analysts and administrators belong to the same organisation and may view its aggregated summary.

```typescript
import { Controller, Get, Req } from "@xtaskjs/common";
import { Auth, Authenticated, AllowAnonymous, Roles } from "@xtaskjs/security";
import { Throttle } from "@xtaskjs/throttler";
import { readDailySummary } from "./orders-summary";

@Controller("/orders")
@Authenticated()
export class OrdersController {
  @Get("/health")
  @AllowAnonymous()
  health() {
    return { ok: true };
  }

  @Get("/summary")
  @Roles("analyst", "admin")
  @Throttle(3, "10s", {
    keyGenerator: ({ request }) => "orders:summary:" + request.user.sub,
  })
  async summary() {
    return readDailySummary(new Date().toISOString().slice(0, 10));
  }
}

@Controller("/private-orders")
@Auth("encrypted")
export class PrivateOrdersController {
  @Get("/summary")
  @Roles("admin")
  async summary(@Req() req: any) {
    return { user: req.user.sub, summary: await readDailySummary(
      new Date().toISOString().slice(0, 10),
    ) };
  }
}
```

Here `readDailySummary` represents the projection reader I left in article VI, not a framework API. I have reserved `/orders/health` for a public check that returns no internal data. `@Authenticated()` uses the default strategy; `@Auth("encrypted")` selects JWE. `@Roles("analyst", "admin")` accepts either role; if I needed both I would use `@Roles({ roles: ["analyst", "admin"], mode: "all" })`.

If the token is missing or fails authentication, the guard raises an HTTP 401 error. If the user is authenticated but lacks the required role, it raises 403. I must not return the entire `req.auth` object: it includes the original token. I would not log it either. A role authorises a general action; if the endpoint read an individual order, I would also check in the domain service that the user may access that particular order.

## Throttling: limiting is not authentication

The dashboard allows three queries per user every ten seconds, a deliberately small value to make the behaviour visible. From the fourth request, the `@xtaskjs/throttler` guard responds with 429 if the counter exceeds the limit. It is not a queue and does not make the fourth request wait: it rejects it. I would choose real limits using latency, capacity and usage measurements.

In this example, class-level authentication runs before the method guard, so the key uses the already validated identifier. The key contains the fixed operation name and the user, preventing another route with a different limit from accidentally sharing the counter. In the current implementation, the default generator uses the IP normalised by the adapter (or the socket IP, then `unknown`) and does not automatically add the route. Global configuration sets values and storage, but **does not protect every route by itself**: I must apply `@Throttle` where needed.

Throttling after authentication does not protect against every unauthenticated request that might consume CPU or hit the directory. In production I would also add limits before authentication at the proxy or gateway, particularly on login routes. Behind a trusted proxy I would configure client identity in the xTaskJS HTTP adapter and restrict direct access to the backend; I would not use `X-Forwarded-For` or a user identifier supplied in a query directly as the key.

```typescript
import { configureThrottler } from "@xtaskjs/throttler";

const redisUrl = process.env.REDIS_URL;
if (process.env.NODE_ENV === "production" && !redisUrl) {
  throw new Error("REDIS_URL is required in production");
}

configureThrottler(
  redisUrl
    ? { driver: "redis", redis: { url: redisUrl } }
    : { driver: "memory" },
);
```

I configure the driver before starting the application. In memory, the counter lives in each process: two replicas may each allow three requests. With Redis and the same key, both share a counter; the adapter uses a Lua script to increment it and manage expiry. It is a fixed window starting with the first request, not a sliding window. If Redis becomes unavailable, I would decide on an explicit policy and test storage errors; I would not assume the guard automatically falls back to memory.

![A fixed window example: three requests use the quota, the fourth receives 429, and a new window opens after expiry.](/img/xtaskjs/xtaskjs-throttling.en.svg)

## What I would test before deploying

With the local server running, a valid analyst token in the `ACCESS_TOKEN` variable and an empty counter, I can see what HTTP statuses I should receive without printing response bodies. The following commands are a proposed test of the example, not a screenshot of a run.

```bash
curl -s -o /dev/null -w '%{http_code}\n' \
  http://127.0.0.1:3000/orders/summary

for i in 1 2 3 4; do
  curl -s -o /dev/null -w '%{http_code}\n' \
    -H "Authorization: Bearer ${ACCESS_TOKEN}" \
    http://127.0.0.1:3000/orders/summary
done
```

I expect a 401, three 200 responses and a 429, provided the four valid queries fall within the same window and the orders reader works. Ten seconds after the first counted query, the next request should pass again. I would also check:

| Test | What I want to see |
|---|---|
| Tampered, expired token or missing `exp` | 401, without running the controller. |
| Incorrect issuer, audience or tenant | 401. |
| Disabled user or revoked role | 401 if no longer active; 403 if active but missing the role. |
| JWT presented to the JWE endpoint | 401; strategies are not interchangeable. |
| Fourth request in the same window | 429; requests are allowed again after expiry. |
| Two processes with shared Redis | One aggregate limit for the same key, not one per process. |
| Untrusted proxy or manipulated headers | A client must not be able to invent an identity to evade limits. |
| Directory or Redis unavailable | A controlled error response and alert; never accidental access. |

To see the individual pieces working, the repository contains the [06-security_app](https://github.com/xtaskjs/xtask/tree/main/samples/06-security_app), [07-security_express_app](https://github.com/xtaskjs/xtask/tree/main/samples/07-security_express_app) and [24-throttler_app](https://github.com/xtaskjs/xtask/tree/main/samples/24-throttler_app) examples. They are demos, not a production identity service: I would review their secrets and token issuance routes before exposing them. I checked the APIs against the xTaskJS [security](https://github.com/xtaskjs/xtask/tree/c04c440c91a067abb2cc20cdb07917c45721fc28/packages/security) and [throttler](https://github.com/xtaskjs/xtask/tree/c04c440c91a067abb2cc20cdb07917c45721fc28/packages/throttler) source.

The idea I take away is that **the token identifies, the guards decide and the throttler limits**. These are separate responsibilities I can add to my existing controller without moving cryptographic checks or counters into the code that calculates orders. That does not absolve me from enforcing data access in the domain, protecting keys and measuring how the service behaves when a dependency fails.

You can find the code on [GitHub](https://github.com/xtaskjs/xtask), the documentation at [xtaskjs.io](https://xtaskjs.io) and the remaining articles in the [xTaskJS series](/en/series/xtaskjs/).
