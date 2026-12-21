# HTTPS

## Why it is mandatory
- `itms-services://` installs only work when **both the manifest plist and the IPA are served over HTTPS with a certificate iOS trusts** (public CA chain, hostname matches, not expired).
- The Profile Service callback (`/register/udid`) and `BASE_URL` embedded in the mobileconfig and manifests must be reachable by the iPhone itself at that https origin.
- **Self-signed certificates do not work** for itms-services installs on iOS (you can install a root CA profile on a device, but it is fragile and not supported here). Use a real domain + Let's Encrypt.
- Session cookies are `Secure` when `BASE_URL` is https.

## Setup with Caddy (default)
1. Create a DNS `A`/`AAAA` record: `ipa.example.com` → your server's public IP.
2. Open ports **80 and 443** to the internet (80 is needed for the ACME HTTP challenge/redirect).
3. In `docker/.env`: `SITE_ADDRESS=ipa.example.com`, `BASE_URL=https://ipa.example.com`, `ACME_EMAIL=you@example.com`.
4. `docker compose up -d`. Caddy obtains and renews the certificate automatically (state in the `caddy_data` volume — do not delete it).

## Verify issuance and renewal
```bash
docker compose logs caddy | grep -iE "certificate obtained|tls|acme"
curl -sI https://ipa.example.com/healthz          # valid TLS, 200
echo | openssl s_client -connect ipa.example.com:443 -servername ipa.example.com 2>/dev/null | openssl x509 -noout -issuer -dates
```
Caddy renews ~30 days before expiry. To confirm: re-run the `openssl` line periodically (or alert on `notAfter` < 14 days) and check `docker compose logs caddy` for "renew". Keep `caddy_data` persisted and ports 80/443 open.

## Alternative: nginx + certbot
Run the backend/frontend without Caddy (publish them on localhost) and use:
```nginx
server {
  listen 443 ssl http2;
  server_name ipa.example.com;
  ssl_certificate     /etc/letsencrypt/live/ipa.example.com/fullchain.pem;
  ssl_certificate_key /etc/letsencrypt/live/ipa.example.com/privkey.pem;
  add_header Strict-Transport-Security "max-age=31536000" always;
  add_header X-Content-Type-Options nosniff always;
  add_header Content-Security-Policy "frame-ancestors 'none'" always;
  client_max_body_size 4g;
  proxy_read_timeout 30m; proxy_send_timeout 30m; proxy_request_buffering off;

  location ~ ^/(api/|auth/|register/profile$|register/udid$|manifest/|ipas/|metrics$|healthz$) {
    proxy_pass http://127.0.0.1:8000;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto https;
    proxy_set_header X-Forwarded-For $remote_addr;
  }
  location / { proxy_pass http://127.0.0.1:8081; }   # frontend
}
server { listen 80; server_name ipa.example.com; return 301 https://$host$request_uri; }
```
Issue with `certbot --nginx -d ipa.example.com`; certbot installs a renewal timer (`systemctl list-timers | grep certbot`, test with `certbot renew --dry-run`). Block `/metrics` from the public (`allow 10.0.0.0/8; deny all;`) or set `METRICS_TOKEN`.
