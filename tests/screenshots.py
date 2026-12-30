"""Take the screenshots of docs/use-cases.md, in a browser on a real Portal.

    ./test.sh -q
    python="${XDG_CACHE_HOME:-$HOME/.cache}/portal-ha-integration/bin/python"
    uv pip install --python "$python" playwright
    "$python" -m playwright install chromium
    ./test.sh tests/screenshots.py

The first line makes the environment. A normal test run skips this file, because
of its name. It needs Portal 0.5.0 or later, for the calendar. Every home,
person and event in it is made up.

There is no model here. `tools` makes the calls that a conversation agent would
make for the prompt in the guide, and the HTML is what it would write.
"""

import asyncio
from datetime import datetime, time, timedelta
from http.cookies import SimpleCookie
from pathlib import Path

import pytest
import yaml
from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.components.calendar.const import DATA_COMPONENT
from homeassistant.components.homeassistant.exposed_entities import async_expose_entity
from homeassistant.components.todo import TodoItem, TodoItemStatus, TodoListEntity, TodoListEntityFeature
from homeassistant.components.todo.const import DATA_COMPONENT as TODO
from homeassistant.components.weather import WeatherEntity, WeatherEntityFeature
from homeassistant.components.weather.const import DATA_COMPONENT as WEATHER
from homeassistant.const import UnitOfTemperature
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM
from playwright.async_api import Error, async_playwright

from .conftest import DOMAIN
from .test_app import mcp  # noqa: F401
from .test_assist import add_state, tools  # noqa: F401
from .test_setup import device
from .test_timers import place, running, satellite

IMAGES = Path(__file__).parent.parent / "docs" / "images"

HOUSE = """<!doctype html>
<html><head><style>
  body { margin: 0; height: 100vh; overflow: hidden; background: linear-gradient(#14213d, #3d5a80 75%); font-family: system-ui, sans-serif }
  svg { width: 100vw; height: 100vh; display: block }
  .window { fill: #24304a; stroke: #fff; stroke-width: 6; transition: fill .5s }
  .window[data-state="on"] { fill: #ffd166; filter: drop-shadow(0 0 14px #ffd166) }
  .door { fill: #c0392b; transition: fill .5s }
  .door[data-state="locked"] { fill: #2a9d5c }
  text { fill: #26324a; font-size: 24px; font-weight: 600; text-anchor: middle }
  .on-door { fill: #fff; font-size: 21px }
</style></head><body>
<svg viewBox="0 0 960 600" preserveAspectRatio="xMidYMax slice">
  <circle cx="820" cy="95" r="38" fill="#f1f3f8"/>
  <rect y="520" width="960" height="80" fill="#2f5d3a"/>
  <rect x="640" y="90" width="56" height="120" fill="#7a3b2e"/>
  <rect x="190" y="240" width="580" height="290" fill="#f4ede1"/>
  <path d="M150 245 480 60 810 245Z" fill="#a4442f"/>
  <rect class="window" data-entity="Bedroom Light" x="425" y="150" width="110" height="75"/>
  <rect class="window" data-entity="Living Room Light" x="235" y="300" width="150" height="120"/>
  <rect class="window" data-entity="Kitchen Light" x="575" y="300" width="150" height="120"/>
  <text x="310" y="460">Living room</text><text x="650" y="460">Kitchen</text>
  <text x="480" y="275">Bedroom</text>
  <rect class="door" data-entity="Front Door" x="420" y="330" width="120" height="200" rx="6"/>
  <circle cx="522" cy="435" r="6" fill="#ffe8a3"/>
  <text class="on-door" x="480" y="385" data-entity="Front Door"></text>
</svg></body></html>"""

PACKING = """<!doctype html>
<html><head><title>Beach weekend</title><style>
  body { margin: 0; height: 100vh; box-sizing: border-box; padding: 6vmin; background: #fdf3dc; color: #17405c; font: 5.4vmin/2 system-ui, sans-serif }
  h1 { margin: 0 0 3vmin; font-size: 9vmin; line-height: 1.1 }
  main { display: grid; grid-template-columns: repeat(3, 1fr); gap: 3vmin }
  section { padding: 3vmin 4vmin; border-radius: 3vmin; background: #fff }
  h2 { margin: 0; font-size: 6vmin; color: #d1603d }
  ul { margin: 0; padding: 0; list-style: none }
</style></head><body><h1>🏖️ Beach weekend</h1><main>
<section><h2>Wear</h2><ul><li>Swimsuits</li><li>Sun hats</li><li>Sandals</li><li>Warm layer</li></ul></section>
<section><h2>Beach</h2><ul><li>Towels</li><li>Sunscreen</li><li>Umbrella</li><li>Buckets</li></ul></section>
<section><h2>Bring</h2><ul><li>Chargers</li><li>Snacks</li><li>Water bottles</li><li>First aid kit</li></ul></section>
</main></body></html>"""

