FROM python:3.12-slim@sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14 AS base
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONUTF8=1
COPY veer_mini.py ./
COPY veer ./veer
COPY web ./web
COPY reports ./reports
USER 10001:10001

FROM base AS test
COPY reproduce.py ./
COPY test_*.py ./
RUN python -m unittest discover && python veer_mini.py --quiet && python -m veer run && python -c "from pathlib import Path; Path('/tmp/tests-passed').touch()"

FROM base AS runtime
COPY --from=test /tmp/tests-passed /app/tests-passed
EXPOSE 8765
HEALTHCHECK --interval=20s --timeout=4s --start-period=15s --start-interval=2s --retries=3 CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/api/health',timeout=3).close()"]
CMD ["python", "-m", "veer", "serve", "--container"]
