(() => {
  const listeners = [];
  let states = {}, updated = 0, events = {}, lists = {};
  // Ticks shown before Home Assistant has confirmed them.
  const ticked = new Map();

  const words = value => {
    const text = String(value);
    if (/^\d{4}-\d\d-\d\d[T ]\d\d:\d\d/.test(text)) {
      const date = new Date(text);
      if (!isNaN(date)) return date.toLocaleString([], { weekday: 'short', hour: 'numeric', minute: '2-digit' });
    }
    if (!/^[a-z][a-z_-]*$/.test(text)) return text;
    const spaced = text.replace(/[_-]/g, ' ');
    return spaced[0].toUpperCase() + spaced.slice(1);
  };

  function render() {
    for (const element of document.querySelectorAll('[data-entity]')) {
      const item = states[element.dataset.entity];
      const attribute = element.dataset.attribute;
      const value = !item ? 'unavailable' : attribute ? item.attributes[attribute] ?? '' : item.state;
      element.dataset.state = value;
      // Elements with children are containers styled through data-state.
      if (!element.childElementCount) {
        const text = item && !attribute ? item.text : words(value);
        if (element.textContent !== text) element.textContent = text;
      }
    }
    for (const listener of listeners) listener(states);
    cameras();
  }

  // Elements that can be seen, and how to stop the video in them. Only those play.
  const seen = new Map();
  const watcher = new IntersectionObserver(entries => {
    for (const { target, isIntersecting } of entries) {
      if (!isIntersecting) {
        seen.get(target)?.();
        seen.delete(target);
      } else if (!seen.has(target)) seen.set(target, null);
    }
    cameras();
  });

  function cameras() {
    for (const element of document.querySelectorAll('[data-camera]')) {
      watcher.observe(element);
      const latest = () => states[element.dataset.camera]?.camera;
      if (!latest()) {
        // It is off, or may no longer be shown.
        seen.get(element)?.();
        if (seen.has(element)) seen.set(element, null);
      } else if (seen.get(element) === null) seen.set(element, haCamera(element, latest));
    }
  }

  function age() {
    const stale = updated && Date.now() - updated > 200000;
    let badge = document.getElementById('ha-stale');
    if (stale && !badge) {
      badge = document.createElement('div');
      badge.id = 'ha-stale';
      badge.style.cssText = 'position:fixed;bottom:0;left:0;right:0;z-index:2147483647;padding:8px;' +
        'background:#b3261e;color:#fff;text-align:center;font:600 20px system-ui,sans-serif';
      document.body.append(badge);
    }
    if (!stale) badge?.remove();
    else badge.textContent = 'Not live. Last update ' +
      new Date(updated).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
  }

  function receive(data) {
    if (!data?.states) return;
    for (const item of Object.values(data.states)) if (item) item.text = item.text ?? words(item.state);
    states = data.states;
    addStored();
    // The display's own clock may be wrong, so correct by the server's age once.
    updated = first ? Date.parse(data.updated) || Date.now() : Date.now();
    first = false;
    if (document.readyState !== 'loading') { render(); age(); }
  }
  let first = true;

  const ticks = () => window.portal?.stores?.home_assistant_ticks;

  function addStored() {
    for (const [ref, item] of Object.entries(states)) {
      if (item?.domain === 'calendar') item.events = events[ref] ?? [];
      if (item?.domain !== 'todo') continue;
      // Without a store the items come with the values.
      item.sent ??= item.items ?? [];
      item.can_tick = Boolean(lists[ref]?.tick && ticks()?.access === 'write');
      item.items = (lists[ref]?.items ?? item.sent).map(entry => {
        const key = JSON.stringify([ref, entry.uid]), status = ticked.get(key)?.status;
        if (status === entry.status) ticked.delete(key);
        return status ? { ...entry, status } : entry;
      });
    }
  }

  function redraw() {
    addStored();
    if (updated && document.readyState !== 'loading') render();
  }

  function tick(ref, uid, done) {
    if (!states[ref]?.can_tick) return;
    const key = JSON.stringify([ref, uid]), mark = { status: done ? 'completed' : 'needs_action' };
    const undo = () => { if (ticked.get(key) === mark) { ticked.delete(key); redraw(); } };
    ticked.set(key, mark);
    redraw();
    ticks().update({ [ref]: { [uid]: mark.status } }).catch(undo);
    // Home Assistant did not take it.
    setTimeout(undo, 10000);
  }

  window.ha = {
    get states() { return states; },
    words,
    tick,
    onUpdate(listener) {
      listeners.push(listener);
      if (Object.keys(states).length && document.readyState !== 'loading') listener(states);
    }
  };
  if (window.portal && 'onstate' in portal) {
    let last;
    portal.onstate = state => {
      // It also runs when the page changes something else.
      if (typeof state.home_assistant !== 'string' || state.home_assistant === last) return;
      receive(JSON.parse(last = state.home_assistant));
    };
  } else if (window.portal) portal.ondata = receive;
  // Calendar events and to-do items come from a store that Home Assistant writes.
  if (window.portal?.stores?.home_assistant) portal.stores.home_assistant.onchange = data => {
    events = Object.fromEntries((data.calendars ?? []).map(calendar => [calendar.id, calendar.events]));
    lists = Object.fromEntries((data.lists ?? []).map(list => [list.id, list]));
    redraw();
  };
  addEventListener('DOMContentLoaded', () => { if (updated) { render(); age(); } });
  setInterval(age, 10000);
})();
