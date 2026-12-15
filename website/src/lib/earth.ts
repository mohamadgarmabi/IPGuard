// A photoreal Earth for the hero scene.
//
// One shader does what a real planet photo shows:
//  - daylight on the land and oceans, with relief from a height map
//  - sun glint on water only, cloud cover with shadows on the ground
//  - city lights that appear only on the night side, dimmed under clouds
//  - a warm twilight band along the terminator and blue haze towards the limb
// A second, larger shell draws the glowing atmosphere around the disc.
//
// Textures: Solar System Scope (CC BY 4.0), via the three.js examples.
// 4K maps load first; capable desktop GPUs then swap in 8K day and night maps.
import * as THREE from "three";

const dir = `${import.meta.env.BASE_URL}textures/earth/`;

const vertex = /* glsl */ `
  varying vec2 vUv;
  varying vec3 vN;      // world normal of the sphere
  varying vec3 vEast;   // world direction of increasing longitude
  varying vec3 vNorth;  // world direction of increasing latitude
  varying vec3 vPos;    // world position
  void main() {
    vUv = uv;
    vec3 n = normalize(position);
    vec3 east = normalize(vec3(n.z, 0.0, -n.x) + vec3(1e-5, 0.0, 0.0));
    mat3 m = mat3(modelMatrix);
    vN = normalize(m * n);
    vEast = normalize(m * east);
    vNorth = normalize(cross(vN, vEast));
    vec4 wp = modelMatrix * vec4(position, 1.0);
    vPos = wp.xyz;
    gl_Position = projectionMatrix * viewMatrix * wp;
  }
`;

const fragment = /* glsl */ `
  uniform sampler2D uDay;
  uniform sampler2D uNight;
  uniform sampler2D uBRC;        // r = height, g = roughness (oceans are smooth), b = clouds
  uniform vec2 uTexel;
  uniform vec3 uSun;             // world direction towards the sun
  uniform vec3 uAtmoDay;
  uniform vec3 uAtmoTwilight;
  uniform float uCloudShift;     // clouds drift slowly over the ground

  varying vec2 vUv;
  varying vec3 vN;
  varying vec3 vEast;
  varying vec3 vNorth;
  varying vec3 vPos;

  float clouds(vec2 uv) { return smoothstep(0.18, 0.95, texture2D(uBRC, uv).b); }

  void main() {
    vec3 n = normalize(vN);
    vec3 V = normalize(cameraPosition - vPos);
    vec3 L = normalize(uSun);

    vec4 brc = texture2D(uBRC, vUv);
    float rough = brc.g;
    float water = 1.0 - smoothstep(0.25, 0.55, rough);

    // Relief: surface normal from the height map (land only).
    float h  = brc.r;
    float hx = texture2D(uBRC, vUv + vec2(uTexel.x, 0.0)).r;
    float hy = texture2D(uBRC, vUv + vec2(0.0, uTexel.y)).r;
    float bump = 7.0 * (1.0 - water);
    vec3 N = normalize(n + (vEast * (h - hx) + vNorth * (h - hy)) * bump);

    float sunGeo = dot(n, L);                       // where the terminator is
    float diffuse = max(dot(N, L), 0.0);
    float day = smoothstep(-0.12, 0.22, sunGeo);    // soft terminator

    // Clouds and the shadows they cast, offset away from the sun.
    vec2 cuv = vUv + vec2(uCloudShift, 0.0);
    float c = clouds(cuv);
    vec2 toSun = vec2(dot(L, vEast), dot(L, vNorth));
    float cShadow = clouds(cuv - toSun * 0.0035);

    vec3 dayCol = texture2D(uDay, vUv).rgb;
    vec3 ground = dayCol * (diffuse * 1.25 + 0.02) * (1.0 - cShadow * 0.55 * (1.0 - c));

    // Sun glint on water.
    vec3 H = normalize(L + V);
    float fres = 0.04 + 0.96 * pow(1.0 - max(dot(n, V), 0.0), 5.0);
    float glint = pow(max(dot(n, H), 0.0), 140.0) * 2.2 + pow(max(dot(n, H), 0.0), 18.0) * 0.18;
    ground += vec3(1.0, 0.93, 0.82) * glint * water * fres * 6.0 * step(0.0, sunGeo);

    // Clouds lit by the sun, with a little blue from the sky on their dark sides.
    vec3 cloudCol = vec3(1.0) * (max(sunGeo, 0.0) * 1.15 + 0.015) + uAtmoDay * 0.05;
    vec3 col = mix(ground, cloudCol, c * 0.92);

    // City lights on the night side, hidden under thick cloud.
    vec3 night = texture2D(uNight, vUv).rgb;
    float dark = smoothstep(0.08, -0.22, sunGeo);
    col += night * vec3(1.0, 0.78, 0.5) * 2.4 * dark * (1.0 - c * 0.85);

    // Twilight band and atmospheric haze, strongest towards the limb.
    float rim = pow(1.0 - max(dot(n, V), 0.0), 3.5);
    float twilight = smoothstep(-0.18, 0.0, sunGeo) * smoothstep(0.16, 0.0, sunGeo);
    vec3 sky = mix(uAtmoTwilight, uAtmoDay, smoothstep(-0.15, 0.12, sunGeo));
    float lit = smoothstep(-0.2, 0.25, sunGeo);
    col = mix(col, sky * (0.3 + day), clamp(rim * 0.7 * lit, 0.0, 1.0));
    col += uAtmoTwilight * twilight * 0.05 * (0.3 + rim);
    col += sky * rim * 0.15 * lit;

    gl_FragColor = vec4(col, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
  }
`;

