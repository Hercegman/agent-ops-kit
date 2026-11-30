---
project: Warehouse
type: hub
tracker_project: OPS
---

# Warehouse

Stock and shipping for Kestrel Cycles. Label printing and the stock sync to the webshop.

## Systems

| Host | Role |
|---|---|
| wh-app-1 | Warehouse app and the stock sync worker |
| wh-print-1 | Label print server on the packing floor |

## Access notes

- VPN needed for wh-print-1.
- Stock sync runs every 5 minutes from cron on wh-app-1.

## Open items

- Stock sync has no retry on a webshop timeout.

## Cases

- [[2026-11-05 - Label printer queue stuck]]
- [[2026-11-19 - Stock sync drift]]