STORYBOOK = """<!doctype html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Storybook Home</title>
<style>
  html,body{margin:0;height:100%;overflow:hidden;background:#33465c}
  #stage{position:absolute;left:50%;top:50%;width:960px;height:600px;transform-origin:0 0;font-family:Georgia,'Times New Roman',serif;color:#4a3a28;user-select:none}
  canvas{position:absolute;left:0;top:0;width:960px;height:600px}
  .sky-text{position:absolute;color:#fffdf4;text-shadow:0 2px 3px #1b2c4488,0 0 18px #1b2c4466}
  #clock{left:28px;top:6px;font-size:106px;font-weight:700;line-height:1.1;letter-spacing:-3px}
  #clock small{font-size:32px;letter-spacing:0;margin-left:8px}
  #date{left:34px;top:124px;font-size:28px;font-style:italic}
  #weather{right:26px;top:10px;text-align:right}
  #now{display:flex;justify-content:flex-end;align-items:center;gap:10px}
  #temp{font-size:78px;font-weight:700;line-height:1.1}
  #cond{font-size:26px;font-style:italic}
  #days{display:flex;flex-direction:column;align-items:flex-end;gap:7px;margin-top:8px}
  .day{background:#fff8e6e6;color:#4a3a28;text-shadow:none;border-radius:14px;padding:4px 12px;font-size:19px;display:flex;align-items:center;gap:6px;box-shadow:0 3px 8px #0003}
  .plaque{position:absolute;transform:translateX(-50%);white-space:nowrap;background:linear-gradient(#f9ecc8,#ebd6a2);border:3px solid #8a6038;border-radius:12px;padding:4px 14px 6px;text-align:center;box-shadow:0 5px 10px #0005}
  .plaque span{display:block;font-size:15px;font-style:italic;line-height:1.2}
  .plaque b{display:block;font-size:26px;line-height:1.15}
  .good{color:#2f6b35}
  .warn{background:linear-gradient(#ffd08a,#f4a64c);color:#7a1f0c;border-color:#a3360f;box-shadow:0 0 0 7px #ff9a3c55,0 5px 10px #0005}
  .paper{position:absolute;top:460px;height:128px;background:radial-gradient(circle at 30% 20%,#fffaeb,#f4e6c2);border:2px solid #b3905f;border-radius:18px;box-shadow:0 6px 16px #0006,inset 0 0 22px #c9a86a55;box-sizing:border-box;overflow:hidden}
  #people{left:12px;width:288px;display:flex;align-items:center;justify-content:space-evenly;padding:0 6px}
  .person{display:flex;flex-direction:column;align-items:center;gap:4px}
  .face{width:64px;height:64px;border-radius:50%;border:4px solid #5d8c45;background:#efe2c4;box-shadow:0 0 0 3px #fff8;overflow:hidden;display:grid;place-items:center}
  .face.away{border:4px dashed #a0917a;filter:grayscale(1);opacity:.48}
  .person small{font-size:14px;font-weight:700;color:#5a4631}
  #events{left:308px;width:398px;padding:8px 14px}
  .ev{display:flex;gap:8px;align-items:baseline;line-height:37px;white-space:nowrap}
  .ev time{font-size:15px;font-style:italic;width:104px;flex:none;font-weight:700}
  .ev div{font-size:19px;overflow:hidden;text-overflow:ellipsis}
  #notes{left:714px;width:234px;padding:8px 12px;display:flex;flex-direction:column;justify-content:center}
  .note{font-size:17px;line-height:26px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .note.alert{color:#a3300f;font-weight:700}
</style>
</head>
<body>
<div id="stage">
  <canvas id="scene"></canvas>
  <div class="sky-text" id="clock"></div>
  <div class="sky-text" id="date"></div>
  <div class="sky-text" id="weather">
    <div id="now"><canvas id="icon" width="110" height="100" style="position:static;width:86px;height:78px"></canvas><div id="temp"></div></div>
    <div id="cond"></div>
    <div id="days"></div>
  </div>
  <div class="plaque good" id="lock" style="left:272px;top:322px"><span>Front lock</span><b>Locked</b></div>
  <div class="plaque good" id="door" style="left:272px;top:390px"><span>Front door</span><b>Closed</b></div>
  <div class="plaque good" id="garage" style="left:687px;top:269px"><span>Garage</span><b>Closed</b></div>
  <div class="paper" id="people"></div>
  <div class="paper" id="events"></div>
  <div class="paper" id="notes"></div>
</div>
<script>
(() => {
const PEOPLE = [
  ['person.alex', 'Alex', '#d9e8f5', '#c87f5a', '#4a3525', '#4f7ea8'],
  ['person.robin', 'Robin', '#f5e1d8', '#e6a887', '#7b3f2b', '#a85b6f'],
  ['person.sam', 'Sam', '#e2eedb', '#d99a78', '#2f2925', '#5d8c45']
];
const avatar = (bg, skin, hair, shirt) => `<svg viewBox="0 0 64 64" width="64" height="64"><rect width="64" height="64" fill="${bg}"/><circle cx="32" cy="59" r="20" fill="${shirt}"/><circle cx="32" cy="27" r="14" fill="${skin}"/><path d="M18 25c0-10 28-12 28 0-4-6-24-6-28 0Z" fill="${hair}"/><circle cx="27" cy="28" r="1.8" fill="#2b211a"/><circle cx="37" cy="28" r="1.8" fill="#2b211a"/><path d="M28 34q4 3 8 0" fill="none" stroke="#8a4b38" stroke-width="2" stroke-linecap="round"/></svg>`;
const LIGHTS = {
  'light.living_room': 'Living room',
  'light.kitchen': 'Kitchen',
  'light.bedroom': 'Bedroom',
  'light.porch': 'Porch'
};
const W = 960, H = 600;
const $ = id => document.getElementById(id);
const stage = $('stage'), view = $('scene'), ctx = view.getContext('2d');
view.width = W; view.height = H;
const layer = () => { const c = document.createElement('canvas'); c.width = W; c.height = H; return [c, c.getContext('2d')]; };
const [skyC, sky] = layer(), [landC, land] = layer();
const fit = () => { const s = Math.min(innerWidth / W, innerHeight / H); stage.style.transform = `scale(${s}) translate(-50%,-50%)`; };
addEventListener('resize', fit); fit();

let S = {}, scene = null, sig = '';
const st = id => S[id]?.state;
const attr = (id, a) => S[id]?.attributes?.[a];
const on = id => st(id) === 'on';

let seed = 1;
const rnd = (a = 1, b = 0) => { seed = (seed * 16807) % 2147483647; return b + (seed / 2147483647) * (a - b); };
const blob = (g, x, y, r, color) => { g.fillStyle = color; g.beginPath(); g.arc(x, y, r, 0, 7); g.fill(); };
const poly = (g, pts, fill, stroke, lw) => {
  g.beginPath(); pts.forEach((p, i) => i ? g.lineTo(p[0], p[1]) : g.moveTo(p[0], p[1])); g.closePath();
  if (fill) { g.fillStyle = fill; g.fill(); }
  if (stroke) { g.strokeStyle = stroke; g.lineWidth = lw || 2; g.lineJoin = 'round'; g.stroke(); }
};
const rect = (g, x, y, w, h, fill, stroke, lw) => poly(g, [[x,y],[x+w,y],[x+w,y+h],[x,y+h]], fill, stroke, lw);
const grad = (g, y0, y1, stops) => { const l = g.createLinearGradient(0, y0, 0, y1); stops.forEach((c, i) => l.addColorStop(i / (stops.length - 1), c)); return l; };

function cloudSprite(w, tone) {
  const c = document.createElement('canvas'); c.width = w; c.height = w * .62;
  const g = c.getContext('2d'), base = w * .48, puffs = [];
  for (let i = 0; i < 26; i++) {
    const t = rnd(), x = w * (.13 + .74 * t), hump = Math.sin(t * Math.PI);
    puffs.push([x, base - rnd(hump * w * .28), w * (.05 + .07 * hump)]);
  }
  for (const [x, y, r] of puffs) blob(g, x, y + 5, r, tone[2]);
  for (const [x, y, r] of puffs) blob(g, x - 1, y - 2, r * .93, tone[1]);
  for (const [x, y, r] of puffs) blob(g, x - r * .2, y - r * .32, r * .62, tone[0]);
  g.clearRect(0, base + w * .035, w, w);
  return { c, w, h: w * .62 };
}

function foliage(g, x, y, rx, ry, pal) {
  for (let i = 0; i < 5; i++) blob(g, x + rnd(rx*.5,-rx*.5), y + rnd(ry*.5,-ry*.2), rx * .62, pal[0]);
  for (let i = 0; i < 240; i++) {
    const a = rnd(6.283), d = Math.sqrt(rnd()), px = x + Math.cos(a) * d * rx, py = y + Math.sin(a) * d * ry;
    const light = (py - y) / ry + (px - x) / rx * .5 + rnd(.5, -.5);
    blob(g, px, py, rnd(8, 3), pal[light > .25 ? 0 : light > -.45 ? 1 : 2]);
  }
}

function hill(g, pts, top, bottom, dabs) {
  g.beginPath(); g.moveTo(0, H); g.lineTo(0, pts[0]);
  g.bezierCurveTo(W * .25, pts[1], W * .55, pts[2], W, pts[3]); g.lineTo(W, H); g.closePath();
  const y0 = Math.min(...pts);
  g.fillStyle = grad(g, y0, y0 + 200, [top, bottom]); g.fill();
  g.save(); g.clip();
  for (let i = 0; i < 1000; i++) {
    g.fillStyle = dabs[i % dabs.length]; g.beginPath();
    g.ellipse(rnd(W), rnd(H, y0), rnd(9, 2), rnd(3, 1), rnd(.5, -.5), 0, 7); g.fill();
  }
  g.restore();
}

function weatherKind() {
  const s = st('weather.home') || 'partlycloudy';
  return { rain: /rain|pour|lightning|hail/.test(s), snow: /snow/.test(s),
    grey: /rain|pour|cloudy$|snow|fog|lightning|hail/.test(s) && s !== 'partlycloudy', pour: s === 'pouring', raw: s };
}

function phase() {
  const e = attr('sun.sun', 'elevation');
  if (e === undefined) { const h = new Date().getHours(); return h < 6 || h >= 19 ? 'night' : 'day'; }
  return e < -6 ? 'night' : e < 8 ? 'dusk' : 'day';
}

function paint() {
  seed = 4242;
  const w = weatherKind(), p = phase(), night = p === 'night';
  const skies = { day: ['#2f74c0', '#6fb0e6', '#cfeaf2'], dusk: ['#3d4f8f', '#c9789a', '#ffc27a'], night: ['#0e1a3a', '#233763', '#4d6490'] };
  const greys = { day: ['#657d94', '#93a8b8', '#c7d0d2'], dusk: ['#46506e', '#84738a', '#c59a8b'], night: ['#121a2b', '#26314a', '#455269'] };
  sky.clearRect(0, 0, W, H);
  sky.fillStyle = grad(sky, 0, 400, (w.grey ? greys : skies)[p]); sky.fillRect(0, 0, W, H);
  if (night) {
    for (let i = 0; i < (w.grey ? 20 : 150); i++) blob(sky, rnd(W), rnd(300), rnd(1.7, .4), `rgba(255,250,220,${rnd(.9, .3)})`);
    if (!w.grey) {
      const halo = sky.createRadialGradient(585, 75, 10, 585, 75, 110);
      halo.addColorStop(0, '#fff6c966'); halo.addColorStop(1, '#fff6c900');
      sky.fillStyle = halo; sky.fillRect(470, 0, 230, 190);
      blob(sky, 585, 75, 34, '#fff3c4'); blob(sky, 574, 66, 7, '#ead9a0'); blob(sky, 597, 88, 5, '#ead9a0');
    }
  } else if (!w.grey) {
    const sy = p === 'dusk' ? 230 : 70;
    const halo = sky.createRadialGradient(590, sy, 5, 590, sy, 150);
    halo.addColorStop(0, '#fffbe0'); halo.addColorStop(.2, '#ffe9a0aa'); halo.addColorStop(1, '#ffe9a000');
    sky.fillStyle = halo; sky.fillRect(430, 0, 320, 390);
  }

  const tone = w.grey
    ? { day: ['#dfe4e6', '#bcc6cd', '#8b9aa8'], dusk: ['#cdb2b4', '#a08c9c', '#6f6683'], night: ['#56627c', '#414c66', '#2d364e'] }[p]
    : { day: ['#ffffff', '#f4f1e8', '#b9cde0'], dusk: ['#ffe4c4', '#f5b39b', '#a87a9c'], night: ['#7d8cb0', '#5b6a92', '#3c4a70'] }[p];
  const clouds = [
    { s: cloudSprite(430, tone), x: 250, y: 20 },
    { s: cloudSprite(300, tone), x: 700, y: 120 },
    { s: cloudSprite(360, tone), x: -90, y: 140 }
  ];
  if (w.grey) clouds.push({ s: cloudSprite(500, tone), x: 460, y: -50 }, { s: cloudSprite(460, tone), x: 0, y: -80 });

  seed = 99;
  const g = land;
  g.clearRect(0, 0, W, H);
  hill(g, [285, 205, 340, 250], '#86abb0', '#5f8b7e', ['#9bc0b840', '#4f7a7440']);
  for (let i = 0; i < 34; i++) { const x = rnd(W), y = rnd(330, 292); poly(g, [[x, y - rnd(34, 18)], [x + 9, y + 12], [x - 9, y + 12]], '#4d7a6c'); }
  hill(g, [330, 390, 290, 345], '#9cc258', '#5f8f3d', ['#c5dd6f55', '#4d7c3355', '#e6e38a33']);
  foliage(g, 78, 315, 92, 82, ['#2f5b37', '#4f8440', '#93b851']);
  rect(g, 68, 370, 22, 62, '#6b4a33');
  foliage(g, 895, 325, 100, 90, ['#2c5540', '#437a48', '#7fab55']);
  rect(g, 885, 385, 24, 60, '#6b4a33');
  foliage(g, 170, 392, 55, 40, ['#356238', '#5a8d42', '#a2c25a']);
  hill(g, [430, 405, 445, 420], '#86b04a', '#3f6f34', ['#b9d65f66', '#335f2b55', '#f0e27a44']);

  g.beginPath(); g.moveTo(452, 432); g.bezierCurveTo(430, 470, 500, 500, 390, H); g.lineTo(590, H);
  g.bezierCurveTo(580, 500, 500, 470, 512, 432); g.closePath(); g.fillStyle = '#d9bd8a'; g.fill();
  for (let i = 0; i < 40; i++) { g.fillStyle = '#b89a6c88'; g.beginPath(); g.ellipse(rnd(540, 440), rnd(465, 436), rnd(8, 3), rnd(3, 2), 0, 0, 7); g.fill(); }

  const lit = Object.keys(LIGHTS).filter(on);
  const windows = [
    [368, 318, on('light.living_room')],
    [548, 318, on('light.kitchen')],
    [368, 254, on('light.bedroom')],
    [548, 254, on('light.bedroom') || on('light.living_room')]
  ];
  rect(g, 548, 140, 34, 76, '#a95f4b', '#5d382c'); rect(g, 543, 136, 44, 12, '#7d4638', '#5d382c');
  rect(g, 346, 234, 272, 198, grad(g, 234, 432, ['#fbefcf', '#e8d2a4']), '#7a5a3c', 3);
  for (let i = 0; i < 240; i++) blob(g, rnd(616, 348), rnd(430, 236), rnd(3, 1), 'rgba(160,120,70,.13)');
  rect(g, 346, 404, 272, 28, '#a89580', '#6d5c4c');
  for (let x = 354; x < 612; x += 31) { g.strokeStyle = '#6d5c4c88'; g.strokeRect(x, 406 + rnd(6), 27, 18); }
  const roof = [[318, 244], [482, 128], [646, 244]];
  poly(g, roof, grad(g, 128, 244, ['#d4694a', '#9c3f33']), '#6a2c25', 4);
  g.save(); g.beginPath(); roof.forEach((q, i) => i ? g.lineTo(...q) : g.moveTo(...q)); g.clip();
  g.strokeStyle = '#7a2f2788'; g.lineWidth = 2;
  for (let y = 150, r = 0; y < 250; y += 15, r++) for (let x = 320 + (r % 2) * 10; x < 650; x += 20) { g.beginPath(); g.arc(x, y - 9, 11, .25, 2.89); g.stroke(); }
  g.restore();
  blob(g, 482, 200, 22, '#6a2c25'); blob(g, 482, 200, 17, lit.length ? '#ffd873' : '#6f8ea6');
  rect(g, 480, 183, 4, 34, '#6a2c25'); rect(g, 465, 198, 34, 4, '#6a2c25');

  const glows = [];
  for (const [x, y, isLit] of windows) {
    rect(g, x - 5, y - 5, 66, 56, '#8a5a36');
    rect(g, x, y, 56, 46, isLit ? grad(g, y, y + 46, ['#fff0a8', '#ffb84d']) : grad(g, y, y + 46, night ? ['#2b3c5c', '#1c2940'] : ['#a9d3e3', '#5f8aa6']));
    if (!isLit) poly(g, [[x + 8, y], [x + 22, y], [x, y + 30], [x, y + 14]], '#ffffff44');
    rect(g, x + 26, y, 4, 46, '#8a5a36'); rect(g, x, y + 21, 56, 4, '#8a5a36');
    rect(g, x - 9, y + 50, 74, 9, '#6d4527');
    for (let i = 0; i < 16; i++) blob(g, x - 4 + rnd(64), y + 49 + rnd(3, -4), rnd(4.5, 2), ['#4f8440', '#e2604f', '#f2c14e', '#6da24a'][i % 4]);
    if (isLit) glows.push([x + 28, y + 23, 70]);
  }

  const open = on('binary_sensor.front_door_opening');
  g.fillStyle = '#8a5a36'; g.beginPath(); g.moveTo(444, 432); g.lineTo(444, 336); g.arc(482, 336, 38, Math.PI, 0); g.lineTo(520, 432); g.fill();
  g.beginPath(); g.moveTo(450, 432); g.lineTo(450, 336); g.arc(482, 336, 32, Math.PI, 0); g.lineTo(514, 432); g.closePath();
  if (open) {
    g.fillStyle = grad(g, 305, 432, ['#fff2b8', '#f2a84a']); g.fill();
    poly(g, [[450, 322], [472, 338], [472, 446], [450, 432]], '#2f6f6a', '#1f4744', 2);
    glows.push([482, 380, 100]);
  } else {
    g.fillStyle = '#35807a'; g.fill();
    g.strokeStyle = '#1f504c'; g.lineWidth = 2;
    for (const x of [466, 482, 498]) { g.beginPath(); g.moveTo(x, 310); g.lineTo(x, 432); g.stroke(); }
    blob(g, 482, 344, 11, '#1f504c'); blob(g, 482, 344, 8, night ? '#ffd873' : '#bfe0ea');
    blob(g, 503, 383, 4.5, '#f0c65a');
  }
  rect(g, 434, 430, 96, 10, '#b7a693', '#6d5c4c');
  const porch = on('light.porch');
  rect(g, 531, 336, 14, 20, porch ? '#ffd873' : '#788a94', '#3c332b', 3); poly(g, [[526, 337], [538, 327], [550, 337]], '#3c332b');
  if (porch) glows.push([538, 346, 80]);

  const gs = st('cover.garage');
  const up = gs === 'open' ? .82 : 0;
  rect(g, 618, 340, 140, 92, '#e4cd9e', '#7a5a3c', 3);
  poly(g, [[606, 346], [668, 300], [772, 346]], grad(g, 300, 346, ['#c65f44', '#94392f']), '#6a2c25', 4);
  rect(g, 632, 360, 112, 72, '#3a2c22');
  if (up) {
    g.fillStyle = '#3f8f96'; g.beginPath(); g.moveTo(646, 420); g.lineTo(650, 402); g.quadraticCurveTo(665, 401, 672, 388); g.quadraticCurveTo(700, 378, 718, 402); g.quadraticCurveTo(734, 404, 732, 420); g.closePath(); g.fill();
    poly(g, [[675, 400], [682, 389], [700, 388], [709, 400]], '#bfe0ea');
    blob(g, 663, 421, 9, '#1d1a18'); blob(g, 714, 421, 9, '#1d1a18'); blob(g, 663, 421, 3, '#ccc'); blob(g, 714, 421, 3, '#ccc');
  }
  const dh = 72 * (1 - up);
  rect(g, 632, 360, 112, dh, '#b98552', '#6d4527', 2);
  for (let y = 360 + 12; y < 360 + dh; y += 12) rect(g, 632, y, 112, 2, '#6d452788');

  for (let i = 0; i < 220; i++) {
    const x = rnd(W), y = rnd(462, 420);
    if ((x > 420 && x < 545) || (x > 625 && x < 752 && y < 445)) continue;
    blob(g, x, y, rnd(3.4, 1.6), ['#fffbe8', '#ffd84d', '#ef7a6a', '#c9a3e6'][i % 4]);
  }
  for (const [a, b] of [[200, 330], [778, 850]]) {
    rect(g, a, 424, b - a, 5, '#a57b50');
    for (let x = a; x <= b; x += 22) poly(g, [[x, 442], [x, 414], [x + 4, 408], [x + 8, 414], [x + 8, 442]], '#c99b69', '#7a5a3c', 1);
  }

  if (p !== 'day' || w.grey) {
    g.save(); g.globalCompositeOperation = 'source-atop';
    g.fillStyle = night ? 'rgba(16,28,70,.48)' : p === 'dusk' ? 'rgba(150,60,70,.2)' : 'rgba(70,90,110,.18)';
    g.fillRect(0, 0, W, H); g.restore();
    g.save(); g.globalCompositeOperation = 'lighter';
    for (const [x, y, r] of glows) {
      const gl = g.createRadialGradient(x, y, 4, x, y, r);
      gl.addColorStop(0, night ? 'rgba(255,190,80,.55)' : 'rgba(255,190,80,.28)'); gl.addColorStop(1, 'rgba(255,170,60,0)');
      g.fillStyle = gl; g.fillRect(x - r, y - r, r * 2, r * 2);
    }
    g.restore();
  }
  for (let i = 0; i < 2400; i++) { const x = rnd(W), y = rnd(H); sky.fillStyle = i % 2 ? '#ffffff12' : '#00000010'; sky.fillRect(x, y, 2, 2); }

  const drops = [];
  for (let i = 0; i < (w.pour ? 160 : w.rain ? 100 : 0); i++) drops.push([rnd(W), rnd(H), rnd(1.3, .7)]);
  const motes = [];
  if (!w.rain) for (let i = 0; i < 16; i++) motes.push([rnd(W), rnd(450, 330), rnd(6.28)]);
  scene = { w, night, clouds, drops, motes, smoke: st('climate.home') === 'heat', asleep: on('binary_sensor.kids_sleeping') };
}

function cat() {
  const x = 562, y = 436, fur = '#d98b4a', dark = '#8d5128';
  ctx.save(); ctx.translate(x, y); ctx.fillStyle = fur; ctx.strokeStyle = fur; ctx.lineCap = 'round';
  const ears = (hx, hy) => { poly(ctx, [[hx - 11, hy - 5], [hx - 9, hy - 19], [hx - 1, hy - 10]], fur, dark, 1); poly(ctx, [[hx + 11, hy - 5], [hx + 9, hy - 19], [hx + 1, hy - 10]], fur, dark, 1); };
  if (scene.asleep) {
    ctx.beginPath(); ctx.ellipse(4, -9, 26, 12, 0, 0, 7); ctx.fill();
    ears(-13, -9); blob(ctx, -13, -8, 11, fur);
    ctx.lineWidth = 6; ctx.beginPath(); ctx.moveTo(28, -6); ctx.quadraticCurveTo(14, 6, -8, 1); ctx.stroke();
    ctx.strokeStyle = dark; ctx.lineWidth = 1.5; for (const e of [-17, -9]) { ctx.beginPath(); ctx.arc(e, -10, 2.5, .2, 2.9); ctx.stroke(); }
    ctx.fillStyle = '#fffbe8'; ctx.font = 'italic bold 15px serif'; ctx.fillText('z', 2, -28); ctx.fillText('z', 14, -40);
  } else {
    ctx.lineWidth = 6; ctx.beginPath(); ctx.moveTo(10, -4); ctx.quadraticCurveTo(30, -4, 24, -26); ctx.stroke();
    ctx.beginPath(); ctx.ellipse(0, -14, 14, 17, 0, 0, 7); ctx.fill();
    ears(0, -32); blob(ctx, 0, -32, 12, fur);
    for (const e of [-5, 5]) blob(ctx, e, -33, 2, '#2b1d12');
    blob(ctx, 0, -28, 1.6, dark);
  }
  ctx.restore();
}

function drawScene() {
  if (!scene) return;
  const { w, night, clouds, drops, motes } = scene;
  ctx.drawImage(skyC, 0, 0, W, H);
  for (const c of clouds) { ctx.globalAlpha = night ? .7 : .95; ctx.drawImage(c.s.c, c.x, c.y, c.s.w, c.s.h); ctx.globalAlpha = 1; }
  ctx.drawImage(landC, 0, 0, W, H);
  if (scene.smoke) for (let i = 0; i < 6; i++) {
    const k = (i / 6 + .08) % 1;
    blob(ctx, 565 + k * k * 55 + Math.sin(k * 9) * 5, 132 - k * 100, 8 + k * 17, `rgba(245,240,232,${.62 * (1 - k)})`);
  }
  cat();
  if (w.rain) {
    ctx.strokeStyle = 'rgba(205,225,245,.58)'; ctx.lineWidth = 1.6; ctx.beginPath();
    for (const [x, y, s] of drops) { ctx.moveTo(x, y); ctx.lineTo(x - 3, y + 17 * s); }
    ctx.stroke();
  }
  for (const [x, y] of motes) {
    if (night) { blob(ctx, x, y, 7, 'rgba(230,255,140,.22)'); blob(ctx, x, y, 2.2, 'rgba(250,255,180,.95)'); }
    else { ctx.fillStyle = '#fff8dccc'; ctx.beginPath(); ctx.ellipse(x, y, 4, 2, .4, 0, 7); ctx.fill(); }
  }
}

function icon(g, kind, night, s) {
  g.save(); g.scale(s, s);
  const cloud = c => { blob(g, 38, 58, 19, c); blob(g, 62, 46, 25, c); blob(g, 84, 60, 17, c); rect(g, 38, 58, 46, 19, c); };
  const clear = /sunny|clear/.test(kind), part = kind === 'partlycloudy';
  if (clear || part) {
    const x = part ? 72 : 55, y = part ? 30 : 48;
    if (night) { g.fillStyle = '#ffeeb0'; g.beginPath(); g.arc(x, y, 28, .5, 4.9); g.quadraticCurveTo(x - 6, y + 4, x + 24.6, y + 13.4); g.fill(); }
    else {
      g.strokeStyle = '#ffd24a'; g.lineWidth = 6; g.lineCap = 'round';
      for (let a = 0; a < 6.2; a += .785) { g.beginPath(); g.moveTo(x + Math.cos(a) * 28, y + Math.sin(a) * 28); g.lineTo(x + Math.cos(a) * 39, y + Math.sin(a) * 39); g.stroke(); }
      blob(g, x, y, 22, '#ffd24a');
    }
  }
  if (!clear) cloud(/rain|pour/.test(kind) ? '#c3d0dc' : '#fff');
  if (/rain|pour/.test(kind)) { g.strokeStyle = '#7fc4ff'; g.lineWidth = 6; g.lineCap = 'round'; for (const x of [42, 61, 80]) { g.beginPath(); g.moveTo(x, 82); g.lineTo(x - 5, 96); g.stroke(); } }
  g.restore();
}

const WORDS = { 'clear-night': 'Clear night', cloudy: 'Cloudy', partlycloudy: 'Partly cloudy', rainy: 'Rainy', sunny: 'Sunny' };
const dayKey = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

function clock() {
  const d = new Date(), [time, ap] = d.toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' }).split(/\\s/);
  $('clock').innerHTML = `${time}<small>${ap}</small>`;
  $('date').textContent = d.toLocaleDateString('en-US', { weekday: 'long', month: 'long', day: 'numeric' });
}

function plaque(id, text, kind) { const el = $(id); el.className = 'plaque ' + kind; el.querySelector('b').textContent = text; }

function events() {
  const now = new Date(), all = [];
  for (const e of S['calendar.family']?.events || []) {
    const allDay = e.start.length === 10;
    const start = new Date(allDay ? e.start + 'T00:00' : e.start), end = new Date(allDay ? (e.end || e.start) + 'T00:00' : e.end || e.start);
    if (end > now) all.push({ start, allDay, text: e.summary });
  }
  return all.slice(0, 3);
}

function when(e) {
  const now = new Date(), tom = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1);
  const d = e.start < now ? now : e.start;
  const day = dayKey(d) === dayKey(now) ? 'Today' : dayKey(d) === dayKey(tom) ? 'Tmrw' : d.toLocaleDateString('en-US', { weekday: 'short' });
  if (e.allDay) return day;
  return `${day} ${d.toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' }).replace(':00', '').replace(/\\s?([AP])M/, (_, a) => a.toLowerCase())}`;
}

function text() {
  const w = weatherKind(), night = phase() === 'night', temp = attr('weather.home', 'temperature');
  $('temp').textContent = temp === undefined ? '' : Math.round(temp) + '°';
  $('cond').textContent = temp === undefined ? '' : WORDS[w.raw] || w.raw;
  const ic = $('icon').getContext('2d'); ic.clearRect(0, 0, 110, 100); if (temp !== undefined) icon(ic, w.raw, night, 1);
  const days = (S['weather.home']?.forecast?.daily || []).slice(0, 2);
  $('days').innerHTML = days.map((d, i) =>
    `<div class="day">${i === 0 ? 'Today' : new Date(d.datetime).toLocaleDateString('en-US', { weekday: 'short' })}<canvas data-c="${esc(d.condition)}" width="36" height="33" style="position:static;width:36px;height:33px;filter:drop-shadow(0 0 1px #456)"></canvas><b>${Math.round(d.temperature)}°</b> ${Math.round(d.templow)}°</div>`).join('');
  for (const c of $('days').querySelectorAll('canvas')) icon(c.getContext('2d'), c.dataset.c, false, .33);

  const L = st('lock.front_door');
  plaque('lock', L === 'locked' ? '🔒 Locked' : '🔓 Unlocked', L === 'locked' ? 'good' : 'warn');
  const D = st('binary_sensor.front_door_opening');
  plaque('door', D === 'off' ? 'Closed' : 'Open', D === 'off' ? 'good' : 'warn');
  const G = st('cover.garage');
  plaque('garage', G === 'closed' ? 'Closed' : 'Open', G === 'closed' ? 'good' : 'warn');

  const colors = ['#5d8c45', '#3f6fa8', '#a8506f'];
  $('events').innerHTML = events().map((e, i) =>
    `<div class="ev"><time style="color:${colors[i % 3]}">${esc(when(e))}</time><div>${esc(e.text)}</div></div>`).join('');

  const notes = [];
  if (on('binary_sensor.kids_sleeping')) notes.push({ text: '🌙 Shh… kids asleep' });
  if (w.rain) notes.push({ text: '☂️ Take an umbrella' });
  if (+st('sensor.commute') > 0 && !night) notes.push({ text: `🚗 Commute ${st('sensor.commute')} min` });
  const litCount = Object.keys(LIGHTS).filter(on).length;
  if (litCount) notes.push({ text: `💡 ${litCount} ${litCount > 1 ? 'lights' : 'light'} on` });
  if (S['climate.home']) notes.push({ text: `🏡 Inside ${attr('climate.home', 'current_temperature')}°` });
  $('notes').innerHTML = notes.slice(0, 4).map(n => `<div class="note">${esc(n.text)}</div>`).join('');
}

$('people').innerHTML = PEOPLE.map(([id, name, bg, skin, hair, shirt]) =>
  `<div class="person"><div class="face away" id="${id}">${avatar(bg, skin, hair, shirt)}</div><small>${name}</small></div>`).join('');

function update(states) {
  S = states;
  for (const [id] of PEOPLE) document.getElementById(id).className = 'face' + (st(id) === 'home' ? '' : ' away');
  const next = [weatherKind().raw, phase(), st('cover.garage'), st('binary_sensor.front_door_opening'), st('climate.home'),
    on('binary_sensor.kids_sleeping'), ...Object.keys(LIGHTS).map(on)].join();
  if (next !== sig) { sig = next; paint(); drawScene(); }
  text();
}

clock(); paint(); drawScene();
if (window.ha) ha.onUpdate(update);
})();
</script>
</body>
</html>"""


