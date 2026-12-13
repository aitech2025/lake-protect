/* eslint-disable @typescript-eslint/no-explicit-any */
import maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Pause, Play, RotateCcw, RotateCw } from "lucide-react";
import { api, fmtDate } from "../api";
import { Segmented } from "../components/Segmented";

/**
 * The change in 3D (D-092): the ground from the Copernicus DEM (GLO-30, 2011–2015), the reference image (the baseline
 * dates in force, D-090/D-091) and the newest image draped on it, the incident's outlines, and each changed 10 m pixel raised and coloured by the month the
 * record shows it changed. The time slider replays the change month by month. Height of the ground is exaggerated as
 * the viewer chooses; the raised pixels' height is not measured. Everything comes from the incident's own scene file,
 * so it works offline.
 */

type Dem = { bbox: [number, number, number, number]; width: number; height: number; h: Float32Array; min: number };

// The DEMs of the scenes on screen, for the terrain protocol below.
const DEMS = new Map<string, Dem>();
let protocolAdded = false;

function decodeDem(d: any): Dem | null {
  if (!d?.dm_b64) return null;
  const bytes = Uint8Array.from(atob(d.dm_b64), (c) => c.charCodeAt(0));
  const view = new DataView(bytes.buffer);
  const h = new Float32Array(d.width * d.height);
  let min = Infinity;
  for (let i = 0; i < h.length; i++) {
    const v = view.getInt16(i * 2, true);
    h[i] = v === -32768 ? NaN : v / 10;
    if (Number.isFinite(h[i]) && h[i] < min) min = h[i];
  }
  for (let i = 0; i < h.length; i++) if (!Number.isFinite(h[i])) h[i] = min;
  return { bbox: d.bbox, width: d.width, height: d.height, h, min: Number.isFinite(min) ? min : 0 };
}

/** Height at a point: bilinear between DEM cell centres, held at the edge outside the DEM (so no cliff at its edge). */
function sample(dem: Dem, lon: number, lat: number): number {
  const [w, s, e, n] = dem.bbox;
  const fx = Math.min(dem.width - 1, Math.max(0, ((lon - w) / (e - w)) * dem.width - 0.5));
  const fy = Math.min(dem.height - 1, Math.max(0, ((n - lat) / (n - s)) * dem.height - 0.5));
  const x0 = Math.floor(fx), y0 = Math.floor(fy);
  const x1 = Math.min(dem.width - 1, x0 + 1), y1 = Math.min(dem.height - 1, y0 + 1);
  const ax = fx - x0, ay = fy - y0;
  const at = (x: number, y: number) => dem.h[y * dem.width + x];
  return (at(x0, y0) * (1 - ax) + at(x1, y0) * ax) * (1 - ay) + (at(x0, y1) * (1 - ax) + at(x1, y1) * ax) * ay;
}

/** A terrain-RGB tile (Mapbox encoding) made in the browser from the incident's DEM. */
async function demTile(key: string, z: number, x: number, y: number): Promise<ArrayBuffer> {
  const dem = DEMS.get(key);
  const size = 256;
  const img = new ImageData(size, size);
  const n = 2 ** z;
  for (let py = 0; py < size; py++) {
    const my = (y + (py + 0.5) / size) / n;
    const lat = (Math.atan(Math.sinh(Math.PI * (1 - 2 * my))) * 180) / Math.PI;
    for (let px = 0; px < size; px++) {
      const lon = ((x + (px + 0.5) / size) / n) * 360 - 180;
      const hgt = dem ? sample(dem, lon, lat) : 0;
      const v = Math.max(0, Math.round((hgt + 10000) * 10));
      const o = (py * size + px) * 4;
      img.data[o] = (v >> 16) & 255;
      img.data[o + 1] = (v >> 8) & 255;
      img.data[o + 2] = v & 255;
      img.data[o + 3] = 255;
    }
  }
  const canvas = new OffscreenCanvas(size, size);
  canvas.getContext("2d")!.putImageData(img, 0, 0);
  const blob = await canvas.convertToBlob({ type: "image/png" });
  return blob.arrayBuffer();
}

function ensureProtocol() {
  if (protocolAdded) return;
  protocolAdded = true;
  maplibregl.addProtocol("lpdem", async (params) => {
    const m = /^lpdem:\/\/([^/]+)\/(\d+)\/(\d+)\/(\d+)/.exec(params.url);
    if (!m) throw new Error("Bad terrain tile address");
    return { data: await demTile(m[1], Number(m[2]), Number(m[3]), Number(m[4])) };
  });
}

