import os
import tempfile
from contextlib import contextmanager


KNESSET_DATA_PIPELINES_AIRFLOW_ROOT_DIR = os.environ.get('KNESSET_DATA_PIPELINES_AIRFLOW_ROOT_DIR')
if not KNESSET_DATA_PIPELINES_AIRFLOW_ROOT_DIR:
    KNESSET_DATA_PIPELINES_AIRFLOW_ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

KNESSET_DATA_PIPELINES_ROOT_DIR = os.environ.get('KNESSET_DATA_PIPELINES_ROOT_DIR')
if not KNESSET_DATA_PIPELINES_ROOT_DIR:
    KNESSET_DATA_PIPELINES_ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

KNESSET_PIPELINES_DATA_PATH = os.environ.get('KNESSET_PIPELINES_DATA_PATH')
if not KNESSET_PIPELINES_DATA_PATH:
    KNESSET_PIPELINES_DATA_PATH = os.path.join(KNESSET_DATA_PIPELINES_ROOT_DIR, 'data')

KNESSET_LOAD_FROM_URL = os.environ.get('KNESSET_LOAD_FROM_URL') == 'yes'
DATASERVICE_LOAD_FROM_URL = os.environ.get('DATASERVICE_LOAD_FROM_URL') == 'yes'
KNESSET_DATASERVICE_INCREMENTAL = os.environ.get('KNESSET_DATASERVICE_INCREMENTAL') == 'yes'

KNESSET_DATA_OUTPUT_SUFFIX = os.environ.get('KNESSET_DATA_OUTPUT_PREFIX', '')

SERVICE_URLS = {
    # these are the new old apis
    'laws': "http://knesset.gov.il/Odata_old/LawsData.svc",
    'members': "http://knesset.gov.il/Odata_old/KnessetMembersData.svc",
    'committees': "http://knesset.gov.il/Odata_old/CommitteeScheduleData.svc",
    'api': 'https://knesset.gov.il/Odata/ParliamentInfo.svc/',
    # these services use the old urls
    'bills': "http://knesset.gov.il/KnessetOdataService/BillsData.svc",
    'final_laws': "http://knesset.gov.il/KnessetOdataService/FinalLawsData.svc",
    'votes': "https://knesset.gov.il/Odata/Votes.svc",
    'messages': "http://knesset.gov.il/KnessetOdataService/KnessetMessagesData.svc",
    'mmm': "http://knesset.gov.il/KnessetOdataService/MMMData.svc",
    'lobbyists': "http://knesset.gov.il/Odata/Lobbyists.svc",
}
DEFAULT_REQUEST_TIMEOUT_SECONDS = 360

SERVICE_URLS_V4 = {
    'api': 'https://knesset.gov.il/OdataV4/ParliamentInfo/',
}
DEFAULT_REQUEST_TIMEOUT_SECONDS_V4 = 900

PGSQL_USER = os.environ.get('PGSQL_USER', 'postgres')
PGSQL_PASSWORD = os.environ.get('PGSQL_PASSWORD', '123456')
PGSQL_HOST = os.environ.get('PGSQL_HOST', 'localhost')
PGSQL_PORT = os.environ.get('PGSQL_PORT', '5432')
PGSQL_DB = os.environ.get('PGSQL_DB', 'postgres')

GOOGLE_SERVICE_ACCOUNT_JSON = os.environ.get('GOOGLE_SERVICE_ACCOUNT_JSON')
GOOGLE_COMMITTEE_MEETING_PROTOCOLS_DRIVE_ID = os.environ.get('GOOGLE_COMMITTEE_MEETING_PROTOCOLS_DRIVE_ID') or '0ABsWRQoKW8czUk9PVA'
GOOGLE_COMMITTEE_MEETING_PROTOCOLS_FOLDER_ID = os.environ.get('GOOGLE_COMMITTEE_MEETING_PROTOCOLS_FOLDER_ID') or '1Nd4HwN_qx2eYnTRdPSXSJ8t036-EGp-3'

# public calendar which the service account can edit, see google_calendar/knesset_events.py
GOOGLE_KNESSET_EVENTS_CALENDAR_ID = os.environ.get('GOOGLE_KNESSET_EVENTS_CALENDAR_ID')
# POST with json body {"SelectedDate": "2026-11-29T10:00:00.000Z", "SelectedMonth": null, "SelectedYear": null}
# returns the agenda of that date: CurrentPlenumEvents / CurrentCommitteeEvents / CurrentKnsEvents
KNESSET_EVENTS_AGENDA_API_URL = os.environ.get('KNESSET_EVENTS_AGENDA_API_URL') or 'https://knesset.gov.il/WebSiteApi/knessetapi/KnessetMainEvents/GetEventsAgendaToday'
# GET, returns {"Table": [{"start": "2026-11-25", "title": "plm1|cmt1|evt0"}, ...]} for all dates which have events
# the SelectedDate param is required but doesn't affect the response
KNESSET_EVENTS_INDEX_API_URL = os.environ.get('KNESSET_EVENTS_INDEX_API_URL') or 'https://knesset.gov.il/WebSiteApi/knessetapi/KnessetMainEvents/GetAllEvents/5?SelectedDate={date}&SelectedMonth=&SelectedYear='
# how many days ahead to sync, only dates which appear in the index are fetched
KNESSET_EVENTS_SYNC_DAYS = int(os.environ.get('KNESSET_EVENTS_SYNC_DAYS') or '60')
# the agenda api doesn't have an end time
KNESSET_EVENTS_DEFAULT_DURATION_MINUTES = int(os.environ.get('KNESSET_EVENTS_DEFAULT_DURATION_MINUTES') or '120')
KNESSET_WEBSITE_URL = os.environ.get('KNESSET_WEBSITE_URL') or 'https://main.knesset.gov.il'

DATASERVICE_HTTP_PROXY = os.environ.get('DATASERVICE_HTTP_PROXY')

AIRFLOW_DEFAULT_EMAILS = [e.strip() for e in (os.environ.get('AIRFLOW_DEFAULT_EMAILS') or '').split(',') if e.strip()]

@contextmanager
def get_google_service_account_json_file_name():
    with tempfile.NamedTemporaryFile('w', suffix='.json') as f:
        f.write(GOOGLE_SERVICE_ACCOUNT_JSON)
        f.flush()
        yield f.name
