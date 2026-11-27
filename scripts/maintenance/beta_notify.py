"""Optional configured webhook alert. Never include runtime secrets or DB content."""
import json
import os
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def notify(url, *, opener=None):
    parsed = urlsplit(url)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password:
        return False
    payload = json.dumps({'text':'Agentrader beta: health check or backup failed. Review local service logs.'}).encode()
    try:
        request = Request(url, data=payload, headers={'Content-Type':'application/json'}, method='POST')
        with (opener or build_opener(ProxyHandler({}),NoRedirect())).open(request,timeout=5) as response:
            return 200 <= response.status < 300
    except (OSError, ValueError):
        return False


if __name__ == '__main__':
    url = os.environ.get('AGENTRADER_ALERT_WEBHOOK','')
    result = bool(url) and notify(url)
    print(json.dumps({'status':'ALERT_SENT' if result else 'ALERT_NOT_DELIVERED'}))
    raise SystemExit(0 if result else 1)
