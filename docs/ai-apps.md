# Connect Claude, Open WebUI and other AI apps

You don't need this to use the assistant in Home Assistant. Use it to ask for displays from an AI app outside Home Assistant.

## What connects to what

Claude, ChatGPT, Gemini and Open WebUI are separate AI apps. **You don't connect Claude to Open WebUI,** and you don't need both. Pick the app you already use, and connect it to Home Assistant over MCP, the standard way to give an AI app tools.

Home Assistant has two MCP servers. An app can use either or both:

| MCP server | Address, after your Home Assistant address | What the app can do |
| --- | --- | --- |
| **Portal**, from this integration | `/api/openwebui_portal/mcp` | Make displays and put them on screens, with live values from Home Assistant |
| **[Home Assistant](https://www.home-assistant.io/integrations/mcp_server/)**, built in | `/api/mcp` | Control your home, such as turning on lights |

```mermaid
flowchart LR
  claude[Claude]
  owui[Open WebUI]
  other[ChatGPT or another app]
  subgraph ha [Home Assistant]
    portal[Portal MCP server]
    home[Home Assistant MCP server]
  end
  claude --> portal & home
  owui --> portal & home
  other --> portal & home
  portal --> screens[Your screens]
  home --> devices[Your devices]
```

Home Assistant's own server also has this integration's dashboard tools, as part of its **Device control** tools, but not Portal's own, such as those for pages without values from your home.

The rest of this page is about the **Portal** server. You sign in with OAuth, so there is no key or token to copy. You need:

- Home Assistant 2026.12 or later, and an administrator's login for it. Another login can sign in, but every request is then refused;
- the integration connected to Portal, which the Open WebUI Portal app for Home Assistant does for you.

**Steps for:** [Open WebUI](#add-it-to-open-webui-with-oauth) · [Claude](#add-it-to-claude) · [ChatGPT](#add-it-to-chatgpt) · [Gemini](#add-it-to-gemini) · [other AI apps](#other-ai-apps)

## Add it to Open WebUI with OAuth

These steps are for Open WebUI 0.14.3. You also need:

- to be an Open WebUI administrator;
- Open WebUI at a public HTTPS address, set as its `WEBUI_URL`. If it only has a local or `http://` address, [use a token](#use-a-token-instead).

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

At first only Open WebUI administrators can use the connection. Each person signs in for themselves, and must be a Home Assistant administrator.

If **Register Client** says that the server doesn't accept Client ID Metadata Documents, the address in **URL** is not the one from step 1, or Home Assistant is older than 2026.12.

## Before you add it to Claude, ChatGPT or Gemini

> [!NOTE]
> Claude has been tried with Portal, and works. **ChatGPT and Gemini are untested:** the maintainer has no subscription for either, so their steps come from each app's own documentation, checked in December 2026. If one doesn't work, please [open an issue](https://github.com/zmnatz/ha-owui-portal/issues/new).

These apps connect from the internet, not from your home network. So you also need [remote access](https://www.home-assistant.io/docs/configuration/remote/) to Home Assistant, at an `https://` address with a domain name. Claude also needs the standard port, 443. Screens still only open on your home network.

**This gives the app access to Home Assistant itself,** not only to Portal: it signs in as you. Only connect apps you trust.

To get the server URL, go to **Settings** > **Devices & services** > **Open WebUI Portal** in Home Assistant and select **Configure** (the gear). It shows the URL to copy and an **Add to Claude** link. If your external address doesn't suit an app, it says why.

By hand, the server URL is your external Home Assistant address followed by `/api/openwebui_portal/mcp`, such as `https://home.example.com/api/openwebui_portal/mcp`.

## Add it to Claude

The Free plan allows one custom connector. On Team and Enterprise, an owner must add it for the organization, so step 1 is different.

1. In Home Assistant, open **Configure** as above and select **Add to Claude**. Claude opens with the name and URL filled in.

   **On Team and Enterprise,** an owner copies the server URL and adds it in [Organization settings > Connectors](https://claude.ai/admin-settings/connectors) instead. Members then start at step 3, from [their connectors](https://claude.ai/customize/connectors/yours).

   By hand, go to [Claude's connectors](https://claude.ai/customize/connectors), select **Add** > **Add custom connector**, and enter the server URL.
2. Check that the URL is yours, and select **Continue** if it is shown. Keep the sign-in settings that Claude detects. If it asks for an OAuth client, choose Claude's own (CIMD), not automatic registration.
3. Select **Add** if you are adding it, then **Connect**, and sign in to Home Assistant.
4. In a chat, select **+** > **Connectors** and turn on **Portal**.

**Check it:** ask "Which screens does Portal have?" Claude should use a Portal tool and name your screens.

To make the link yourself, replace `home.example.com` in this one:

```
https://claude.ai/customize/connectors?modal=add-custom-connector&connectorName=Portal&connectorUrl=https%3A%2F%2Fhome.example.com%2Fapi%2Fopenwebui_portal%2Fmcp
```

See also [Claude's documentation](https://claude.com/docs/connectors/custom/remote-mcp).

## Add it to ChatGPT

**Untested.**

Use ChatGPT on the web. Its documentation names no plans, but a workspace can restrict custom servers.

1. Go to [chatgpt.com/plugins](https://chatgpt.com/plugins), select the plus button, then **Add custom MCP server**.
2. Enter the name `Portal`. Under **Connection**, enter the server URL in **Server URL**.
3. For authentication, choose **OAuth**. If it asks how to register, choose client ID metadata documents (CIMD).
4. Read the warning, select **I understand and want to continue**, then **Create as a plugin**.
5. Install the plugin, and sign in to Home Assistant when it asks.

**Check it:** in a new chat, type `@`, select **Portal**, and ask which screens it has. ChatGPT should use a Portal tool and name your screens. It asks before it changes something.

See also [ChatGPT's documentation](https://developers.openai.com/api/docs/guides/developer-mode).

## Add it to Gemini

**Untested, and it may not work.** If it doesn't, please [open an issue](https://github.com/zmnatz/ha-owui-portal/issues/new). Google's documentation [says that it needs dynamic client registration](https://developers.google.com/connected-apps/mcp/oauth), which Home Assistant doesn't have, even for servers with client ID metadata documents, which it does have. [Another page](https://developers.google.com/connected-apps/gpc/perform-the-steps) says that Google checks for those documents first.

You must be 18 or over and in the US, use Gemini in English with a personal Google Account, and have **History** on. You add the app on the web. After that it is in the mobile app too.

1. Go to [gemini.google.com](https://gemini.google.com) and select **Settings** > **Connected Apps**. If it isn't there, look under **Personal Intelligence**.
2. Under **Custom apps**, enter the server URL. If you already have a custom app, select **Add a custom app** first.
3. Select **Next**, follow the instructions, and sign in to Home Assistant.

If Gemini asks for credentials under **Advanced features**, stop there. Home Assistant has no client ID or secret to give you.

**Check it:** in a chat, type `@`, select the app you added, and ask which screens Portal has. Gemini should name your screens. It asks before it changes something.

See also [Gemini's documentation](https://support.google.com/gemini/answer/17209137?hl=en).

## If an app can't connect

| What happens | Why |
| --- | --- |
| The app can't reach the server | It must be reachable from the internet. A `.local` name, a local IP address or a VPN address doesn't work. A firewall or a login page in front of Home Assistant can also block the app. |
| Registration fails | Home Assistant is older than 2026.12, the URL isn't Home Assistant's own external address, or the app only supports dynamic client registration. |
| You can sign in, but no tools appear | The login isn't an administrator's, or the integration isn't connected to Portal. |

## Other AI apps

- **Address:** your Home Assistant address, followed by `/api/openwebui_portal/mcp`
- **Type:** Streamable HTTP
- **Sign-in:** OAuth. The app must support OAuth with client ID metadata documents. Home Assistant has no dynamic client registration.

## Use a token instead

If the app can't sign in with OAuth, create a long-lived access token in your Home Assistant profile > **Security**, and give it to the app as the bearer token. In Open WebUI, set **Auth** to **Bearer**, paste the token, and skip **Register Client** and signing in. Everyone you give the connection to then uses your token, and controls all of Portal through it, so choose them with care.

## Good to know

- It offers everything the integration's own Portal key allows. Either way of signing in also gives access to Home Assistant itself, so only connect apps you trust.
- **Two kinds of pages:** a dashboard made with this integration's tools has live values, and is saved in Home Assistant. A page that the app sends with Portal's own `set_portal` tool has none.
- This lets the app read the states of all entities that you exposed to Assist.
- This is not an ingress address. Ingress only accepts a browser session from Home Assistant's own pages, which MCP apps don't have.
