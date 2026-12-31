FROM node:22-alpine AS frontend-build
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
COPY backend/high_probability_defaults.json backend/strategy_guide_defaults.json /backend/
COPY backend/strategy_profiles/balanced.json /backend/strategy_profiles/balanced.json
RUN npm run build

FROM nginx:1-alpine AS web
COPY deploy/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=frontend-build /web/dist/ /usr/share/nginx/html/

FROM python:3.12-slim AS api
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app
WORKDIR /app
COPY backend/requirements.txt ./backend/requirements.txt
RUN python -m pip install --no-cache-dir -r backend/requirements.txt
COPY backend/ ./backend/
COPY breakout_algo.py trade_management.py ./
RUN groupadd --gid 10001 myalgo \
    && useradd --uid 10001 --gid myalgo --no-create-home --shell /usr/sbin/nologin myalgo \
    && mkdir -p /app/data_cache /app/results /var/lib/myalgo \
    && chown -R myalgo:myalgo /app/data_cache /app/results /var/lib/myalgo
USER myalgo
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
