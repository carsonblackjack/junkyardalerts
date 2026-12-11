from web import create_app

# The Flask website on its own. `python run_web.py` runs this for local
# development (no Parts Hunter connector).
flask_app = create_app()


def _build_app():
    """What Render serves (`gunicorn run_web:app`, see gunicorn.conf.py):
    the website plus the Parts Hunter connector at /mcp. If the connector
    can't load for any reason, the website still runs on its own."""
    try:
        from parts_hunter.server import build_asgi_app

        return build_asgi_app(flask_app)
    except Exception as error:  # pragma: no cover - safety net for deploys
        print(f"[parts-hunter] connector disabled, could not load: {error!r}", flush=True)
        from a2wsgi import WSGIMiddleware

        return WSGIMiddleware(flask_app)


app = _build_app()

if __name__ == "__main__":
    flask_app.run(debug=True)
