import click


@click.group()
def google_calendar():
    pass


@google_calendar.command()
@click.option('--days', type=int, help='number of days ahead to sync, starting from --from-date')
@click.option('--from-date', help='YYYY-MM-DD, defaults to today')
@click.option('--dry-run', is_flag=True, help='do not change the calendar, without a calendar id just print the events')
def knesset_events(**kwargs):
    """Sync the Knesset agenda events to a public Google Calendar"""
    from .knesset_events import main
    main(**kwargs)