async def turn_clocks_to(hass, hour):
    """Move Home Assistant to a time zone where it is this hour now, and return it."""
    ahead = (hour - dt_util.utcnow().hour + 11) % 24 - 11
    zone = f"Etc/GMT{-ahead:+d}"  # These have the sign the other way around.
    await hass.config.async_set_time_zone(zone)
    return zone


class Tablet:
    """A screen that is a browser."""

    def __init__(self, portal, viewer, page):
        self.portal, self.viewer, self.page = portal, viewer, page

    async def _sees(self, text):
        # Portal shows a page, and what is over it, in frames.
        for frame in self.page.frames[1:]:
            try:
                if await frame.get_by_text(text, exact=True).locator("visible=true").count():
                    return True
            except Error:  # Portal just replaced it.
                continue
        return False

    async def shows(self, *texts):
        """Wait until all of these are on the screen."""
        async with asyncio.timeout(10):
            for text in texts:
                while not await self._sees(text):
                    await asyncio.sleep(0.1)

    async def tap(self, text):
        """Tap the text on the screen."""
        for frame in self.page.frames[1:]:
            found = frame.get_by_text(text, exact=True).locator("visible=true")
            if await found.count():
                await found.click()
                return
        raise AssertionError(f"{text} is not on the screen")

    async def page_count(self):
        """Return how many pages were sent to it."""
        return len(await self.portal.call("GET", "/portal/history", viewer=self.viewer))

    async def shoot(self, name):
        await asyncio.sleep(5)  # Let it finish moving.
        IMAGES.mkdir(parents=True, exist_ok=True)
        await self.page.screenshot(path=IMAGES / f"{name}.png")


