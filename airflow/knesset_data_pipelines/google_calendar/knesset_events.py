"""Sync the Knesset daily agenda (committee / plenum / general events) to a public Google Calendar.

Setup:
1. create a Google Calendar under an organizational account and make it public
2. share it with the service account email (GOOGLE_SERVICE_ACCOUNT_JSON) with "Make changes to events"
3. set GOOGLE_KNESSET_EVENTS_CALENDAR_ID
"""
import datetime
import hashlib
import json
import logging
import re
import time
from collections import defaultdict
from contextlib import contextmanager
from pprint import pprint
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from knesset_data_pipelines import config
from knesset_data_pipelines.get_retry_response_content import get_retry_response_content, is_blocked


TIMEZONE = 'Asia/Jerusalem'
SOURCE = 'knesset-data-pipelines'
# the agenda api key -> hebrew label used as a title fallback
EVENT_TYPES = {
    'CurrentPlenumEvents': 'מליאה',
    'CurrentCommitteeEvents': 'ועדה',
    'CurrentKnsEvents': 'אירוע בכנסת',
}
CANCELED_TITLE_PREFIX = 'מבוטל: '
SYNCED_FIELDS = ['summary', 'description', 'location']


def clean_text(text):
    lines = [re.sub(r'\s+', ' ', line).strip() for line in (text or '').splitlines()]
    return '\n'.join(line for line in lines if line)


def get_event_body(event_type, key, title, description, start_str, canceled=False):
    start = datetime.datetime.strptime(start_str[:19], '%Y-%m-%dT%H:%M:%S')
    end = start + datetime.timedelta(minutes=config.KNESSET_EVENTS_DEFAULT_DURATION_MINUTES)
    return {
        # google event ids allow only base32hex chars (0-9, a-v), hex digest is a subset of that
        'id': hashlib.sha1('|'.join([event_type, key]).encode('utf-8')).hexdigest(),
        'summary': (CANCELED_TITLE_PREFIX if canceled else '') + title,
        'description': description,
        'location': 'הכנסת, ירושלים',
        'start': {'dateTime': start.isoformat(), 'timeZone': TIMEZONE},
        'end': {'dateTime': end.isoformat(), 'timeZone': TIMEZONE},
        'transparency': 'transparent',
        'extendedProperties': {'private': {'source': SOURCE, 'type': event_type}},
    }


def parse_event(event_type, event, key_suffix=''):
    """Convert a committee / general agenda api event to a Google Calendar event body (including a deterministic id)

    Committee events have a link to the committee in the first paragraph and the agenda in the following paragraphs,
    canceled events also have a "meeting is canceled" text after the link. General events don't have a link.
    """
    soup = BeautifulSoup(event.get('EventName') or '', 'html.parser')
    link = soup.find('a')
    paragraphs = soup.find_all('p')
    if link:
        title = clean_text(link.get_text(' '))
        paragraphs = [p for p in paragraphs if not p.find('a')]
    else:
        title = clean_text(paragraphs[0].get_text(' ')) if paragraphs else clean_text(soup.get_text(' '))
        paragraphs = paragraphs[1:]
    title = title.replace('\n', ' ')
    if event_type == 'CurrentKnsEvents':
        title = ': '.join(t for t in [EVENT_TYPES[event_type], title] if t)
    title = title or EVENT_TYPES[event_type]
    agenda = '\n\n'.join(p for p in [clean_text(p.get_text('\n')) for p in paragraphs] if p)
    url = urljoin(config.KNESSET_WEBSITE_URL, link['href']) if link and link.get('href') else None
    # the api has no event id, so we build a stable one, a changed start time is a delete + create
    key = '|'.join([(link.get('href') if link else None) or title, event['EventStart'][:19]]) + key_suffix
    return get_event_body(
        event_type, key, title, '\n\n'.join(p for p in [agenda, url] if p), event['EventStart'],
        canceled=bool(event.get('IsCanceled')),
    )


