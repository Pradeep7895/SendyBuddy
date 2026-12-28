"""Conservative parsing of timezone markers in untrusted meeting text."""
import re
from datetime import timedelta, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo, available_timezones


@lru_cache(maxsize=1)
def zone_names():
    return {name.casefold(): name for name in available_timezones()}


def meeting_zone(text, default):
    offset_pattern = r"(?:\b(?:UTC|GMT)|\b\d{1,2}:\d{2})\s*([+-])(\d{2}):?(\d{2})\b"
    offsets = re.findall(offset_pattern, text, re.I)
    without_offsets = re.sub(offset_pattern, ' ', text, flags=re.I)
    if re.search(r'(?:\bUTC|\bGMT|\b\d{1,2}:\d{2})\s*[+-]\d', without_offsets, re.I):
        raise ValueError('Malformed UTC offset.')
    names = re.findall(r"\b[A-Za-z_]+/[A-Za-z_]+(?:/[A-Za-z_]+)?\b", without_offsets)
    abbr = re.findall(r"\b(?:UTC|GMT|IST|[ECMP][DS]T|CET|CEST|BST|JST|[A-Z]{1,2}EST|[A-Z]{1,2}DST)\b", without_offsets, re.I)
    if any(a.upper() not in {'UTC', 'GMT'} for a in abbr):
        raise ValueError('Use an IANA timezone or an explicit UTC offset.')
    trailing = re.findall(r"\b\d{1,2}:\d{2}\s+([A-Za-z]{2,6})\b", without_offsets)
    ordinary = {'am', 'pm', 'on', 'at', 'for', 'to', 'and', 'with', 'please', 'local', 'monday', 'friday', 'today'}
    for word in trailing:
        if word.casefold() not in ordinary and word.upper() not in {'UTC', 'GMT'} and not any(n.casefold().startswith(word.casefold() + '/') for n in names):
            raise ValueError('Unknown timezone marker.')
    candidates = []
    for sign, hours, minutes in offsets:
        h, m = int(hours), int(minutes)
        if h > 14 or m > 59 or (h == 14 and m):
            raise ValueError('Invalid UTC offset.')
        candidates.append(timezone(timedelta(minutes=(h * 60 + m) * (1 if sign == '+' else -1))))
    candidates.extend(ZoneInfo(zone_names().get(name.casefold(), name)) for name in names)
    if abbr:
        candidates.append(timezone.utc)
    distinct = {str(z): z for z in candidates}
    if len(distinct) > 1:
        raise ValueError('Multiple timezone markers require clarification.')
    return next(iter(distinct.values()), ZoneInfo(default))
