---
project: Office-IT
date: 2026-11-21
tags: [wifi]
ticket: OPS-102
---

# Wi-Fi drops in the meeting room

Hub: [[Office-IT]]

## Problem

Calls in the meeting room dropped every few minutes. office-ap-2 and a neighbour network shared a channel.

## Fix

Moved office-ap-2 to a free channel and lowered its transmit power one step.

## Verification

A 45 minute test call had no drops. Roaming between access points still works.
