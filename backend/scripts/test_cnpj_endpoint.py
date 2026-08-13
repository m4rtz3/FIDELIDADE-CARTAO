import httpx

URL = 'http://localhost:8080/api/v1/merchant/auth/cnpj/47960950000121'

with httpx.Client(timeout=10.0) as client:
    resp = client.get(URL)
    print('status', resp.status_code)
    try:
        print(resp.json())
    except Exception:
        print(resp.text)