@pytest.fixture
async def tablet(hass, portal, setup):
    """Return a function that pairs a browser, where it is a certain hour."""
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch()

        async def connect(name, hour):
            zone = await turn_clocks_to(hass, hour)
            viewer, headers = await portal.pair(name)
            context = await browser.new_context(
                viewport={"width": 960, "height": 600},
                timezone_id=zone,
                locale="en-US",
                color_scheme="dark",
            )
            [cookie] = SimpleCookie(headers["Cookie"]).values()
            await context.add_cookies(
                [{"name": cookie.key, "value": cookie.value, "url": portal.url}]
            )
            page = await context.new_page()
            await page.goto(portal.url)
            async with asyncio.timeout(10):
                while not (await portal.screen(viewer))["viewers"]:
                    await asyncio.sleep(0.1)
            await setup()
            return Tablet(portal, viewer, page)

        yield connect
        await browser.close()


async def ask(tools, tool, **args):  # noqa: F811
    error, result = await tools(tool, **args)
    assert not error, result
    return result


class Weather(WeatherEntity):
    _attr_name = "Weather"
    entity_id = "weather.home"
    _attr_supported_features = WeatherEntityFeature.FORECAST_DAILY

    def __init__(self, condition="partlycloudy", temperature=54):
        self._attr_condition = condition
        self._attr_native_temperature = temperature
        self._attr_native_temperature_unit = UnitOfTemperature.FAHRENHEIT

    async def async_forecast_daily(self):
        noon = dt_util.start_of_local_day() + timedelta(hours=12)
        days = [
            ("partlycloudy", 61, 48),
            ("sunny", 66, 50),
            ("rainy", 57, 46),
            ("cloudy", 55, 43),
            ("sunny", 63, 45),
        ]
        return [
            {
                "datetime": (noon + timedelta(days=day)).isoformat(),
                "condition": condition,
                "native_temperature": high,
                "native_templow": low,
            }
            for day, (condition, high, low) in enumerate(days)
        ]


