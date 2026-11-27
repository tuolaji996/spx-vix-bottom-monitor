# docker build -t spx-monitor https://github.com/tuolaji996/spx-vix-bottom-monitor.git
# docker run -d --name spx -p 127.0.0.1:8787:8787 -e SPX_ADMIN_TOKEN=<your-long-password> -v spx-data:/data spx-monitor
FROM python:3.12-slim
WORKDIR /app
COPY SPX-VIX-Bottom-Detection-Prompt.md ./
COPY webapp ./webapp
RUN pip install --no-cache-dir -r webapp/requirements.txt
ENV SPX_DOCKER=1 SPX_HOST=0.0.0.0 SPX_PORT=8787 SPX_DATA_DIR=/data PYTHONUNBUFFERED=1
VOLUME /data
EXPOSE 8787
CMD ["python", "webapp/server.py"]
