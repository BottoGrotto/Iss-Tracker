import * as THREE from "/vendor/three.module.js";
import { OrbitControls } from "/vendor/controls/OrbitControls.js";

window.__issVisualizerBooted = true;

const EARTH_RADIUS_UNITS = 2;
const EARTH_RADIUS_KM = 6371;
const ISS_MAX_SIZE_KM = 0.109;
const MIN_MARKER_RADIUS_UNITS = 0.035;
const TRACK_WINDOW_MINUTES = 180;
const TRACK_STEP_MINUTES = 5;
const EARTH_TEXTURE_YAW = 0;

const sceneRoot = document.getElementById("scene");
const statusNode = document.getElementById("status");
const timeSlider = document.getElementById("time-slider");
const timeLabel = document.getElementById("time-label");

const infoNodes = {
  latitude: document.getElementById("latitude"),
  longitude: document.getElementById("longitude"),
  altitude: document.getElementById("altitude"),
  timestamp: document.getElementById("timestamp"),
};

const state = {
  renderMode: "webgl",
  currentSample: null,
  trackSamples: [],
  earthImage: null,
  trackImageReady: false,
};

let renderer;
let scene;
let camera;
let controls;
let stars;
let globeGroup;
let sunLight;
let issMarker;
let markerGlow;
let orbitLine;
let drawFallbackFrame = null;

function orbitRadiusFromAltitude(altitudeKm) {
  return EARTH_RADIUS_UNITS * (1 + altitudeKm / EARTH_RADIUS_KM);
}

function markerRadiusFromScale() {
  const physicalRadius = EARTH_RADIUS_UNITS * (ISS_MAX_SIZE_KM / EARTH_RADIUS_KM);
  return Math.max(physicalRadius, MIN_MARKER_RADIUS_UNITS);
}

function latLonToVector3(latitude, longitude, radius) {
  const phi = THREE.MathUtils.degToRad(90 - latitude);
  const theta = THREE.MathUtils.degToRad(longitude + 180);
  return new THREE.Vector3(
    -radius * Math.sin(phi) * Math.cos(theta),
    radius * Math.cos(phi),
    radius * Math.sin(phi) * Math.sin(theta)
  );
}

function julianDate(date) {
  return date.getTime() / 86400000 + 2440587.5;
}

function normalizeDegrees(degrees) {
  let value = degrees % 360;
  if (value < 0) {
    value += 360;
  }
  return value;
}

function sunSubpoint(date) {
  const jd = julianDate(date);
  const n = jd - 2451545.0;
  const meanLongitude = normalizeDegrees(280.46 + 0.9856474 * n);
  const meanAnomaly = normalizeDegrees(357.528 + 0.9856003 * n);
  const meanAnomalyRad = THREE.MathUtils.degToRad(meanAnomaly);
  const eclipticLongitude =
    meanLongitude +
    1.915 * Math.sin(meanAnomalyRad) +
    0.02 * Math.sin(2 * meanAnomalyRad);
  const eclipticLongitudeRad = THREE.MathUtils.degToRad(eclipticLongitude);
  const obliquityRad = THREE.MathUtils.degToRad(23.439 - 0.0000004 * n);

  const declination = THREE.MathUtils.radToDeg(
    Math.asin(Math.sin(obliquityRad) * Math.sin(eclipticLongitudeRad))
  );

  const rightAscension = THREE.MathUtils.radToDeg(
    Math.atan2(
      Math.cos(obliquityRad) * Math.sin(eclipticLongitudeRad),
      Math.cos(eclipticLongitudeRad)
    )
  );
  const raNormalized = normalizeDegrees(rightAscension);
  const gmst = normalizeDegrees(280.46061837 + 360.98564736629 * (jd - 2451545.0));
  let subsolarLongitude = raNormalized - gmst;
  if (subsolarLongitude > 180) {
    subsolarLongitude -= 360;
  } else if (subsolarLongitude < -180) {
    subsolarLongitude += 360;
  }

  return { latitude: declination, longitude: subsolarLongitude };
}

function updateSunLighting(sample) {
  const subsolar = sunSubpoint(new Date(sample.timestampUtc));
  const sunDirection = latLonToVector3(subsolar.latitude, subsolar.longitude, 1).normalize();
  if (state.renderMode === "webgl" && sunLight) {
    sunLight.position.copy(sunDirection.multiplyScalar(7));
  }
  return subsolar;
}

function findSampleByOffset(offsetMinutes) {
  return state.trackSamples.find((sample) => sample.offsetMinutes === offsetMinutes) || null;
}