async def add_weather(hass, condition="partlycloudy", temperature=54):
    hass.config.units = US_CUSTOMARY_SYSTEM
    assert await async_setup_component(hass, "weather", {})
    await hass.data[WEATHER].async_add_entities([Weather(condition, temperature)])
    async_expose_entity(hass, "conversation", "weather.home", True)


async def test_morning(hass, tablet, tools):  # noqa: F811
    kitchen = await tablet("Kitchen tablet", 7)
    await add_weather(hass)
    add_state(
        hass, "sensor.commute", "24", "Commute", unit_of_measurement="min", device_class="duration"
    )
    add_state(hass, "lock.front_door", "locked", "Front Door")
    add_state(hass, "cover.garage", "closed", "Garage Door", device_class="garage")
    result = await ask(
        tools,
        "make_dashboard",
        name="Morning",
        entities=["Weather", "Commute", "Front Door", "Garage Door"],
        note="Trash goes out today",
        screen="Kitchen tablet",
    )
    assert result["shown"]
    await kitchen.shows("54°F", "24 min", "Locked", "Trash goes out today", "Today", "66°")
    await kitchen.shoot("morning")


class Calendar(CalendarEntity):
    def __init__(self, name, events):
        self._attr_name = name
        self.entity_id = f"calendar.{name.lower()}"
        self.events = events

    @property
    def event(self):
        return None

    async def async_get_events(self, hass, start_date, end_date):
        return self.events