/** Where the camera looks: the change with at least `minM` metres around it, inside the scene's window. */
function focusBounds(scene: any, minM = 300): [[number, number], [number, number]] {
  const corners = scene.window.corners as [number, number][];
  const wlon = corners.map((c) => c[0]), wlat = corners.map((c) => c[1]);
  const win = [Math.min(...wlon), Math.min(...wlat), Math.max(...wlon), Math.max(...wlat)];
  const pts: number[][] = [];
  const walk = (c: any) => (typeof c[0] === "number" ? pts.push(c) : c.forEach(walk));
  for (const f of scene.outlines?.features ?? []) if (f.properties?.kind === "change") walk(f.geometry.coordinates);
  if (!pts.length) for (const f of scene.pixels?.features ?? []) walk(f.geometry.coordinates);
  if (!pts.length) return [[win[0], win[1]], [win[2], win[3]]];
  let [w, s2, e, n] = [Math.min(...pts.map((p) => p[0])), Math.min(...pts.map((p) => p[1])), Math.max(...pts.map((p) => p[0])), Math.max(...pts.map((p) => p[1]))];
  const lat = (s2 + n) / 2, mLat = 111320, mLon = 111320 * Math.cos((lat * Math.PI) / 180);
  const cx = (w + e) / 2, cy = (s2 + n) / 2;
  const hx = Math.max((e - w) / 2 * 1.4, minM / 2 / mLon), hy = Math.max((n - s2) / 2 * 1.4, minM / 2 / mLat);
  [w, e, s2, n] = [Math.max(win[0], cx - hx), Math.min(win[2], cx + hx), Math.max(win[1], cy - hy), Math.min(win[3], cy + hy)];
  return [[w, s2], [e, n]];
}

const monthOf = (code: number, epoch: number) => new Date(Date.UTC(epoch + Math.floor((code - 1) / 12), (code - 1) % 12, 1));
const toBlobUrl = (b64: string) => URL.createObjectURL(new Blob([Uint8Array.from(atob(b64), (c) => c.charCodeAt(0))], { type: "image/png" }));
// Older changes pale, newer ones deep (sequential, colour-blind safe); a pixel the record cannot date is grey.
const RAMP = ["#fde68a", "#f59e0b", "#dc2626", "#7f1d1d"];
const UNDATED = "#9aa3a0";

export function Scene3DPanel({ alertId }: { alertId: number }) {
  const { t } = useTranslation();
  const [scene, setScene] = useState<any>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    setScene(null);
    setError(null);
    api<any>(`/alerts/${alertId}/scene3d`).then((s) => live && setScene(s)).catch((e) => live && setError(String(e.message ?? e)));
    return () => { live = false; };
  }, [alertId]);
  if (error) return <p className="muted scene3d-empty" data-testid="scene3d-none">{t("scene3d.none")}</p>;
  if (!scene) return <p className="muted scene3d-empty" aria-busy="true">{t("scene3d.loading")}</p>;
  return <SceneView alertId={alertId} scene={scene} />;
}

