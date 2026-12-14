from __future__ import annotations

import errno
import os
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

from database import browser_bridge_settings as pairing
from database.browser_bridge_port_settings import (
    BridgePortPreferences as Pref, candidate_ports, load_bridge_port_preferences,
    save_bridge_port_preferences, validate_port,
)
from browser_integration import streamlit_runtime as runtime


class BridgePortPreferencesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.old_path = pairing.DB_PATH
        pairing.DB_PATH = Path(self.temp.name) / 'applications.db'
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(setattr, pairing, 'DB_PATH', self.old_path)

    def test_default_and_remembered_port(self):
        self.assertEqual(load_bridge_port_preferences(), Pref())
        save_bridge_port_preferences(Pref(), 8766)
        p = load_bridge_port_preferences()
        self.assertEqual(p, Pref(8765, True, 8766))
        self.assertEqual(candidate_ports(p)[0], 8766)
        self.assertEqual(candidate_ports(p, remember=False)[0], 8765)

    def test_range_bounds_and_strict_mode(self):
        for port in (1, 8765, 65530, 65535):
            ports = candidate_ports(Pref(port, True))
            self.assertEqual(len(ports), 11)
            self.assertEqual(len(set(ports)), 11)
            self.assertEqual(ports[0], port)
            self.assertTrue(all(1 <= p <= 65535 for p in ports))
        self.assertEqual(candidate_ports(Pref(8765, False, 8766)), [8765])
        for bad in (0, 65536, -1, True, '8765', 1.5):
            with self.assertRaises(ValueError):
                validate_port(bad)

    def test_preferences_do_not_change_pairing_token(self):
        token = pairing.get_or_create_browser_bridge_token()
        save_bridge_port_preferences(Pref(9000, False), 9000)
        self.assertEqual(pairing.get_or_create_browser_bridge_token(), token)
        self.assertEqual(load_bridge_port_preferences(), Pref(9000, False, 9000))
        with self.assertRaises(ValueError):
            save_bridge_port_preferences(Pref(9000, False), 9001)
        self.assertEqual(load_bridge_port_preferences(), Pref(9000, False, 9000))

    def test_actual_socket_conflict_and_fallback(self):
        # Occupy an ephemeral loopback port without touching any real application.
        with socket.socket() as blocker:
            if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
                blocker.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            blocker.bind(('127.0.0.1', 0))
            blocker.listen()
            port = blocker.getsockname()[1]
            result = runtime._start_for_preferences(Pref(port), remember=False)
            try:
                self.assertNotEqual(result.port, port)
                self.assertIn(result.port, candidate_ports(Pref(port)))
                self.assertEqual(result.host, '127.0.0.1')
                self.assertTrue(result.is_alive)
            finally:
                result.stop()
            with self.assertRaises(OSError):
                runtime._start_for_preferences(Pref(port, False), remember=False)

    def test_non_bind_error_not_retried(self):
        with patch.object(runtime, 'start_browser_bridge_runtime', side_effect=OSError(errno.EIO, 'test')) as start:
            with self.assertRaises(OSError):
                runtime._start_for_preferences(Pref(), remember=False)
            start.assert_called_once()

    def test_windows_reserved_and_occupied_errors(self):
        for code in (errno.EADDRINUSE, errno.EACCES, 10013, 10048):
            with self.subTest(code=code):
                with patch.object(runtime, 'start_browser_bridge_runtime', side_effect=[OSError(code, 'test'), Mock(port=8766)]) as start:
                    self.assertEqual(runtime._start_for_preferences(Pref(), remember=False).port, 8766)
                    self.assertEqual(start.call_count, 2)

    def test_exhausted_ports_are_bounded(self):
        with patch.object(runtime, 'start_browser_bridge_runtime', side_effect=OSError(errno.EADDRINUSE, 'test')) as start:
            with self.assertRaisesRegex(OSError, 'No available local bridge port'):
                runtime._start_for_preferences(Pref(), remember=False)
            self.assertEqual(start.call_count, 11)

    def test_environment_validation(self):
        with patch.dict(os.environ, {runtime.PORT_ENV: '9090'}):
            self.assertEqual(runtime._configured_bridge_port(), 9090)
        with patch.dict(os.environ, {runtime.PORT_ENV: 'bad'}):
            with self.assertRaises(ValueError):
                runtime._configured_bridge_port()

    def _switch(self, resource, preferred, fallback, new=None, failure=None, persist_failure=None):
        with patch.dict(os.environ, {runtime.PORT_ENV: ''}), \
             patch.object(runtime.streamlit_runtime, 'exists', return_value=True), \
             patch.object(runtime, 'ensure_streamlit_browser_bridge', return_value=resource), \
             patch.object(runtime, '_start_for_preferences', return_value=new, side_effect=failure), \
             patch.object(runtime, 'save_bridge_port_preferences', side_effect=persist_failure) as save:
            result = runtime.reconfigure_streamlit_browser_bridge(preferred, fallback)
            save.assert_called_once_with(Pref(preferred, fallback), new.port)
            return result

    def test_live_switch_stops_old_only_after_success(self):
        old = Mock(is_alive=True, port=8765, token='test-token')
        new = Mock(is_alive=True, port=9000, token='test-token')
        res = runtime.StreamlitBrowserBridgeResource(old)
        self.assertIs(self._switch(res, 9000, False, new=new).runtime, new)
        self.assertEqual(res.preferences, Pref(9000, False, 9000))
        old.stop.assert_called_once()
        new.stop.assert_not_called()

    def test_failed_switch_retains_old(self):
        old = Mock(is_alive=True, port=8765)
        res = runtime.StreamlitBrowserBridgeResource(old)
        with self.assertRaises(OSError):
            self._switch(res, 9000, False, failure=OSError('occupied'))
        self.assertIs(res.runtime, old)
        old.stop.assert_not_called()

    def test_persistence_failure_stops_new_and_retains_old(self):
        old = Mock(is_alive=True, port=8765)
        new = Mock(is_alive=True, port=9000)
        res = runtime.StreamlitBrowserBridgeResource(old)
        with self.assertRaises(OSError):
            self._switch(res, 9000, False, new=new, persist_failure=OSError('disk'))
        new.stop.assert_called_once()
        old.stop.assert_not_called()
        self.assertIs(res.runtime, old)

    def test_same_port_does_not_restart(self):
        old = Mock(is_alive=True, port=8765, token='test-token')
        with patch.object(runtime, 'start_browser_bridge_runtime') as start:
            self.assertIs(runtime._start_for_preferences(Pref(8765), remember=False, current=old), old)
            start.assert_not_called()

    def test_switch_preserves_token(self):
        old = Mock(is_alive=True, port=8765, token='test-token')
        with patch.object(runtime, 'start_browser_bridge_runtime') as start:
            runtime._start_for_preferences(Pref(9000), remember=False, current=old)
            start.assert_called_once_with(port=9000, token='test-token')

    def test_startup_remembers_successful_fallback(self):
        startup = getattr(runtime._cached_browser_bridge_resource, '__wrapped__', runtime._cached_browser_bridge_resource)
        new = Mock(is_alive=True, port=8766)
        with patch.dict(os.environ, {runtime.PORT_ENV: ''}),              patch.object(runtime, '_start_for_preferences', return_value=new) as start:
            resource = startup()
            self.assertTrue(resource.running)
            start.assert_called_once_with(Pref(), remember=True)
            self.assertEqual(load_bridge_port_preferences(), Pref(8765, True, 8766))
            self.assertEqual(resource.preferences, Pref(8765, True, 8766))

    def test_environment_startup_is_strict_and_does_not_replace_preference(self):
        startup = getattr(runtime._cached_browser_bridge_resource, '__wrapped__', runtime._cached_browser_bridge_resource)
        save_bridge_port_preferences(Pref(9000, False), 9000)
        new = Mock(is_alive=True, port=9100)
        with patch.dict(os.environ, {runtime.PORT_ENV: '9100'}),              patch.object(runtime, '_start_for_preferences', return_value=new) as start:
            resource = startup()
            self.assertTrue(resource.environment_override)
            start.assert_called_once_with(Pref(9100, False), remember=True)
            self.assertEqual(load_bridge_port_preferences(), Pref(9000, False, 9000))

    def test_failed_startup_exposes_error_for_retry(self):
        startup = getattr(runtime._cached_browser_bridge_resource, '__wrapped__', runtime._cached_browser_bridge_resource)
        with patch.dict(os.environ, {runtime.PORT_ENV: ''}),              patch.object(runtime, '_start_for_preferences', side_effect=OSError('occupied')):
            resource = startup()
            self.assertFalse(resource.running)
            self.assertIn('occupied', resource.error)

    def test_environment_override_blocks_ui_switch(self):
        resource = runtime.StreamlitBrowserBridgeResource(None, environment_override=True)
        with patch.object(runtime.streamlit_runtime, 'exists', return_value=True), \
             patch.object(runtime, 'ensure_streamlit_browser_bridge', return_value=resource), \
             patch.object(runtime, '_start_for_preferences') as start:
            with self.assertRaises(RuntimeError):
                runtime.reconfigure_streamlit_browser_bridge(9000, False)
            start.assert_not_called()


if __name__ == '__main__':
    unittest.main()
