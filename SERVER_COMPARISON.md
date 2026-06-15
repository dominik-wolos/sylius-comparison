# Sylius Server Comparison: FrankenPHP vs Nginx vs Apache

This repository contains Docker configurations for running Sylius with three different web servers for performance comparison.

## Overview

- **FrankenPHP**: Modern PHP application server with built-in HTTP/2, HTTP/3 support
- **Nginx**: Traditional reverse proxy with PHP-FPM
- **Apache**: Traditional web server with mod_php

## Port Mappings

Each configuration uses different ports to allow running them simultaneously:

| Server      | Web Port | MySQL Port | MailHog Port |
|-------------|----------|------------|--------------|
| FrankenPHP  | 8083     | 3307       | 8026         |
| Nginx       | 8084     | 3308       | 8027         |
| Apache      | 8085     | 3309       | 8028         |

## Prerequisites

- Docker and Docker Compose installed
- At least 4GB RAM available for Docker
- Ports 8083-8085 available

## Setup Instructions

### Initial Setup (Required for all servers)

First, install dependencies (only needs to be done once):

```bash
# Copy environment file
cp .env .env.local

# Install PHP dependencies (using any of the configurations)
docker compose -f compose.nginx.yml run --rm php composer install

# Install Node dependencies and build assets
docker compose -f compose.nginx.yml run --rm nodejs sh -c "yarn install && yarn build"
```

### Running FrankenPHP

```bash
# Start the services
docker compose -f compose.frankenphp.yml up -d

# Initialize database (first time only)
docker compose -f compose.frankenphp.yml exec frankenphp bin/console doctrine:database:create --if-not-exists
docker compose -f compose.frankenphp.yml exec frankenphp bin/console doctrine:migrations:migrate -n
docker compose -f compose.frankenphp.yml exec frankenphp bin/console sylius:fixtures:load -n

# Access the application
# Frontend: http://localhost:8083
# Admin: http://localhost:8083/admin (admin/sylius)

# Stop the services
docker compose -f compose.frankenphp.yml down
```

### Running Nginx

```bash
# Start the services
docker compose -f compose.nginx.yml up -d

# Initialize database (first time only)
docker compose -f compose.nginx.yml exec php bin/console doctrine:database:create --if-not-exists
docker compose -f compose.nginx.yml exec php bin/console doctrine:migrations:migrate -n
docker compose -f compose.nginx.yml exec php bin/console sylius:fixtures:load -n

# Access the application
# Frontend: http://localhost:8084
# Admin: http://localhost:8084/admin (admin/sylius)

# Stop the services
docker compose -f compose.nginx.yml down
```

### Running Apache

```bash
# Build the Apache image (first time only)
docker compose -f compose.apache.yml build

# Start the services
docker compose -f compose.apache.yml up -d

# Initialize database (first time only)
docker compose -f compose.apache.yml exec apache bin/console doctrine:database:create --if-not-exists
docker compose -f compose.apache.yml exec apache bin/console doctrine:migrations:migrate -n
docker compose -f compose.apache.yml exec apache bin/console sylius:fixtures:load -n

# Access the application
# Frontend: http://localhost:8085
# Admin: http://localhost:8085/admin (admin/sylius)

# Stop the services
docker compose -f compose.apache.yml down
```

## Performance Testing

### Using Apache Bench (ab)

```bash
# Test homepage
ab -n 1000 -c 10 http://localhost:8083/  # FrankenPHP
ab -n 1000 -c 10 http://localhost:8084/  # Nginx
ab -n 1000 -c 10 http://localhost:8085/  # Apache

# Test with keep-alive
ab -k -n 1000 -c 10 http://localhost:8083/
```

### Using wrk

```bash
# Install wrk first: brew install wrk (macOS) or apt-get install wrk (Linux)

# Test for 30 seconds with 10 connections
wrk -t4 -c10 -d30s http://localhost:8083/  # FrankenPHP
wrk -t4 -c10 -d30s http://localhost:8084/  # Nginx
wrk -t4 -c10 -d30s http://localhost:8085/  # Apache
```

### Using Siege

```bash
# Install siege first: brew install siege (macOS) or apt-get install siege (Linux)

# Benchmark with 25 concurrent users for 60 seconds
siege -c25 -t60s http://localhost:8083/  # FrankenPHP
siege -c25 -t60s http://localhost:8084/  # Nginx
siege -c25 -t60s http://localhost:8085/  # Apache
```

## Monitoring

### View logs

```bash
# FrankenPHP
docker compose -f compose.frankenphp.yml logs -f frankenphp

# Nginx
docker compose -f compose.nginx.yml logs -f nginx php

# Apache
docker compose -f compose.apache.yml logs -f apache
```

### Check resource usage

```bash
docker stats
```

## Troubleshooting

### Clear cache

```bash
# FrankenPHP
docker compose -f compose.frankenphp.yml exec frankenphp bin/console cache:clear

# Nginx
docker compose -f compose.nginx.yml exec php bin/console cache:clear

# Apache
docker compose -f compose.apache.yml exec apache bin/console cache:clear
```

### Reset database

```bash
# FrankenPHP
docker compose -f compose.frankenphp.yml exec frankenphp bin/console doctrine:database:drop --force
docker compose -f compose.frankenphp.yml exec frankenphp bin/console doctrine:database:create
docker compose -f compose.frankenphp.yml exec frankenphp bin/console doctrine:migrations:migrate -n
docker compose -f compose.frankenphp.yml exec frankenphp bin/console sylius:fixtures:load -n
```

## Comparison Metrics to Track

1. **Response Time**: Average, median, 95th percentile
2. **Throughput**: Requests per second
3. **Resource Usage**: CPU and memory consumption
4. **Concurrency**: Performance under different load levels
5. **Latency**: Time to first byte (TTFB)
6. **Error Rate**: Failed requests under load

## Notes

- Each server uses its own MySQL volume to prevent data conflicts
- FrankenPHP includes worker mode for improved performance
- Nginx uses PHP-FPM for PHP processing
- Apache uses mod_php with PHP embedded in the server
- All configurations use the same Sylius codebase and dependencies

## Architecture Differences

### FrankenPHP
- Single binary, no separate PHP-FPM process
- Built on top of Caddy web server
- Native HTTP/2 and HTTP/3 support
- Worker mode keeps application in memory

### Nginx
- Separate Nginx and PHP-FPM processes
- Nginx acts as reverse proxy to PHP-FPM
- Excellent at serving static files
- Battle-tested and widely used

### Apache
- PHP embedded via mod_php
- Single process handles both HTTP and PHP
- .htaccess support built-in
- Traditional and well-documented
