FROM python:3.12-slim@sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14
WORKDIR /stand
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUTF8=1 PYTHONUNBUFFERED=1
COPY . .
USER 10001:10001
RUN python -B verify.py
HEALTHCHECK --interval=20s --timeout=4s --start-period=15s --start-interval=2s --retries=3 CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8766/health',timeout=3).close()"]
EXPOSE 8766
CMD ["python","-B","app.py","--container"]
