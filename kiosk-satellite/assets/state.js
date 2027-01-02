// What Portal's viewer shows, as "kind|connection|element|hash|popups". The plugin
// runs this in the viewer every second. It finds things by the labels in Portal's
// own page, which an update of Portal can change: see tests/browser_kiosk.py.
(() => {
  const random = () => Math.random().toString(36).slice(2);
  const self = window.__portalKiosk ??= (() => {
    const self = { connection: random() };
    // The viewer asks for approval again each time that it reconnects.
    new MutationObserver((changes) => {
      for (const { addedNodes } of changes) {
        for (const node of addedNodes) {
          if (node.querySelector?.('h1[aria-live]')) self.connection = random();
        }
      }
    }).observe(document.documentElement, { childList: true, subtree: true });
    // Without a page, let the dashboard show through instead of Portal's clock.
    const style = document.createElement('style');
    style.textContent = `
      html, body { background: transparent !important }
      div:has(> footer[aria-live]) { visibility: hidden !important }`;
    document.head.append(style);
    return self;
  })();

  const hash = (text) => {
    let value = 0;
    for (let i = 0; i < text.length; i++) value = (value * 31 + text.charCodeAt(i)) | 0;
    return (value >>> 0).toString(36);
  };
  // Without the values and keys that differ each time the same page is loaded.
  const content = (html) => html
    .replace(/data-(viewer|stores|state|channel|parent)="[^"]*"/g, '')
    .replace(/([?&])access=[\w-]*/g, '$1');

  const page = document.querySelector('iframe[title="Agent content"]');
  // Home Assistant also plays sounds and checks the screen with pop-ups that show nothing.
  const visible = (html) => !!new DOMParser().parseFromString(html, 'text/html')
    .body.querySelector(':not(script, style, link, meta, template, audio)');
  const popups = [...document.querySelectorAll('iframe[title="Agent overlay"]')]
    .filter((popup) => popup.portalKiosk ??= visible(popup.srcdoc)).length;
  let kind = 'other';
  if (page) {
    page.portalKiosk ??= { element: random(), hash: hash(content(page.srcdoc)) };
    kind = 'page';
  } else if (document.querySelector('h1[aria-live]')) {
    const code = [...document.querySelectorAll('main p')]
      .some((item) => /^\d{3} \d{3}$/.test(item.textContent.trim()));
    kind = code ? 'code' : 'connecting';
  } else if (document.querySelector('footer[aria-live]')) {
    kind = document.querySelector('footer[aria-live]').textContent.trim() ? 'connecting' : 'empty';
  }
  const { element = '', hash: same = '' } = page?.portalKiosk ?? {};
  return [kind, self.connection, element, same, popups].join('|');
})()
