---
title: "Building my own homelab with a Raspberry Pi 4: Docker, Pi-hole, Tailscale and Cloudflare"
description: "From a Raspberry Pi to a small home infrastructure: security, monitoring, DNS and remote access."
date: 2026-11-14
author: "Xavi Rodríguez"
tags: ["homelab", "raspberry-pi", "docker", "devops", "tailscale", "cloudflare", "pihole", "linux"]
categories: ["DevOps", "Homelab"]
cover:
  image: "img/homelab/homelab-raspberry-pi-architecture.en.png"
  alt: "Raspberry Pi 4 homelab architecture: Docker services, Tailscale, Cloudflare and monitoring"
  relative: false
draft: false
---
For some time I've wanted to set up a home infrastructure where I could experiment, learn and run my own services without constantly depending on external solutions.

The initial idea was simple: make use of a Raspberry Pi to centralise network services, improve the security of my home connection, monitor devices and have remote access when away from home.

What started as a Pi-hole installation has ended up becoming a small homelab based on Docker, Debian, Tailscale and Cloudflare.

In this article I'll document the architecture, technical decisions and main components of the infrastructure.

![Raspberry Pi 4 used as a home server](/img/homelab/raspberry-pi-4.jpg)

*Raspberry Pi 4 with 4 GB of RAM: the starting point for my homelab.*

## 1. Hardware and operating system

The main machine is a Raspberry Pi 4 with 4 GB of RAM.

It isn't a particularly powerful machine, but it is sufficient to run several lightweight services in Docker containers.

| Component | Configuration |
|---|---|
| Hardware | Raspberry Pi 4 |
| Memory | 4 GB RAM |
| Operating system | Debian 13 (Trixie) |
| Architecture | ARM64 |
| Containers | Docker Engine |
| Orchestration | Docker Compose |
| Network | Ethernet |
| IP address | Static |

I've chosen Debian 13 to keep the system lightweight and reserve its resources for the services.

## 2. General architecture

The idea is to separate responsibilities:

- The Raspberry Pi runs the services.
- Docker provides isolation and makes maintenance easier.
- Pi-hole manages DNS and ad blocking.
- Homepage centralises access to services.
- Uptime Kuma checks their availability.
- Glances provides information about system resources.
- Cloudflare Tunnel enables remote connectivity without opening ports.
- Tailscale provides a private VPN and allows the Raspberry Pi to be used as an internet exit node.

The architecture is represented in the following diagram.

![Raspberry Pi 4 homelab architecture diagram](/img/homelab/homelab-raspberry-pi-architecture.en.png)

*Logical architecture of the homelab: Docker services, connectivity, remote access and monitoring.*

Tailscale runs directly on Debian, while the application services are containerised.

This separation is intentional: the Raspberry Pi's own network connectivity should not depend on a VPN container running.

## 3. Docker as the foundation of the infrastructure

I've chosen Docker Compose to manage the services.

Each service has its own directory, with its configuration and `compose.yaml` file.

```text
~/docker/
├── pihole/
│   └── compose.yaml
├── homepage/
│   ├── compose.yaml
│   └── config/
├── uptime-kuma/
│   └── compose.yaml
├── glances/
│   └── compose.yaml
├── dockerproxy/
│   └── compose.yaml
└── cloudflared/
    ├── compose.yaml
    └── secrets/
```

This organisation makes it easier to update, stop, rebuild and back up each service independently.

## 4. Pi-hole: DNS control and ad blocking

The first service I installed was Pi-hole.

Pi-hole works as the DNS server for the home network and enables domains associated with advertising, trackers and other unwanted content to be blocked.

It works relatively simply:

1. A device requests resolution of a domain.
2. The request reaches Pi-hole.
3. Pi-hole checks its blocklists.
4. If the domain is blocked, it returns a response that prevents its resolution.
5. If allowed, it queries the upstream DNS server.

![Pi-hole administration dashboard](/img/homelab/pihole-dashboard.png)

*Pi-hole lets you view DNS requests, blocked domains and device activity.*

The administration interface is available at:

```text
http://IP_DE_LA_RASPBERRY:8091/admin/
```

DNS uses port 53 TCP/UDP.

One of the advantages of centralising Pi-hole is that there is no need to configure an individual blocker on each device.

By configuring the home network's DNS to use Pi-hole, all compatible devices can benefit from filtering.

