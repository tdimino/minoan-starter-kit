# Cloudflare domain routing

Use this runbook for Pages custom domains, canonical-host redirects, and domain-to-domain forwarding.

## Choose the routing mechanism

- Attach a hostname that should serve a Pages project through **Workers & Pages → project → Custom domains**. Wrangler does not currently expose a Pages custom-domain command.
- Forward one hostname or domain to another with **Single Redirects**. Use the Rulesets API for automation because Wrangler does not currently expose Redirect Rules commands.
- Keep the redirecting domain as its own active Cloudflare zone. Delegating the destination zone does not delegate the source zone.

## Permissions

Prefer a scoped API token over a Global API Key. Restrict the token to the exact zones being changed.

- `Zone Read` resolves and inspects the zone.
- `DNS Read` inspects records; `DNS Write` creates, updates, or removes records.
- `Dynamic URL Redirects Read` inspects the phase entry point; `Dynamic URL Redirects Write` manages Single Redirects.

Cloudflare may label write permissions as **Edit** in the dashboard and **Write** in API documentation.

Verify access before mutation:

```sh
curl -sS -H "Authorization: Bearer $CLOUDFLARE_API_TOKEN" \
  "https://api.cloudflare.com/client/v4/zones?name=example.com"
```

An API error `10000` means the token lacks permission for that resource. Do not fall back to the Global API Key merely to bypass a scoped-token failure.

## Redirect an entire domain while preserving paths and queries

This example redirects both `example.com` and `www.example.com` to `https://example.org`.

1. Confirm that the source zone is active and delegated to its assigned Cloudflare nameservers.
2. List existing DNS records and redirect rules. Preserve mail, TXT, verification, and unrelated subdomain records.
3. Create proxied placeholder A records for redirect-only HTTP hostnames:

```json
{
  "type": "A",
  "name": "example.com",
  "content": "192.0.2.1",
  "ttl": 1,
  "proxied": true
}
```

Create the same record for `www.example.com`. `192.0.2.1` is an IANA documentation address used here only to activate Cloudflare's proxy; the redirect runs before an origin request.

4. Add one enabled rule to the zone entry-point ruleset for `http_request_dynamic_redirect`:

```json
{
  "action": "redirect",
  "action_parameters": {
    "from_value": {
      "status_code": 301,
      "target_url": {
        "expression": "concat(\"https://example.org\", http.request.uri.path)"
      },
      "preserve_query_string": true
    }
  },
  "expression": "(http.host eq \"example.com\") or (http.host eq \"www.example.com\")",
  "description": "Canonical domain redirect",
  "enabled": true
}
```

If no entry-point ruleset exists, create a zone ruleset with `kind: "zone"`, `phase: "http_request_dynamic_redirect"`, and the rule above. If it exists, append the rule with the ruleset-rules endpoint. Do not replace the complete ruleset unless intentionally preserving every existing rule in the submitted payload.

5. Verify HTTP and HTTPS, apex and `www`, path retention, and query retention:

```sh
curl -sS -I "http://example.com/path?q=term"
curl -sS -I "https://www.example.com/path?q=term"
```

Expect `301` and `Location: https://example.org/path?q=term`. Avoid redirect chains by ensuring the destination is already canonical.

## Safety checks

- Redirect rules only run when incoming hostname traffic is proxied by Cloudflare.
- Remove or replace only conflicting web records. Do not delete MX, DKIM, DMARC, SPF, verification, or unrelated subdomain records.
- Inspect the current phase entry point before creating a ruleset. A zone has only one entry-point ruleset per phase.
- Use `301` after the destination is stable; use `302` during a reversible trial.
- Preserve paths and query strings unless the product explicitly requires collapsing every request to the destination homepage.

## Official references

- https://developers.cloudflare.com/rules/url-forwarding/examples/redirect-all-another-domain/
- https://developers.cloudflare.com/rules/url-forwarding/single-redirects/create-api/
- https://developers.cloudflare.com/pages/how-to/www-redirect/
- https://developers.cloudflare.com/dns/proxy-status/use-cases/
- https://developers.cloudflare.com/fundamentals/api/reference/permissions/
