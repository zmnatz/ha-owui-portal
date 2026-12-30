# Dashboards on a card

The **Portal** card shows a dashboard you made here, live, inside a Home Assistant dashboard. It works on any device, also away from home, and needs no screen.

![Two Portal dashboards on cards in Home Assistant](images/card.png)

1. On your Home Assistant dashboard, select **Edit** > **Add card**, and search for **Portal** under **By card**. If it isn't there, reload the page.
2. Pick a Portal that you already made, or [describe a new one](#describe-a-dashboard-in-the-cards-editor). Home Assistant calls these dashboards Portals here, because it has dashboards of its own.
3. Save.

> [!IMPORTANT]
> **Everyone who can sign in to Home Assistant and opens the card sees everything on it,** including entities that they can't see otherwise.

## Describe a dashboard in the card's editor

This needs [Home Assistant's own assistant](../README.md#advanced-use-home-assistants-assistant), which is an advanced setup. Without it, make the dashboard in your AI app and pick it on the card.

Write what you want to see, pick an assistant and select **Create**. It can take a minute or more. You get a live preview, as large as the card.

![A described dashboard in the card's editor, with its preview](images/describe.png)

Descriptions to start from:

- "The weather, the garage and the family calendar, like a train station board"
- "Are all doors locked? Large and green if they are, and red with the names of the open ones if not"
- "The temperature in every room as a simple floor plan, in soft colors"

Then:

- **Change it:** write what should be different, such as "Make the clock bigger".
- **Use this:** saves it under the name you see, and puts it on the card. You can then use it on other cards and screens too. If the name is taken, it asks before it replaces that dashboard.
- **Discard:** leaves nothing behind. Closing the editor does the same within a minute.

To change one that you already have, pick it and select **Edit this Portal**, then **Save changes**. With another name it is saved as a new one.

The assistant must use AI and have **Assist** selected under **Control Home Assistant** in its settings.

- **AI is only used while you describe.** Opening the dashboard later costs nothing.
- **Your text and the names and states of the entities exposed to Assist go to the assistant.** The editor says when that is, or may be, a cloud service.
- **It can only read from your home and make this dashboard.** Home Assistant can't make sure of that for assistants from custom integrations. With those the editor warns you, because your text could also make them do something else, such as unlock a door.

## Good to know

- **It needs Portal's admin key,** which the app sets up. The card's editor says so when Home Assistant has a [limited key](../README.md#create-a-portal-key).
- **An administrator has to open a new card once.** The preview in the editor counts. After that it works for everybody.
- **Change it like any other.** "Add the garage to Morning" changes the cards too. To put a dashboard that is on a card on a screen as well, name the screen.
- **Cards are view only.** They can't be tapped or scrolled. Pages that other AI apps made without live values can't be picked.
- **Use at most four on one view** if your address starts with `http://`. Each card keeps a connection open, and browsers then allow about six at a time.
- **Each dashboard on a card has a hidden viewer in Portal,** called "Card: Morning" in Portal's Admin and in [AI apps](ai-apps.md). If another app shows something else on it, the dashboard is back within about a minute. It is deleted along with the dashboard, and after 30 days in which no card showed it. An administrator then has to open the card once more.

## Delete a dashboard

- **As a device:** go to **Settings** > **Devices & services** > **Open WebUI Portal**, open the dashboard's device, and select **Delete** in its menu.
- **In the card's editor:** pick it and select **Delete this Portal**.

Both delete it for good, and clear the screens and cards that show it. This needs a connection to Portal.