def parse_plenum_events(rows):
    """The plenum agenda has a row per agenda item, we create a single calendar event per plenum session"""
    sessions = {}
    for row in rows:
        if row.get('startTime'):
            session_key = str(row.get('FK_SessionID') or row['startTime'][:19])
            sessions.setdefault(session_key, []).append(row)
    for session_key, session_rows in sessions.items():
        first = session_rows[0]
        # looks like "הישיבה השמינית, בשעה 11:00"
        session_title = clean_text(first.get('SessionTitleStr') or '').split(',')[0].strip()
        title = ' - '.join(t for t in ['מליאת הכנסת', session_title] if t)
        names = []
        for row in session_rows:
            name = clean_text(row.get('Name') or '').replace('\n', ' ')
            if name and name not in names:
                names.append(name)
        description = '\n'.join(f'{i}. {name}' for i, name in enumerate(names, 1))
        yield get_event_body('CurrentPlenumEvents', session_key, title, description, first['startTime'])


def parse_agenda(data, date):
    """Convert the agenda api response of a single date to Google Calendar event bodies"""
    events = list(parse_plenum_events(data.get('CurrentPlenumEvents') or []))
    ids = set()
    for event_type in ['CurrentCommitteeEvents', 'CurrentKnsEvents']:
        for event in data.get(event_type) or []:
            if event.get('EventStart'):
                body = parse_event(event_type, event)
                # the same committee can have more than one meeting at the same time
                num = 1
                while body['id'] in ids:
                    num += 1
                    body = parse_event(event_type, event, key_suffix=f'|{num}')
                ids.add(body['id'])
                events.append(body)
            else:
                logging.warning(f'unexpected {event_type} event, skipping: {event}')
    for event in events:
        # make sure the api understood the requested date
        if event['start']['dateTime'][:10] != date.isoformat():
            raise Exception(f'requested agenda for {date} but got an event for {event["start"]["dateTime"]}')
    return events


def parse_index_dates(data, from_date, to_date):
    """Get the dates in the range (inclusive) which have at least one event according to the index"""
    dates = set()
    for row in data.get('Table') or []:
        try:
            date = datetime.datetime.strptime(row['start'][:10], '%Y-%m-%d').date()
        except (KeyError, TypeError, ValueError):
            continue
        # title looks like "plm1|cmt1|evt0" - flags for plenum / committees / other events
        has_events = any(flag.endswith('1') for flag in (row.get('title') or '').split('|'))
        if has_events and from_date <= date <= to_date:
            dates.add(date)
    return sorted(dates)


def fetch_index_dates(from_date, to_date):
    url = config.KNESSET_EVENTS_INDEX_API_URL.format(date=from_date.strftime('%Y-%m-%d'))
    content = get_retry_response_content(
        url, None, None, None, retry_num=1, num_retries=10, seconds_between_retries=10
    )
    return parse_index_dates(json.loads(content), from_date, to_date)


def post_json(url, body, num_retries=10, seconds_between_retries=10):
    """POST with retries, same proxy and blocking detection as get_retry_response_content (which only supports GET)"""
    proxies = {}
    if config.DATASERVICE_HTTP_PROXY:
        proxies['https'] = proxies['http'] = config.DATASERVICE_HTTP_PROXY
    for retry_num in range(1, num_retries + 1):
        try:
            response = requests.post(url, json=body, timeout=60, proxies=proxies)
            response.raise_for_status()
            if is_blocked(response.text):
                raise Exception(f'request seems to be blocked: {url}')
            return response.json()
        except Exception as e:
            if retry_num >= num_retries:
                raise
            logging.warning(f'{url} {body}: {e!r}, retry {retry_num} / {num_retries}')
            time.sleep(seconds_between_retries)


def fetch_date_events(date):
    # the website sends the current time in UTC, noon UTC is the same date in Israel
    data = post_json(config.KNESSET_EVENTS_AGENDA_API_URL, {
        'SelectedDate': f'{date.isoformat()}T10:00:00.000Z',
        'SelectedMonth': None,
        'SelectedYear': None,
    })
    events = parse_agenda(data, date)
    if not events:
        logging.warning(f'no events for {date} although the date appears in the index')
    return events


@contextmanager
def get_google_calendar_service():
    from google.oauth2 import service_account
    from googleapiclient.discovery import build
    with config.get_google_service_account_json_file_name() as service_account_json_file_name:
        credentials = service_account.Credentials.from_service_account_file(
            service_account_json_file_name, scopes=['https://www.googleapis.com/auth/calendar.events']
        )
        yield build('calendar', 'v3', credentials=credentials, cache_discovery=False)


