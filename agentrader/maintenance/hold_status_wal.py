"""Keep SQLite WAL/SHM available across gaps between financial writers.

No open transaction, exchange credentials, broker adapter or execution lock.
Stop the connection before an offline restore or cutover.
"""
from contextlib import closing
import os
from pathlib import Path
import signal
import socket
import sqlite3


def main():
    database = Path(os.environ['AGENTRADER_EXECUTION_DATABASE']).resolve(strict=True)
    with closing(sqlite3.connect(database.as_uri() + '?mode=rw', uri=True)) as db:
        db.execute('PRAGMA query_only=ON')
        if db.execute('PRAGMA journal_mode').fetchone() != ('wal',):
            raise ValueError('STATUS_DATABASE_REQUIRES_WAL')
        db.execute('SELECT count(*) FROM sqlite_schema').fetchone()
        address = os.environ['NOTIFY_SOCKET']
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as notification:
            notification.sendto(b'READY=1', '\0' + address[1:] if address.startswith('@') else address)
        while True:
            signal.pause()


if __name__ == '__main__':
    main()
