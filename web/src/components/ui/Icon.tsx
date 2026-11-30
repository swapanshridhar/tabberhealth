// A small hand-drawn icon set (1.6px strokes, 20px grid). currentColor only.

const paths: Record<string, string> = {
  today: 'M4 9h12M6 3v3M14 3v3M4.5 5.5h11a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1h-11a1 1 0 0 1-1-1v-9a1 1 0 0 1 1-1Z',
  timeline: 'M6 4v12M6 6h8M6 10h6M6 14h9',
  labs: 'M8 3v5L4 15a1.5 1.5 0 0 0 1.3 2h9.4A1.5 1.5 0 0 0 16 15l-4-7V3M7 3h6M6.5 12h7',
  meds: 'M7.5 3.5 3.5 7.5a3.5 3.5 0 0 0 5 5l4-4a3.5 3.5 0 0 0-5-5ZM5.5 5.5l5 5M13 11.5h4M15 9.5v4',
  body: 'M10 4.5a1.5 1.5 0 1 0 0-.01M5 8h10M10 8v4l-2.5 5M10 12l2.5 5',
  visits: 'M6 3v4a4 4 0 0 0 8 0V3M10 11v2a3 3 0 0 0 6 0v-1M16 10.5a1.5 1.5 0 1 0 0-.01',
  records: 'M5.5 3h6l3.5 3.5v10a.5.5 0 0 1-.5.5h-9a.5.5 0 0 1-.5-.5v-13a.5.5 0 0 1 .5-.5ZM11 3v4h4M7.5 11h5M7.5 14h5',
  ask: 'M10 2.5c.5 3.6 2.9 6 6.5 6.5-3.6.5-6 2.9-6.5 6.5-.5-3.6-2.9-6-6.5-6.5 3.6-.5 6-2.9 6.5-6.5Z',
  profile: 'M10 9.5a3 3 0 1 0 0-6 3 3 0 0 0 0 6ZM4 17c.8-3 3.2-4.5 6-4.5s5.2 1.5 6 4.5',
  doctors: 'M8 9.5a3 3 0 1 0 0-6 3 3 0 0 0 0 6ZM2.5 17c.7-3 2.9-4.5 5.5-4.5s4.8 1.5 5.5 4.5M15.5 6v5M13 8.5h5',
  settings:
    'M10 12.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5ZM10 2.5v2M10 15.5v2M2.5 10h2M15.5 10h2M4.7 4.7l1.4 1.4M13.9 13.9l1.4 1.4M4.7 15.3l1.4-1.4M13.9 6.1l1.4-1.4',
  plus: 'M10 4v12M4 10h12',
  search: 'M9 15a6 6 0 1 0 0-12 6 6 0 0 0 0 12ZM13.5 13.5 17 17',
  close: 'M5 5l10 10M15 5 5 15',
  check: 'M4.5 10.5l3.5 3.5 7.5-8',
  chevronRight: 'M8 5l5 5-5 5',
  chevronLeft: 'M12 5l-5 5 5 5',
  chevronDown: 'M5 8l5 5 5-5',
  arrowUp: 'M10 16V4M5 9l5-5 5 5',
  arrowRight: 'M4 10h12M11 5l5 5-5 5',
  upload: 'M10 13V3M6 7l4-4 4 4M4 13v3h12v-3',
  turn: 'M15.5 10a5.5 5.5 0 1 1-1.6-3.9L15.5 8M15.5 4v4h-4',
  camera: 'M3.5 6.5h3l1.5-2h4l1.5 2h3v9h-13v-9ZM10 13.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5Z',
  file: 'M5.5 3h6l3.5 3.5v10a.5.5 0 0 1-.5.5h-9a.5.5 0 0 1-.5-.5v-13a.5.5 0 0 1 .5-.5ZM11 3v4h4',
  more: 'M5 10h.01M10 10h.01M15 10h.01',
  menu: 'M3.5 6h13M3.5 10h13M3.5 14h13',
  edit: 'M12.5 4.5l3 3L8 15H5v-3l7.5-7.5Z',
  trash: 'M4.5 6h11M8 6V4h4v2M6 6l.7 10h6.6L14 6',
  print: 'M6 8V3h8v5M6 14H4v-6h12v6h-2M6 12h8v5H6v-5Z',
  bell: 'M5 14V9a5 5 0 0 1 10 0v5l1.5 1.5h-13L5 14ZM8.5 17a1.5 1.5 0 0 0 3 0',
  heart: 'M10 16.5S3.5 12.6 3.5 8A3.5 3.5 0 0 1 10 6a3.5 3.5 0 0 1 6.5 2c0 4.6-6.5 8.5-6.5 8.5Z',
  scale: 'M4 4h12l-1 12H5L4 4ZM8 8a2 2 0 0 1 4 0',
  shield: 'M10 3l6 2.5v4.5c0 3.5-2.6 6-6 7-3.4-1-6-3.5-6-7V5.5L10 3Z',
  lock: 'M6 9V6.5a4 4 0 0 1 8 0V9M5 9h10v8H5V9Z',
  user: 'M10 9.5a3 3 0 1 0 0-6 3 3 0 0 0 0 6ZM4 17c.8-3 3.2-4.5 6-4.5s5.2 1.5 6 4.5',
  users: 'M7.5 9a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5ZM2.5 16c.6-2.5 2.6-4 5-4s4.4 1.5 5 4M13 4.2a2.5 2.5 0 0 1 0 4.6M14.5 12.2c1.4.5 2.5 1.8 3 3.8',
  cloud: 'M6 15.5a3.5 3.5 0 0 1-.4-7 4.5 4.5 0 0 1 8.7-.9A3.5 3.5 0 0 1 14 15.5H6Z',
  server: 'M4 4h12v5H4V4ZM4 11h12v5H4v-5ZM7 6.5h.01M7 13.5h.01',
  info: 'M10 17a7 7 0 1 0 0-14 7 7 0 0 0 0 14ZM10 9v4.5M10 6.5h.01',
  warn: 'M10 3.5 17.5 16.5h-15L10 3.5ZM10 8.5v3.5M10 14.5h.01',
  link: 'M8.5 11.5a3 3 0 0 0 4.2 0l2.5-2.5a3 3 0 0 0-4.2-4.2l-.8.8M11.5 8.5a3 3 0 0 0-4.2 0L4.8 11a3 3 0 0 0 4.2 4.2l.8-.8',
  copy: 'M7 7h9v9H7V7ZM4 13V4h9',
  pin: 'M10 17v-5M6 12h8l-1.5-2.5V4h-5v5.5L6 12Z',
  calendar: 'M4 9h12M6 3v3M14 3v3M4.5 5.5h11a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1h-11a1 1 0 0 1-1-1v-9a1 1 0 0 1 1-1Z',
  clock: 'M10 17a7 7 0 1 0 0-14 7 7 0 0 0 0 14ZM10 6v4l2.5 2',
  sun: 'M10 13.5a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7ZM10 2v1.5M10 16.5V18M2 10h1.5M16.5 10H18M4.3 4.3l1 1M14.7 14.7l1 1M4.3 15.7l1-1M14.7 5.3l1-1',
  moon: 'M15.5 12.5A6.5 6.5 0 0 1 7.5 4.5a6.5 6.5 0 1 0 8 8Z',
  logout: 'M8 4H4.5v12H8M12 6.5 15.5 10 12 13.5M15.5 10H8',
  scan: 'M4 7V5a1 1 0 0 1 1-1h2M13 4h2a1 1 0 0 1 1 1v2M16 13v2a1 1 0 0 1-1 1h-2M7 16H5a1 1 0 0 1-1-1v-2M7 10h6',
  zip: 'M5.5 3h9v14h-9V3ZM9 3v1.5h2V6H9v1.5h2V9H9v1.5h2',
  question: 'M10 17a7 7 0 1 0 0-14 7 7 0 0 0 0 14ZM8 8a2 2 0 1 1 2.8 1.8c-.5.3-.8.7-.8 1.2v.5M10 14h.01',
  drop: 'M10 3c3 3.6 5 6.3 5 8.5a5 5 0 0 1-10 0C5 9.3 7 6.6 10 3Z',
  history: 'M3.5 10a6.5 6.5 0 1 0 2-4.7M3.5 3.5v3h3M10 6.5V10l2.5 1.5',
  sparkle: 'M10 2.5c.5 3.6 2.9 6 6.5 6.5-3.6.5-6 2.9-6.5 6.5-.5-3.6-2.9-6-6.5-6.5 3.6-.5 6-2.9 6.5-6.5Z',
  emergency: 'M8 3h4v5h5v4h-5v5H8v-5H3V8h5V3Z',
  folder: 'M3 6a1 1 0 0 1 1-1h3.5l1.5 2h7a1 1 0 0 1 1 1v7a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V6ZM3 9h14',
  activity: 'M2.5 10.5h3l2.2-5 4.6 9.5 2.2-4.5h3',
  download: 'M10 3v10M6 9l4 4 4-4M4 16h12',
};

export type IconName = keyof typeof paths;

export function Icon({ name, size = 20, className, title }: { name: IconName; size?: number; className?: string; title?: string }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.6}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      aria-hidden={title ? undefined : true}
      role={title ? 'img' : undefined}
      style={{ flex: 'none' }}
    >
      {title && <title>{title}</title>}
      <path d={paths[name]} fill={name === 'ask' || name === 'sparkle' ? 'currentColor' : 'none'} />
    </svg>
  );
}

/** A T and an H above a line of readings. */
export function Logo({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 28 28" aria-hidden="true" className="logo-mark">
      <rect width="28" height="28" rx="7" className="logo-bg" />
      <g fill="none" className="logo-line" strokeLinecap="round" strokeLinejoin="round">
        <path d="M6 6h7M9.5 6v9M16 6v9M23 6v9M16 10.5h7" strokeWidth="2.1" />
        <path d="M4.5 20.5h6.2l1.6-2.6 2.2 4.6 1.6-2h7.4" strokeWidth="1.9" />
      </g>
    </svg>
  );
}
