# Job Hunter backend + admin panel (one self-contained image).
#
# The admin panel (admin-ui/) is bundled: this build compiles it and the
# backend serves it at /admin. You run TWO processes in production: this
# server, and the desktop client on each user's machine.
#
#   docker build -t jobhunter-server .
#   docker run -p 8000:8000 --env-file .env jobhunter-server
#
# Production notes:
#   - Put TLS in front (reverse proxy / load balancer); the client
#     refuses plain http:// to remote hosts.
#   - Set DATABASE_URL to PostgreSQL and run `alembic upgrade head`
#     (AUTO_CREATE_TABLES=false).

FROM node:20-slim AS admin-ui
WORKDIR /build
COPY admin-ui/package.json admin-ui/package-lock.json* ./
RUN npm install --no-fund --no-audit
COPY admin-ui/ ./
# vite.config.js outputs to ../app/static/admin relative to admin-ui/
RUN mkdir -p /build/app && npm run build

FROM python:3.12-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt "psycopg[binary]>=3.1"
COPY app/ app/
COPY alembic/ alembic/
COPY alembic.ini .
COPY --from=admin-ui /build/app/static/admin app/static/admin

EXPOSE 8000
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
