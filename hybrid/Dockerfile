FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY *.py ./
COPY veer/ veer/
COPY triada/ triada/
COPY examples/ examples/
COPY results/ results/
COPY --chmod=0555 bin/ bin/
USER 65534:65534
ENTRYPOINT ["python","-B","hybrid.py"]
