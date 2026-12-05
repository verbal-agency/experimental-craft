"""Canary promotion over MCP Events: compare ways of building the client, then add a model.

A deploy agent runs a canary of the checkout service from 02:00 to 08:00 and
promotes it at 08:00 only if no alert related to the canary fired during that
window. It watches platform alerts through an MCP Events subscription that may
drop. See README.md, section "The canary experiment".
"""
