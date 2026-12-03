import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import {
  Activity,
  CalendarDays,
  ChevronDown,
  Flag,
  Gauge,
  LoaderCircle,
  Pause,
  Play,
  Radio,
  RotateCcw,
  Timer,
} from "lucide-react";

type SessionOption = { name: string; code: string };
type EventOption = {
  round: number;
  name: string;
  location: string;
  country: string;
  date: string | null;
  sessions: SessionOption[];
};
type Driver = {
  abbreviation: string;
  number: string;
  team: string;
  color: string;
  classification: string;
  positions: number[][];
};
type Replay = {
  year: number;
  event: string;
  session: string;
  session_name: string;
  start_time_s: number;
  end_time_s: number;
  track: number[][];
  drivers: Driver[];
};

const API_URL = (import.meta.env.VITE_API_URL ?? "").replace(/\/$/, "");
const CURRENT_YEAR = new Date().getFullYear();
const YEARS = Array.from(
  { length: Math.max(1, CURRENT_YEAR - 2023 + 1) },
  (_, index) => CURRENT_YEAR - index,
);
const SESSION_LABELS: Record<string, string> = {
  FP1: "Practice 1",
  FP2: "Practice 2",
  FP3: "Practice 3",
  Q: "Qualifying",
  R: "Race",
  S: "Sprint",
  SQ: "Sprint qualifying",
  SS: "Sprint shootout",
};

async function requestJson<T>(path: string): Promise<T> {
  const response = await fetch(`${API_URL}${path}`);
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const body = await response.json();
      if (typeof body.detail === "string") message = body.detail;
    } catch {
      // The response body may not be JSON.
    }
    throw new Error(message);
  }
  return response.json() as Promise<T>;
}

function formatClock(seconds: number): string {
  const safe = Math.max(0, Math.floor(seconds));
  const hours = Math.floor(safe / 3600);
  const minutes = Math.floor((safe % 3600) / 60);
  const remainder = safe % 60;
  return hours > 0
    ? `${hours}:${String(minutes).padStart(2, "0")}:${String(remainder).padStart(2, "0")}`
    : `${String(minutes).padStart(2, "0")}:${String(remainder).padStart(2, "0")}`;
}

function interpolate(points: number[][], time: number): [number, number] | null {
  let low = 0;
  let high = points.length - 1;
  while (low <= high) {
    const middle = Math.floor((low + high) / 2);
    if (points[middle][0] <= time) low = middle + 1;
    else high = middle - 1;
  }
  const before = points[high];
  const after = points[low];
  if (!before || time - before[0] > 2) return null;
  if (!after || after[0] === before[0]) return [before[1], before[2]];
  const fraction = (time - before[0]) / (after[0] - before[0]);
  return [
    before[1] + fraction * (after[1] - before[1]),
    before[2] + fraction * (after[2] - before[2]),
  ];
}

function TrackMap({ replay, time }: { replay: Replay; time: number }) {
  const points = replay.track;
  const bounds = useMemo(() => {
    const xs = points.map((point) => point[0]);
    const ys = points.map((point) => -point[1]);
    const minX = Math.min(...xs);
    const maxX = Math.max(...xs);
    const minY = Math.min(...ys);
    const maxY = Math.max(...ys);
    const padding = Math.max(maxX - minX, maxY - minY) * 0.12;
    return {
      x: minX - padding,
      y: minY - padding,
      width: Math.max(1, maxX - minX + padding * 2),
      height: Math.max(1, maxY - minY + padding * 2),
    };
  }, [points]);
  const path = points
    .map(([x, y], index) => `${index === 0 ? "M" : "L"}${x},${-y}`)
    .join(" ");

  return (
    <svg
      className="track-map"
      viewBox={`${bounds.x} ${bounds.y} ${bounds.width} ${bounds.height}`}
      role="img"
      aria-label="Animated map showing replay car positions"
    >
      <path d={path} className="track-shadow" />
      <path d={path} className="track-line" />
      {replay.drivers.map((driver) => {
        const position = interpolate(driver.positions, time);
        if (!position) return null;
        return (
          <g key={driver.abbreviation}>
            <circle
              cx={position[0]}
              cy={-position[1]}
              r={bounds.width / 115}
              fill={driver.color}
              className="car-dot"
            />
          </g>
        );
      })}
    </svg>
  );
}

