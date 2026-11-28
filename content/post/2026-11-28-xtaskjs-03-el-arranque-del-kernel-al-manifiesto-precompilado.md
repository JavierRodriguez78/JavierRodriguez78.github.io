---
title: "xTaskJS (III): el arranque, del kernel al manifiesto precompilado"
description: "Tercer artículo de la serie sobre xTaskJS: cómo arranca la aplicación, cómo encuentra tus clases sin que las registres y qué hago para que el inicio sea rápido: worker threads, resolución perezosa y manifiesto precompilado."
date: 2026-11-28
author: "Xavi Rodríguez"
tags: ["xtaskjs", "typescript", "nodejs", "framework", "worker-threads", "rendimiento", "open-source"]
categories: ["Proyectos", "xTaskJS"]
series: ["xTaskJS"]
cover:
  image: "img/xtaskjs/xtaskjs-logo.png"
  alt: "Logo de xTaskJS"
  relative: false
  draft: false
---
En el [artículo anterior]({{< ref "2026-11-20-xtaskjs-02-el-contenedor-de-dependencias.md" >}}) vimos cómo el contenedor registra y construye una clase. Pero dejé una pregunta en el aire: si tú nunca registras tus clases a mano, ¿cómo sabe el contenedor que existen?
Hoy contesto a eso. Te cuento qué pasa entre que ejecutas `node` y la aplicación empieza a escuchar peticiones: el kernel, el escaneo de clases, el uso de worker threads, la resolución perezosa y el manifiesto precompilado.
## Qué pasa cuando llamas a `CreateApplication`
Recuerda el fichero de arranque del primer artículo: una llamada a `CreateApplication` y poco más. Por dentro, esa función hace esto, en este orden:
Crea el ciclo de vida de la aplicación y le pone una tubería de validación global.
Crea el Kernel con las opciones que le pases.
Registra los eventos del ciclo de vida (`starting`, `ready`...).
Arranca el kernel (`kernel.boot`) y, cuando termina, deja el contenedor accesible para el resto del framework.
Crea el adaptador HTTP (`node:http`, Express o Fastify) y, si lo pides con `autoListen`, se pone a escuchar.
Este es el mapa completo del arranque. Lo iremos recorriendo por partes a lo largo del artículo:
![Diagrama del proceso de arranque de xTaskJS: CreateApplication, kernel.boot, fuentes del manifiesto, autoloadFiles y adaptador HTTP](/img/xtaskjs/xtaskjs-arranque.svg)
El kernel es el director de orquesta del arranque. Su trabajo es construir el contenedor y conseguir que sepa qué clases existen. Todo lo demás (rutas, colas, bots) llega después, cuando el contenedor ya está lleno.

## Cómo encuentra tus clases
El método de `Kernel.boot` busca en tres sitios, siempre que existan: la carpeta `src` y la carpeta `packages` de tu proyecto, y el código del paquete `common`. En esas carpetas hace dos pasos:
Recorrer los directorios y quedarse con los ficheros `.ts` y `.js`. Se ignoran `node_modules`, `.git`, `coverage`, `dist`, `build` y `out`, y también los `index`, `app`, `main`, los `.d.ts` y los `.test` / `.spec`.
Importar cada fichero candidato, mirar qué clases exporta y, si alguna lleva la nota que deja `@Service()`, `@Controller()` y compañía (¿te acuerdas del artículo anterior?), registrarla en el contenedor.
Así de sencillo es el truco que hay detrás de "no hay que registrar nada". El problema es el coste: importar un fichero es caro, porque Node lo carga, lo compila si hace falta y ejecuta todo lo que tenga dentro. Si tu proyecto tiene 300 ficheros y solo 40 son componentes, importar los 300 es malgastar arranque.

