---
title: "Emulators"
description: "An article about emulators."
date: 2020-08-15
author: "Xavi Rodríguez"
tags: ["emulators", "zx-spectrum", "chip-8", "amstrad-cpc"]
categories: ["Tech"]
cover:
  image: "img/retro.jpg"
  alt: "Retro computer"
  relative: false
draft: false
---
I've wanted to get into the world of emulators for some time and they've always fascinated me, both because of the technical complexity involved in understanding the system you want to emulate and because of development itself.

Also, as I'm of a certain age, I always shed a little tear when I see a photograph of the [Amstrad CPC 464](https://es.wikipedia.org/wiki/Amstrad_CPC_464). I took my first steps with it at the age of 12 and it introduced me to programming, because the machine came with a [BASIC book](http://www.cpcmania.com/Docs/Manuals/Manual%20de%20Usuario%20Amstrad%20CPC%20464.pdf) ([BASIC](https://es.wikipedia.org/wiki/BASIC)). At the end of the book there were always games written out for you to type into your machine.

![Amstrad CPC 464](/img/emuladores/amstrad-cpc464.jpg)

**First of all, I should say that I'm not a specialist in this field.** I'm simply gathering information about emulation in this post to understand the basic concepts, so here goes.

## What is an emulator?

According to Wikipedia's definition:

> In [computing](https://es.wikipedia.org/wiki/Inform%C3%A1tica), an **emulator** is [software](https://es.wikipedia.org/wiki/Software) that allows [programs](https://es.wikipedia.org/wiki/Programa_inform%C3%A1tico) or [video games](https://es.wikipedia.org/wiki/Videojuego) to run on a platform (either a [hardware](https://es.wikipedia.org/wiki/Hardware) architecture or an [operating system](https://es.wikipedia.org/wiki/Sistema_operativo)) different from the one they were originally written for. Unlike a [simulator](https://es.wikipedia.org/wiki/Simulador), which only tries to reproduce the behaviour of the program, an emulator attempts to model the device accurately so that it works as though it were being used on the original machine.

The first thing to remember is that an **emulator** is not a **simulator**, and therefore we must try to program the internal operation of what we want to emulate as faithfully as possible: CPU behaviour, memory accesses and so on.

## How does an emulator work?

To understand how an emulator works, we need to know that it translates instructions so that a system they were not originally designed for can understand and execute the list of instructions constituting the programs or games being emulated.

It does so by emulating the original system, executing the CPU's [opcodes](https://es.wikipedia.org/wiki/C%C3%B3digo_de_operaci%C3%B3n).

![Opcode table](/img/emuladores/opcodes.png)

## Types of emulation

We can distinguish different classifications of emulators:

- Low-level emulation, or **[LLE](http://emulation.gametechwiki.com/index.php/High/Low_level_emulation)**, describes emulating all the components of a system: CPU, memory and so on.
- High-level emulation, or **[HLE](http://emulation.gametechwiki.com/index.php/High/Low_level_emulation)**, could be described as simulating BIOS dumps and other machine-specific code rather than emulating every internal process in detail.

The advantages of **HLE** mainly include being able to make better and easier use of the host hardware, and optimising results as the code and hardware improve.

Progress in implementations is also much more independent of detailed hardware documentation, rather than relying solely on the list of possible functions available to the programmer.

Disadvantages include a much greater reliance on standardisation among target applications and the presence of sufficiently high-level mechanisms on the emulated platforms. If such a mechanism does not exist, or applications do not use it in one of the ways already supported, they will not work correctly.

## Where to start?

Initially I wanted to go big and start by emulating a **[ZX Spectrum](https://es.wikipedia.org/wiki/Sinclair_ZX_Spectrum)**. Those of us who've been around a while know how many hours of sleep that machine cost us, both because of the games and the loading processes. XD

But after reviewing the documentation, with no background in emulation, I decided to come back down to earth and start with something simpler before scaling up, something that would also help us understand the whole emulation process.

So I've decided to start with **[CHIP-8](https://es.wikipedia.org/wiki/CHIP-8)**, which contains a set of opcodes that will let me experiment and learn how everything works internally.

## How am I going to do it?

Using a language that surprises me more and more, [Go](https://golang.org/).

In a future post we'll talk in more detail about **CHIP-8** and start structuring the project.

See you soon.
