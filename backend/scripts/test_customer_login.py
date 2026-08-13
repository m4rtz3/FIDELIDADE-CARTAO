import os
import sys
import httpx

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

BASE = 'http://localhost:8080/api/v1/customer/auth'
PHONE = '+5511961943404'
NAME = 'Test User'

with httpx.Client(timeout=10.0) as client:
    try:
        resp = client.post(f'{BASE}/login', json={'phone_e164': PHONE, 'display_name': NAME})
        print('status:', resp.status_code)
        try:
            print(resp.json())
        except Exception:
            print(resp.text)
    except Exception as e:
        print('request failed:', repr(e))
