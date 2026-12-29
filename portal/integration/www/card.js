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
    // A draft has no name of its own yet.
    const name = this.#config.title ?? this.#config.dashboard;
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

// In pixels, about: a section is up to 500 wide, and a row is 56 high with 8 between them.
function cardSize({ grid_options: { columns = 12, rows = 6 } = {} }) {
  const wide = columns === 'full' ? 12 : columns;
  return {
    width: Math.max(120, Math.round(wide * 40)),
    height: typeof rows === 'number' ? Math.max(56, rows * 64 - 8) : 376,
  };
}

function make(tag, properties = {}, ...children) {
  const element = Object.assign(document.createElement(tag), properties);
  element.append(...children);
  return element;
}

// Has an assistant make a dashboard from a description. Fires "portal-made" with its name.
class PortalDescribe extends HTMLElement {
  #hass;
  #config = {};
  #assistants;
  #data = { text: '', assistant: undefined };
  // The draft in Home Assistant, which is dropped when this ends: { id, unsubscribe }.
  #draft;
  #made;
  #described = '';
  #answer = '';
  // What it waits for: "ask" or "save".
  #busy;
  // Why saving needs a yes first.
  #exists;
  #problem;
  #leaving;
  #form = make('ha-form');
  #name = make('ha-form');
  #preview;
  #onLost = () => {
    if (!this.#draft) return;
    this.#draft = undefined;
    this.#forget('The connection to Home Assistant was lost, and the preview with it. Create it again.');
  };

