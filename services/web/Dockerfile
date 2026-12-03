FROM nginxinc/nginx-unprivileged:1.31-alpine@sha256:b5047b9b76845eac124358373c6852377c52e4b05834a47647e955dd91cb8f1e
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