## Primera optimización: no importes lo que no hace falta
Antes de importar nada, el contenedor hace una pasada barata: leer cada fichero como texto y buscar marcas como `@Service`, `@Controller`, `Component(`... Si no aparece ninguna, ese fichero ni se importa.
Y esa lectura de ficheros la reparto entre worker threads. Funciona así:
Se parte la lista de ficheros en trozos, repartidos en rondas entre los workers.
Hay un worker por núcleo (`availableParallelism()`), y puedes cambiarlo con la variable `XTASK_SCAN_WORKERS`.
Cada worker lee sus ficheros, aplica una expresión regular y devuelve los que tienen pinta de ser componentes.
Si un worker tarda más de 5 segundos, o falla, el contenedor no se queja: vuelve al comportamiento de siempre y se queda con la lista original.
Es un "plan B" a propósito. Una optimización que puede romperte el arranque no es una optimización.
Con la lista ya recortada llega la segunda parte: importar los ficheros que quedan. Aquí no uso un `Promise.all` a lo loco, sino un semáforo que limita cuántos imports hay a la vez (10 por defecto, o lo que digas en `XTASK_IMPORT_CONCURRENCY`). Más paralelismo no siempre es más rápido: en un contenedor pequeño o en una CI, demasiados imports a la vez saturan el disco y empeoran el resultado.
Un detalle que me gusta: los imports se hacen en paralelo, pero el registro se hace después, en orden y de uno en uno. El orden de las clases en el contenedor no depende de qué fichero terminó antes, así que el arranque es determinista.

## Segunda optimización: resolución perezosa
Ya lo vimos en el artículo anterior, pero aquí es donde cobra sentido. Con `resolutionStrategy: "lazy"` (el valor por defecto), cuando el contenedor construye una clase no construye sus dependencias: le entrega proxies que las crean la primera vez que se usan.
Eso no significa que no se instancie nada en el arranque. Los controladores, los manejadores de eventos y los runners sí se instancian al arrancar, porque hay que registrar sus rutas y sus eventos. Lo que no se construye hasta que hace falta es todo lo que cuelga de ellos. En una aplicación con muchos servicios que solo se usan en rutas concretas, la diferencia se nota.
Además el contenedor mide cuánto tarda cada componente en crearse. Lo puedes consultar así:
```typescript
const app = await CreateApplication({ autoListen: false });
const container = await app.getKernel().getContainer();

console.table(container.getInstantiationMetrics());
```
Te devuelve, por componente, cuántas instancias se han creado y cuánto han tardado de media y en total, ordenado de más a menos lento. Si tu arranque va lento, ahí tienes al culpable.

## Tercera optimización: el manifiesto
Por muy bien que escanees, lo más rápido es no escanear. Esa es la idea del manifiesto: un fichero JSON con la lista de ficheros del proyecto, para no tener que recorrer los directorios en cada arranque.
El kernel busca la lista en este orden:
Orden	Fuente	Cuándo se usa
1	`.xtask-manifest.prebuilt.json` (precompilado)	Por defecto en `NODE_ENV=production`
2	`.xtask-manifest.json` (caché)	Si no hay precompilado
3	Escaneo completo	Si no hay ninguno, o no son válidos
Si el escaneo completo tiene que hacerse, al terminar escribe la caché para que el siguiente arranque ya no lo necesite. Y si un manifiesto da error al cargarse (por ejemplo, porque borraste un fichero), el kernel lo da por inválido, avisa con un evento (`manifestCacheInvalid`) y pasa al siguiente. Los eventos `manifestCacheHit`, `manifestCacheMiss` y `manifestCacheRebuilt` te dejan ver qué ha pasado.
Para generar el precompilado en la fase de build:
```typescript
import { prebuildManifest } from "@xtaskjs/core";

await prebuildManifest({ projectRoot: process.cwd() });
```
Y si quieres forzarlo (o desactivarlo) sin depender de `NODE_ENV`:
```typescript
await CreateApplication({
  prebuiltManifest: { enabled: true },
});
```
Un detalle práctico: el manifiesto solo vale si las carpetas de escaneo con las que se generó coinciden exactamente con las del arranque. Si no coinciden, el kernel lo ignora sin hacer ruido y vuelve al escaneo. Por eso conviene generarlo desde la raíz del proyecto.