def iterate_calendar_events(service, calendar_id, time_min, time_max):
    page_token = None
    while True:
        res = service.events().list(
            calendarId=calendar_id, timeMin=time_min, timeMax=time_max, timeZone=TIMEZONE,
            # deleted events keep their id, so we need to see them to be able to restore them
            showDeleted=True, singleEvents=True, maxResults=2500, pageToken=page_token,
        ).execute()
        yield from res.get('items', [])
        page_token = res.get('nextPageToken')
        if not page_token:
            break


def is_changed(existing, body):
    if existing.get('status') == 'cancelled':
        return True
    if any((existing.get(field) or '') != (body.get(field) or '') for field in SYNCED_FIELDS):
        return True
    return any(
        (existing.get(field) or {}).get('dateTime', '')[:19] != body[field]['dateTime'][:19]
        for field in ['start', 'end']
    )


def sync(service, calendar_id, events, from_date, to_date, stats, dry_run=False):
    """Make the calendar match the given events for the given dates range (inclusive)

    Only events which were created by this pipeline are updated / deleted.
    """
    # google requires a time zone offset in timeMin / timeMax, we use a wider range in UTC and filter by the local
    # start date, this also skips events of the previous day which end after midnight
    time_min = f'{(from_date - datetime.timedelta(days=1)).isoformat()}T00:00:00Z'
    time_max = f'{(to_date + datetime.timedelta(days=2)).isoformat()}T00:00:00Z'
    existing_events = {}
    for event in iterate_calendar_events(service, calendar_id, time_min, time_max):
        if event.get('status') == 'cancelled':
            # only used to restore an event which was deleted and then returned to the agenda
            existing_events[event['id']] = event
        elif ((event.get('extendedProperties') or {}).get('private') or {}).get('source') == SOURCE:
            # start time is in the Knesset time zone because we list the events with timeZone param
            start_date = ((event.get('start') or {}).get('dateTime') or '')[:10]
            if from_date.isoformat() <= start_date <= to_date.isoformat():
                existing_events[event['id']] = event
    for body in events:
        body = dict(body, status='confirmed')
        existing = existing_events.pop(body['id'], None)
        if existing is None:
            stats['inserted'] += 1
            if not dry_run:
                service.events().insert(calendarId=calendar_id, body=body).execute()
        elif is_changed(existing, body):
            stats['updated'] += 1
            if not dry_run:
                service.events().update(calendarId=calendar_id, eventId=body['id'], body=body).execute()
        else:
            stats['unchanged'] += 1
    # whatever is left was removed from the Knesset agenda (or its start time was changed)
    for event_id, existing in existing_events.items():
        if existing.get('status') != 'cancelled':
            stats['deleted'] += 1
            if not dry_run:
                service.events().delete(calendarId=calendar_id, eventId=event_id).execute()


def main(days=None, from_date=None, dry_run=False):
    days = int(days) if days else config.KNESSET_EVENTS_SYNC_DAYS
    if from_date:
        from_date = datetime.datetime.strptime(from_date, '%Y-%m-%d').date()
    else:
        from_date = datetime.datetime.utcnow().date()
    to_date = from_date + datetime.timedelta(days=days - 1)
    stats = defaultdict(int)
    # fetch everything before changing the calendar, a failed fetch must not cause events to be deleted
    events = {}
    for date in fetch_index_dates(from_date, to_date):
        for event in fetch_date_events(date):
            events[event['id']] = event
        stats['fetched_days'] += 1
    stats['fetched_events'] = len(events)
    if dry_run and not config.GOOGLE_KNESSET_EVENTS_CALENDAR_ID:
        pprint(list(events.values()))
    else:
        assert config.GOOGLE_KNESSET_EVENTS_CALENDAR_ID, 'missing GOOGLE_KNESSET_EVENTS_CALENDAR_ID'
        with get_google_calendar_service() as service:
            sync(service, config.GOOGLE_KNESSET_EVENTS_CALENDAR_ID, events.values(), from_date, to_date, stats,
                 dry_run=dry_run)
    pprint(dict(stats))
