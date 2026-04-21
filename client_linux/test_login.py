import sys
print('Starting...')
sys.path.insert(0, 'src')
from client import HTTPClient
print('Import OK')
client = HTTPClient('http://localhost:8000', 'test', 'test')
print('Client created')
result = client.login()
print('Login result:', result)
