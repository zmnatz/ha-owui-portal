
// Play a camera in an element with the kinds of video it has, best first. Returns how to stop.
// `latest` returns its addresses, which change while the video plays.
window.haCamera = (box, latest) => {
  // Only a screen at Portal's own address has to be told where Home Assistant is.
  const here = new URL(document.baseURI);
  const at = path => new URL(path,
    here.pathname.startsWith('/api/openwebui_portal/') ? here : latest().home ?? here).href;
  let index = -1, stop = () => {};

  // Portal draws this page on a server, for a screen that only shows pictures. The next
  // picture comes along with the values.
  if (!latest().video.length) {
    const element = document.createElement('img');
    let shown;
    const update = () => {
      const image = latest()?.image;
      if (image && image !== shown) element.src = at(shown = image);
    };
    element.style.cssText = 'display:block;width:100%;height:100%;object-fit:contain';
    box.append(element);
    update();
    const timer = setInterval(update, 1000);
    return () => { clearInterval(timer); element.remove(); };
  }

  async function connect(address, video, signal) {
    const { configuration, dataChannel } = await (await fetch(address, { signal })).json();
    const peer = new RTCPeerConnection(configuration), media = new MediaStream(), early = [];
    signal.addEventListener('abort', () => peer.close());
    if (dataChannel) peer.createDataChannel(dataChannel);
    // Some cameras insist on this order.
    for (const kind of ['audio', 'video']) peer.addTransceiver(kind, { direction: 'recvonly' });
    peer.ontrack = ({ track }) => { media.addTrack(track); video.srcObject = media; };
    peer.onconnectionstatechange = () => { if (peer.connectionState === 'failed') video.onerror(); };
    const ready = new Promise(resolve => {
      peer.onicegatheringstatechange = () => { if (peer.iceGatheringState === 'complete') resolve(); };
      setTimeout(resolve, 1500);
    });
    await peer.setLocalDescription(await peer.createOffer());
    await ready;
    const response = await fetch(address, { method: 'POST', body: peer.localDescription.sdp, signal });
    if (!response.ok) throw new Error(response.status);
    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
    const add = candidate => peer.addIceCandidate({ sdpMLineIndex: 0, ...candidate }).catch(() => {});
    for (let text = ''; ;) {
      const { value, done } = await reader.read();
      if (done) return;
      const lines = (text + value).split('\n');
      text = lines.pop();
      for (const line of lines.filter(Boolean)) {
        const message = JSON.parse(line);
        if (message.type === 'error') throw new Error(message.message);
        if (message.type === 'candidate') peer.remoteDescription ? add(message.candidate) : early.push(message.candidate);
        if (message.type === 'answer') {
          await peer.setRemoteDescription({ type: 'answer', sdp: message.answer });
          early.splice(0).forEach(add);
        }
      }
    }
  }

  function next() {
    stop();
    // After the last kind it starts over, such as when Home Assistant restarted.
    const source = latest();
    // If video became empty, switch to picture-only mode.
    if (!source.video.length && source.image) {
      const element = document.createElement('img');
      element.style.cssText = 'display:block;width:100%;height:100%;object-fit:contain';
      box.append(element);
      element.src = at(source.image);
      stop = () => element.remove();
      return;
    }
    index = (index + 1) % source.video.length;
    const { type, url } = source.video[index], still = type === 'mjpeg';
    const element = document.createElement(still ? 'img' : 'video'), ended = new AbortController();
    let timer;
    const fail = () => {
      if (ended.signal.aborted) return;
      clearTimeout(timer);
      timer = setTimeout(next, still ? 5000 : 0);
    };
    stop = () => {
      ended.abort();
      clearTimeout(timer);
      element.remove();
      // Taking it away does not end the download.
      element.onerror = null;
      element.srcObject = null;
      element.removeAttribute('src');
      if (!still) element.load();
    };
    element.style.cssText = 'display:block;width:100%;height:100%;object-fit:contain';
    element.onerror = fail;
    box.append(element);
    if (still) {
      // A browser does not tell when these pictures stop coming. The last one would
      // pass for live, so ask again. It stays until the next one is there.
      const ask = () => {
        const source = latest();
        // If video became empty, switch to picture-only mode.
        if (!source.video.length && source.image) {
          element.src = at(source.image);
          return;
        }
        element.src = at(source.video.at(-1).url) + '&at=' + Date.now();
        timer = setTimeout(ask, 1000);
      };
      ask();
      return;
    }
    element.muted = element.autoplay = element.playsInline = true;
    element.poster = at(source.image);
    if (type === 'hls' && !element.canPlayType('application/vnd.apple.mpegurl')) return next();
    timer = setTimeout(next, type === 'webrtc' ? 8000 : 20000);
    element.onplaying = () => clearTimeout(timer);
    element.onended = fail;
    if (type === 'hls') element.src = at(url);
    else connect(at(url), element, ended.signal).catch(fail);
  }
  next();
  return () => stop();
};
