---
project: Webshop
type: hub
tracker_project: OPS
---

# Webshop

Public storefront of Kestrel Cycles. Orders, catalogue, checkout.

## Systems

| Host | Role |
|---|---|
| shop-web-1, shop-web-2 | App servers behind the load balancer |
| shop-db-1 | PostgreSQL primary, nightly dump to object storage |
| shop-cache-1 | Redis, sessions and catalogue cache |

## Access notes

- Deploys run from CI only.
- Read-only DB access through the `shop_ro` role.
- Operations tickets go to OPS. The development backlog SHOP is owned by the
  webshop team and is read only for agents.

## Open items

- Checkout p95 latency creeps up during sales.
- Image resize job has no alert.

## Cases

- [[2026-11-12 - Disk full on shop-db-1]]
- [[2026-11-24 - Checkout 502 after deploy]]
