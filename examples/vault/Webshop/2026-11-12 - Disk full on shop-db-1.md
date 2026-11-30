---
project: Webshop
date: 2026-11-12
tags: [postgres, disk]
ticket: OPS-101
---

# Disk full on shop-db-1

Hub: [[Webshop]]

## Problem

The disk alert fired on shop-db-1 at 91 percent. Old WAL archives were never pruned.

## Fix

Pruned archives older than 7 days and added a retention setting to the archive job.

## Verification

Disk at 54 percent after the prune. Alert cleared. Next archive run kept 7 days.
