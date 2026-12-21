import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import sys
from threading import Thread
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import history_services


class HistoryServiceStatusTests(unittest.TestCase):
    config = {'runtime_url': 'http://127.0.0.1:8080'}

    def test_probe_runtime_and_execution_separately(self):
        for status, ready, backend, expected in [
            (200, True, 'available', 'ready'),
            (503, False, 'available', 'not_ready'),
            (200, True, 'unavailable', 'degraded'),
            (200, 'true', 'available', 'invalid_health'),
            (200, True, None, 'invalid_health'),
            (302, True, 'available', 'invalid_health'),
        ]:
            with self.subTest(expected=expected), patch('http.client.HTTPConnection') as connect:
                conn = connect.return_value
                response = conn.getresponse.return_value
                response.status = status
                response.read.return_value = json.dumps(dict(
                    ready=ready, execution_backend=backend, execution_error='private'
                )).encode()
                result = history_services.service_status(self.config)
                conn.request.assert_called_once_with('GET', '/healthz')
                conn.close.assert_called_once()
                self.assertTrue(result['http_reachable'])
                self.assertEqual(result['state'], expected)
                self.assertEqual(result['ready'], expected == 'ready')
                self.assertNotIn('private', str(result))

    def test_config_does_not_prove_readiness(self):
        with patch('http.client.HTTPConnection') as connect:
            connect.return_value.request.side_effect = ConnectionRefusedError()
            result = history_services.service_status(self.config)
            self.assertEqual(result['state'], 'unreachable')
            self.assertFalse(result['ready'])
            self.assertFalse(result['http_reachable'])

    def test_local_http_response_and_invalid_body(self):
        class Health(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200 if self.path == '/healthz' else 404)
                self.end_headers()
                self.wfile.write(self.server.payload)

            def log_message(self, *_args):
                pass

        with HTTPServer(('127.0.0.1', 0), Health) as server:
            server.timeout = 3
            config = dict(runtime_url=f'http://127.0.0.1:{server.server_port}')
            for payload, expected in [
                (b'{"ready":true,"execution_backend":"available"}', 'ready'),
                (b'<html>unrelated</html>', 'invalid_health'),
                (b'{"ready":true,"execution_backend":"available"}' + b' ' * 8192, 'invalid_health'),
            ]:
                server.payload = payload
                thread = Thread(target=server.handle_request)
                thread.start()
                try:
                    self.assertEqual(history_services.service_status(config)['state'], expected)
                finally:
                    thread.join()

    def test_skip_cleaned_and_reject_nonlocal_address(self):
        with patch('http.client.HTTPConnection') as connect:
            result = history_services.service_status(dict(self.config, cleaned=True))
            self.assertEqual(result['state'], 'cleaned')
            with self.assertRaises(history_services.base.ServiceError):
                history_services.service_status({'runtime_url': 'http://example.org:8080'})
            connect.assert_not_called()