  constructor() {
    super();
    this.#form.computeLabel = ({ name }) => {
      if (name === 'assistant') return 'Assistant';
      return this.#made ? 'What should be different?' : 'Describe a dashboard';
    };
    this.#form.computeHelper = ({ name }) => (name === 'text' && !this.#made
      ? 'Such as "The weather, the garage and the family calendar, like a train station board"' : undefined);
    this.#form.addEventListener('value-changed', event => {
      event.stopPropagation();
      this.#data = { ...this.#data, ...event.detail.value };
      this.#render();
    });
    this.#name.computeLabel = () => 'Name';
    this.#name.addEventListener('value-changed', event => {
      event.stopPropagation();
      this.#made = event.detail.value.name ?? '';
      this.#exists = undefined;
      this.#render();
    });
  }

  set hass(hass) {
    const first = !this.#hass;
    this.#hass = hass;
    this.#form.hass = this.#name.hass = hass;
    if (this.#preview) this.#preview.hass = hass;
    if (first) this.#load();
  }

  set config(config) {
    this.#config = config;
  }

  connectedCallback() {
    clearTimeout(this.#leaving);
  }

  disconnectedCallback() {
    // The editor also takes this out while it shows another tab, so wait a moment.
    clearTimeout(this.#leaving);
    this.#leaving = setTimeout(() => this.#discard(), 60000);
  }

  async #load() {
    try {
      const { assistants, default: preferred } = await this.#hass.callWS({ type: `${DOMAIN}/assistants` });
      this.#assistants = assistants;
      this.#data = { ...this.#data, assistant: preferred ?? assistants[0]?.id };
    } catch (error) {
      this.#assistants = [];
      this.#problem = `Could not list the assistants. ${error.message ?? ''}`;
    }
    this.#render();
  }

  #ws(command, data) {
    return this.#hass.callWS({ type: `${DOMAIN}/draft/${command}`, draft: this.#draft?.id, ...data });
  }

  async #open() {
    const { connection } = this.#hass;
    let unsubscribe;
    const id = await new Promise((resolve, reject) => {
      connection.subscribeMessage(({ draft }) => resolve(draft), { type: `${DOMAIN}/draft` }, { resubscribe: false })
        .then(stop => { unsubscribe = stop; }, reject);
    });
    connection.addEventListener('disconnected', this.#onLost);
    this.#draft = { id, unsubscribe: () => unsubscribe?.() };
  }

  async #ask() {
    const { text, assistant } = this.#data;
    this.#busy = 'ask';
    this.#problem = this.#exists = undefined;
    this.#render();
    try {
      if (!this.#draft) {
        await this.#open();
        this.#render();
      }
      const { name, answer } = await this.#ws('ask', { agent_id: assistant, text, ...cardSize(this.#config) });
      // The name can have been changed here already.
      this.#made ??= name;
      this.#described ||= text;
      this.#answer = answer;
      this.#data = { ...this.#data, text: '' };
      if (!this.#preview) this.#showPreview();
    } catch (error) {
      if (error.code !== 'cancelled') this.#fail(error);
    }
    this.#busy = undefined;
    this.#render();
  }

  #showPreview() {
    const { width, height } = cardSize(this.#config);
    // The card itself, so a page runs in the same sandbox here.
    this.#preview = make(TYPE);
    this.#preview.layout = 'grid';
    this.#preview.style.cssText = `aspect-ratio: ${width} / ${height}; height: auto; max-width: ${width}px`;
    this.#preview.setConfig({ dashboard: this.#draft.id, title: this.#made });
    this.#preview.hass = this.#hass;
  }

  async #use(replace) {
    const name = this.#made.trim();
    this.#busy = 'save';
    this.#problem = this.#exists = undefined;
    this.#render();
    try {
      const { dashboard } = await this.#ws('keep', { name, replace });
      this.#end();
      this.#forget();
      this.#described = '';
      this.dispatchEvent(new CustomEvent('portal-made', { detail: dashboard }));
    } catch (error) {
      if (error.code === 'exists') this.#exists = error.message;
      else this.#fail(error);
    }
    this.#busy = undefined;
    this.#render();
  }

  #fail({ code, message }) {
    if (code === 'not_found') {
      this.#end();
      this.#forget(`${message} Create it again.`);
    } else this.#problem ??= message ?? 'The connection to Home Assistant was lost. Try again.';
  }

  #end() {
    this.#hass?.connection.removeEventListener('disconnected', this.#onLost);
    // Home Assistant drops the draft, and stops the assistant.
    this.#draft?.unsubscribe();
    this.#draft = undefined;
  }

  // Go back to describing, with the text that was used.
  #forget(problem) {
    this.#data = { ...this.#data, text: this.#data.text || this.#described };
    this.#made = this.#preview = this.#exists = undefined;
    this.#answer = '';
    this.#problem = problem;
    this.#render();
  }

  #discard() {
    this.#end();
    this.#forget();
    this.#described = '';
  }

  #render() {
    if (!this.#assistants) return;
    const chosen = this.#assistants.find(({ id }) => id === this.#data.assistant);
    const made = this.#made !== undefined;
    this.#form.schema = [
      { name: 'text', selector: { text: { multiline: true } } },
      { name: 'assistant', required: true, selector: { select: { mode: 'dropdown',
        options: this.#assistants.map(({ id, name, problem }) => ({
          value: id, label: problem ? `${name} (cannot make dashboards)` : name,
        })) } } },
    ];
    this.#form.data = this.#data;
    this.#form.disabled = Boolean(this.#busy);
    const alert = (alertType, textContent) => make('ha-alert', { alertType, textContent });
    const button = (textContent, onclick, disabled = Boolean(this.#busy), appearance = 'plain') =>
      make('ha-button', { textContent, onclick, disabled, appearance });
    const row = (...items) => {
      const element = make('div', {}, ...items);
      element.style.cssText = 'display: flex; flex-wrap: wrap; align-items: center; gap: 8px';
      return element;
    };
    const note = textContent => {
      const element = make('div', { textContent });
      element.style.color = 'var(--secondary-text-color)';
      return element;
    };

    const parts = [this.#form];
    if (!this.#assistants.length && !this.#problem) parts.push(alert('info', 'Home Assistant has no assistant that uses AI yet.'));
    else if (chosen?.problem) parts.push(alert('error', chosen.problem));
    else if (chosen) {
      parts.push(note(`Your text, and the names and states of the entities exposed to Assist, go to ${chosen.name}`
        + `${chosen.cloud ? ', which is a cloud service' : chosen.cloud === null ? ', which may be a cloud service' : ''}. Only this step uses AI, not showing the dashboard.`));
      if (!chosen.limited) {
        parts.push(alert('warning', `${chosen.name} is not part of Home Assistant, which cannot make sure that it only `
          + 'makes dashboards. It could also do other things that your text asks for, such as unlock a door.'));
      }
    }
    if (this.#problem) parts.push(alert('error', this.#problem));
    const working = this.#busy === 'ask';
    const ready = !this.#busy && chosen && !chosen.problem && this.#data.text?.trim();
    parts.push(row(
      button(made ? 'Change it' : 'Create', () => this.#ask(), !ready, made ? 'plain' : 'accent'),
      ...(working ? [
        button('Cancel', () => this.#ws('cancel').catch(() => {}), !this.#draft),
        make('ha-spinner', { size: 'small' }),
        note('Working on it. This can take a minute or more.'),
      ] : []),
    ));
    if (made) {
      if (this.#answer) parts.push(note(this.#answer));
      if (this.#preview) parts.push(this.#preview);
      this.#name.schema = [{ name: 'name', required: true, selector: { text: {} } }];
      this.#name.data = { name: this.#made };
      this.#name.disabled = Boolean(this.#busy);
      parts.push(this.#name);
      if (this.#exists) parts.push(alert('warning', `${this.#exists} Replace it, or change the name.`));
      parts.push(row(
        button(this.#exists ? 'Replace it' : 'Use this', () => this.#use(Boolean(this.#exists)),
          Boolean(this.#busy) || !this.#made.trim(), 'accent'),
        button('Discard', () => this.#discard()),
      ));
    }
    this.style.cssText = 'display: grid; gap: 16px';
    // Moving the preview would load it again, and moving a field would take its focus.
    const wanted = new Set(parts);
    for (const child of [...this.children]) if (!wanted.has(child)) child.remove();
    parts.forEach((part, index) => {
      if (this.children[index] !== part) this.insertBefore(part, this.children[index] ?? null);
    });
  }
}

class PortalCardEditor extends HTMLElement {
  #hass;
  #config;
  #state;
  #form;
  #describe;

  setConfig(config) {
    this.#config = config;
    this.#render();
  }

  set hass(hass) {
    const first = !this.#hass;
    this.#hass = hass;
    if (this.#form) this.#form.hass = hass;
    if (this.#describe) this.#describe.hass = hass;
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

  #choose(dashboard) {
    this.#config = { ...this.#config, dashboard };
    this.dispatchEvent(new CustomEvent('config-changed', {
      detail: { config: this.#config }, bubbles: true, composed: true,
    }));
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
        this.#choose(event.detail.value.dashboard);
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
        alert('info', 'There are no dashboards yet. Describe one below, or use the action ' +
          'openwebui_portal.make_dashboard and open this editor again.');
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
    if (connected && !limited && !this.#describe) {
      this.#describe = document.createElement(`${TYPE}-describe`);
      this.#describe.hass = this.#hass;
      this.#describe.addEventListener('portal-made', ({ detail }) => {
        this.#choose(detail);
        this.#load();
      });
    }
    if (this.#describe) this.#describe.config = this.#config;
    // It stays in its place, because moving its preview would load that again.
    for (const child of [...this.children]) if (child !== this.#describe) child.remove();
    if (this.#describe && this.#describe.parentNode !== this) this.append(this.#describe);
    this.prepend(...(show ? [this.#form] : []), ...alerts);
  }
}

if (!customElements.get(TYPE)) {
  customElements.define(TYPE, PortalCard);
  customElements.define(`${TYPE}-editor`, PortalCardEditor);
  customElements.define(`${TYPE}-describe`, PortalDescribe);
  (window.customCards ??= []).push({
    type: TYPE,
    name: 'Portal dashboard',
    description: 'Shows one of your Portal dashboards, live.',
    documentationURL: GUIDE,
  });
}
