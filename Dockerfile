FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY *.py *.html *.json *.csv ./
RUN useradd -m researcher && chown researcher /app
USER researcher
ENV BIND=0.0.0.0
EXPOSE 8000
CMD ["python","-u","app.py","--daily"]
