# appconf

Layered application configuration: defaults < config file < environment.

    from appconf.loader import load_config
    cfg = load_config("app.ini", environ=os.environ)
    cfg["server"]["port"]

Environment variables look like `APP_SERVER__PORT=9000` (prefix, section, `__`, key).
