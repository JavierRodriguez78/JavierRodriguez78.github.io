---
title: "Is PHP cool?"
description: "Just my opinion of PHP and its evolution."
date: 2020-12-09
author: "Xavi Rodríguez"
tags: ["php", "laravel", "symfony", "code"]
categories: ["Tech", "Opinion"]
cover:
  image: "img/php.jpg"
  alt: "PHP logo"
  relative: false
draft: false
---
Here's another **opinion** post, but from the perspective of experience, since I've worked with PHP on my recent projects, in some cases using [Laravel](https://laravel.com/) and in others [Symfony](https://symfony.com/).

I don't want to focus so much on frameworks, but rather on the language and the interesting ecosystem surrounding it.

![PHP logo](/img/php/php-logo.svg)

## A little history

[PHP](https://es.wikipedia.org/wiki/PHP) is a language that has been with us for several decades, first appearing in 1995. From my point of view, however, several factors have made this interpreted language particularly interesting.

The first, which you'll already know, is the adoption of OOP that the language has pursued for some years, since versions before 5 did not implement this paradigm, as well as features that bring it closer to other high-level languages such as Java and C#.

At the time of writing, the latest version is 7.4, where the language has reached considerable maturity and incorporates features such as [arrow functions](https://wiki.php.net/rfc/arrow_functions), typed object properties, an [array spread](https://wiki.php.net/rfc/spread_operator_for_array) operator, and much more.

Other aspects make the language interesting too, notably the ecosystem around it, particularly [PHP-FIG](https://www.php-fig.org/).

This is an association of software vendors and language maintainers, created with the intention of establishing standards for software development. At one time it included major companies such as [Zend Software](https://www.zend.com/), Symfony, Laravel and [Magento](https://magento.com/), although in the previous two years there seemed to have been some disagreement that led Symfony and Laravel to leave the [group](https://www.php-fig.org/personnel/).

Its specifications, or [PSRs](https://www.php-fig.org/psr/), remain relevant. I would highlight two in particular that have helped the language and its ecosystem make considerable progress:

- PSR-04: This gives us the possibility of creating and establishing namespaces and autoloading, opening many possibilities for the language, projects and interoperability. Nowadays, for example, in a PHP project you can add a Symfony component such as [Forms](https://github.com/symfony/form) following the rules set out in the PSR, without first having to install Symfony itself.
- PSR-11: This PSR in particular has opened many doors in current frameworks, as it defines an interface to create and manage dependency containers, enabling dependency injection and possibilities such as object composition or decoupling the various layers of our application for testing. This point could fill another entire post.

We also have a tool that makes our lives easier, [Composer](https://getcomposer.org/), which as well as managing dependencies helps us keep library autoloading in order.

Finally, there are a great many components and libraries available, as you can see on [Packagist](https://packagist.org/).

I'd highlight:

- [**PHP-DI**](http://php-di.org/): a library that lets us create and manage a dependency container.
- [**Doctrine**](https://www.doctrine-project.org/): the [ORM](https://es.wikipedia.org/wiki/Mapeo_objeto-relacional) used with Symfony.
- [**FastRoute**](https://github.com/nikic/FastRoute): a fairly complete routing manager for PHP.
- And so on.

All these tools let us build projects without great complexity, avoiding the **classic PHP** spaghetti code where there wasn't even separation into layers.

We shouldn't forget the number of well-known applications based on this language:

- [WordPress](https://es.wordpress.com/create/)
- [Drupal](https://www.drupal.org/)
- [Magento](https://magento.com/)
- [SugarCRM](https://www.sugarcrm.com/es/)
- And so on.

It also has a great variety of frameworks from which we can choose according to our needs:

- Symfony
- [Laminas](https://getlaminas.org/)
- Laravel
- [Yii](https://www.yiiframework.com/)
- [CakePHP](https://cakephp.org/)
- [Phalcon](https://phalcon.io/en-us)
- And so on.

## The future of PHP

The current release will be supported for at least another two years, until [2022](https://www.php.net/supported-versions.php), but a few months ago the beginning of development of [PHP 8](https://wiki.php.net/rfc/php8) was announced, and some places have already [hinted](https://stitcher.io/blog/new-in-php-8) at the new features it will bring to the language.

I would particularly highlight JIT (Just in time), which would enable parts of the code to be compiled in real time. In their words:

> Think of it like a "cached version" of the interpreted code, generated at runtime.

It will be interesting to see how it materialises, but if it does, it will be a qualitative leap for the language.

## Conclusion

For all the reasons above and many more, I think **PHP** is a cool language that still has plenty to offer and, although it's now well into adulthood, remains a serious and relevant alternative to other languages or more modern stacks in the **web** environment.

See you in another post!
