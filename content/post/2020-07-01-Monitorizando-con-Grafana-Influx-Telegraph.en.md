---
title: "Monitoring our servers with Grafana, InfluxDB and Telegraf"
description: "How we can monitor our web application."
date: 2020-07-01
author: "Xavi Rodríguez"
tags: ["nginx", "grafana", "influxdb", "telegraf"]
categories: ["Tech"]
cover:
  image: "img/monitoring.jpg"
  alt: "Screen with monitoring charts"
  relative: false
draft: false
---
We often need to monitor several applications, and rather than switching from one screen to another, it is useful to centralise everything in one place.

On the bastion machine:

1. Create a directory at:

```bash
$>\opt\monitoring
```

In it, create the following Docker Compose script:

```yaml
version: "2"  
services:  
  grafana:  
    image: grafana/grafana  
    container_name: grafana  
    restart: always  
    ports:  
      - 3000:3000  
    networks:  
      - monitoring  
    volumes:  
      - grafana-volume:/var/lib/grafana influxdb:  
    image: influxdb  
    container_name: influxdb  
    restart: always  
    ports:  
      - 8086:8086  
    networks:  
      - monitoring  
    volumes:  
      - influxdb-volume:/var/lib/influxdbnetworks:  
  monitoring:volumes:  
  grafana-volume:  
    external: true  
  influxdb-volume:  
    external: true
```

This creates two containers, one for Grafana and the other for InfluxDB.

We now need to create the network and the volumes where our container data will be shared and persisted.

```bash
$> docker network create monitoring  
$> docker volume create grafana-volume  
$> docker volume create influxdb-volume
```

We can check that the volumes have been created by running:

```bash
$> docker volume ls
```

And check the creation of the internal network:

```bash
$> docker network ls
```

At this point, initialise the containers and volumes to configure the access details. Once the temporary containers have been created, they will be automatically removed.

```bash
$> docker run --rm \  
-e INFLUXDB_DB=telegraf -e INFLUXDB_ADMIN_ENABLED=true \  
-e INFLUXDB_ADMIN_USER=admin \  
-e INFLUXDB_ADMIN_PASSWORD=supersecretpassword \  
-e INFLUXDB_USER=telegraf -e INFLUXDB_USER_PASSWORD=secretpassword \  
-v influxdb-volume:/var/lib/influxdb \  
influxdb /init-influxdb.sh
```

Finally, we can launch our service with Docker Compose.

```bash
$> docker-compose up
```

We can check that everything is working by going to:

**http://[our machine's IP]:3000**

And checking that we have access to **Grafana**.

![Grafana login screen](/img/monitoring/grafana-login.png)

The login details are:

- username: admin
- password: admin

It will ask us to change the login details:

![Changing the password in Grafana](/img/monitoring/grafana-reset-pass.png)

Once inside, the first thing we need to configure is our data source, which in our case is **InfluxDB**. Select the option to add a data source.

![Adding a data source in Grafana](/img/monitoring/grafana-add-datasource.png)

Select **InfluxDB** and configure the following fields:

- URL: https://influxdb:8086
- Database: telegraf
- User: telegraf
- Password: secretpassword

![InfluxDB data source configuration](/img/monitoring/grafana-import.png)

Once we have entered the details, click the save/test button. If everything has gone well, we should see a message like the following:

![Importing a dashboard in Grafana](/img/monitoring/grafana-dashboard-id.png)

Let's install our first predefined dashboard to collect data from the machines.

Download an existing dashboard from the Grafana website:

[https://grafana.com/grafana/dashboards/928](https://grafana.com/grafana/dashboards/928)

Import this dashboard into Grafana. On the main screen, click import and enter the dashboard ID.

![Dashboard import options](/img/monitoring/grafana-import-options.png)

Once imported, select the data source, in our case InfluxDB.

![Telegraf dashboard in Grafana](/img/monitoring/grafana-telegraf-dashboard.png)
