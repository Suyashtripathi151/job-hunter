# Job Hunter backend.
#
# The admin panel is a SEPARATE project (../job-hunter-admin) that builds
# its static assets into app/static/admin. Build it BEFORE building this
# image so those files are present in the build context:
#
#   cd ..\job-hunter-admin && npm install && npm run build   # -> server/app/static/admin
#   cd ..\job-hunter\server && docker build -t jobhunter-server .
#   docker run -p 8000:8000 --env-file .env jobhunter-server
#
# (app/static/admin is copied in via `COPY app/ app/` below, so it just
# needs to exist locally. If it's absent the server runs fine but /admin
# 404s.)
#
# Production notes:
#   - Put TLS in front (reverse proxy / load balancer); the client
#     refuses plain http:// to remote hosts.
#   - Set DATABASE_URL to PostgreSQL and run `alembic upgrade head`
#     (AUTO_CREATE_TABLES=false).

FROM python:3.12-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt "psycopg[binary]>=3.1"
COPY app/ app/
COPY alembic/ alembic/
COPY alembic.ini .

EXPOSE 8000
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
