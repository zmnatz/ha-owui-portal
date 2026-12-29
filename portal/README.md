# Open WebUI Portal

Runs [Portal](https://github.com/open-webui/portal), so that your assistant can put live dashboards on tablets and other screens. It also installs the Home Assistant integration and connects it. **Alpha software.**

## Add it to Open WebUI (MCP with OAuth)

You sign in with OAuth, so there is no key or token to copy. You need:

- Home Assistant 2026.12 or later, and an administrator's login for it;
- Open WebUI 0.14.3, where you are an administrator;
- Open WebUI at a public HTTPS address, set as its `WEBUI_URL`.

First install and start this app, and restart Home Assistant when it asks. Then:

1. In Home Assistant, go to **Settings** > **System** > **Network** and note your Home Assistant address. Use this exact address in step 3.
2. In Open WebUI, go to **Admin Panel** > **Settings** > **Integrations**. Under **Tools**, add a connection to **Connectors** and choose **MCP**.
3. Fill in:

   | Field | Value |
   | --- | --- |
   | Name | `Portal` |
   | URL | Your Home Assistant address followed by `/api/openwebui_portal/mcp`, such as `https://home.example.com/api/openwebui_portal/mcp` |
   | Auth | **OAuth 2.1 (CIMD)** |

4. Select **Register Client**. The badge changes from **Not Registered** to **Registered**.
5. Save the connection, then save the page.
6. In a chat, open the tools menu below the message box and select **Portal**. Sign in to Home Assistant when it asks.
7. Turn on **Portal** in the same menu, and ask what is on your screens.

Use your Home Assistant address, not the app's port 8000. For other AI apps, or if your Open WebUI has no public HTTPS address, see [the guide](https://github.com/zmnatz/ha-owui-portal#mcp).