export default function App() {
  const [year, setYear] = useState(2024);
  const [events, setEvents] = useState<EventOption[]>([]);
  const [eventRound, setEventRound] = useState("");
  const [sessionCode, setSessionCode] = useState("");
  const [replay, setReplay] = useState<Replay | null>(null);
  const [time, setTime] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [loadingSchedule, setLoadingSchedule] = useState(false);
  const [loadingReplay, setLoadingReplay] = useState(false);
  const [error, setError] = useState("");
  const previousFrame = useRef<number | null>(null);

  const selectedEvent = events.find((item) => String(item.round) === eventRound);
  const selectedSession = selectedEvent?.sessions.find((item) => item.code === sessionCode);

  useEffect(() => {
    let active = true;
    setLoadingSchedule(true);
    setError("");
    setEvents([]);
    setEventRound("");
    setSessionCode("");
    setReplay(null);
    setPlaying(false);
    requestJson<{ events: EventOption[] }>(`/api/schedule/${year}`)
      .then((data) => {
        if (!active) return;
        setEvents(data.events);
        const preferred = data.events.find((event) => event.name.toLowerCase().includes("monaco"))
          ?? data.events[0];
        if (preferred) {
          setEventRound(String(preferred.round));
          const defaultSession = preferred.sessions.find((session) => session.code === "R")
            ?? preferred.sessions[preferred.sessions.length - 1];
          if (defaultSession) setSessionCode(defaultSession.code);
        }
      })
      .catch((cause: unknown) => {
        if (active) setError(cause instanceof Error ? cause.message : "Could not load the season schedule.");
      })
      .finally(() => {
        if (active) setLoadingSchedule(false);
      });
    return () => {
      active = false;
    };
  }, [year]);

  useEffect(() => {
    if (!playing || !replay) {
      previousFrame.current = null;
      return;
    }
    let frame = 0;
    const advance = (timestamp: number) => {
      if (previousFrame.current !== null) {
        const elapsed = (timestamp - previousFrame.current) / 1000;
        setTime((current) => {
          const next = current + elapsed * speed;
          if (next >= replay.end_time_s) {
            setPlaying(false);
            return replay.end_time_s;
          }
          return next;
        });
      }
      previousFrame.current = timestamp;
      frame = requestAnimationFrame(advance);
    };
    frame = requestAnimationFrame(advance);
    return () => cancelAnimationFrame(frame);
  }, [playing, replay, speed]);

  const loadReplay = useCallback(async () => {
    if (!selectedEvent || !selectedSession) return;
    setLoadingReplay(true);
    setPlaying(false);
    setError("");
    try {
      const data = await requestJson<Replay>(
        `/api/replay/${year}/${selectedEvent.round}/${selectedSession.code}`,
      );
      setReplay(data);
      setTime(data.start_time_s);
    } catch (cause) {
      setReplay(null);
      setError(cause instanceof Error ? cause.message : "Could not load this replay.");
    } finally {
      setLoadingReplay(false);
    }
  }, [selectedEvent, selectedSession, year]);

  const progress = replay
    ? Math.max(0, Math.min(100, ((time - replay.start_time_s) / (replay.end_time_s - replay.start_time_s || 1)) * 100))
    : 0;
  const activeDrivers = replay
    ? replay.drivers.filter((driver) => interpolate(driver.positions, time) !== null).length
    : 0;
  const eventDate = selectedEvent?.date
    ? new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric" }).format(new Date(selectedEvent.date))
    : "Season archive";

  return (
    <main className="app-shell">
      <header className="topbar">
        <a className="brand" href="/" aria-label="F1 Replay Studio home">
          <span className="brand-mark"><Activity size={18} strokeWidth={2.5} /></span>
          <span>F1<span className="brand-light"> REPLAY STUDIO</span></span>
        </a>
        <div className="topbar-right">
          <span className="archive-label"><span className="status-dot" /> HISTORICAL ARCHIVE</span>
          <a className="top-link" href="https://github.com/DrCatnip/F1-Replay-Studio" target="_blank" rel="noreferrer">SOURCE</a>
        </div>
      </header>

      <section className="page-heading">
        <div>
          <p className="eyebrow"><span className="eyebrow-line" /> THE RACE, REWOUND</p>
          <h1>Every lap tells a story.</h1>
          <p className="subheading">Explore session position data from the Formula 1 archive.</p>
        </div>
        <div className="heading-stamp"><Flag size={14} /> REPLAY / 001</div>
      </section>

      <section className="selector-panel">
        <div className="selector-title">
          <span className="section-index">01</span>
          <span>SELECT A SESSION</span>
        </div>
        <div className="selector-controls">
          <label className="select-wrap season-select">
            <span className="field-label">SEASON</span>
            <span className="select-control"><CalendarDays size={15} />
              <select value={year} onChange={(event) => setYear(Number(event.target.value))}>
                {YEARS.map((season) => <option key={season} value={season}>{season}</option>)}
              </select>
              <ChevronDown size={14} />
            </span>
          </label>
          <label className="select-wrap event-select">
            <span className="field-label">GRAND PRIX</span>
            <span className="select-control">
              <select value={eventRound} onChange={(event) => {
                const nextEvent = events.find((item) => String(item.round) === event.target.value);
                setEventRound(event.target.value);
                setSessionCode(nextEvent?.sessions.find((item) => item.code === "R")?.code ?? nextEvent?.sessions.at(-1)?.code ?? "");
                setReplay(null);
              }} disabled={loadingSchedule || events.length === 0}>
                {events.map((item) => <option key={item.round} value={item.round}>{item.name}</option>)}
              </select>
              <ChevronDown size={14} />
            </span>
          </label>
          <label className="select-wrap session-select">
            <span className="field-label">SESSION</span>
            <span className="select-control">
              <select value={sessionCode} onChange={(event) => {
                setSessionCode(event.target.value);
                setReplay(null);
              }} disabled={!selectedEvent}>
                {selectedEvent?.sessions.map((item) => <option key={item.code} value={item.code}>{SESSION_LABELS[item.code] ?? item.name}</option>)}
              </select>
              <ChevronDown size={14} />
            </span>
          </label>
          <button className="load-button" type="button" onClick={loadReplay} disabled={!selectedEvent || !selectedSession || loadingSchedule || loadingReplay}>
            {loadingReplay ? <LoaderCircle size={16} className="spin" /> : <Play size={15} fill="currentColor" />}
            {loadingReplay ? "LOADING" : "LOAD REPLAY"}
          </button>
        </div>
        {error && <div className="error-banner" role="alert">{error}</div>}
      </section>

      <section className="workspace">
        <div className="workspace-header">
          <div className="workspace-title">
            <span className="section-index">02</span>
            <span>TRACK REPLAY</span>
            {replay && <span className="session-chip">{replay.session_name.toUpperCase()}</span>}
          </div>
          <div className="workspace-meta">
            <span><CalendarDays size={13} /> {selectedEvent?.location || "Choose an event"}</span>
            <span className="meta-divider" />
            <span>{eventDate}, {year}</span>
          </div>
        </div>
        <div className="replay-canvas">
          {replay ? (
            <TrackMap replay={replay} time={time} />
          ) : (
            <div className="empty-state">
              <div className="empty-icon"><Gauge size={25} /></div>
              <p className="empty-kicker">{loadingSchedule ? "CONNECTING TO ARCHIVE" : "YOUR RACE STARTS HERE"}</p>
              <p className="empty-copy">{loadingSchedule ? "Fetching the season schedule…" : "Choose a season and session, then load the replay."}</p>
              {loadingSchedule && <LoaderCircle size={17} className="spin empty-spinner" />}
            </div>
          )}
          {replay && <div className="canvas-coordinate">TRACK POSITIONS · APPROXIMATE</div>}
          {replay && <div className="canvas-lap"><span className="live-dot" /> REPLAY</div>}
        </div>
        <div className="playback-bar">
          <div className="playback-controls">
            <button className="icon-button" title="Restart" onClick={() => { if (replay) setTime(replay.start_time_s); setPlaying(false); }} disabled={!replay}><RotateCcw size={15} /></button>
            <button className="play-button" title={playing ? "Pause" : "Play"} onClick={() => setPlaying((current) => !current)} disabled={!replay}>
              {playing ? <Pause size={15} fill="currentColor" /> : <Play size={15} fill="currentColor" />}
            </button>
            <span className="play-time">{replay ? formatClock(time - replay.start_time_s) : "00:00"}</span>
          </div>
          <input
            className="timeline"
            aria-label="Replay timeline"
            type="range"
            min={replay?.start_time_s ?? 0}
            max={replay?.end_time_s ?? 1}
            step="0.1"
            value={replay ? time : 0}
            style={{ "--progress": `${progress}%` } as CSSProperties}
            onChange={(event) => { setTime(Number(event.target.value)); setPlaying(false); }}
            disabled={!replay}
          />
          <div className="playback-right">
            <span className="play-time">{replay ? formatClock(replay.end_time_s - replay.start_time_s) : "—"}</span>
            <select className="speed-select" value={speed} onChange={(event) => setSpeed(Number(event.target.value))} aria-label="Playback speed">
              <option value="0.5">0.5×</option><option value="1">1×</option><option value="2">2×</option><option value="4">4×</option>
            </select>
          </div>
        </div>
      </section>

      <section className="telemetry-strip">
        <div className="metric-card">
          <span className="metric-icon"><Radio size={15} /></span>
          <div><span className="metric-label">CARS ON TRACK</span><strong>{replay ? String(activeDrivers).padStart(2, "0") : "—"}</strong></div>
          <span className="metric-unit">POSITION DATA</span>
        </div>
        <div className="metric-card">
          <span className="metric-icon"><Timer size={15} /></span>
          <div><span className="metric-label">SESSION ELAPSED</span><strong>{replay ? formatClock(time - replay.start_time_s) : "—"}</strong></div>
          <span className="metric-unit">SESSION TIME</span>
        </div>
        <div className="metric-card">
          <span className="metric-icon"><Flag size={15} /></span>
          <div><span className="metric-label">SESSION</span><strong className="session-value">{replay ? replay.session_name : selectedSession?.name ?? "—"}</strong></div>
          <span className="metric-unit">OPENF1 ARCHIVE</span>
        </div>
      </section>

      <section className="driver-section">
        <div className="driver-heading">
          <div className="selector-title"><span className="section-index">03</span><span>DRIVER FIELD</span></div>
          <span className="driver-count">{replay ? `${replay.drivers.length} CARS` : "AWAITING SESSION"}</span>
        </div>
        {replay ? (
          <div className="driver-grid">
            {replay.drivers.map((driver) => {
              const position = interpolate(driver.positions, time);
              return (
                <article className={`driver-card${position ? " is-active" : ""}`} key={driver.abbreviation}>
                  <span className="driver-color" style={{ backgroundColor: driver.color }} />
                  <span className="driver-number">{driver.number}</span>
                  <span className="driver-name">{driver.abbreviation}</span>
                  <span className="driver-team">{driver.team}</span>
                  <span className={`driver-status${position ? "" : " is-away"}`}>{position ? "ON TRACK" : "NO SIGNAL"}</span>
                </article>
              );
            })}
          </div>
        ) : (
          <div className="driver-placeholder"><span>—</span> Load a replay to inspect the driver field.</div>
        )}
      </section>

      <footer className="footer">
        <span>F1 REPLAY STUDIO <span className="footer-muted">· AN UNOFFICIAL DATA VISUALIZATION</span></span>
        <span>POSITION DATA VIA OPENF1 · HISTORICAL SESSIONS</span>
      </footer>
    </main>
  );
}
