import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Check, Copy, MapPin, Navigation } from "lucide-react";

/**
 * Where a location or incident is, and directions to it in Google Maps (D-073). The link is Google's
 * universal Maps link: on a phone it opens the Google Maps app, on a computer the Maps website. Only
 * the coordinates go to Google, when the person taps it.
 */
export function directionsUrl(lat: number, lon: number): string {
  return `https://www.google.com/maps/dir/?api=1&destination=${lat.toFixed(6)},${lon.toFixed(6)}`;
}

export function NavigateTo({ lat, lon, compact = false, testId = "navigate" }: { lat: number | null | undefined; lon: number | null | undefined; compact?: boolean; testId?: string }) {
  const { t } = useTranslation();
  const [copied, setCopied] = useState(false);
  if (lat == null || lon == null || !Number.isFinite(lat) || !Number.isFinite(lon)) return null;
  const coords = `${lat.toFixed(6)}, ${lon.toFixed(6)}`;
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(coords);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      // Clipboard blocked: the coordinates stay on screen to copy by hand.
    }
  };
  return (
    <span className={`navigate${compact ? " compact" : ""}`} data-testid={testId}>
      {!compact && (
        <span className="navigate-coords" title={t("navigate.coords")}>
          <MapPin aria-hidden="true" /><span className="mono">{coords}</span>
          <button type="button" className="icon-btn" onClick={() => void copy()} aria-label={t("navigate.copy")} title={t("navigate.copy")}>
            {copied ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
          </button>
        </span>
      )}
      <a className="btn secondary sm" href={directionsUrl(lat, lon)} target="_blank" rel="noopener noreferrer" data-testid={`${testId}-link`}>
        <Navigation aria-hidden="true" />{t("navigate.go")}
      </a>
    </span>
  );
}
