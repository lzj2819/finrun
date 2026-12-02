import asyncio
import sys
from pathlib import Path
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'python'))
from finrun_agent.research_v28.__main__ import run
from finrun_agent.model import AgentError
class LiveGateTests(unittest.TestCase):
 def test_unapproved_live_stops_before_model_or_checkpoint(self):
  for marker in (None,'','agent-a27-live-20261025','research27-production',True,{},[]):
   value={'protocol_version':14,'model_mode':'live'}
   if marker is not None:value['live_approval']=marker
   with patch('finrun_agent.research_v28.__main__.DeepSeekModel') as model:
    with self.assertRaises(AgentError) as error:asyncio.run(run(value))
    self.assertEqual(error.exception.code,'RESEARCH_LIVE_APPROVAL_REQUIRED');model.assert_not_called()
 def test_mock_marker_rejected(self):
  with self.assertRaises(AgentError) as error:asyncio.run(run({'protocol_version':14,'model_mode':'mock','live_approval':'research28-production'}))
  self.assertEqual(error.exception.code,'RESEARCH_BOOTSTRAP_INVALID')
 def test_approved_markers_and_mock_reach_exact_bootstrap_validation(self):
  for mode,marker in [('mock',None),('live','research28-production'),('live','agent-a28-reader-live-20261026'),('live','agent-a28-reader-recovery-live-20261026'),('live','agent-a28-reading3-live-20261026')]:
   value={'protocol_version':14,'model_mode':mode}
   if marker:value['live_approval']=marker
   with patch('finrun_agent.research_v28.__main__.validate_agent_bootstrap',side_effect=AgentError('CONTROLLED_BOOTSTRAP')) as validate:
    with self.assertRaises(AgentError) as error:asyncio.run(run(value))
    self.assertEqual(error.exception.code,'CONTROLLED_BOOTSTRAP');self.assertEqual(validate.call_args.args[0],{'protocol_version':2})