## 5. Homepage: a centralised dashboard

With several services running, I needed an entry point from which to access all of them.

For this I used Homepage.

Homepage is a self-hosted dashboard that allows services, shortcuts and monitoring information to be organised.

In my case the idea is to visually separate two broad areas:

- **Infrastructure:** services that are part of the homelab itself.
- **Projects:** applications, websites and other personal developments that do not directly belong to the infrastructure.

![Homepage dashboard](/img/homelab/homepage-dashboard.png)

*Homepage centralises access to services and projects.*

It is available at:

```text
http://IP_DE_LA_RASPBERRY:3000
```

Homepage can also integrate widgets from other services, such as Glances and Uptime Kuma.

## 6. Uptime Kuma: availability monitoring

The next component is Uptime Kuma.

Its function is to periodically check that services remain available.

It can monitor different protocols and services:

- HTTP and HTTPS.
- TCP.
- DNS.
- Ping.
- Other services through specific integrations.

![Uptime Kuma monitoring dashboard](/img/homelab/uptime-kuma.png)

*Uptime Kuma lets you check the status and availability history of services.*

In this homelab I use it to centralise monitoring of the main services.

The interface is available at:

```text
http://IP_DE_LA_RASPBERRY:3001
```

One improvement I want to introduce is monitoring the availability of Tailscale and Cloudflare Tunnel too, so I can detect connectivity problems rather than only web application outages.

## 7. Glances: system monitoring

Uptime Kuma checks whether services respond, but I also need to know the status of the Raspberry Pi itself.

I use Glances for this.

Glances lets you view information such as:

- CPU usage.
- RAM.
- Disk space.
- Processes.
- System load.
- Network activity.
- Sensor information when available.

![Glances dashboard](/img/homelab/glances-dashboard.png)

*Glances provides an overview of the Raspberry Pi's status and resource consumption.*

Its web interface is available at:

```text
http://IP_DE_LA_RASPBERRY:61208
```

The Homepage integration allows system information to be viewed from the centralised dashboard.

## 8. Docker Socket Proxy: limiting access to Docker

Homepage can obtain information from Docker containers.

However, mounting the Docker socket directly in an application has significant security implications.

The Docker socket provides a very high level of control over the container engine.

That's why I've introduced a Docker Socket Proxy.

The idea is to offer applications only the querying operations they need, without directly exposing the complete socket.

The proxy remains within Docker's internal network and does not publish its management port on the home network.

## 9. Remote access: the CGNAT problem

One of the most interesting parts of the project has been gaining access to services from outside my home.

Initially I thought about using classic port forwarding on the router.

However, when reviewing the connection configuration, I discovered that the router's WAN address belonged to the `100.64.0.0/10` range.

This indicates the connection is behind CGNAT.

With CGNAT, the router does not have a directly assigned public IPv4 address that permits incoming connections through traditional port forwarding.

I therefore needed another solution.

I've ended up using two complementary technologies:

- Cloudflare Tunnel.
- Tailscale.

### 9.1 Cloudflare Tunnel

Cloudflare Tunnel allows an outbound connection to be established from the home infrastructure to Cloudflare's network.

The `cloudflared` component runs in a Docker container.

The connection is initiated from home to Cloudflare, so I don't need to open incoming ports on the router.

In this project I've used a private route to access the home network.

The configured network is:

```text
RED_DOMESTICA/24
```

This allows access to private network resources via Cloudflare Zero Trust and WARP infrastructure.

### 9.2 Tailscale as a private VPN

To have a VPN that lets me both access home services and use my home connection to browse the internet, I've introduced Tailscale.

Tailscale is installed directly on Debian, outside Docker.

Once the Raspberry Pi was authenticated, I configured two functions:

1. Exit Node.
2. Subnet Router.

The first allows general internet traffic to be routed through the Raspberry Pi.

The second allows access to the home network `RED_DOMESTICA/24`.

The basic configuration to advertise the Raspberry Pi as an Exit Node is:

```bash
sudo tailscale set --advertise-exit-node
```

And to advertise the home network:

```bash
sudo tailscale set --advertise-routes=RED_DOMESTICA/24
```

The corresponding options then need to be authorised from the Tailscale administration console.

On Android I've installed Tailscale and selected the Raspberry Pi as the Exit Node.

The result is that, when away from home:

