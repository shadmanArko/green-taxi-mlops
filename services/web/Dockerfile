FROM nginxinc/nginx-unprivileged:1.29-alpine@sha256:0c79d56aee561a1d81c63f00eee5fb5fe29279560cdc55e91425133104c7fbe6
# CI passes today's date: a changed build arg forces this layer to rebuild, so cached images
# still pick up OS security fixes published since the last build (at least daily).
ARG SECURITY_REFRESH=manual
USER 0
RUN apk upgrade --no-cache
USER 101
COPY nginx.conf /etc/nginx/nginx.conf
COPY proxy_common.conf /etc/nginx/proxy_common.conf
COPY site/ /usr/share/nginx/html/
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --start-interval=1s CMD ["wget", "-qO", "/dev/null", "http://127.0.0.1:8080/"]
