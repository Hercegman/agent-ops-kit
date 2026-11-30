---
project: Warehouse
date: 2026-11-19
tags: [sync, cron]
ticket: OPS-103
---

# Stock sync drift

Hub: [[Warehouse]]

## Problem

Webshop showed 14 items in stock that the warehouse had sold out. The sync cron had stopped after a failed run left a lock file.

## Fix

Removed the stale lock and made the worker clear locks older than 15 minutes.

## Verification

Ran the sync by hand, counts match for the 14 items. Next three cron runs succeeded.
