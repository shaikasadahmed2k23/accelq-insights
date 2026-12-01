"""gunicorn worker class for production (scripts/start.sh).

uvicorn's stock worker already trusts X-Forwarded-For/-Proto from gunicorn's --forwarded-allow-ips;
this subclass makes proxy_headers explicit (the equivalent of `uvicorn --proxy-headers`) and leaves
logging to app.logging_config, which writes JSON lines in production.
"""

from uvicorn.workers import UvicornWorker


class ProxyUvicornWorker(UvicornWorker):
    CONFIG_KWARGS = {"proxy_headers": True, "server_header": False, "date_header": True}