## Y en desarrollo: recarga sin reiniciar
En desarrollo (`NODE_ENV=development`) hay un vigilante que observa tus directorios. Cuando cambias un fichero, solo ese fichero se vuelve a importar y sus clases se registran de nuevo, sin repetir el escaneo completo ni reiniciar el proceso. Para saltarse la caché de módulos de Node, el import lleva un parámetro con la hora (`?xtaskHot=...`). Hay un pequeño retardo de 60 ms para agrupar los cambios, y el vigilante emite eventos con métricas (`hotManifestUpdated`, `hotManifestReloadError`...).
<!-- TODO Xavi: aquí encajan muy bien tus números reales. Ejecuta `XTASKJS_BENCH_WARMUP=5 XTASKJS_BENCH_ITERATIONS=20 XTASKJS_BENCH_NODE_ENV=production pnpm -C packages/core benchmark:startup` en la raíz del monorepo, con y sin manifiesto, y pon aquí la tabla (media, p50, p95). -->

## Lo que todavía me falta
Como en el artículo anterior, al repasar el código para escribir esto encontré cosas que prefiero contarte yo:
El detector de componentes tiene huecos. La expresión regular busca `@Service`, `@Component`, `@Controller` y sus llamadas, pero no incluye `@Repository`: un fichero que solo tenga un repositorio no se detectaría. Y tampoco reconoce el JavaScript compilado, donde un decorador se convierte en algo como `(0, core_1.Service)()` y no coincide con ningún patrón (lo comprobé compilando una clase de prueba). Si ningún fichero coincide, el plan B importa todos y funciona; pero si escaneas JavaScript compilado y algunos ficheros coinciden por otros motivos, se podrían quedar clases fuera. Es un fallo real que tengo que arreglar.
El manifiesto guarda todos los ficheros `.ts` y `.js`, no solo los componentes. Eso ahorra el recorrido de directorios, pero no el descubrimiento ni los imports, que se hacen igual en cada arranque. El siguiente paso lógico es guardar en el manifiesto solo los ficheros que ya sé que contienen componentes. (El resultado del prebuild los llama `componentFiles`, y ahora mismo el nombre es engañoso.)
La caché `.xtask-manifest.json` no se entera de los ficheros nuevos. Si añades un componente y no aparece, borra ese fichero. En desarrollo no pasa porque el vigilante lo actualiza, y en producción se usa el precompilado, que se regenera en cada build.
No he medido todavía, de forma seria, cuánto compensan los worker threads. Lanzar workers también cuesta, y en proyectos pequeños puede que no salga a cuenta. Hay un benchmark de arranque en el repositorio precisamente para responder a eso con datos, no con intuiciones.
Prefiero contarte esto a darte una tabla bonita de mejoras que no he comprobado.

## Lo que viene
Ya sabemos cómo arranca la aplicación y cómo se llena el contenedor. En el siguiente artículo, "Un núcleo, tres servidores", vemos cómo el mismo código funciona con `node:http`, con Express y con Fastify, y qué hace falta para que cambiar de servidor sea cambiar una línea.
Mientras tanto, el código está en GitHub y la documentación en xtaskjs.io. Si pruebas el benchmark en tu máquina, cuéntame qué números te salen. Y recuerda que todos los artículos se van agrupando en la serie xTaskJS.
Lo que viene
Ya sabemos cómo arranca la aplicación y cómo se llena el contenedor. En el siguiente artículo, "Un núcleo, tres servidores", vemos cómo el mismo código funciona con `node:http`, con Express y con Fastify, y qué hace falta para que cambiar de servidor sea cambiar una línea.
Mientras tanto, el código está en GitHub y la documentación en xtaskjs.io. Si pruebas el benchmark en tu máquina, cuéntame qué números te salen. Y recuerda que todos los artículos se van agrupando en la serie xTaskJS
