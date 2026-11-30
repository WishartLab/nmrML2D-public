"""Parsers for the small VnmrJ text files: log, text (title) and sampling.sch (sparse schedule)."""
import datetime
import re

LOG_RE = re.compile(r'^(?P<when>[A-Z][a-z]{2} [A-Z][a-z]{2} +\d{1,2} \d{2}:\d{2}:\d{2} \d{4}): ?(?P<msg>.*)$')
BS_RE = re.compile(r'^BS (\d+) completed$')
FID_WARN_RE = re.compile(r'^FID (\d+): (.*)$')


def _log_time(s):
    try:
        return datetime.datetime.strptime(s, '%a %b %d %H:%M:%S %Y').isoformat()
    except ValueError:
        return None


def parse_log(text):
    """Acquisition log: 'Thu May 23 23:41:13 2024: Experiment started'.

    Returns events (every line except 'BS n completed', which are summarised), the start / end
    times and the final state. Times are spectrometer local time, no time zone."""
    events, unparsed, bs = [], [], []
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        m = LOG_RE.match(line.rstrip('\r'))
        if not m:
            unparsed.append({'line': n, 'text': line})
            continue
        when, msg = _log_time(m.group('when')), m.group('msg').strip()
        b = BS_RE.match(msg)
        if b:
            bs.append((n, when, int(b.group(1))))
            continue
        ev = {'line': n, 'when': when, 'message': msg}
        low = msg.lower()
        if low.startswith('experiment started'):
            ev['event'] = 'started'
        elif low.startswith('acquisition complete'):
            ev['event'] = 'completed'
        elif 'abort' in low:
            ev['event'] = 'aborted'
        elif low.startswith('acquisition halted') or 'halt' in low or 'stopped' in low:
            ev['event'] = 'stopped'
        f = FID_WARN_RE.match(msg)
        if f:
            ev['event'] = ev.get('event', 'warning')
            ev['fid'] = int(f.group(1))
            ev['warning'] = f.group(2)
        elif re.search(r'overflow|error|warning|lost', low):
            ev.setdefault('event', 'warning')
        events.append(ev)
    out = {'events': events, 'event_count': len(events)}
    if bs:
        resets = sum(1 for a, b in zip(bs, bs[1:]) if b[2] <= a[2])
        out['block_size_completions'] = {'count': len(bs), 'first': {'line': bs[0][0], 'when': bs[0][1], 'block': bs[0][2]},
                                         'last': {'line': bs[-1][0], 'when': bs[-1][1], 'block': bs[-1][2]},
                                         'restarts': resets}
    kinds = [e.get('event') for e in events]
    out['started'] = next((e['when'] for e in events if e.get('event') == 'started'), None)
    end = next((e for e in reversed(events) if e.get('event') in ('completed', 'aborted', 'stopped')), None)
    out['ended'] = end['when'] if end else None
    out['final_state'] = end['event'] if end else ('running or interrupted (no completion entry)' if events or bs else None)
    out['warnings'] = [e['message'] for e in events if e.get('event') == 'warning']
    if unparsed:
        out['unparsed_lines'] = unparsed[:50]
    out['has_completion_entry'] = 'completed' in kinds
    return out


def parse_text(text):
    """VnmrJ 'text' file: the experiment title / comment entered by the operator."""
    return {'title': text.strip(), 'lines': len(text.splitlines()), 'empty': not text.strip()}


def parse_sampling_schedule(text):
    """sampling.sch: one sampled grid point per line (one integer per indirect dimension)."""
    rows, bad = [], []
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            rows.append([int(float(t)) for t in line.split()])
        except ValueError:
            bad.append(n)
    ncol = sorted({len(r) for r in rows})
    out = {'points': len(rows), 'columns': ncol, 'schedule': [r[0] if len(r) == 1 else r for r in rows]}
    if rows and ncol == [1]:
        idx = [r[0] for r in rows]
        out['min'], out['max'] = min(idx), max(idx)
        out['sorted'] = idx == sorted(idx)
        out['unique'] = len(set(idx)) == len(idx)
    if bad:
        out['warnings'] = [f'lines not numeric: {bad[:20]}']
    return out
