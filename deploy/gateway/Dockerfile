# Login gateway: nginx + basic auth in front of the dashboards and Dagster.
FROM nginx:1.27-alpine
RUN apk add --no-cache openssl
COPY nginx.conf.template /etc/nginx/templates/default.conf.template
COPY 10-htpasswd.sh /docker-entrypoint.d/10-htpasswd.sh
COPY building.html /usr/share/nginx/html/building.html
RUN chmod +x /docker-entrypoint.d/10-htpasswd.sh
