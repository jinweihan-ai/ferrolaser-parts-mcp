FROM python:3.12-slim
RUN pip install --no-cache-dir "mcp>=1.9" httpx
WORKDIR /app
COPY app/ /app/
EXPOSE 8890
CMD ["python", "server.py"]
