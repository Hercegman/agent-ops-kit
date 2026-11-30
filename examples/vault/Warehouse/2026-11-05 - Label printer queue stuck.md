---
project: Warehouse
date: 2026-11-05
tags: [printing]
ticket: OPS-98
---

# Label printer queue stuck

Hub: [[Warehouse]]

## Problem

Packing reported no labels for 20 minutes. The print queue on wh-print-1 held one corrupt job.

## Fix

Removed the corrupt job and restarted the spooler. Added a queue length check.

## Verification

Test label printed. Queue length back to zero. Packing confirmed normal flow.