def event(day, clock, summary):
    """Return an event some days from now, for an hour or for all day."""
    date = dt_util.now().date() + timedelta(days=day)
    if clock is None:
        return CalendarEvent(date, date + timedelta(days=1), summary)
    start = datetime.combine(date, time.fromisoformat(clock), dt_util.get_default_time_zone())
    return CalendarEvent(start, start + timedelta(hours=1), summary)


async def add_family_calendar(hass):
    assert await async_setup_component(hass, "calendar", {})
    events = [
        event(0, "16:00", "Swimming lesson"),
        event(0, "18:30", "Dinner with Robin"),
        event(1, None, "Library books due"),
        event(1, "09:15", "Dentist, Alex"),
        event(2, "17:00", "Football practice"),
        event(4, "11:00", "Birthday party, Sam"),
    ]
    await hass.data[DATA_COMPONENT].async_add_entities([Calendar("Family", events)])
    async_expose_entity(hass, "conversation", "calendar.family", True)


async def test_family_calendar(hass, tablet, tools):  # noqa: F811
    kitchen = await tablet("Kitchen tablet", 8)
    await add_family_calendar(hass)
    await ask(
        tools,
        "make_dashboard",
        name="Family calendar",
        entities=["Family"],
        screen="Kitchen tablet",
    )
    await kitchen.shows("Today", "4:00 PM Swimming lesson", "Tomorrow", "Library books due")
    await kitchen.shoot("family-calendar")


