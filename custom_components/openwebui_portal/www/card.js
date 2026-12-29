// The "Portal dashboard" card. Home Assistant's frontend loads this by itself.

// Home Assistant's app replaces the browser's registry of elements when it starts, and
// would lose a card that was there first. This can load before it, so wait for the app.
await customElements.whenDefined('home-assistant');

const DOMAIN = 'openwebui_portal';
const TYPE = 'openwebui-portal-card';
const GUIDE = 'https://github.com/zmnatz/ha-owui-portal#show-a-dashboard-on-a-card';

const MESSAGES = {
  not_connected: () => 'Portal is not connected. The dashboard comes back by itself.',
  not_found: name => `There is no Portal dashboard named "${name}". It may have been deleted. Edit this card to pick another.`,
  not_started: () => 'An administrator has to open this card once before others can see it.',
  limited_key: () => "Cards need Portal's admin key, and Home Assistant has another one. An administrator can change it under Settings > Devices & services > Open WebUI Portal > Reconfigure.",
  failed: (name, error) => `Could not start this dashboard. ${error}`,
};

class PortalCard extends HTMLElement {
  #hass;
  #config = {};
  #unsubscribe;
  #shows;
  #status;
  #retry;
  #onReady = () => this.#start(true);
  // Answers to an earlier request, for another dashboard, are ignored.
  #request = 0;

  constructor() {
    super();
    this.attachShadow({ mode: 'open' }).innerHTML = `<style>
      :host { display: block; height: 100% }
      ha-card { height: 100%; min-height: 160px; overflow: hidden; display: grid }
      :host(:not([fills])) ha-card { height: auto; aspect-ratio: 4 / 3 }
      /* Pages only show things. Without this, a finger on one could not scroll the dashboard. */
      iframe { border: 0; width: 100%; height: 100%; display: block; pointer-events: none }
      p { place-self: center; margin: 0; padding: 16px; text-align: center; color: var(--secondary-text-color) }
    </style><ha-card></ha-card>`;
  }

  static getConfigElement() {
    return document.createElement(`${TYPE}-editor`);
  }

  static getStubConfig() {
    return { dashboard: '' };
  }

  setConfig(config) {
    const changed = config.dashboard !== this.#config.dashboard;
    this.#config = config;
    if (changed || !config.dashboard) this.#start();
  }

  set hass(hass) {
    const first = !this.#hass;
    this.#hass = hass;
    if (first) this.#start();
  }

  // Sections and panels give the card a height. Elsewhere it keeps a shape of its own.
  set layout(layout) {
    this.toggleAttribute('fills', layout === 'grid' || layout === 'panel');
  }

  getCardSize() {
    return 6;
  }

  getGridOptions() {
    return { columns: 12, rows: 6, min_columns: 6, min_rows: 3 };
  }

  connectedCallback() {
    this.#start();
  }

  disconnectedCallback() {
    this.#stop();
    this.#hass?.connection.removeEventListener('ready', this.#onReady);
  }

  #stop(reconnected) {
    this.#request++;
    clearTimeout(this.#retry);
    // A new connection counts from 1 again, so this could end another subscription.
    if (!reconnected) this.#unsubscribe?.();
    this.#unsubscribe = undefined;
    // What is on the card stays while Home Assistant restarts.
    if (!reconnected) this.#show();
  }