function SceneView({ alertId, scene }: { alertId: number; scene: any }) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const box = useRef<HTMLDivElement>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const spin = useRef<number | null>(null);
  const key = `a${alertId}`;
  const epoch = scene.months?.epoch_year ?? 2015;
  const first: number | null = scene.months?.first ?? null;
  const last: number | null = scene.months?.last ?? null;
  const textures = scene.textures ?? {};
  const [image, setImage] = useState<"before" | "after">(textures.after ? "after" : "before");
  const [exag, setExag] = useState<"1" | "3" | "6">("3");
  const [month, setMonth] = useState<number>(last ?? 0);
  const [playing, setPlaying] = useState(false);
  const [turning, setTurning] = useState(false);
  const [ready, setReady] = useState(false);
  const hasDem = !!scene.dem?.dm_b64;

  const counts = useMemo(() => {
    const ms: number[] = (scene.pixels?.features ?? []).map((f: any) => Number(f.properties?.m ?? 0));
    return { all: ms.length, undated: ms.filter((m) => m <= 0).length, upTo: (m: number) => ms.filter((x) => x > 0 && x <= m).length };
  }, [scene]);

  // The map: made once per scene.
  useEffect(() => {
    if (!box.current) return;
    ensureProtocol();
    const dem = decodeDem(scene.dem);
    if (dem) DEMS.set(key, dem);
    const urls: Record<string, string> = {};
    for (const k of ["before", "after"]) if (textures[k]?.png_b64) urls[k] = toBlobUrl(textures[k].png_b64);
    const corners = scene.window.corners as [number, number][];
    const bounds = new maplibregl.LngLatBounds(focusBounds(scene));
    const lo = first ?? 1, hi = Math.max(last ?? lo, lo + 1);
    const style: maplibregl.StyleSpecification = {
      version: 8,
      sources: {
        ...(dem ? { dem: { type: "raster-dem", tiles: [`lpdem://${key}/{z}/{x}/{y}`], tileSize: 256, maxzoom: 16, encoding: "mapbox" } } : {}),
        ...Object.fromEntries(Object.entries(urls).map(([k, url]) => [`img-${k}`, { type: "image", url, coordinates: corners }])),
        pixels: { type: "geojson", data: scene.pixels },
        outlines: { type: "geojson", data: scene.outlines },
      } as any,
      layers: [
        { id: "bg", type: "background", paint: { "background-color": "#0f1412" } },
        ...Object.keys(urls).map((k) => ({ id: `img-${k}`, type: "raster", source: `img-${k}`, paint: { "raster-opacity": 1, "raster-fade-duration": 0 },
          layout: { visibility: k === image ? "visible" : "none" } }) as maplibregl.LayerSpecification),
        { id: "lake", type: "line", source: "outlines", filter: ["==", ["get", "kind"], "lake"], paint: { "line-color": "#46a0ff", "line-width": 2 } },
        { id: "buffer", type: "line", source: "outlines", filter: ["==", ["get", "kind"], "buffer"], paint: { "line-color": "#e6463c", "line-width": 1.5, "line-dasharray": [3, 2] } },
        { id: "change", type: "line", source: "outlines", filter: ["==", ["get", "kind"], "change"], paint: { "line-color": "#ffd640", "line-width": 2 } },
        {
          id: "pixels", type: "fill-extrusion", source: "pixels",
          paint: {
            "fill-extrusion-color": ["case", ["<=", ["get", "m"], 0], UNDATED,
              ["interpolate", ["linear"], ["get", "m"], lo, RAMP[0], lo + (hi - lo) / 3, RAMP[1], lo + (2 * (hi - lo)) / 3, RAMP[2], hi, RAMP[3]]],
            "fill-extrusion-height": 6,
            "fill-extrusion-base": 0,
            "fill-extrusion-opacity": 0.85,
          },
        },
      ],
    };
    const map = new maplibregl.Map({
      container: box.current, style, bounds, fitBoundsOptions: { padding: 24 }, maxPitch: 80, attributionControl: false,
      canvasContextAttributes: { antialias: true },
    } as any);
    mapRef.current = map;
    map.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), "top-right");
    map.on("load", () => {
      if (dem) map.setTerrain({ source: "dem", exaggeration: Number(exag) });
      const cam = map.cameraForBounds(bounds, { padding: 40 });
      map.jumpTo({ ...cam, pitch: 58, bearing: -24 });
      setReady(true);
    });
    const stop = () => setTurning(false);
    map.on("mousedown", stop);
    map.on("touchstart", stop);
    return () => {
      if (spin.current) cancelAnimationFrame(spin.current);
      map.remove();
      mapRef.current = null;
      DEMS.delete(key);
      Object.values(urls).forEach((u) => URL.revokeObjectURL(u));
      setReady(false);
    };
    // The map is made once per scene; the controls below change it in place.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scene, key]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    for (const k of ["before", "after"]) if (map.getLayer(`img-${k}`)) map.setLayoutProperty(`img-${k}`, "visibility", k === image ? "visible" : "none");
  }, [image, ready]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready || !hasDem) return;
    map.setTerrain({ source: "dem", exaggeration: Number(exag) });
  }, [exag, ready, hasDem]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    const atEnd = last == null || month >= last;
    map.setFilter("pixels", atEnd ? null : ["all", [">", ["get", "m"], 0], ["<=", ["get", "m"], month]]);
  }, [month, ready, last]);

  // Replay the change month by month.
  useEffect(() => {
    if (!playing || first == null || last == null) return;
    const id = window.setInterval(() => {
      setMonth((m) => {
        if (m >= last) { setPlaying(false); return last; }
        return m + 1;
      });
    }, 220);
    return () => window.clearInterval(id);
  }, [playing, first, last]);

  // A slow turn around the change, until the viewer takes the map.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready || !turning) return;
    const step = () => {
      map.setBearing(map.getBearing() + 0.12);
      spin.current = requestAnimationFrame(step);
    };
    spin.current = requestAnimationFrame(step);
    return () => { if (spin.current) cancelAnimationFrame(spin.current); spin.current = null; };
  }, [turning, ready]);

  const play = () => {
    if (first == null || last == null) return;
    if (!playing && month >= last) setMonth(first);
    setPlaying((p) => !p);
  };
  const reset = () => {
    const map = mapRef.current;
    if (!map) return;
    const cam = map.cameraForBounds(focusBounds(scene), { padding: 40 });
    map.easeTo({ ...cam, pitch: 58, bearing: -24, duration: 600 });
  };
  const shown = last == null || month >= last ? counts.all : counts.upTo(month);
  const monthLabel = (code: number) => monthOf(code, epoch).toLocaleDateString(lang === "te" ? "te-IN" : "en-IN", { month: "short", year: "numeric", timeZone: "UTC" });

  return (
    <div className="scene3d" data-testid="scene3d">
      <div className="scene3d-tools">
        {textures.before && textures.after && (
          <Segmented label={t("scene3d.image")} value={image} onChange={setImage}
            options={[{ value: "before", label: t("scene3d.before", { date: fmtDate(textures.before.date, lang) }), testId: "scene3d-before" },
              { value: "after", label: t("scene3d.after", { date: fmtDate(textures.after.date, lang) }), testId: "scene3d-after" }]} />
        )}
        {hasDem && (
          <Segmented label={t("scene3d.relief")} value={exag} onChange={setExag}
            options={[{ value: "1", label: "×1" }, { value: "3", label: "×3" }, { value: "6", label: "×6" }]} />
        )}
        <button type="button" className="btn quiet sm" onClick={() => setTurning((x) => !x)} aria-pressed={turning} data-testid="scene3d-turn">
          <RotateCw aria-hidden="true" />{turning ? t("scene3d.stop_turn") : t("scene3d.turn")}
        </button>
        <button type="button" className="btn quiet sm" onClick={reset}><RotateCcw aria-hidden="true" />{t("scene3d.reset")}</button>
      </div>
      <div className="scene3d-stage">
        <div ref={box} className="scene3d-map" role="img" aria-label={t("scene3d.alt", { count: counts.all })} />
      </div>
      {first != null && last != null && (
        <div className="scene3d-time" data-testid="scene3d-time">
          <button type="button" className="btn quiet sm" onClick={play} aria-pressed={playing} data-testid="scene3d-play">
            {playing ? <Pause aria-hidden="true" /> : <Play aria-hidden="true" />}{playing ? t("scene3d.pause") : t("scene3d.play")}
          </button>
          <input type="range" min={first} max={last} value={Math.min(Math.max(month, first), last)} onChange={(e) => { setPlaying(false); setMonth(Number(e.target.value)); }}
            aria-label={t("scene3d.slider")} aria-valuetext={monthLabel(month)} data-testid="scene3d-range" />
          <span className="scene3d-month" aria-live="polite">
            {t("scene3d.by_month", { month: monthLabel(Math.min(Math.max(month, first), last)), area: (shown * 100).toLocaleString(lang === "te" ? "te-IN" : "en-IN"), count: shown })}
          </span>
        </div>
      )}
      <div className="scene3d-legend small">
        {first != null && last != null && (
          <span className="scene3d-ramp">
            <span>{monthLabel(first)}</span>
            <i style={{ background: `linear-gradient(90deg, ${RAMP.join(", ")})` }} aria-hidden="true" />
            <span>{monthLabel(last)}</span>
          </span>
        )}
        {counts.undated > 0 && <span><i className="sw" style={{ background: UNDATED }} aria-hidden="true" />{t("scene3d.undated", { count: counts.undated })}</span>}
        <span><i className="ln" style={{ background: "#46a0ff" }} aria-hidden="true" />{t("scene3d.lake")}</span>
        <span><i className="ln dash" style={{ borderColor: "#e6463c" }} aria-hidden="true" />{t("scene3d.buffer")}</span>
        <span><i className="ln" style={{ background: "#ffd640" }} aria-hidden="true" />{t("scene3d.change")}</span>
      </div>
      <p className="muted small">
        {hasDem ? t("scene3d.source_dem", { min: Math.round(scene.dem.min_m), max: Math.round(scene.dem.max_m), epoch: scene.dem.epoch }) : t("scene3d.no_dem")}{" "}
        {t("scene3d.source_images")} {t("scene3d.height_note")}
      </p>
    </div>
  );
}
