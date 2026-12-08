# Security Policy

Voice Now is self-hosted software: you run it on infrastructure you control, with
your own Meta app and your own model provider keys. That makes the security of
this repository — and of the defaults it ships — worth reporting properly.

## Do not open a public issue

**Please do not report a vulnerability in a public GitHub issue, discussion,
pull request or chat.** A public report tells everyone who runs the stack, before
a fix exists. Use one of the private channels below.

## How to report

1. **Preferred: GitHub private vulnerability reporting.** Open the repository's
   **Security** tab → **Report a vulnerability**. This opens a private advisory
   visible only to the maintainers, and it keeps the whole discussion, the patch
   and the credit in one place.
2. **Email:** `support@voicenow.id` with the subject line starting
   `[security]`. Use this if you cannot use GitHub or do not have an account.

Please include what you can:

- the affected version, tag or commit (`git rev-parse HEAD`), and how you run it
  (Docker Compose, Coolify, Railway, Render, bare metal);
- the minimal reproduction — request, payload, configuration — and the impact you
  believe it has;
- any logs, with tokens, keys, phone numbers and customer data redacted.

Encrypt nothing, but do not paste real customer data, access tokens or Meta
credentials into a report. Replace them with placeholders.

## What happens next

| Step | Target |
| --- | --- |
| Acknowledgement of your report | 3 business days |
| Initial triage and severity assessment | 10 business days |
| Fix or mitigation plan shared with you | 30 days for high and critical severity |
| Public disclosure | coordinated with you, after a fix ships |

This is a volunteer-maintained open-source project. There is **no bug bounty and
no payment** for reports; credit is given in the advisory and the changelog
unless you ask otherwise. Please give us a reasonable window to fix the issue
before publishing details.

## Scope

In scope — anything in this repository that a deployment runs:

- the FastAPI API, its JWT/JWKS verification and tenant isolation
- the Next.js dashboard, its auth flows and server-side routes
- database migrations and row-level security policies in `migrations/`
- the Docker images, Compose files and deploy templates
- plugin transport (HMAC-SHA256 signing, SSRF guard, timeout handling)
- prompt/inbox/RAG handling of untrusted input (prompt injection, SSRF via
  imported URLs, path traversal)
- secret handling: how environment variables, Meta tokens and keys are stored or
  logged

Out of scope:

- the Meta / WhatsApp Business Platform, model providers and other third-party
  services — report those to the provider
- misconfiguration of *your* deployment (open ports, no TLS, unrotated demo
  credentials, `ALLOW_OPEN_API=1` in production)
- the demo credentials in `.env.example`: they are public by design, allowlisted
  in `.gitleaks.toml`, and documented as local-development-only. Leaking them is
  not a vulnerability; shipping them to a public host is a deployment mistake
- vulnerabilities that require an already-compromised host, browser extension or
  physical access
- brute-force or volumetric denial of service, and missing security headers with
  no demonstrated impact
- automated scanner output without a working proof of concept

## Hardening a deployment

The defaults are for a single-machine local stack. Before exposing an install:

- rotate `JWT_SECRET`, the anon/service_role keys, `GOTRUE_JWT_KEYS`,
  `PGRST_JWT_SECRET` and the keys in `docker/kong.yml` together;
- put TLS in front of the dashboard and the webhook, and keep every published
  port bound to `127.0.0.1`;
- never run with `ALLOW_OPEN_API=1`;
- run `./scripts/check-internal-identifiers.sh` and gitleaks before publishing a
  fork — CI runs both.

## Supported versions

The project has not cut versioned maintenance branches yet. Security fixes land on
`main` and on the latest tagged release; older commits are not patched
individually.