async def test_doors(hass, tablet, tools):  # noqa: F811
    hall = await tablet("Hall tablet", 17)
    add_state(hass, "lock.front_door", "locked", "Front Door")
    add_state(hass, "lock.back_door", "locked", "Back Door")
    add_state(hass, "cover.garage", "closed", "Garage Door", device_class="garage")
    add_state(hass, "binary_sensor.patio", "off", "Patio Door", device_class="door")
    add_state(hass, "binary_sensor.window", "off", "Hall Window", device_class="window")
    add_state(hass, "light.porch", "on", "Porch Light")
    await ask(
        tools,
        "make_dashboard",
        name="Doors",
        entities=[
            *("Front Door", "Back Door", "Garage Door"),
            *("Patio Door", "Hall Window", "Porch Light"),
        ],
        screen="Hall tablet",
    )
    await hall.shows("Garage Door")
    count = await hall.page_count()
    add_state(hass, "lock.back_door", "unlocked", "Back Door")
    # It changes by itself, on the same page.
    await hall.shows("Unlocked")
    assert await hall.page_count() == count
    await hall.shoot("doors")


async def test_house(hass, tablet, tools):  # noqa: F811
    kitchen = await tablet("Kitchen tablet", 20)
    add_state(hass, "lock.front_door", "unlocked", "Front Door")
    add_state(hass, "light.living_room", "on", "Living Room Light")
    add_state(hass, "light.kitchen", "on", "Kitchen Light")
    add_state(hass, "light.bedroom", "off", "Bedroom Light")
    names = ["Front Door", "Living Room Light", "Kitchen Light", "Bedroom Light"]
    await ask(
        tools,
        "make_custom_page",
        name="House",
        html=HOUSE,
        entities=names,
        screen="Kitchen tablet",
    )
    await kitchen.shows("Unlocked")
    add_state(hass, "lock.front_door", "locked", "Front Door")
    await kitchen.shows("Locked")
    await kitchen.shoot("house")


class ShoppingList(TodoListEntity):
    _attr_name = "Shopping List"
    _attr_supported_features = TodoListEntityFeature.UPDATE_TODO_ITEM
    entity_id = "todo.shopping_list"

    def __init__(self):
        self._attr_todo_items = [
            TodoItem(uid=summary, summary=summary, status=TodoItemStatus.NEEDS_ACTION)
            for summary in ("Milk", "Eggs", "Bread", "Coffee")
        ]

    async def async_update_todo_item(self, item):
        self._attr_todo_items = [item if old.uid == item.uid else old for old in self.todo_items]
        self.__dict__.pop("todo_items", None)
        self.async_write_ha_state()


async def test_shopping_list(hass, tablet, tools):  # noqa: F811
    kitchen = await tablet("Kitchen tablet", 12)
    assert await async_setup_component(hass, "todo", {})
    shopping = ShoppingList()
    await hass.data[TODO].async_add_entities([shopping])
    async_expose_entity(hass, "conversation", shopping.entity_id, True)
    await ask(
        tools,
        "make_dashboard",
        name="Shopping",
        entities=["Shopping List"],
        screen="Kitchen tablet",
    )
    await kitchen.shows("Milk", "Coffee")
    # A tap on the screen ticks the item in Home Assistant.
    await kitchen.tap("Eggs")
    async with asyncio.timeout(10):
        while {item.uid: item.status for item in shopping.todo_items}["Eggs"] != "completed":
            await asyncio.sleep(0.1)
    await kitchen.shoot("shopping-list")


CHECKLIST = """<!doctype html><html><body><ul id="list"></ul><script>
ha.onUpdate(states => {
  const item = states['todo.shopping_list'];
  list.replaceChildren(...(item?.items ?? []).map(({ uid, summary, status }) => {
    const line = document.createElement('li'), done = status === 'completed';
    line.textContent = (done ? '\u2611 ' : '\u2610 ') + summary;
    line.onclick = () => ha.tick('todo.shopping_list', uid, !done);
    return line;
  }));
});
</script></body></html>"""


async def test_a_custom_checklist(hass, tablet, tools):  # noqa: F811
    """The example in docs/automations.md. Takes no screenshot."""
    kitchen = await tablet("Kitchen tablet", 12)
    assert await async_setup_component(hass, "todo", {})
    shopping = ShoppingList()
    await hass.data[TODO].async_add_entities([shopping])
    async_expose_entity(hass, "conversation", shopping.entity_id, True)
    await ask(
        tools,
        "make_custom_page",
        name="Shopping",
        html=CHECKLIST,
        entities=[shopping.entity_id],
        screen="Kitchen tablet",
    )
    for before, after, status in (("☐", "☑", "completed"), ("☑", "☐", "needs_action")):
        await kitchen.shows(f"{before} Eggs")
        await kitchen.tap(f"{before} Eggs")
        await kitchen.shows(f"{after} Eggs")
        async with asyncio.timeout(10):
            while {item.uid: item.status for item in shopping.todo_items}["Eggs"] != status:
                await asyncio.sleep(0.1)


