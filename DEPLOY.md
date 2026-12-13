# Deploying PolyArbitrage with Coolify

This guide assumes Coolify runs on one machine and the app runs on a separate
AWS instance that Coolify manages. Each step ends with a check. If a check
fails, stop and fix that step before going on: the later steps can't work
without it.

In the examples the domain is `arbi.domainandco.com`. Replace `AWS_IP` with
the instance's public IP.

## 1. Prepare the AWS instance

1. Give the instance an **Elastic IP**, so its public address doesn't change
   when it restarts.
2. In the instance's **security group**, allow inbound:
   - TCP 22 from the Coolify server's IP (Coolify manages it over SSH)
   - TCP 80 and TCP 443 from anywhere
3. In Coolify, under **Servers**, add the instance with that IP and click
   **Validate Server**. Coolify installs Docker if it's missing.
4. On the server's **Proxy** tab, choose Traefik and start it.

**Check (from your own machine):**

```bash
curl -s -o /dev/null -w '%{http_code}\n' http://AWS_IP/
```

`404` is correct at this point: Traefik is answering, but nothing is deployed
yet. A timeout means port 80 is closed in the security group, or the proxy
isn't running.

## 2. Point the domain at the instance

In Cloudflare, under **DNS** for `domainandco.com`:

- Type `A`, name `arbi`, content `AWS_IP`.
- Set proxy status to **DNS only** (grey cloud) for now.

With the grey cloud, Coolify can get a Let's Encrypt certificate directly,
and errors come straight from your server instead of through Cloudflare.
You'll switch the orange cloud on at the end.

**Check:**

```bash
dig +short arbi.domainandco.com
```

This must print exactly `AWS_IP`. If it prints anything else, or a
Cloudflare address (104.x or 172.67.x), the record is wrong or still proxied.
Wait a minute and try again.

## 3. Create the resource in Coolify

1. **Projects → (your project) → + New → Resource**.
2. Choose **Private Repository (with GitHub App)**, or a deploy key, and pick
   `domainandco/PolyArbitrage`, branch `main`.
3. **Build Pack: Docker Compose**. Base directory `/`, compose file
   `/docker-compose.yml`.
4. **Server / destination: the AWS server**, not the server Coolify itself
   runs on.
5. Under **Environment Variables**, set:

   | Variable | Value |
   | --- | --- |
   | `DASHBOARD_PASSWORD` | the password for the dashboard |
   | `SESSION_SECRET` | output of `openssl rand -hex 32` |
   | `POSTGRES_PASSWORD` | output of `openssl rand -hex 16` |

   Leave `COOKIE_SECURE` unset (it defaults to `true`). Add the
   `POLYMARKET_*` variables from `.env.example` only when you want trading.
6. In the list of services, set a domain on **web** only:
   protocol `https`, domain `arbi.domainandco.com`, port `3000`. Leave `api`,
   the bots and `db` without a domain.
7. Remove this domain from any other resource, on any server. Two resources
   claiming the same domain can each break the other.
8. Click **Deploy** and wait until the deployment log says it finished.
   After any later change to domains or variables, use **Redeploy**: a
   restart keeps the old container settings.

**Check (SSH into the AWS instance):**

```bash
docker ps --format 'table {{.Names}}\t{{.Status}}'
```

You should see `coolify-proxy`, plus `web-…`, `api-…` (healthy), `db-…`
(healthy), `discovery-…`, `updater-…`, `archiver-…`, `finder-…` and `scanner-…`, all `Up`.
If a container keeps restarting, read its logs with `docker logs <name>`.

## 4. Check the proxy on the instance

Still on the instance, ask the local proxy for the site, skipping DNS and
Cloudflare:

```bash
curl -sk -o /dev/null -w '%{http_code}\n' --resolve arbi.domainandco.com:443:127.0.0.1 https://arbi.domainandco.com/login
```

- `200`: the app is deployed and routed correctly. Go to step 5.
- `503` ("no available server"): the proxy has the domain but can't reach the
  `web` container. Go to "Proxy can't reach web" below.
- `404`: the proxy doesn't know the domain. The domain isn't set on `web`, or
  the resource was restarted instead of redeployed.

## 5. Open the site and switch Cloudflare on

1. Open `https://arbi.domainandco.com` and sign in with `DASHBOARD_PASSWORD`.
2. In Cloudflare, under **SSL/TLS → Overview**, set the mode to **Full
   (strict)**. Never use Flexible: it causes a redirect loop.
3. Switch the `arbi` record to **Proxied** (orange cloud).
4. Reload the site.

The first discovery sweep takes about a minute. Correlations fill in over the
next hour while price history is backfilled.

## Troubleshooting

### Proxy can't reach web (503 in step 4)

The proxy and the `web` container must share a Docker network. On the
instance, run:

```bash
WEB=$(docker ps --format '{{.Names}}' | grep '^web-' | head -1)
echo "web:   $(docker inspect $WEB --format '{{range $n,$_ := .NetworkSettings.Networks}}{{$n}} {{end}}')"
echo "proxy: $(docker inspect coolify-proxy --format '{{range $n,$_ := .NetworkSettings.Networks}}{{$n}} {{end}}')"
docker inspect $WEB --format '{{range $k,$v := .Config.Labels}}{{$k}}={{$v}}{{"\n"}}{{end}}' | grep -i traefik
docker logs coolify-proxy --tail 100 2>&1 | grep -iE 'error|unable|arbi'
```

- If the two network lists share no name, attach the proxy to web's network,
  then rerun the step 4 check:

  ```bash
  docker network connect <network-name-from-web> coolify-proxy
  ```

  For a permanent fix, open the resource's **Advanced** settings, turn on
  **Connect to Predefined Network**, and redeploy.
- If a `traefik.docker.network` label names a network that isn't in web's
  list, that's the cause too: the network fix above solves it.
- If the Traefik labels list no `Host(\`arbi.domainandco.com\`)` rule, the
  domain isn't on this container. Set it on `web` and redeploy.

### What each public error means

| You see | Cause |
| --- | --- |
| Cloudflare error 521 or 522 | Ports 80/443 closed in the security group, or the proxy is stopped |
| Too many redirects | Cloudflare SSL mode is Flexible; set it to Full (strict) |
| Cloudflare error 526 | Strict mode, but Coolify has no valid certificate yet. Grey-cloud the record, redeploy, wait a minute, then turn the orange cloud back on |
| `no available server` publicly, `200` in step 4 | DNS points at another server. Fix step 2 |
| `no available server` in step 4 too | Proxy can't reach web (see above) |
| Sign-in page keeps coming back | The site is being served over plain HTTP; open it with `https://` |
