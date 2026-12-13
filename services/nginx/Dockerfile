FROM nginx:stable-alpine@sha256:f0727776f9401cbf050049551a438f4a5343b007220b14c9432af54a0bb9a849 AS production
RUN apk add --no-cache tini=0.19.0-r3 \
    && sed -i '/^user /d;s#^pid .*;#pid /tmp/nginx.pid;#' /etc/nginx/nginx.conf \
    && chown -R nginx:nginx /var/cache/nginx
COPY services/nginx/default.conf /etc/nginx/conf.d/default.conf
COPY dist/ /usr/share/nginx/html/
USER nginx:nginx
EXPOSE 8080
ENTRYPOINT ["/sbin/tini", "-g", "--"]
CMD ["nginx", "-g", "daemon off;"]