async def test_timer(hass, tablet, tools):  # noqa: F811
    kitchen = await tablet("Kitchen tablet", 18)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    place(hass, entry, kitchen.viewer, "Kitchen")
    add_state(hass, "lock.front_door", "locked", "Front Door")
    add_state(hass, "light.kitchen", "on", "Kitchen Light")
    await ask(
        tools,
        "make_dashboard",
        name="Kitchen",
        entities=["Front Door", "Kitchen Light"],
        screen="Kitchen tablet",
    )
    await kitchen.shows("Locked")
    # A stand-in: the test harness has no timer lists yet.
    satellite(hass, entry, "Kitchen").change(running("Pasta", 9))
    await kitchen.shows("Pasta")
    await kitchen.shoot("timer")


async def test_message(hass, tablet, tools):  # noqa: F811
    kitchen = await tablet("Kitchen tablet", 18)
    await add_family_calendar(hass)
    await ask(tools, "make_dashboard", name="Family calendar", entities=["Family"])
    await kitchen.shows("Library books due")
    await ask(tools, "show_message", message="Dinner is ready", screen="Kitchen tablet")
    await kitchen.shows("Dinner is ready")
    await kitchen.shoot("message")


async def test_bedtime(hass, tablet, tools):  # noqa: F811
    bedroom = await tablet("Bedroom tablet", 21)
    add_state(hass, "lock.front_door", "locked", "Front Door")
    add_state(hass, "cover.garage", "closed", "Garage Door", device_class="garage")
    add_state(hass, "light.living_room", "on", "Living Room Light")
    add_state(hass, "weather.home", "clear-night", "Weather", temperature=46, temperature_unit="°F")
    for name, entities in {
        "Night": ["Front Door", "Garage Door", "Living Room Light"],
        "Morning": ["Weather"],
    }.items():
        await ask(tools, "make_dashboard", name=name, entities=entities, screen="Bedroom tablet")
    await bedroom.shows("Morning")

    # The automation in the guide.
    text = (IMAGES.parent / "use-cases.md").read_text()
    example = text.partition("```yaml\n")[2].partition("```")[0]
    config = yaml.safe_load(
        example.replace("<the bedroom tablet's device>", device(hass, bedroom.viewer).id)
    )
    assert await async_setup_component(hass, "automation", {"automation": config})
    await hass.async_block_till_done()
    [automation] = hass.states.async_entity_ids("automation")
    assert hass.states.get(automation).state == "on"
    await hass.services.async_call(
        "automation", "trigger", {"entity_id": automation}, blocking=True
    )
    await bedroom.shows("Night", "Living Room Light")
    await bedroom.shoot("bedtime")
    await hass.services.async_call(
        "automation", "turn_off", {"entity_id": automation}, blocking=True
    )


async def test_page_from_another_app(hass, tablet, mcp):  # noqa: F811
    kitchen = await tablet("Kitchen tablet", 10)
    status, text = await mcp(
        "tools/call",
        name="set_portal",
        arguments={"viewer": kitchen.viewer, "content": PACKING},
    )
    assert status == 200 and '"isError":true' not in text, text
    await kitchen.shows("Swimsuits", "Sunscreen")
    await kitchen.shoot("packing-list")


async def shoot_storybook(hass, tablet, tools, *, name, hour, elevation, condition, temp, states, expect):
    hall = await tablet("Hall tablet", hour)
    await add_weather(hass, condition, temp)
    await add_family_calendar(hass)
    add_state(hass, "sun.sun", "above_horizon" if elevation > 0 else "below_horizon", "Sun", elevation=elevation)
    add_state(hass, "lock.front_door", states["lock"], "Front Door")
    add_state(hass, "binary_sensor.front_door_opening", states["door"], "Front Door Open", device_class="door")
    add_state(hass, "cover.garage", states["garage"], "Garage Door", device_class="garage")
    add_state(hass, "climate.home", states["climate"], "Thermostat", current_temperature=states["inside"])
    add_state(hass, "light.living_room", states["living"], "Living Room Light")
    add_state(hass, "light.kitchen", states["kitchen"], "Kitchen Light")
    add_state(hass, "light.bedroom", states["bedroom"], "Bedroom Light")
    add_state(hass, "light.porch", states["porch"], "Porch Light")
    add_state(hass, "binary_sensor.kids_sleeping", states["asleep"], "Kids Sleeping")
    add_state(hass, "sensor.commute", "22", "Commute", unit_of_measurement="min")
    add_state(hass, "person.alex", states["alex"], "Alex")
    add_state(hass, "person.robin", states["robin"], "Robin")
    add_state(hass, "person.sam", states["sam"], "Sam")
    entities = [
        "weather.home",
        "calendar.family",
        "sun.sun",
        "lock.front_door",
        "binary_sensor.front_door_opening",
        "cover.garage",
        "climate.home",
        "light.living_room",
        "light.kitchen",
        "light.bedroom",
        "light.porch",
        "binary_sensor.kids_sleeping",
        "sensor.commute",
        "person.alex",
        "person.robin",
        "person.sam",
    ]
    await ask(
        tools,
        "make_custom_page",
        name="Storybook Home",
        html=STORYBOOK,
        entities=entities,
        screen="Hall tablet",
    )
    await hall.shows(*expect)
    await hall.shoot(name)


async def test_storybook_day(hass, tablet, tools):  # noqa: F811
    await shoot_storybook(
        hass,
        tablet,
        tools,
        name="storybook-day",
        hour=14,
        elevation=42,
        condition="partlycloudy",
        temp=64,
        states={
            "lock": "locked",
            "door": "off",
            "garage": "open",
            "climate": "cool",
            "inside": 70,
            "living": "off",
            "kitchen": "off",
            "bedroom": "off",
            "porch": "off",
            "asleep": "off",
            "alex": "home",
            "robin": "not_home",
            "sam": "home",
        },
        expect=("64°", "Open", "Swimming lesson", "🏡 Inside 70°"),
    )


async def test_storybook_dusk(hass, tablet, tools):  # noqa: F811
    await shoot_storybook(
        hass,
        tablet,
        tools,
        name="storybook-dusk",
        hour=18,
        elevation=2,
        condition="rainy",
        temp=52,
        states={
            "lock": "unlocked",
            "door": "off",
            "garage": "closed",
            "climate": "heat",
            "inside": 68,
            "living": "on",
            "kitchen": "on",
            "bedroom": "off",
            "porch": "on",
            "asleep": "off",
            "alex": "home",
            "robin": "home",
            "sam": "home",
        },
        expect=("52°", "☂️ Take an umbrella", "🏡 Inside 68°"),
    )


async def test_storybook_night(hass, tablet, tools):  # noqa: F811
    await shoot_storybook(
        hass,
        tablet,
        tools,
        name="storybook-night",
        hour=21,
        elevation=-18,
        condition="clear-night",
        temp=44,
        states={
            "lock": "locked",
            "door": "off",
            "garage": "closed",
            "climate": "heat",
            "inside": 67,
            "living": "on",
            "kitchen": "off",
            "bedroom": "off",
            "porch": "on",
            "asleep": "on",
            "alex": "home",
            "robin": "home",
            "sam": "home",
        },
        expect=("44°", "🌙 Shh… kids asleep", "🏡 Inside 67°"),
    )
