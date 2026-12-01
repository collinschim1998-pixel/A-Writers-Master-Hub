"""Compatibility ASGI entrypoint. Actual app is implemented in server.py.

Railway deployment is configured through railway.json and Dockerfile to
initialize the administrator and start server:app instead of relying on main.
"""
from server import app
