FROM python:3.11-slim

WORKDIR /app

# py 源自身依赖（requests/bs4/pyquery/pycryptodome），网关本身零依赖
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY base ./base
COPY server.py .

# sources 目录建议用 volume 挂载（见 docker-compose.yml），换 py 不用重建镜像
VOLUME /app/sources

ENV LX_PORT=8899
ENV LX_SOURCES_DIR=/app/sources
# 需要鉴权时取消下面注释（App 设置里同一个 token）
# ENV LX_TOKEN=

EXPOSE 8899

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8899/health',timeout=4).status==200 else 1)"

CMD ["python", "-u", "server.py"]
