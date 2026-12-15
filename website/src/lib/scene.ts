// The hero animation: the real logic of IPGuard, acted out in 3D.
// Framework-free: React only mounts it and listens to phase changes.
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";

import { AWAY, HOME, KILL_DELAY, type Phase } from "./story";

export type { Phase };
const T = { watch: 0, change: 5, paused: 6.2, closed: 6.2 + KILL_DELAY, trust: 14.5, end: 19 };

export interface SceneHandle {
  drop(): void;
  setPlaying(p: boolean): void;
  dispose(): void;
}

export interface SceneOptions {
  onPhase(p: Phase): void;
  onCountdown(seconds: number): void;
  startAt?: number;
  playing: boolean;
  reduceMotion: boolean;
}

export function createScene(canvas: HTMLCanvasElement, opts: SceneOptions): SceneHandle {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.outputColorSpace = THREE.SRGBColorSpace;

  const scene = new THREE.Scene();
  scene.fog = new THREE.FogExp2(0x070b14, 0.035);
  const camera = new THREE.PerspectiveCamera(38, 1, 0.1, 200);
  camera.position.set(0, 1.4, 17);

  const controls = new OrbitControls(camera, canvas);
  controls.enableDamping = true;
  controls.enableZoom = false;
  controls.enablePan = false;
  controls.minPolarAngle = Math.PI * 0.32;
  controls.maxPolarAngle = Math.PI * 0.62;
  controls.autoRotateSpeed = 0.35;
  controls.target.set(0, -0.6, 0);

  scene.add(new THREE.AmbientLight(0x8899bb, 0.7));
  const key = new THREE.DirectionalLight(0xffffff, 2.2);
  key.position.set(5, 8, 7);
  scene.add(key);
  const rim = new THREE.PointLight(0x22c55e, 40, 30);
  rim.position.set(0, 1, -3);
  scene.add(rim);

  const C = {
    green: new THREE.Color(0x22c55e),
    red: new THREE.Color(0xef4444),
    ice: new THREE.Color(0x7dd3fc),
    grey: new THREE.Color(0x94a3b8),
  };

  // ---------- stars
  {
    const g = new THREE.BufferGeometry();
    const n = 1400;
    const p = new Float32Array(n * 3);
    for (let i = 0; i < n; i++) {
      const r = 30 + Math.random() * 50, t = Math.random() * Math.PI * 2, f = Math.acos(2 * Math.random() - 1);
      p.set([r * Math.sin(f) * Math.cos(t), r * Math.cos(f) * 0.6, r * Math.sin(f) * Math.sin(t)], i * 3);
    }
    g.setAttribute("position", new THREE.BufferAttribute(p, 3));
    scene.add(new THREE.Points(g, new THREE.PointsMaterial({ color: 0x94a3b8, size: 0.08, transparent: true, opacity: 0.7 })));
  }

  // ---------- the shield (centre)
  const root = new THREE.Group();
  root.position.y = -0.9;
  scene.add(root);
  const shape = new THREE.Shape();
  shape.moveTo(0, 1.6); shape.lineTo(1.35, 1.15); shape.lineTo(1.25, -0.2);
  shape.quadraticCurveTo(1.0, -1.1, 0, -1.75); shape.quadraticCurveTo(-1.0, -1.1, -1.25, -0.2);
  shape.lineTo(-1.35, 1.15); shape.lineTo(0, 1.6);
  const shieldGeo = new THREE.ExtrudeGeometry(shape, { depth: 0.35, bevelEnabled: true, bevelThickness: 0.12, bevelSize: 0.08, bevelSegments: 6 });
  shieldGeo.center();
  const shieldMat = new THREE.MeshStandardMaterial({ color: C.green, emissive: C.green, emissiveIntensity: 0.35, metalness: 0.35, roughness: 0.3 });
  const shield = new THREE.Mesh(shieldGeo, shieldMat);
  root.add(shield);

  const symCanvas = document.createElement("canvas");
  symCanvas.width = symCanvas.height = 256;
  const symTex = new THREE.CanvasTexture(symCanvas);
  symTex.colorSpace = THREE.SRGBColorSpace;
  function drawSymbol(kind: "check" | "pause" | "alert") {
    const x = symCanvas.getContext("2d")!;
    x.clearRect(0, 0, 256, 256);
    x.strokeStyle = x.fillStyle = "#fff"; x.lineCap = x.lineJoin = "round"; x.lineWidth = 30;
    if (kind === "check") { x.beginPath(); x.moveTo(62, 132); x.lineTo(110, 180); x.lineTo(196, 84); x.stroke(); }
    else if (kind === "pause") { x.fillRect(78, 66, 36, 124); x.fillRect(142, 66, 36, 124); }
    else { x.fillRect(113, 50, 30, 105); x.beginPath(); x.arc(128, 196, 18, 0, 7); x.fill(); }
    symTex.needsUpdate = true;
  }
  const sym = new THREE.Mesh(new THREE.PlaneGeometry(1.5, 1.5), new THREE.MeshBasicMaterial({ map: symTex, transparent: true }));
  sym.position.z = 0.33;
  shield.add(sym);
  const symBack = sym.clone();
  symBack.rotation.y = Math.PI; symBack.position.z = -0.33;
  shield.add(symBack);

  const bubbleMat = new THREE.MeshBasicMaterial({ color: C.green, transparent: true, opacity: 0.07, side: THREE.DoubleSide, depthWrite: false });
  const bubble = new THREE.Mesh(new THREE.SphereGeometry(2.55, 48, 32), bubbleMat);
  root.add(bubble);
  const ringMat = new THREE.MeshBasicMaterial({ color: C.green, transparent: true, opacity: 0.5 });
  const ring = new THREE.Mesh(new THREE.TorusGeometry(2.6, 0.02, 8, 160), ringMat);
  ring.rotation.x = Math.PI / 2;
  root.add(ring);

  // ---------- apps orbiting the shield
  function appTexture(label: string, emoji: string, bg: [string, string]) {
    const c = document.createElement("canvas"); c.width = c.height = 256;
    const x = c.getContext("2d")!;
    const grd = x.createLinearGradient(0, 0, 256, 256); grd.addColorStop(0, bg[0]); grd.addColorStop(1, bg[1]);
    x.fillStyle = grd; x.fillRect(0, 0, 256, 256);
    x.font = "110px 'Apple Color Emoji','Segoe UI Emoji','Noto Color Emoji',sans-serif"; x.textAlign = "center"; x.textBaseline = "middle";
    x.fillText(emoji, 128, 108);
    x.font = "bold 34px Inter, -apple-system, Segoe UI, sans-serif"; x.fillStyle = "#fff"; x.fillText(label, 128, 205);
    const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t;
  }
  const APPS: { label: string; emoji: string; bg: [string, string]; watched: boolean }[] = [
    { label: "Chat", emoji: "💬", bg: ["#2563eb", "#1e40af"], watched: true },
    { label: "Browser", emoji: "🧭", bg: ["#0891b2", "#155e75"], watched: false },
    { label: "Torrent", emoji: "⬇️", bg: ["#16a34a", "#166534"], watched: true },
    { label: "Mail", emoji: "✉️", bg: ["#7c3aed", "#5b21b6"], watched: false },
    { label: "Crypto", emoji: "🪙", bg: ["#d97706", "#92400e"], watched: true },
    { label: "Music", emoji: "🎵", bg: ["#db2777", "#9d174d"], watched: false },
  ];
  interface AppData {
    watched: boolean; ang: number; base: THREE.Vector3; mat: THREE.MeshStandardMaterial; spin: number;
    ice: THREE.Mesh<THREE.BufferGeometry, THREE.MeshPhysicalMaterial>; badge?: THREE.Mesh<THREE.BufferGeometry, THREE.MeshBasicMaterial>;
  }
  const appGroup = new THREE.Group();
  root.add(appGroup);
  const apps = APPS.map((a, i) => {
    const mat = new THREE.MeshStandardMaterial({ map: appTexture(a.label, a.emoji, a.bg), roughness: 0.35, metalness: 0.1, emissive: 0x000000 });
    const side = new THREE.MeshStandardMaterial({ color: new THREE.Color(a.bg[1]), roughness: 0.4 });
    const m = new THREE.Mesh(new RoundedBoxGeometry(1.25, 1.25, 0.28, 4, 0.18), [side, side, side, side, mat, side]);
    const ang = (i / APPS.length) * Math.PI * 2;
    const ice = new THREE.Mesh(new RoundedBoxGeometry(1.42, 1.42, 0.46, 4, 0.22),
      new THREE.MeshPhysicalMaterial({ color: C.ice, transparent: true, opacity: 0, roughness: 0.05, transmission: 0.2, thickness: 0.5, depthWrite: false }));
    m.add(ice);
    const u: AppData = { watched: a.watched, ang, base: new THREE.Vector3(Math.cos(ang) * 4.4, Math.sin(i * 1.7) * 0.35, Math.sin(ang) * 4.4), mat, spin: 0, ice };
    if (a.watched) { // small orange badge = "Pause on change"
      const b = new THREE.Mesh(new THREE.CircleGeometry(0.16, 24), new THREE.MeshBasicMaterial({ color: 0xf97316 }));
      b.position.set(0.5, 0.5, 0.16); m.add(b); u.badge = b;
    }
    m.position.copy(u.base);
    appGroup.add(m);
    return { m, u };
  });

  // ---------- the Earth, with your IP address at its real place on the map
  const R = 1.6;
  const DEG = Math.PI / 180;
  const globe = new THREE.Group();          // position on screen
  globe.position.set(-7.4, 0.6, -2.5);
  scene.add(globe);
  const facing = new THREE.Group();         // turns towards the camera as it orbits
  const tilt = new THREE.Group();           // brings Europe down to the middle of the disc
  tilt.rotation.x = 0.62;
  const earth = new THREE.Group();          // the planet and its pins
  globe.add(facing); facing.add(tilt); tilt.add(earth);

  const loader = new THREE.TextureLoader();
  const maxAniso = renderer.capabilities.getMaxAnisotropy();
  const tex = (file: string, color = true) => {
    const t = loader.load(`${import.meta.env.BASE_URL}textures/earth/${file}`);
    if (color) t.colorSpace = THREE.SRGBColorSpace;
    t.anisotropy = maxAniso;
    return t;
  };

  // Day map, oceans that shine, relief, and city lights that only show on the night side.
  const sunDir = { value: new THREE.Vector3() };
  const earthMat = new THREE.MeshPhongMaterial({
    map: tex("earth_atmos_2048.jpg"),
    specularMap: tex("earth_specular_2048.jpg", false),
    specular: new THREE.Color(0x4a5a70),
    shininess: 22,
    normalMap: tex("earth_normal_2048.jpg", false),
    normalScale: new THREE.Vector2(0.85, -0.85),
    emissiveMap: tex("earth_lights_2048.png"),
    emissive: new THREE.Color(0xffc477),
    emissiveIntensity: 1.4,
  });
  earthMat.onBeforeCompile = (sh) => {
    sh.uniforms.uSunDir = sunDir;
    sh.fragmentShader = sh.fragmentShader
      .replace("#include <common>", "#include <common>\nuniform vec3 uSunDir;")
      .replace("#include <emissivemap_fragment>",
        "#include <emissivemap_fragment>\ntotalEmissiveRadiance *= smoothstep(0.12, -0.25, dot(normal, uSunDir));");
  };
  earth.add(new THREE.Mesh(new THREE.SphereGeometry(R, 96, 64), earthMat));

  const clouds = new THREE.Mesh(new THREE.SphereGeometry(R * 1.012, 96, 64),
    new THREE.MeshLambertMaterial({ map: tex("earth_clouds_1024.png"), transparent: true, opacity: 0.85, depthWrite: false }));
  earth.add(clouds);

  // Atmosphere: a soft rim of light that turns red when the connection changes.
  const atmoColor = { value: new THREE.Color(0x4aa8ff) };
  const atmosphere = new THREE.Mesh(new THREE.SphereGeometry(R * 1.1, 64, 48), new THREE.ShaderMaterial({
    uniforms: { uColor: atmoColor },
    vertexShader: "varying vec3 vN; void main() { vN = normalize(normalMatrix * normal); gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }",
    // Brightest at the planet's edge, fading to nothing at the outside of the shell.
    fragmentShader: "uniform vec3 uColor; varying vec3 vN; void main() { float i = pow(smoothstep(0.0, 0.5, -vN.z), 2.2) * 0.75; gl_FragColor = vec4(uColor * i, 1.0); }",
    side: THREE.BackSide, blending: THREE.AdditiveBlending, transparent: true, depthWrite: false,
  }));
  globe.add(atmosphere);

  // Latitude/longitude → a point on the sphere, matching how the map wraps around it.
  function onEarth(lat: number, lon: number, r: number) {
    const phi = (90 - lat) * DEG, th = (lon + 180) * DEG;
    return new THREE.Vector3(-r * Math.sin(phi) * Math.cos(th), r * Math.cos(phi), r * Math.sin(phi) * Math.sin(th));
  }

  // An IP marker: a beam out of the ground, a glowing head and circular pulses on the surface.
  const Z = new THREE.Vector3(0, 0, 1);
  function makeMarker(lat: number, lon: number) {
    const up = onEarth(lat, lon, 1).normalize();
    const g = new THREE.Group();
    g.position.copy(up.clone().multiplyScalar(R * 1.005));
    g.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), up);
    const mat = new THREE.MeshBasicMaterial({ color: C.green, transparent: true });
    const beam = new THREE.Mesh(new THREE.CylinderGeometry(0.008, 0.008, 0.32, 8), mat);
    beam.position.y = 0.16;
    const head = new THREE.Mesh(new THREE.SphereGeometry(0.045, 16, 16), mat);
    head.position.y = 0.33;
    g.add(beam, head);
    const rings = [0, 1].map(() => {
      const r = new THREE.Mesh(new THREE.RingGeometry(0.05, 0.065, 48),
        new THREE.MeshBasicMaterial({ color: C.green, transparent: true, side: THREE.DoubleSide, depthWrite: false }));
      r.quaternion.setFromUnitVectors(Z, new THREE.Vector3(0, 1, 0));
      r.position.y = 0.004;
      g.add(r);
      return r;
    });
    earth.add(g);
    return { g, mat, head, rings, up, level: 0 };
  }
  const homeMark = makeMarker(HOME.lat, HOME.lon);
  const awayMark = makeMarker(AWAY.lat, AWAY.lon);
  // Turn the Earth so the point between the two cities faces the camera.
  const between = onEarth((HOME.lat + AWAY.lat) / 2, (HOME.lon + AWAY.lon) / 2, 1);
  const centreYaw = Math.atan2(between.x, between.z);

  // The jump from the old IP to the new one, drawn as an arc above the surface.
  const arcCurve = new THREE.QuadraticBezierCurve3(
    homeMark.up.clone().multiplyScalar(R * 1.01),
    homeMark.up.clone().add(awayMark.up).normalize().multiplyScalar(R * 1.2),
    awayMark.up.clone().multiplyScalar(R * 1.01),
  );
  const arcGeo = new THREE.TubeGeometry(arcCurve, 48, 0.009, 6, false);
  const arcMat = new THREE.MeshBasicMaterial({ color: C.red, transparent: true, opacity: 0.95 });
  const arc = new THREE.Mesh(arcGeo, arcMat);
  arcGeo.setDrawRange(0, 0);
  earth.add(arc);

  const lblCanvas = document.createElement("canvas"); lblCanvas.width = 512; lblCanvas.height = 128;
  const lblTex = new THREE.CanvasTexture(lblCanvas); lblTex.colorSpace = THREE.SRGBColorSpace;
  const label = new THREE.Sprite(new THREE.SpriteMaterial({ map: lblTex, transparent: true, depthWrite: false }));
  label.scale.set(3.2, 0.8, 1); label.position.set(0, -R - 0.75, 0); globe.add(label);
  function drawLabel(city: string, ip: string, ok: boolean) {
    const x = lblCanvas.getContext("2d")!;
    x.clearRect(0, 0, 512, 128);
    x.fillStyle = ok ? "rgba(34,197,94,.18)" : "rgba(239,68,68,.22)"; x.strokeStyle = ok ? "#22c55e" : "#ef4444"; x.lineWidth = 4;
    x.beginPath(); x.roundRect(6, 10, 500, 108, 26); x.fill(); x.stroke();
    x.fillStyle = "#fff"; x.font = "bold 38px Inter, Segoe UI, sans-serif"; x.textAlign = "center"; x.fillText(city, 256, 58);
    x.fillStyle = "#cbd5e1"; x.font = "30px ui-monospace, Menlo, Consolas, monospace"; x.fillText(ip, 256, 98);
    lblTex.needsUpdate = true;
  }

  // ---------- data packets: globe → shield
  const packets: { m: THREE.Mesh<THREE.BufferGeometry, THREE.MeshBasicMaterial>; t: number; speed: number; off: THREE.Vector3 }[] = [];
  const pGeo = new THREE.SphereGeometry(0.07, 10, 10);
  const start = new THREE.Vector3(), mid = new THREE.Vector3(), end = new THREE.Vector3();
  for (let i = 0; i < 46; i++) {
    const m = new THREE.Mesh(pGeo, new THREE.MeshBasicMaterial({ color: C.green, transparent: true }));
    scene.add(m);
    packets.push({ m, t: Math.random(), speed: 0.18 + Math.random() * 0.14,
      off: new THREE.Vector3((Math.random() - 0.5) * 1.6, (Math.random() - 0.5) * 1.2, (Math.random() - 0.5) * 1.6) });
  }

  // ---------- story timeline
  let t = opts.startAt ?? 0, playing = opts.playing, forced = false, phase: Phase | "" = "", lastCount = -1;
  controls.autoRotate = playing && !opts.reduceMotion;

  function setPhase(p: Phase) {
    if (p === phase) return;
    phase = p;
    // Each phase draws its own state, so starting mid-story (?t=8) looks right too.
    drawSymbol(p === "change" ? "alert" : p === "paused" || p === "closed" ? "pause" : "check");
    const at = p === "watch" ? HOME : AWAY;
    drawLabel(at.city, at.ip, p === "watch" || p === "trust");
    opts.onPhase(p);
  }

  const gw = new THREE.Vector3();
  const atmoBlue = new THREE.Color(0x4aa8ff);
  const ease = (a: number) => (a < 0 ? 0 : a > 1 ? 1 : a * a * (3 - 2 * a));
  const tmp = new THREE.Color();

  function update(dt: number, time: number) {
    if (playing || forced) t += dt;
    if (t > T.end) { t = 0; forced = false; }
    const p: Phase = t < T.change ? "watch" : t < T.paused ? "change" : t < T.closed ? "paused" : t < T.trust ? "closed" : "trust";
    setPhase(p);
    if (p === "paused") {
      const n = Math.max(1, Math.ceil(T.closed - t));
      if (n !== lastCount) { lastCount = n; opts.onCountdown(n); }
    } else lastCount = -1;

    const alert = p === "change" || p === "paused" || p === "closed";
    const target = alert ? C.red : C.green;
    shieldMat.color.lerp(target, 0.08); shieldMat.emissive.lerp(target, 0.08);
    shieldMat.emissiveIntensity = 0.35 + (alert ? 0.25 + Math.sin(time * 8) * 0.15 : Math.sin(time * 2) * 0.08);
    bubbleMat.color.lerp(target, 0.08); ringMat.color.lerp(target, 0.08); rim.color.lerp(target, 0.08);
    bubble.scale.setScalar(1 + Math.sin(time * 1.6) * 0.015 + (p === "change" ? Math.max(0, Math.sin((t - T.change) * 6)) * 0.08 : 0));
    shield.rotation.y = Math.sin(time * 0.6) * 0.35;
    ring.rotation.z += dt * 0.3;

    // Earth: Europe stays towards the camera, sways gently; clouds drift.
    globe.getWorldPosition(gw);
    const camYaw = Math.atan2(camera.position.x - gw.x, camera.position.z - gw.z);
    facing.rotation.y = camYaw;
    earth.rotation.y = -centreYaw + Math.sin(time * 0.18) * 0.35;
    clouds.rotation.y += dt * 0.012;
    sunDir.value.copy(key.position).normalize().transformDirection(camera.matrixWorldInverse);
    atmoColor.value.lerp(alert ? C.red : atmoBlue, 0.06);

    // IP markers: the current address is bright and pulsing, the old one fades.
    const onAway = p !== "watch";
    for (const [mk, active] of [[homeMark, !onAway], [awayMark, onAway]] as const) {
      mk.level += ((active ? 1 : 0.25) - mk.level) * 0.08;
      mk.mat.color.lerp(active && alert ? C.red : active ? C.green : C.grey, 0.1);
      mk.mat.opacity = 0.35 + mk.level * 0.65;
      mk.head.scale.setScalar(0.6 + mk.level * 0.4 + (active ? Math.sin(time * 4) * 0.08 : 0));
      mk.rings.forEach((r, i) => {
        const k = (time * 0.9 + i * 0.5) % 1;
        r.scale.setScalar(1 + k * 5);
        r.material.color.copy(mk.mat.color);
        r.material.opacity = active ? (1 - k) * 0.9 : 0;
      });
    }
    // The arc grows from the old place to the new one when the change is spotted.
    const arcK = p === "watch" ? 0 : ease((t - T.change) / 0.9);
    arcGeo.setDrawRange(0, Math.floor(arcK * arcGeo.index!.count / 3) * 3);
    arcMat.color.lerp(alert ? C.red : C.green, 0.08);
    arcMat.opacity = p === "trust" ? 0.5 : 0.95;
    label.quaternion.copy(camera.quaternion);

    appGroup.rotation.y += dt * (alert ? 0.05 : 0.22);
    for (const { m, u } of apps) {
      let freeze = 0, scale = 1;
      if (u.watched) {
        if (p === "paused") freeze = ease((t - T.paused) / 0.4);
        if (p === "closed") { freeze = 1; scale = 1 - ease((t - T.closed) / 0.7); }
        if (p === "trust") { freeze = 0; scale = ease((t - T.trust) / 0.8); }
      }
      u.spin = freeze > 0.5 ? u.spin : u.spin + dt * 1.2;
      m.rotation.y = Math.sin(u.spin + u.ang) * 0.45 - appGroup.rotation.y - u.ang + Math.PI / 2;
      m.position.y = u.base.y + (freeze > 0.5 ? 0 : Math.sin(time * 1.4 + u.ang * 3) * 0.18);
      m.scale.setScalar(Math.max(0.0001, scale));
      u.ice.material.opacity = freeze * 0.55;
      tmp.setRGB(freeze * 0.25, freeze * 0.45, freeze * 0.6);
      u.mat.emissive.copy(tmp);
      u.badge?.material.color.set(freeze > 0.5 ? 0x7dd3fc : 0xf97316);
    }

    (onAway ? awayMark : homeMark).head.getWorldPosition(start);
    root.getWorldPosition(end);
    for (const pk of packets) {
      pk.t += dt * pk.speed * (alert ? 1.5 : 1);
      if (pk.t > 1) pk.t = 0;
      const blocked = alert && pk.t > 0.78;
      const k = blocked ? 0.78 - (pk.t - 0.78) * 1.5 : pk.t;
      mid.copy(start).lerp(end, 0.5); mid.y += 0.9; mid.z += 2.2;
      const a = 1 - k;
      pk.m.position.set(
        a * a * start.x + 2 * a * k * mid.x + k * k * end.x,
        a * a * start.y + 2 * a * k * mid.y + k * k * end.y,
        a * a * start.z + 2 * a * k * mid.z + k * k * end.z,
      ).addScaledVector(pk.off, Math.sin(k * Math.PI));
      pk.m.material.color.copy(alert ? C.red : C.green);
      pk.m.material.opacity = blocked ? Math.max(0, 1 - (pk.t - 0.78) * 4.5) : Math.min(1, pk.t * 6) * (k > 0.93 ? (1 - k) * 14 : 1);
    }
  }

  function resize() {
    const w = canvas.clientWidth, h = canvas.clientHeight;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.position.z = w < 700 ? 24 : w < 1000 ? 19.5 : 17;
    globe.position.x = w < 700 ? -3.4 : w < 1000 ? -6.2 : -7.4;
    globe.position.y = w < 700 ? -4.9 : 0.6;
    camera.updateProjectionMatrix();
  }
  const ro = new ResizeObserver(resize);
  ro.observe(canvas);
  resize();

  // Settle colours and positions when starting mid-story (?t=7).
  if (t > 0) for (let i = 0; i < 90; i++) update(0, 0);

  let visible = true;
  const io = new IntersectionObserver((e) => { visible = e[0].isIntersecting; });
  io.observe(canvas);
  const clock = new THREE.Clock();
  renderer.setAnimationLoop(() => {
    const dt = Math.min(clock.getDelta(), 0.05);
    if (!visible) return;
    update(dt, clock.elapsedTime);
    controls.update();
    renderer.render(scene, camera);
  });

  return {
    drop() { t = T.change - 0.01; forced = true; },
    setPlaying(p) { playing = p; controls.autoRotate = p && !opts.reduceMotion; },
    dispose() {
      renderer.setAnimationLoop(null);
      ro.disconnect(); io.disconnect(); controls.dispose();
      scene.traverse((o) => {
        const mesh = o as THREE.Mesh;
        mesh.geometry?.dispose();
        const mats = Array.isArray(mesh.material) ? mesh.material : mesh.material ? [mesh.material] : [];
        for (const m of mats) { (m as THREE.MeshBasicMaterial).map?.dispose(); m.dispose(); }
      });
      renderer.dispose();
    },
  };
}
