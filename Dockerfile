FROM python:3.11-slim
COPY requirements.txt /
RUN pip3 install --upgrade pip
RUN pip3 install --no-cache-dir -r /requirements.txt
# Playwright's bundled node driver needs libatomic, which slim images lack
# and `--with-deps` doesn't install.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libatomic1 \
    && rm -rf /var/lib/apt/lists/*
RUN playwright install --with-deps chromium
COPY . /app
WORKDIR /app/src
EXPOSE 8000
ENV FLASK_ENV=production
CMD ["gunicorn", "-c", "gunicorn.conf.py", "app:server", "-k", "gevent"]
