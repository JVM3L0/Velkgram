const NB = " ";
const pad = (n: number) => String(n).padStart(2, "0");

/** "há 5 s", "há 3 min", "há 2 h", "há 4 d" (as the server's `ago`); "agora" for a future time. */
export function ago(at: Date, now: Date): string {
  const seconds = Math.floor((now.getTime() - at.getTime()) / 1000);
  if (seconds < 0) return "agora";
  if (seconds < 60) return `há ${seconds}${NB}s`;
  if (seconds < 3600) return `há ${Math.floor(seconds / 60)}${NB}min`;
  if (seconds < 86400) return `há ${Math.floor(seconds / 3600)}${NB}h`;
  return `há ${Math.floor(seconds / 86400)}${NB}d`;
}

/** DD/MM/YYYY HH:MM (with seconds on request) in the browser's time zone, like the `local` filter. */
export function localDateTime(at: Date, seconds = false): string {
  const base = `${pad(at.getDate())}/${pad(at.getMonth() + 1)}/${at.getFullYear()} ${pad(at.getHours())}:${pad(at.getMinutes())}`;
  return seconds ? `${base}:${pad(at.getSeconds())}` : base;
}

export const plural = (n: number, one: string, many: string) => (n === 1 ? one : many);
