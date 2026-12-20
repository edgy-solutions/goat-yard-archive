// The monthly live gathering (Chris, 2026-12-20, build order item 4): "a short block on the page with the next
// date and a sign-up that adds the person to the list; the call link goes only to those who sign up. I will set
// the date and service."
//
// Chris sets the dates here: ISO 8601 with the UTC offset, for example "2027-01-10T19:00:00-06:00".  Several
// may be listed at once; order does not matter.  The block shows the earliest one that has not ended and hides
// itself when none is left, so an out-of-date block never shows a past date.
//
// The call link is never in this file, the page or any reply: Kit emails it to those who signed up (the
// "gathering" form; worker/subscribe.js KIT_FORM_GATHERING).
//
// Plain TypeScript with nothing but erasable types, so worker/gathering.test.mjs can load it with Node.

export const GATHERING = {
    dates: [] as string[],
    durationMinutes: 60,
    timeZone: 'America/Chicago',
    timeZoneLabel: 'Central Time',
};

// The start of the earliest listed gathering that has not ended at `now`, or null.  A date that does not
// parse, or that has no UTC offset, is ignored: a time without an offset means a different hour to each reader.
export function nextGathering(now: Date, dates: string[] = GATHERING.dates, durationMinutes: number = GATHERING.durationMinutes): Date | null {
    const OFFSET = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?(Z|[+-]\d{2}:\d{2})$/;
    let best: Date | null = null;
    for (const s of dates) {
        if (typeof s !== 'string' || !OFFSET.test(s)) continue;
        const start = new Date(s);
        if (Number.isNaN(start.getTime())) continue;
        const end = start.getTime() + durationMinutes * 60_000;
        if (end <= now.getTime()) continue;
        if (best === null || start.getTime() < best.getTime()) best = start;
    }
    return best;
}

// "Sunday, January 10, 2027, 7:00 PM Central Time", in the gathering's own time zone.
export function formatGathering(start: Date, timeZone: string = GATHERING.timeZone, label: string = GATHERING.timeZoneLabel): string {
    const when = new Intl.DateTimeFormat('en-US', {
        timeZone,
        weekday: 'long',
        year: 'numeric',
        month: 'long',
        day: 'numeric',
        hour: 'numeric',
        minute: '2-digit',
    }).format(start);
    return `${when} ${label}`;
}