- I can browse using the home internet connection.
- I can access services on the Raspberry Pi.
- I can access other devices on the home network through the advertised route.

This combination has been especially interesting because it meets two different needs with a single home node.

## 10. Pi-hole and DNS when I'm away from home

One of the improvements I want to consolidate is using Pi-hole when I access the network from outside home via Tailscale too.

The architecture allows remote DNS lookups to use the home network's Pi-hole server, provided the client is configured with that DNS server and connectivity is correctly established.

The reference DNS address would be:

```text
IP_DE_LA_RASPBERRY
```

In Tailscale administration, a global nameserver or an appropriate DNS configuration for clients can be set.

It's important to check from the mobile phone that queries actually reach Pi-hole. VPN connectivity alone does not guarantee that the client is using the desired DNS server.

## 11. Security: firewall and service exposure

A home infrastructure needs security measures too.

In this project I've used UFW as the system firewall and Docker-specific rules to control forwarded traffic.

The general policy is:

- Deny incoming connections by default.
- Allow SSH only from the home network.
- Allow DNS from authorised segments.
- Restrict access to web interfaces to the home network.
- Control traffic reaching containers.
- Avoid unnecessarily publishing internal services.
- Avoid exposing the Docker Socket Proxy.

I've also kept the rules needed for Tailscale to manage VPN traffic and home network routing.

An important consideration: Docker can modify iptables rules, and traffic handling can differ from traffic passing directly through UFW.

This is why Docker and UFW rules must be reviewed together, instead of assuming that a UFW rule automatically controls every port published by Docker.

It's unwise to disable the firewall to solve a connectivity problem without first understanding how the packets travel.

## 12. Automated backups

Another important aspect is having a way to restore the infrastructure.

I've prepared a backup script that gathers configuration and persistent data for services.

The system uses:

- A backup script.
- A systemd timer.
- Daily execution at 03:00.
- Validation of the generated file.
- Retention of the latest seven backups.

The idea is that, if an update breaks a service or I have to reinstall the system, I can recover the configuration without starting from scratch.

It isn't just a matter of saving the Compose files. Persistent data and configurations must also form part of the recovery strategy.

Backups should also be kept outside the Raspberry Pi to protect against physical device or storage failure.

## 13. What do we have now?

| Service | Technology | Function |
|---|---|---|
| Pi-hole | Docker | DNS and blocking |
| Homepage | Docker | Dashboard |
| Uptime Kuma | Docker | Availability |
| Glances | Docker | Monitoring |
| Docker Socket Proxy | Docker | Restricted Docker access |
| Cloudflared | Docker | Private tunnel |
| Tailscale | Debian | VPN, Exit Node and Subnet Router |
| UFW | Debian | Firewall |
| systemd | Debian | Backup automation |

## 14. Next steps

The homelab still has room to grow. Some improvements I'd like to add are:

- Configure Uptime Kuma notifications, for instance via Telegram.
- Finish integrating all services and statuses into Homepage.
- Verify and consolidate remote use of Pi-hole as DNS via Tailscale.
- Add external storage for backups.
- Introduce historical performance metrics.
- Explore distributing services across several Raspberry Pis.
- Improve update and maintenance automation.

The idea isn't to install services for the sake of installing them, but to build infrastructure that is useful, secure and easy to maintain.

## Conclusion

This project has allowed me to experiment with technologies we normally find in professional infrastructures, but brought into a home environment.

Docker, DNS, VPNs, private tunnels, firewalls, monitoring and automation are also part of everyday life on any technology platform.

A Raspberry Pi 4 with 4 GB of RAM is no replacement for an enterprise server, but it is a fantastic platform for learning, testing architectures and building your own services.

Best of all, the project can grow little by little, incorporating new services without having to redesign the entire infrastructure.

**We'll keep expanding the homelab.**

## References

- [Raspberry Pi](https://www.raspberrypi.com/)
- [Debian](https://www.debian.org/)
- [Docker](https://www.docker.com/)
- [Pi-hole](https://pi-hole.net/)
- [Homepage](https://gethomepage.dev/)
- [Uptime Kuma](https://github.com/louislam/uptime-kuma)
- [Glances](https://github.com/nicolargo/glances)
- [Cloudflare Tunnel](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/)
- [Tailscale](https://tailscale.com/kb/)
- [UFW](https://help.ubuntu.com/community/UFW)
- [Hugo](https://gohugo.io/)