const haloVertex = /* glsl */ `
  varying vec3 vN;
  varying vec3 vRad;
  void main() {
    vN = normalize(normalMatrix * normal);
    vRad = normalize(mat3(modelMatrix) * normalize(position));
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`;

const haloFragment = /* glsl */ `
  uniform vec3 uSun;
  uniform vec3 uAtmoDay;
  uniform vec3 uAtmoTwilight;
  varying vec3 vN;
  varying vec3 vRad;
  void main() {
    // Bright at the planet's edge, fading to nothing at the outside of the shell.
    float edge = pow(smoothstep(0.0, 0.55, -vN.z), 3.0);
    float sun = dot(normalize(vRad), normalize(uSun));
    float lit = smoothstep(-0.35, 0.35, sun);
    vec3 col = mix(uAtmoTwilight, uAtmoDay, smoothstep(-0.1, 0.5, sun));
    gl_FragColor = vec4(col * edge * (0.08 + lit * 1.1), 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
  }
`;

export interface Earth {
  planet: THREE.Mesh;
  halo: THREE.Mesh;
  /** sun: world direction towards the sun; alert: 0 = calm blue sky, 1 = red. */
  update(sun: THREE.Vector3, alert: number, dt: number): void;
}

export function createEarth(renderer: THREE.WebGLRenderer, radius: number): Earth {
  const loader = new THREE.TextureLoader();
  const aniso = renderer.capabilities.getMaxAnisotropy();
  const load = (file: string, color: boolean, onLoad?: (t: THREE.Texture<HTMLImageElement>) => void) => {
    const t = loader.load(dir + file, onLoad);
    if (color) t.colorSpace = THREE.SRGBColorSpace;
    t.anisotropy = aniso;
    return t;
  };

  const blue = new THREE.Color(0x3d8bff);
  const twilight = new THREE.Color(0xff7a3d);
  const red = new THREE.Color(0xff2a2a);

  const u = {
    uDay: { value: load("day_4k.jpg", true) },
    uNight: { value: load("night_4k.jpg", true) },
    uBRC: { value: load("bump_rough_clouds_4k.jpg", false) },
    uTexel: { value: new THREE.Vector2(1 / 4096, 1 / 2048) },
    uSun: { value: new THREE.Vector3(1, 0, 0) },
    uAtmoDay: { value: blue.clone() },
    uAtmoTwilight: { value: twilight.clone() },
    uCloudShift: { value: 0 },
  };

  // Sharper maps for big screens: only where the GPU takes 8K textures and the visitor isn't saving data.
  const saveData = (navigator as Navigator & { connection?: { saveData?: boolean } }).connection?.saveData;
  if (renderer.capabilities.maxTextureSize >= 8192 && window.innerWidth >= 1024 && !saveData) {
    const upgrade = (key: "uDay" | "uNight", file: string) =>
      load(file, true, (t) => {
        const old = u[key].value;
        u[key].value = t;
        old.dispose();
      });
    setTimeout(() => {
      upgrade("uDay", "day_8k.jpg");
      upgrade("uNight", "night_8k.jpg");
    }, 1200);
  }

  const planet = new THREE.Mesh(
    new THREE.SphereGeometry(radius, 256, 128),
    new THREE.ShaderMaterial({ uniforms: u, vertexShader: vertex, fragmentShader: fragment }),
  );

  // The surface keeps its natural sky; only the glow around the planet turns red on an alert.
  const hu = { uSun: u.uSun, uAtmoDay: { value: blue.clone() }, uAtmoTwilight: { value: twilight.clone() } };
  const halo = new THREE.Mesh(
    new THREE.SphereGeometry(radius * 1.085, 128, 64),
    new THREE.ShaderMaterial({
      uniforms: hu, vertexShader: haloVertex, fragmentShader: haloFragment,
      side: THREE.BackSide, transparent: true, depthWrite: false,
      // Add light, but leave the canvas alpha alone so the page background shows through.
      blending: THREE.CustomBlending, blendEquation: THREE.AddEquation,
      blendSrc: THREE.OneFactor, blendDst: THREE.OneFactor, blendSrcAlpha: THREE.ZeroFactor, blendDstAlpha: THREE.OneFactor,
    }),
  );

  const tmpDay = new THREE.Color(), tmpTw = new THREE.Color();
  return {
    planet,
    halo,
    update(sun, alert, dt) {
      u.uSun.value.copy(sun);
      tmpDay.copy(blue).lerp(red, alert);
      tmpTw.copy(twilight).lerp(red, alert);
      hu.uAtmoDay.value.lerp(tmpDay, 0.08);
      hu.uAtmoTwilight.value.lerp(tmpTw, 0.08);
      u.uCloudShift.value = (u.uCloudShift.value + dt * 0.0012) % 1;
    },
  };
}