  async #start(reconnected) {
    this.#stop(reconnected);
    if (!this.isConnected || !this.#hass) return;
    // Listening twice to the same event with the same function does nothing.
    this.#hass.connection.addEventListener('ready', this.#onReady);
    const dashboard = this.#config.dashboard;
    if (!dashboard) return this.#say("Pick a Portal dashboard in this card's editor.");
    const request = this.#request;
    try {
      const unsubscribe = await this.#hass.connection.subscribeMessage(
        status => this.#receive(request, status),
        { type: `${DOMAIN}/card`, dashboard },
        // It gives up when Home Assistant is back before this integration is.
        { resubscribe: false },
      );
      if (request === this.#request) this.#unsubscribe = unsubscribe;
      else unsubscribe();
    } catch (error) {
      if (request !== this.#request) return;
      if (!this.#shows) this.#say(`Could not open this dashboard. ${error.message ?? ''}`);
      this.#again(() => this.#start(true));
    }
  }

  #again(what) {
    clearTimeout(this.#retry);
    this.#retry = setTimeout(what, 5000);
  }

  async #receive(request, message) {
    if (request !== this.#request) return;
    const { status, path, error } = message;
    const name = this.#config.dashboard;
    clearTimeout(this.#retry);
    this.#status = message;
    if (status !== 'ready') return this.#say((MESSAGES[status] ?? MESSAGES.failed)(name, error ?? ''));
    try {
      // The frame cannot send Home Assistant's token, so get it a cookie.
      const response = await this.#hass.fetchWithAuth(`/api/${DOMAIN}/card`, { method: 'POST' });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
    } catch (problem) {
      if (request !== this.#request || this.#status !== message) return;
      if (!this.#shows) this.#say(`Could not sign in to this dashboard. ${problem.message}`);
      return this.#again(() => this.#receive(request, message));
    }
    if (request !== this.#request || this.#status !== message) return;
    // A frame that is there connects again on its own.
    if (this.#shows === path) return;
    const frame = document.createElement('iframe');
    frame.title = `Portal dashboard: ${name}`;
    // Portal's viewer keeps a screen awake, which a card should not.
    frame.allow = "screen-wake-lock 'none'; camera 'none'; microphone 'none'; geolocation 'none'";
    frame.src = this.#hass.hassUrl(path);
    this.#show(frame, path);
  }

  #say(text) {
    const message = document.createElement('p');
    message.textContent = text;
    this.#show(message);
  }

  #show(element, path) {
    this.#shows = path;
    this.shadowRoot.querySelector('ha-card').replaceChildren(...(element ? [element] : []));
  }
}

class PortalCardEditor extends HTMLElement {
  #hass;
  #config;
  #state;
  #form;

  setConfig(config) {
    this.#config = config;
    this.#render();
  }

  set hass(hass) {
    const first = !this.#hass;
    this.#hass = hass;
    if (this.#form) this.#form.hass = hass;
    if (first) this.#load();
  }

  async #load() {
    // Home Assistant only loads its form with the editor of one of its own cards.
    const [state] = await Promise.all([
      this.#hass.callWS({ type: `${DOMAIN}/dashboards` }).catch(error => ({ error: error.message })),
      customElements.get('ha-form') ?? window.loadCardHelpers()
        .then(helpers => helpers.createCardElement({ type: 'entities', entities: [] }))
        .then(card => card.constructor.getConfigElement()),
    ]);
    this.#state = state;
    this.#render();
  }

  #render() {
    if (!this.#state || !this.#config) return;
    const { connected, limited_key: limited, dashboards = [], error } = this.#state;
    const chosen = this.#config.dashboard;
    if (!this.#form) {
      this.#form = document.createElement('ha-form');
      this.#form.computeLabel = () => 'Dashboard';
      this.#form.addEventListener('value-changed', event => {
        event.stopPropagation();
        this.#config = { ...this.#config, ...event.detail.value };
        this.dispatchEvent(new CustomEvent('config-changed', {
          detail: { config: this.#config }, bubbles: true, composed: true,
        }));
      });
    }
    this.#form.hass = this.#hass;
    this.#form.data = { dashboard: chosen };
    const alerts = [];
    const alert = (type, text) => {
      const element = document.createElement('ha-alert');
      element.alertType = type;
      element.textContent = text;
      alerts.push(element);
    };
    if (error) alert('error', `Could not list the dashboards. ${error}`);
    else if (!connected) alert('error', MESSAGES.not_connected());
    else {
      if (limited) alert('error', MESSAGES.limited_key());
      if (!dashboards.length) {
        alert('info', 'There are no dashboards yet. Ask your assistant, such as "Make a dashboard called ' +
          'Morning with the weather and the front door", or use the action openwebui_portal.make_dashboard. ' +
          'Then open this editor again.');
      }
    }
    alert('warning', 'Everyone who can sign in to Home Assistant and opens this card sees everything on it, ' +
      'including entities that they cannot see otherwise.');
    const show = dashboards.length > 0;
    if (show) {
      const names = chosen && !dashboards.includes(chosen) ? [chosen, ...dashboards] : dashboards;
      this.#form.schema = [{
        name: 'dashboard', required: true, selector: { select: { mode: 'dropdown', options: names } },
      }];
    }
    this.style.cssText = 'display: grid; gap: 16px';
    this.replaceChildren(...(show ? [this.#form] : []), ...alerts);
  }
}

if (!customElements.get(TYPE)) {
  customElements.define(TYPE, PortalCard);
  customElements.define(`${TYPE}-editor`, PortalCardEditor);
  (window.customCards ??= []).push({
    type: TYPE,
    name: 'Portal dashboard',
    description: 'Shows one of your Portal dashboards, live.',
    documentationURL: GUIDE,
  });
}
