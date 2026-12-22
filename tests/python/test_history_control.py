"""Offline service lifecycle and public directory regression tests."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import company_directory as directory
import history_services as app
import history_control as control
from filing_worker_control import FilingWorker, exclusive


class DirectoryTests(unittest.TestCase):
    def test_filters_market_and_preserves_zeros(self):
        rows = dict(stockList=[
            dict(code='000001', zwjc='平安银行', category='A股', pinyin='PAYH', orgId='private'),
            dict(code='000002', zwjc='万科', category='B股'),
            dict(code='123456', zwjc='无效', category='A股'),
            dict(code='00700', zwjc='腾讯控股', category='港股', pinyin='txkg'),
            dict(code='00701', zwjc='异常\n行', category='港股')])
        self.assertEqual(directory.parse('CN', rows), [['000001', '平安银行', 'payh']])
        self.assertEqual(directory.parse('HK', rows), [['00700', '腾讯控股', 'txkg']])

    def test_us_mapping_uses_field_names(self):
        rows = dict(fields=['ticker', 'exchange', 'name'], data=[
            ['ABC', 'Nasdaq', 'ABC Company'], ['XYZ', 'OTC', 'XYZ Company'],
            ['BAD/URL', 'NYSE', 'ABC'], ['BRK-B', 'NYSE', 'Berkshire']])
        self.assertEqual(directory.parse('US', rows), [['ABC','ABC Company',''],['BRK-B','Berkshire','']])

    def test_keep_last_good_market_after_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            old = {'updated': 1, 'rows': [['600519','贵州茅台','gzmt']]}
            (root / 'companies.json').write_text(json.dumps({'CN':old,'HK':old}))
            def fetch(market):
                if market == 'CN':
                    raise OSError('private network error')
                return [] if market == 'HK' else [['A'+str(i), 'Company', ''] for i in range(120)]
            with patch.object(directory, 'download', side_effect=fetch):
                result = directory.summary(root, refresh=True)
            self.assertEqual(result['CN']['state'], 'stale')
            self.assertEqual(result['US']['count'], 120)
            self.assertEqual(directory.read(root)['HK'], old)
            self.assertEqual(directory.read(root)['CN'], old)
            self.assertNotIn('private', str(result))


class ControlTests(unittest.TestCase):
    def test_worker_lock_excludes_duplicates_and_uses_instance_stop(self):
        with tempfile.TemporaryDirectory() as tmp, patch('filing_worker_control.ROOT', Path(tmp)):
            worker = FilingWorker('queue', 'evidence', 'pdf')
            with worker.watch() as current:
                self.assertEqual(worker.state(), 'ready')
                self.assertEqual(FilingWorker('queue','another','pdf').state(), 'conflict')
                self.assertFalse(FilingWorker('queue','another','pdf').stop(0))
                with exclusive(worker.lock) as free:
                    self.assertFalse(free)
                with patch('subprocess.Popen') as launch:
                    self.assertEqual(worker.start(), 'ready')
                    launch.assert_not_called()
                self.assertFalse(worker.stopping(current))
                worker.stop(0)
                self.assertTrue(worker.stopping(current))
            self.assertEqual(worker.state(), 'stopped')
            with worker.watch() as second:
                self.assertFalse(worker.stopping(second))

    def test_no_cross_role_operations(self):
        cfg = {'runtime_container_id':'a'*64}
        info = {'id':'a'*64, 'labels':{'io.finrun.service':'postgres'}, 'state':{'Running':True}}
        with patch.object(control.base,'_owned',return_value=info), patch.object(control.base,'_docker') as docker:
            with self.assertRaisesRegex(control.base.ServiceError, 'OWNERSHIP'):
                control.halt(cfg, 'runtime')
            docker.assert_not_called()

    def test_active_task_does_not_stop_any_services(self):
        with patch.object(control, 'container', return_value={'state':{'Running':True}}), \
             patch.object(control, 'resume'), patch.object(control, 'halt') as halt, \
             patch.object(control, 'stop_worker') as stop, \
             patch.object(control.base, '_idle', side_effect=control.base.ServiceError('RUNTIME_NOT_IDLE')):
            with self.assertRaisesRegex(control.base.ServiceError, 'NOT_IDLE'):
                control.stop(app, {}, False)
            halt.assert_not_called()
            stop.assert_not_called()

    def test_not_ready_just_because_health_is_good(self):
        cfg = {'runtime_url':'http://127.0.0.1:8080','directory_mounted':True,
               'data_image_id':'a','runtime_image_id':'a','postgres_image_id':'a'}
        with patch.object(app,'service_status',return_value={'ready':True,'state':'ready'}), \
             patch.object(control,'docker_ready',return_value=True), \
             patch.object(control,'container',return_value={'state':{'Running':True},'image':'a'}), \
             patch.object(control,'healthy',side_effect=[True,False]), \
             patch.object(control,'image_version',return_value='unknown'), \
             patch.object(directory,'summary',return_value={}):
            out=control.status(app,cfg)
        self.assertFalse(out['ready'])
        self.assertFalse(out['fully_ready'])
        self.assertEqual(out['services']['data'],'not_ready')

    def test_image_manifest_detects_drift(self):
        sample = {'image_id':'img','source_sha256':{'entry':'one'}}
        with patch.object(control,'manifests',return_value=[sample]), \
                patch.object(control.build_runtime_image,'build_inputs',return_value={'entry':'two'}):
            self.assertEqual(control.image_version('runtime','img'),'outdated')
            self.assertEqual(control.image_version('runtime','other'),'unknown')

    def test_rollback_restores_old_runtime_after_failed_health(self):
        cfg = {'containers':['original'], 'runtime_container_id':'original', 'data_container_id':'data'}
        target = dict(cfg)
        service = MagicMock()
        def start_bad_runtime(settings):
            settings['runtime_container_id']='replacement'
            raise control.base.ServiceError('HISTORY_RUNTIME_NOT_READY')
        service.runtime.side_effect = start_bad_runtime
        with patch.object(control,'require_idle'), patch.object(control,'halt'), \
             patch.object(control,'resume') as resume, patch.object(control.base,'_save') as save, \
             patch.object(control.base,'_stop_remove') as remove:
            with self.assertRaisesRegex(control.base.ServiceError, 'NOT_READY'):
                control.replace_services(service,cfg,target,False)
            save.assert_called_once_with(cfg)
            remove.assert_called_once_with('replacement',target)
            resume.assert_called_with(cfg,'runtime')