function selectedSample() {
  const offsetMinutes = Number(timeSlider.value);
  if (offsetMinutes === 0 && state.currentSample) {
    return { ...state.currentSample, offsetMinutes: 0 };
  }
  return findSampleByOffset(offsetMinutes);
}

function updateTimeLabel() {
  const minutes = Number(timeSlider.value);
  if (minutes === 0) {
    timeLabel.textContent = "Now";
    return;
  }
  const direction = minutes > 0 ? "ahead" : "ago";
  timeLabel.textContent = `${Math.abs(minutes)} min ${direction}`;
}

function updateReadout(sample) {
  infoNodes.latitude.textContent = `${sample.latitude.toFixed(2)}°`;
  infoNodes.longitude.textContent = `${sample.longitude.toFixed(2)}°`;
  infoNodes.altitude.textContent = `${sample.altitudeKm.toFixed(1)} km`;
  infoNodes.timestamp.textContent = new Date(sample.timestampUtc).toLocaleString();
}

function buildOrbitGeometry(samples) {
  const points = samples.map((sample) =>
    latLonToVector3(sample.latitude, sample.longitude, orbitRadiusFromAltitude(sample.altitudeKm))
  );
  return new THREE.BufferGeometry().setFromPoints(points);
}

function createStars() {
  const starGeometry = new THREE.BufferGeometry();
  const starCount = 1500;
  const starPositions = new Float32Array(starCount * 3);
  for (let i = 0; i < starCount * 3; i += 3) {
    const radius = 20 + Math.random() * 30;
    const theta = Math.random() * Math.PI * 2;
    const phi = Math.acos(2 * Math.random() - 1);
    starPositions[i] = radius * Math.sin(phi) * Math.cos(theta);
    starPositions[i + 1] = radius * Math.cos(phi);
    starPositions[i + 2] = radius * Math.sin(phi) * Math.sin(theta);
  }
  starGeometry.setAttribute("position", new THREE.BufferAttribute(starPositions, 3));
  return new THREE.Points(
    starGeometry,
    new THREE.PointsMaterial({ color: 0xffffff, size: 0.055, sizeAttenuation: true })
  );
}

function setupWebGLScene() {
  renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setSize(sceneRoot.clientWidth, sceneRoot.clientHeight);
  sceneRoot.appendChild(renderer.domElement);

  scene = new THREE.Scene();
  scene.fog = new THREE.Fog(0x02050c, 7, 17);

  camera = new THREE.PerspectiveCamera(
    45,
    sceneRoot.clientWidth / sceneRoot.clientHeight,
    0.1,
    100
  );
  camera.position.set(0, 1.8, 6.8);

  controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  controls.minDistance = 3.6;
  controls.maxDistance = 12;

  scene.add(new THREE.AmbientLight(0x7aa6ff, 0.8));

  sunLight = new THREE.DirectionalLight(0xffffff, 1.45);
  sunLight.position.set(5, 2, 5);
  scene.add(sunLight);

  const rimLight = new THREE.PointLight(0x4dd8ff, 14, 24, 2);
  rimLight.position.set(-4, -2, -3);
  scene.add(rimLight);

  stars = createStars();
  scene.add(stars);

  globeGroup = new THREE.Group();
  scene.add(globeGroup);

  const textureLoader = new THREE.TextureLoader();
  const earthTexture = textureLoader.load("/assets/earth-blue-marble-2048.jpg");
  earthTexture.colorSpace = THREE.SRGBColorSpace;

  globeGroup.add(
    new THREE.Mesh(
      new THREE.SphereGeometry(EARTH_RADIUS_UNITS, 64, 64),
      new THREE.MeshStandardMaterial({
        map: earthTexture,
        roughness: 1,
        metalness: 0.02,
        emissive: 0x071a3b,
        emissiveIntensity: 0.12,
      })
    )
  );

  globeGroup.add(
    new THREE.Mesh(
      new THREE.SphereGeometry(EARTH_RADIUS_UNITS * 1.015, 64, 64),
      new THREE.MeshBasicMaterial({
        color: 0xeef7ff,
        transparent: true,
        opacity: 0.08,
      })
    )
  );

  globeGroup.add(
    new THREE.Mesh(
      new THREE.SphereGeometry(EARTH_RADIUS_UNITS * 1.04, 64, 64),
      new THREE.MeshBasicMaterial({
        color: 0x5ec8ff,
        transparent: true,
        opacity: 0.16,
        side: THREE.BackSide,
      })
    )
  );

  const markerRadius = markerRadiusFromScale();
  issMarker = new THREE.Mesh(
    new THREE.SphereGeometry(markerRadius, 24, 24),
    new THREE.MeshStandardMaterial({
      color: 0xffd166,
      emissive: 0xff9f1c,
      emissiveIntensity: 0.9,
    })
  );
  scene.add(issMarker);

  markerGlow = new THREE.Mesh(
    new THREE.SphereGeometry(markerRadius * 2.4, 20, 20),
    new THREE.MeshBasicMaterial({
      color: 0xffd166,
      transparent: true,
      opacity: 0.2,
    })
  );
  scene.add(markerGlow);
}

