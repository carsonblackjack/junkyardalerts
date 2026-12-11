# Gunicorn reads this file automatically when Render runs
# `gunicorn run_web:app`.
#
# run_web:app is an ASGI app (the website plus the Parts Hunter connector
# at /mcp), so Gunicorn needs the Uvicorn worker to serve it.
worker_class = "uvicorn_worker.UvicornWorker"
workers = 1

# Render's proxy sits in front of the app. Trust its X-Forwarded-For /
# X-Forwarded-Proto headers so the site sees each visitor's real address
# and https.
forwarded_allow_ips = "*"
