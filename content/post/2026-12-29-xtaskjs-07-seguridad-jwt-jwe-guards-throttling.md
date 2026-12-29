---
title: "xTaskJS (VII): seguridad con JWT, JWE, guards y throttling"
description: "Séptimo artículo de la serie sobre xTaskJS: autenticación JWT y JWE, autorización mediante guards y roles, y límites de peticiones con memoria o Redis."
date: 2026-12-29
author: "Xavi Rodríguez"
tags: ["xtaskjs", "typescript", "nodejs", "seguridad", "jwt", "jwe", "guards", "throttling", "redis"]
categories: ["Proyectos", "xTaskJS"]
series: ["xTaskJS"]
cover:
  image: "img/xtaskjs/xtaskjs-logo.png"
  alt: "Logo de xTaskJS"
  relative: false
draft: false
---

En el [artículo anterior]({{< ref "2026-12-19-xtaskjs-06-colas-scheduler-cache.md" >}}) dejé un panel que lee el resumen de pedidos del día sin recalcularlo en cada petición. Ahora quiero que ese panel solo lo puedan ver quienes tienen permiso y que una aplicación que se queda reintentando no termine saturando el servicio.

Añadir un token a la cabecera de una petición parece suficiente hasta que me pregunto tres cosas: ¿quién ha emitido ese token?, ¿puede su usuario consultar este informe? y ¿cuántas veces le voy a dejar hacerlo? Son problemas diferentes. En xTaskJS los separo con dos paquetes: `@xtaskjs/security` y `@xtaskjs/throttler`.

![Tres controles de una petición en xTaskJS: autenticación, autorización y límite de frecuencia. Cada uno puede impedir que se ejecute el controlador.](/img/xtaskjs/xtaskjs-seguridad.svg)

## JWT y JWE: no es lo mismo firmar que cifrar

Cuando hablo de JWT en el primer caso me refiero a un JWT firmado (JWS). Su representación compacta tiene tres partes: cabecera, contenido y firma o MAC. El contenido está codificado en Base64URL, no cifrado. Cualquiera que tenga el token puede leerlo, aunque no debería poder modificarlo y conseguir que la verificación siga siendo válida. Por eso no pondría en él contraseñas, datos personales innecesarios ni el detalle de los pedidos.

Un JWE cifra el contenido y protege su integridad. Su representación compacta tiene cinco partes; la cabecera protegida sigue siendo legible. En xTaskJS la estrategia JWE que he revisado admite `alg: dir` y `enc: A256GCM`: cifrado directo con una clave simétrica de 32 bytes; el segmento de clave cifrada queda vacío. No es un adaptador para todos los algoritmos JOSE.

![Comparación de un JWT firmado, con tres segmentos y cabecera y contenido legibles, frente a un JWE compacto con cinco segmentos y contenido cifrado.](/img/xtaskjs/xtaskjs-jwt-jwe.svg)

| | JWT firmado (JWS) | JWT cifrado (JWE) |
|---|---|---|
| Contenido | Legible | Cifrado |
| Protección | Integridad y autenticidad según la clave | Confidencialidad e integridad mediante cifrado autenticado |
| En este ejemplo | HS256 | dir / A256GCM |
| Uso | Acceso al panel | Acceso a un endpoint que exige un token cifrado |

En ambos casos un token Bearer robado puede ser reutilizado durante su vigencia. JWE no evita eso, ni sustituye HTTPS. Tampoco resuelve por sí solo la revocación. En el caso simétrico, quien conoce la clave puede generar tokens; solo la compartiría con servicios de confianza que deban disponer de ella. Si necesito que un consumidor verifique sin poder emitir, elegiría una estrategia JWT con firma asimétrica y su algoritmo explícitamente permitido.

## Registrar las estrategias en xTaskJS

`@xtaskjs/security` integra las estrategias con Passport y el ciclo de vida de xTaskJS. Registro ambas antes de `CreateApplication()`. El emisor de identidad, que no voy a implementar aquí, autentica al usuario y emite tokens de corta duración destinados a esta API. En el ejemplo uso un emisor ficticio y dos claves distintas, generadas aleatoriamente y suministradas desde un gestor de secretos. No hay valores por defecto.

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

