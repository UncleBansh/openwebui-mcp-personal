# Open WebUI Personal MCP Credentials

[Русская инструкция](README.ru.md) · [Changelog](CHANGELOG.md)

An unofficial patch for [Open WebUI](https://github.com/open-webui/open-webui) that lets users bring their own tokens to shared MCP connections. An administrator configures a connection once. Open WebUI inserts each user's saved values into HTTP headers when its native MCP client connects.

- Works with MCP Streamable HTTP and header-based authentication.
- The **Personal MCP connections** tab lists each connection on one collapsible row. Expanding a connection shows its key fields and actions.
- A connection can use multiple independent keys. Each user can replace individual values, list available tools to test the connection, or delete their saved values.
- Values are encrypted with Fernet in SQLite and bound to a user, connection ID, endpoint and header templates. Saved secrets stay on the server.

## Docker Compose
```
└── owui
    ├── data
    ├── docker-compose.yml
    └── openwebui-mcp-personal
```


```yaml
services:
  open-webui:
    image: ${OPENWEBUI_MCP_IMAGE:-open-webui-personal-mcp:${OWUI_VERSION:-v0.13.5}-v0.3.1}
    build:
      context: ./openwebui-mcp-personal
      args:
        BASE_IMAGE: ghcr.io/open-webui/open-webui:${OWUI_VERSION:-v0.13.5}
        SOURCE_REF: ${OWUI_VERSION:-v0.13.5}
        NODE_HEAP_MB: ${NODE_HEAP_MB:-8192}
    ports:
      - "${OPENWEBUI_BIND_ADDRESS:-127.0.0.1}:${OPENWEBUI_PORT:-3000}:8080"
    volumes:
      - ./data/open-webui:/app/backend/data
    environment:
      WEBUI_SECRET_KEY: ${WEBUI_SECRET_KEY:?Set WEBUI_SECRET_KEY in .env}
      ENABLE_TOOL_SERVERS: "true"
      AIOHTTP_CLIENT_SESSION_TOOL_SERVER_SSL: "true"
      MCP_CREDENTIALS_ENCRYPTION_KEY: ${MCP_CREDENTIALS_ENCRYPTION_KEY:?Set MCP_CREDENTIALS_ENCRYPTION_KEY in .env}
      MCP_CREDENTIALS_DB: /app/backend/data/mcp-credentials.sqlite3
      MCP_CREDENTIALS_TRUSTED_HTTP_HOSTS: ${MCP_CREDENTIALS_TRUSTED_HTTP_HOSTS:-}
    restart: unless-stopped
```
### Fresh installation

You need Docker with Compose and network access to GitHub, GitHub Container Registry and npm during the build. The frontend build uses an 8 GiB Node heap limit by default. Adjust `NODE_HEAP_MB` if needed.

From the cloned project directory, copy the [environment template](.env.example) to `.env` and restrict its permissions.

```bash
cp -n .env.example .env
chmod 600 .env
```

For a fresh installation, generate two separate secrets and use their outputs in `.env`.

| Variable | Command |
| --- | --- |
| `WEBUI_SECRET_KEY` | `openssl rand -hex 32` |
| `MCP_CREDENTIALS_ENCRYPTION_KEY` | `python3 -c 'import base64,secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())'` |

The [Compose file](compose.yaml) uses Open WebUI [v0.13.5](https://github.com/open-webui/open-webui/releases/tag/v0.13.5) by default. `OWUI_VERSION` selects the same release for the base image and frontend sources. Other Open WebUI versions may require changes to the patch.

```bash
docker compose config --quiet
docker compose build open-webui
docker compose up -d --no-build --pull never open-webui
```

Open `http://127.0.0.1:3000` on the Docker host. Set `OPENWEBUI_PORT` to change the port or `OPENWEBUI_BIND_ADDRESS` to change the bind address. Put a remotely accessed instance behind HTTPS. The example stores Open WebUI data and MCP credentials in `./data/open-webui/`.

### Existing Compose installation

Keep the existing Compose service, networks, data mount, `WEBUI_SECRET_KEY` and, if you already use this patch, the Fernet key and database path. Back up the persistent data and configuration. Retain a local tag for the running image before building an update.

Place this repository next to your existing Compose file as `openwebui-mcp-personal/`. Copy the `image` and `build` settings and the MCP-related environment variables from [compose.yaml](compose.yaml) into your existing `open-webui` service. Use `./openwebui-mcp-personal` as `build.context`, set `OWUI_VERSION` to match your upstream release and keep your existing ports, volumes and other environment variables. Validate, rebuild and recreate only Open WebUI.

```bash
docker compose config --quiet
docker compose build open-webui
docker compose up -d --no-deps --no-build --pull never open-webui
```

For an image-only service, [build.sh](build.sh) can build from the running Open WebUI image and save a rollback tag. It checks that the upstream revision matches the source. The default container name is `open-webui`. Set `OPENWEBUI_CONTAINER` if yours is different. Run these commands from the existing Compose directory, leaving its service configured without `build:`.

```bash
bash openwebui-mcp-personal/build.sh v0.13.5
docker compose -f compose.yaml -f openwebui-mcp-personal/compose.mcp.yaml config --quiet
docker compose -f compose.yaml -f openwebui-mcp-personal/compose.mcp.yaml \
  up -d --no-deps --no-build --pull never open-webui
```

Use the release matching your image in the `build.sh` command. With the override, use the same two `-f` arguments on subsequent runs. To roll back, start the previous image by setting `OPENWEBUI_MCP_IMAGE` to its local rollback tag and running Compose with `--no-build --pull never`.

## Configure an MCP connection

1. In Open WebUI, open **Admin Settings → Integrations → External Tool Servers**.
2. Add an enabled **MCP Streamable HTTP** connection with a unique, stable ID, an endpoint URL and read access for the intended users or groups.
3. Set **Auth** to **None** and set **Headers** to a JSON object with placeholders. For a personal Redmine key, use this configuration.

   ```json
   {"X-Redmine-API-Key": "${MCP_USER_KEY}"}
   ```

   A gateway and a downstream service can use different keys.

   ```json
   {
     "Authorization": "Bearer ${MCP_USER_GATEWAY_TOKEN}",
     "X-Redmine-API-Key": "${MCP_USER_REDMINE_KEY}"
   }
   ```

4. As a user, open **Profile → Settings → Personal MCP connections**, expand the connection and enter your own values. Blank fields keep existing values. Select **Save**, then **Test**. The test lists MCP tools without invoking them.
5. Enable the connection in a new chat. The native MCP tools work under the permissions of the user's credentials.

Placeholders have the form `${MCP_USER_NAME}` with an uppercase letter followed by uppercase letters, digits or underscores after `MCP_USER_`. A connection supports up to 32 distinct names. Repeated names reuse one value. Values must be printable ASCII and at most 4096 characters each. Reserved transport headers cannot carry credentials. The standalone settings page is at `/api/v1/mcp-credentials/ui` on the same origin after signing in to Open WebUI.

Use HTTPS with certificate verification. For an internal HTTP endpoint, set `MCP_CREDENTIALS_TRUSTED_HTTP_HOSTS` to a comma-separated list such as `mcp-gateway:4000,redmine.internal` and recreate the container. Entries match the exact host and port, with port 80 assumed when omitted. HTTP sends credentials in cleartext.

## Storage and compatibility

- Back up the credential database, the corresponding Fernet key and the connection configuration together. Store the key securely outside the repository. Deleting an entry in Open WebUI does not revoke the token at its source.
- Changing the URL, connection ID or personal header templates can require users to re-enter their keys. Compatible `${MCP_USER_KEY}` records remain readable. When adding a new field to a legacy connection, preserve the exact old ID, URL and `${MCP_USER_KEY}` header templates to retain the old key during migration. An image rollback to v0.2.1 cannot read migrated multi-key rows.
- SQLite is intended for one Open WebUI node. The patch supports Streamable HTTP headers and relies on Open WebUI's connection access checks and MCP transport.
- If a connection is missing from the list, check that it is enabled, has a unique ID and the user has read access. Check the placeholder syntax and HTTP allowlist. If storage returns 503, verify the existing Fernet key and database permissions before changing either.

## Development

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-test.txt
python -m unittest discover -v
```

The tests cover encrypted storage, user isolation, migration, header validation and patch installation. The API tests use a stub upstream. Verify the full Docker build and a real MCP connection before deploying an upstream version change.

The patch builds on Open WebUI. See the [upstream license for v0.13.5](https://github.com/open-webui/open-webui/blob/v0.13.5/LICENSE) for the base project. This repository does not declare a separate license for the patch.