function setupCanvasFallback() {
  state.renderMode = "canvas";
  sceneRoot.innerHTML = "";
  const canvas = document.createElement("canvas");
  const context = canvas.getContext("2d");
  sceneRoot.appendChild(canvas);

  const earthImage = new Image();
  earthImage.src = "/assets/earth-blue-marble-2048.jpg";
  earthImage.onload = () => {
    state.earthImage = earthImage;
    state.trackImageReady = true;
    renderSelection();
  };

  function resizeCanvas() {
    const width = sceneRoot.clientWidth;
    const height = sceneRoot.clientHeight;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.max(1, Math.floor(width * dpr));
    canvas.height = Math.max(1, Math.floor(height * dpr));
    canvas.style.width = `${width}px`;
    canvas.style.height = `${height}px`;
    context.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  drawFallbackFrame = (sample) => {
    resizeCanvas();
    const width = sceneRoot.clientWidth;
    const height = sceneRoot.clientHeight;
    const cx = width / 2;
    const cy = height / 2;
    const globeRadius = Math.min(width, height) * 0.32;
    const subsolar = updateSunLighting(sample);

    context.clearRect(0, 0, width, height);

    const sky = context.createRadialGradient(cx, cy, globeRadius * 0.2, cx, cy, width * 0.75);
    sky.addColorStop(0, "rgba(16, 37, 77, 0.5)");
    sky.addColorStop(1, "rgba(2, 5, 12, 0)");
    context.fillStyle = sky;
    context.fillRect(0, 0, width, height);

    context.save();
    context.beginPath();
    context.arc(cx, cy, globeRadius, 0, Math.PI * 2);
    context.clip();
    if (state.earthImage) {
      context.drawImage(
        state.earthImage,
        cx - globeRadius,
        cy - globeRadius,
        globeRadius * 2,
        globeRadius * 2
      );
    } else {
      context.fillStyle = "#164d99";
      context.fillRect(cx - globeRadius, cy - globeRadius, globeRadius * 2, globeRadius * 2);
    }
    context.restore();

    context.strokeStyle = "rgba(160, 210, 255, 0.22)";
    context.lineWidth = 1;
    context.beginPath();
    context.arc(cx, cy, globeRadius, 0, Math.PI * 2);
    context.stroke();

    const sunX = cx + (subsolar.longitude / 180) * globeRadius;
    const sunY = cy - (subsolar.latitude / 90) * globeRadius;
    const terminator = context.createRadialGradient(
      sunX,
      sunY,
      globeRadius * 0.15,
      cx,
      cy,
      globeRadius * 1.2
    );
    terminator.addColorStop(0, "rgba(0, 0, 0, 0)");
    terminator.addColorStop(0.55, "rgba(0, 0, 0, 0.08)");
    terminator.addColorStop(1, "rgba(1, 5, 12, 0.62)");

    context.save();
    context.beginPath();
    context.arc(cx, cy, globeRadius, 0, Math.PI * 2);
    context.clip();
    context.fillStyle = terminator;
    context.fillRect(cx - globeRadius, cy - globeRadius, globeRadius * 2, globeRadius * 2);
    context.restore();

    if (state.trackSamples.length > 1) {
      context.beginPath();
      state.trackSamples.forEach((trackSample, index) => {
        const orbitRadius = globeRadius * (1 + trackSample.altitudeKm / EARTH_RADIUS_KM);
        const x = cx + (trackSample.longitude / 180) * orbitRadius * 0.92;
        const y = cy - (trackSample.latitude / 90) * orbitRadius * 0.92;
        if (index === 0) {
          context.moveTo(x, y);
        } else {
          context.lineTo(x, y);
        }
      });
      context.strokeStyle = "rgba(77, 216, 255, 0.55)";
      context.lineWidth = 2;
      context.stroke();
    }

    const orbitRadius = globeRadius * (1 + sample.altitudeKm / EARTH_RADIUS_KM);
    const markerX = cx + (sample.longitude / 180) * orbitRadius * 0.92;
    const markerY = cy - (sample.latitude / 90) * orbitRadius * 0.92;

    context.beginPath();
    context.moveTo(cx, cy);
    context.lineTo(markerX, markerY);
    context.strokeStyle = "rgba(255, 209, 102, 0.35)";
    context.lineWidth = 1.5;
    context.stroke();

    context.beginPath();
    context.arc(markerX, markerY, 16, 0, Math.PI * 2);
    context.fillStyle = "rgba(255, 209, 102, 0.18)";
    context.fill();

    context.beginPath();
    context.arc(markerX, markerY, 6, 0, Math.PI * 2);
    context.fillStyle = "#ffd166";
    context.fill();

    context.fillStyle = "#eef4ff";
    context.font = '600 14px "Avenir Next", "Segoe UI", sans-serif';
    context.fillText("ISS", markerX + 12, markerY - 10);
  };
}

function renderOrbitTrack() {
  if (state.renderMode !== "webgl" || state.trackSamples.length < 2) {
    return;
  }
  if (orbitLine) {
    scene.remove(orbitLine);
    orbitLine.geometry.dispose();
  }
  orbitLine = new THREE.Line(
    buildOrbitGeometry(state.trackSamples),
    new THREE.LineBasicMaterial({
      color: 0x4dd8ff,
      transparent: true,
      opacity: 0.56,
    })
  );
  scene.add(orbitLine);
}

function renderSelection() {
  const sample = selectedSample();
  if (!sample) {
    return;
  }

  updateReadout(sample);
  if (state.renderMode === "webgl") {
    globeGroup.rotation.y = EARTH_TEXTURE_YAW;
    updateSunLighting(sample);
    const position = latLonToVector3(
      sample.latitude,
      sample.longitude,
      orbitRadiusFromAltitude(sample.altitudeKm)
    );
    issMarker.position.copy(position);
    markerGlow.position.copy(position);
  } else if (drawFallbackFrame) {
    drawFallbackFrame(sample);
  }
}

async function fetchTrack() {
  const response = await fetch(`/api/orbit-track?windowMinutes=${TRACK_WINDOW_MINUTES}&stepMinutes=${TRACK_STEP_MINUTES}`);
  const payload = await response.json();
  if (!response.ok) {
    throw new Error(payload.error || "Unable to fetch ISS orbit track");
  }
  state.trackSamples = payload.samples;
  timeSlider.min = String(-payload.windowMinutes);
  timeSlider.max = String(payload.windowMinutes);
  timeSlider.step = String(payload.stepMinutes);
  renderOrbitTrack();
}

async function refreshCurrentPosition() {
  const response = await fetch("/api/iss-position");
  const payload = await response.json();
  if (!response.ok) {
    throw new Error(payload.error || "Unable to fetch ISS position");
  }
  state.currentSample = payload;
  if (Number(timeSlider.value) === 0) {
    renderSelection();
  }
}

async function bootstrap() {
  try {
    await fetchTrack();
    await refreshCurrentPosition();
    updateTimeLabel();
    renderSelection();
    statusNode.textContent =
      state.renderMode === "webgl"
        ? "Live orbit loaded. Drag the slider to scrub through time."
        : "WebGL unavailable. Showing 2D Earth view with orbit scrubber.";
  } catch (error) {
    statusNode.textContent = error.message;
  }
}

function animate() {
  if (state.renderMode !== "webgl") {
    return;
  }
  requestAnimationFrame(animate);
  stars.rotation.y += 0.00015;
  markerGlow.scale.setScalar(1 + Math.sin(performance.now() * 0.005) * 0.08);
  controls.update();
  renderer.render(scene, camera);
}

window.addEventListener("resize", () => {
  if (state.renderMode === "webgl") {
    const { clientWidth, clientHeight } = sceneRoot;
    camera.aspect = clientWidth / clientHeight;
    camera.updateProjectionMatrix();
    renderer.setSize(clientWidth, clientHeight);
  } else {
    renderSelection();
  }
});

timeSlider.addEventListener("input", () => {
  updateTimeLabel();
  renderSelection();
});

try {
  setupWebGLScene();
  animate();
} catch (error) {
  console.warn("WebGL initialization failed, switching to 2D fallback.", error);
  setupCanvasFallback();
}

bootstrap();
setInterval(() => {
  refreshCurrentPosition().catch((error) => {
    statusNode.textContent = error.message;
  });
}, 5000);