`UserDirectoryService` es un servicio de mi aplicación, registrado en el contenedor (puede seguir el patrón `@Service()` del framework). Su método devuelve únicamente usuarios activos de la organización del panel y sus roles vigentes. No es una clase que suministre xTaskJS. Si el directorio falla prefiero no conceder acceso; también debo monitorizar esa dependencia. Dejo fuera su implementación y el proceso de login para centrarme en el recorrido de la petición.

Fijo los algoritmos permitidos de JWT y verifico emisor (`iss`) y audiencia (`aud`). La estrategia comprueba la caducidad cuando está presente; por eso además exijo un `exp` numérico y vigente en `validate`, también en JWE. El callback comprueba el identificador de usuario y el tenant esperado y devuelve los roles actuales del directorio, no los que el cliente diga tener. Si una cuenta se desactiva o cambia de rol, la siguiente autenticación debe reflejarlo. Para una API multi-tenant comprobaría también la pertenencia al tenant y filtraría las consultas por él.

El formato y las recomendaciones de validación están descritos en [RFC 7519](https://www.rfc-editor.org/rfc/rfc7519), [RFC 7516](https://www.rfc-editor.org/rfc/rfc7516) y [RFC 8725](https://www.rfc-editor.org/rfc/rfc8725). Consultaría esas pautas antes de ampliar las estrategias; no implementaría mi propia criptografía para emitir tokens de producción.

## Los guards protegen el controlador

El controlador no tiene que verificar la firma en cada método. Los decoradores de seguridad de xTaskJS registran guards con `UseGuards`; el framework los ejecuta antes del método de la ruta. Uso la autenticación a nivel de clase y los roles en los métodos que lo necesitan. En este panel ficticio todos los analistas y administradores autorizados pertenecen a la misma organización y pueden ver su resumen agregado.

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

Aquí `readDailySummary` representa el lector de la proyección que dejé en el artículo VI, no una API del framework. He reservado `/orders/health` para una comprobación pública que no devuelve datos internos. `@Authenticated()` usa la estrategia por defecto; `@Auth("encrypted")` selecciona la estrategia JWE. `@Roles("analyst", "admin")` acepta cualquiera de los dos roles; si los necesitara todos usaría `@Roles({ roles: ["analyst", "admin"], mode: "all" })`.

Si falta el token o no pasa la autenticación, el guard devuelve un error HTTP 401. Si el usuario está autenticado pero no tiene el rol requerido, 403. No debo devolver el objeto `req.auth` entero: incluye el token original. Tampoco lo registraría en logs. Un rol autoriza una acción general; si el endpoint leyera un pedido concreto, comprobaría además que el usuario puede acceder a ese pedido en el servicio de dominio.

## Throttling: limitar no es autenticar

El panel admite tres consultas por usuario cada diez segundos, un valor deliberadamente pequeño para ver el comportamiento. A partir de la cuarta, el guard de `@xtaskjs/throttler` responde con 429 si se supera el contador. No es una cola ni hace esperar a la cuarta petición: la rechaza. Los valores reales los fijaría con medidas de latencia, capacidad y patrones de uso.

En el ejemplo, la autenticación de clase se ejecuta antes que el guard del método, de modo que la clave usa el identificador ya validado. La clave contiene el nombre fijo de la operación y el usuario: así otra ruta con otro límite no comparte accidentalmente el contador. En la implementación actual, el generador por defecto usa la IP normalizada por el adaptador (o la del socket, y finalmente `unknown`) y no añade automáticamente la ruta. Una configuración global establece valores y almacenamiento, pero **no protege por sí sola todas las rutas**: hay que aplicar `@Throttle` donde corresponda.

El throttling situado tras la autenticación no protege frente a todas las peticiones sin credenciales que podrían consumir CPU o consultas al directorio. En producción añadiría también límites antes de autenticar, en el proxy o gateway, especialmente en las rutas de login. Detrás de un proxy confiable configuraría la identidad del cliente en el adaptador HTTP de xTaskJS y limitaría el acceso directo al backend; no usaría `X-Forwarded-For` ni un identificador de usuario enviado en una query como clave directamente.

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

Configuro el driver antes de arrancar la aplicación. En memoria el contador vive en cada proceso: dos réplicas pueden admitir cada una tres peticiones. Con Redis y la misma clave, ambas comparten el contador; el adaptador utiliza un script Lua para incrementar y gestionar el vencimiento. Es una ventana fija iniciada por la primera petición, no una ventana deslizante. Si Redis no está accesible, decidiría una política explícita y probaría los errores del almacenamiento; no confiaría en que el guard degrade automáticamente a memoria.

![Ejemplo de ventana fija: tres peticiones consumen el cupo, la cuarta recibe 429 y al vencer el intervalo se abre una nueva ventana.](/img/xtaskjs/xtaskjs-throttling.svg)

## Qué probaría antes de desplegar

Con el servidor local arrancado, un token de analista válido en la variable `ACCESS_TOKEN` y el contador vacío, puedo ver qué códigos HTTP debería obtener sin imprimir los cuerpos de respuesta. Los siguientes comandos son una prueba propuesta del ejemplo, no una captura de una ejecución.

```bash
curl -s -o /dev/null -w '%{http_code}\n' \
  http://127.0.0.1:3000/orders/summary

for i in 1 2 3 4; do
  curl -s -o /dev/null -w '%{http_code}\n' \
    -H "Authorization: Bearer ${ACCESS_TOKEN}" \
    http://127.0.0.1:3000/orders/summary
done
```

Espero un 401, tres respuestas 200 y un 429, siempre que las cuatro consultas válidas caigan dentro de la misma ventana y el lector de pedidos funcione. Después de diez segundos desde la primera consulta contabilizada, la próxima debe volver a pasar. Además comprobaría:

| Prueba | Lo que quiero ver |
|---|---|
| Token manipulado, caducado o sin `exp` | 401, sin ejecutar el controlador. |
| Emisor, audiencia o tenant incorrectos | 401. |
| Usuario desactivado o rol revocado | 401 si ya no está activo; 403 si sigue activo pero no tiene el rol. |
| JWT presentado al endpoint JWE | 401; no se intercambian estrategias. |
| Cuarta petición en la misma ventana | 429; tras el vencimiento vuelve a permitir peticiones. |
| Dos procesos con Redis compartido | Un límite agregado para la misma clave, no uno por proceso. |
| Proxy sin confianza o cabeceras manipuladas | El cliente no debe poder inventar una identidad para evadir límites. |
| Directorio o Redis indisponibles | Una respuesta de error controlada y alerta; nunca acceso por accidente. |

Para ver las piezas funcionando por separado están los ejemplos [06-security_app](https://github.com/xtaskjs/xtask/tree/main/samples/06-security_app), [07-security_express_app](https://github.com/xtaskjs/xtask/tree/main/samples/07-security_express_app) y [24-throttler_app](https://github.com/xtaskjs/xtask/tree/main/samples/24-throttler_app). Son demos, no un servicio de identidad para producción: revisaría sus secretos y sus rutas de emisión antes de exponerlos. He contrastado las APIs con el código de [security](https://github.com/xtaskjs/xtask/tree/c04c440c91a067abb2cc20cdb07917c45721fc28/packages/security) y [throttler](https://github.com/xtaskjs/xtask/tree/c04c440c91a067abb2cc20cdb07917c45721fc28/packages/throttler) de xTaskJS.

Me quedo con una idea: **el token identifica, los guards deciden y el throttler limita**. Son responsabilidades distintas que puedo añadir al controlador que ya tenía sin llevar las comprobaciones criptográficas ni los contadores al código que calcula los pedidos. Eso no me exime de comprobar el acceso a los datos en el dominio, proteger las claves y medir cómo se comporta el servicio cuando falla alguna dependencia.

Tienes el código en [GitHub](https://github.com/xtaskjs/xtask), la documentación en [xtaskjs.io](https://xtaskjs.io) y el resto de artículos en la [serie xTaskJS](/series/xtaskjs/).
