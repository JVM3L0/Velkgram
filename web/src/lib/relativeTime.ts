const pad = (n: number) => String(n).padStart(2, "0");

/** "agora", "há N min", "há N h", "ontem HH:MM" or "DD/MM HH:MM", in the browser's time zone. */
export function relativeTime(at: Date, now: Date): string {
  const minutes = Math.floor((now.getTime() - at.getTime()) / 60_000);
  if (minutes < 1) return "agora";
  const day = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const days = Math.round((day(now) - day(at)) / 86_400_000);
  const clock = `${pad(at.getHours())}:${pad(at.getMinutes())}`;
  if (days === 0) return minutes < 60 ? `há ${minutes} min` : `há ${Math.floor(minutes / 60)} h`;
  if (days === 1) return `ontem ${clock}`;
  return `${pad(at.getDate())}/${pad(at.getMonth() + 1)} ${clock}`;
}
