"""Tiny sample app for the A3b script-harness proof (NIN-887).

Behaviours (inventory):
  B1 slugify lowercases and joins words with '-'
  B2 slugify strips punctuation
  B3 clamp bounds a value into [lo, hi]
  B4 parse_port accepts 1..65535, rejects out of range
  B5 initials takes first letters, uppercased, dot-joined
"""
import re


def slugify(text):
    cleaned = re.sub(r"[^a-z0-9 ]", "", text.lower())
    return "-".join(cleaned.split())


def clamp(value, lo, hi):
    return max(lo, min(hi, value))


def parse_port(text):
    port = int(text)
    if port < 1 or port > 65535:
        raise ValueError("port out of range")
    return port


def initials(name):
    return ".".join(part[0].upper() for part in name.split())
