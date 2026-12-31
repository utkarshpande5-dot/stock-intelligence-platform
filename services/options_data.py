"""Load complete end-of-day derivatives reports through the existing archive client."""

from datetime import date
from services.feed import BASE
from services.options import read_fo, ban_list, update_options

ARCHIVES = (BASE, "https://archives.nseindia.com/content/")


def closing_report(feed, day):
    for root in ARCHIVES:
        try:
            data = feed.get(
                root + f"fo/BhavCopy_NSE_FO_0_0_0_{day:%Y%m%d}_F_0000.csv.zip"
            )
            return read_fo(data, day)
        except Exception:
            continue
    raise ValueError("No validated option close")


def restrictions(feed, day):
    for root in ARCHIVES:
        try:
            values = ban_list(feed.get(root + "fo/fo_secban.csv"), day)
            if values is not None:
                return values
        except Exception:
            continue
    return None


def daily_book(feed, prior, day, cash, events):
    return update_options(
        prior,
        day,
        cash,
        lambda d: closing_report(feed, d),
        lambda d: restrictions(feed, d),
        events,
    )
