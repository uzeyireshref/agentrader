from fastapi.responses import JSONResponse
from agentrader.shared.error_records import capture_error


def error_response(code, status):
    capture_error(code)
    return JSONResponse({'error': {'code': code}}, status_code=status)
