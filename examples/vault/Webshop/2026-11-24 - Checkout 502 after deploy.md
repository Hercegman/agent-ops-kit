---
project: Webshop
date: 2026-11-24
tags: [deploy, nginx]
ticket: OPS-104
---

# Checkout 502 after deploy

Hub: [[Webshop]]

## Problem

Checkout returned 502 for about 6 minutes after a deploy. shop-web-2 started before migrations finished.

## Fix

Rolled shop-web-2 back, ran migrations, redeployed. Added a migration gate to the deploy job.

## Verification

Synthetic checkout passed 20 times in a row. No 502 in the access log after the redeploy.
