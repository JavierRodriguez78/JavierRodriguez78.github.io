---
title: "Monitoring our servers with Grafana, InfluxDB and Telegraf"
description: "How we can monitor our web application."
date: 2020-08-01
author: "Xavi Rodríguez"
tags: ["nginx", "grafana", "influxdb", "telegraf"]
categories: ["Tech"]
cover:
  image: "img/monitoring.jpg"
  alt: "Screen with monitoring charts"
  relative: false
draft: false
---
Let's now access the client server so we can send metrics from it using Telegraf.

Configure Nginx and check whether its geo and status modules are enabled.

Add the code needed to check the Nginx status. Go to the following directory:

```bash
$> /etc/ningx/status
```

Create a file called status.conf:

```
server { 
  listen 127.0.0.1:9090;  
  location /nginx_status {
        stub_status on;
        access_log off;
        allow 127.0.0.0/24;  
  }
}
```

Check that it works using the following command:

```bash
$> curl 127.0.0.1:9090/nginx_status
```

It will return information.

For geolocation, create a directory inside Nginx called geoip, at the following location:

```bash
$> /etc/nginx/geoip 
```

Download the following files:

 ```bash
$> wget https://web.archive.org/web/20181119091911/http://geolite.maxmind.com/download/geoip/database/GeoLiteCountry/GeoIP.dat.gz
$> wget https://web.archive.org/web/20181119091911/http://geolite.maxmind.com/download/geoip/database/GeoLiteCity.dat.gz
```

Once downloaded, decompress them with:

```bash
$> gunzip GeoIP.dat.gz
$> gunzip GeoLiteCity.dat.gz
```

Now we are going to enable geolocation in Nginx, so we need to modify nginx.conf.

Change the following parameters:

```
        log_format vhosts '$remote_addr - $remote_user [$time_local] "$request" $status $body_bytes_sent "$http_referer" "$http_user_agent" "$request_time" "$upstream_connect_time" "$geoip_city" "$geoip_city_country_code"';
        access_log /var/log/nginx/access.log vhosts;
        error_log /var/log/nginx/error.log;


        # Add GEO IP support 
        geoip_country /etc/nginx/geoip/GeoIP.dat; # the country IP data
        geoip_city /etc/nginx/geoip/GeoLiteCity.dat; # the city IP data

```

For our hosts, we must comment out the log settings. Go to sites-enabled and comment out the log lines:

```

        #access_log /var/log/nginx/access.log;
        #error_log /var/log/nginx/error.log;

```

1. The first step is to install Telegraf on our server. We are going to use the InfluxData repositories, so run:

```bash
$> wget -qO- https://repos.influxdata.com/influxdb.key | sudo apt-key add -
source /etc/lsb-release
$> echo "deb https://repos.influxdata.com/${DISTRIB_ID,,} ${DISTRIB_CODENAME} stable" | sudo tee /etc/apt/sources.list.d/influxdb.list
```

2. Install Telegraf:

```bash
$> sudo apt-get update && sudo apt-get install telegraf
$> sudo service telegraf start 
```

3. Check that Telegraf is running.

```bash
$> service telegraf status
``` 

It should indicate that it is operational.

4. Configure Telegraf to send metrics correctly to our Grafana instance. Go to the directory:

```bash
$>/etc/telegraph
```

Edit telegraf.conf, adding the following lines at the end.

We need to replace:

- URLs: the IP of our bastion machine.
- username: the username we have configured.
- password: the password we have configured.

Once done, just restart the service using:

```bash
$>service telegraf restart
```

We can now check the dashboard previously installed in Grafana to see whether data is arriving from this machine.
