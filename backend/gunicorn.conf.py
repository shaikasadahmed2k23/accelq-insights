"""gunicorn settings, loaded automatically from the working directory (/app in the image).

Command-line flags in scripts/start.sh (workers, bind, forwarded-allow-ips) take precedence. This
file only makes gunicorn's own lines ("Booting worker ...") JSON, like the app's, so every line in
Render's log is one JSON object.
"""

logconfig_dict = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"json": {"()": "app.logging_config.JsonFormatter"}},
    "handlers": {"stdout": {"class": "logging.StreamHandler", "formatter": "json", "stream": "ext://sys.stdout"}},
    "loggers": {
        "gunicorn.error": {"handlers": ["stdout"], "level": "INFO", "propagate": False},
        # One structured line per request comes from app.middleware.AccessLogMiddleware instead.
        "gunicorn.access": {"handlers": [], "level": "WARNING", "propagate": False},
    },
    "root": {"handlers": ["stdout"], "level": "INFO"},
}
