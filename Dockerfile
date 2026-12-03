ARG BASE_IMAGE
FROM node:22-alpine3.20 AS frontend
ARG SOURCE_REF
RUN apk add --no-cache git python3
WORKDIR /app
RUN test -n "$SOURCE_REF" && git init && git remote add origin https://github.com/open-webui/open-webui.git \
    && case "$SOURCE_REF" in \
        v*) git fetch --depth=1 origin "refs/tags/$SOURCE_REF" && git checkout --detach FETCH_HEAD ;; \
        *) git fetch --depth=1 origin "$SOURCE_REF" && git checkout --detach FETCH_HEAD \
            && test "$(git rev-parse HEAD)" = "$SOURCE_REF" ;; \
    esac && git rev-parse HEAD
COPY patch_frontend.py PersonalMcpCredentials.svelte /tmp/mcp-ui/
RUN python3 /tmp/mcp-ui/patch_frontend.py /app
RUN ONNXRUNTIME_NODE_INSTALL_CUDA=skip npm ci --force
ARG NODE_HEAP_MB=8192
ENV NODE_OPTIONS=--max-old-space-size=${NODE_HEAP_MB}
ENV APP_BUILD_CHANNEL=custom
RUN APP_BUILD_HASH="$(git rev-parse HEAD)" npm run build && test -f /app/build/index.html

FROM ${BASE_IMAGE}
COPY install_backend.py patch.py personal_mcp.py personal_mcp_store.py personal_mcp.html /tmp/mcp-patch/
RUN python /tmp/mcp-patch/install_backend.py /app/backend/open_webui \
    && rm -rf /tmp/mcp-patch \
    && test -f /app/build/index.html && rm -rf /app/build
COPY --from=frontend /app/build /app/build
LABEL org.openwebui.personal-mcp.ui="0.3" org.openwebui.personal-mcp.bundle="0.3.1"
