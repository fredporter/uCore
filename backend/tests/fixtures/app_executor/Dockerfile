FROM python:3.12-alpine
COPY fixture_app.py /usr/local/bin/fixture-app
RUN chmod +x /usr/local/bin/fixture-app
# No ENTRYPOINT: the catalogue entrypoint argv IS the container command.
