---
project: Office-IT
date: 2026-11-08
tags: [backup]
ticket: OPS-99
---

# Backup job failed on office-nas-1

Hub: [[Office-IT]]

## Problem

The nightly backup failed two nights in a row. The target volume had run out of snapshots.

## Fix

Raised the snapshot limit and set pruning to keep 30 daily snapshots.

## Verification

Manual backup run finished. The next morning report was green.
