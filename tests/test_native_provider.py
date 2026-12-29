"""Run against Hermes's installed public ABC; skip when Hermes is absent."""
import base64
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).parents[1]/'plugin'))
try:
 from ownmachine.provider import OwnMachineBackend
except ModuleNotFoundError:
 OwnMachineBackend=None
from ownmachine.config import Config
from ownmachine.transport import TransportError

class FakeTransport:
 def __init__(self):
  names=['get_desktop_state','get_window_state','list_windows','list_apps','click','type_text',
         'press_key','hotkey','scroll','start_session','end_session','bring_to_front','launch_app','set_value']
  self.tools={n:{'properties':{'session':{}}} for n in names}
  self.tools['click']['properties'].update(capture_id={},button={},count={})
  self.calls=[];self.fail=False
 def start(self):pass
 def stop(self):pass
 def call(self,name,args):
  self.calls.append((name,args))
  if self.fail:raise TransportError('transport_outcome_unknown')
  if name=='list_windows':return {'structuredContent':{'windows':[{'pid':12,'window_id':34,'app_name':'Editor','bounds':{'x':0,'y':0,'width':100,'height':100}}]}}
  if name=='get_window_state':
   import png
   import io
   stream=io.BytesIO()
   png.Writer(100,100,greyscale=True).write(stream, [bytes(100)]*100)
   image=base64.b64encode(stream.getvalue()).decode()
   return {'content':[{'type':'image','data':image}], 'structuredContent':{'capture_id':'capture-fixture','elements':[
    {'element_index':0,'element_token':'s00000001:0','role':'AXButton','label':'OK','frame':{'x':1,'y':2,'w':3,'h':4}}]}}
  return {'structuredContent':{'effect':'unverifiable','escalation':{'recommended':'foreground'},'path':'ax'}}

@unittest.skipIf(OwnMachineBackend is None,'Requires installed Hermes public provider contract')
class NativeProviderTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.fake=FakeTransport();self.config=Config(host_alias='test',control_dir=self.tmp.name)
  self.b=OwnMachineBackend(self.config,transport=self.fake);self.b.start();self.addCleanup(self.b.stop)
 def test_som_without_pillow_keeps_screenshot_and_accessibility_tree(self):
  from unittest.mock import patch
  self.b.lease.transfer('agent')
  with patch.dict(sys.modules, {'PIL':None}):
   result=self.b.capture(app='Editor',mode='som')
  self.assertEqual(result.mode,'vision')
  self.assertTrue(result.png_b64)
  self.assertEqual(result.elements[0].label,'OK')
  self.assertIn('no numbered overlays',result.note)

 def test_failed_read_disconnects_without_replay_and_next_read_recovers(self):
  from unittest.mock import patch
  self.b.lease.transfer('agent');self.b.capture(app='Editor')
  self.fake.fail=True;self.b.type_text('uncertain');self.fake.fail=False
  original=self.fake.call
  def failed(name,args):
   if name=='get_window_state':
    self.fake.calls.append((name,args));return {'isError':True}
   return original(name,args)
  with patch.object(self.fake,'call',side_effect=failed),patch.object(self.fake,'stop') as stop:
   before=sum(n=='get_window_state' for n,a in self.fake.calls)
   with self.assertRaisesRegex(RuntimeError,'driver_read_failed'):self.b.capture(app='Editor')
   self.assertEqual(sum(n=='get_window_state' for n,a in self.fake.calls),before+1)
   stop.assert_called_once();self.assertFalse(self.b._connected)
  before=sum(n=='start_session' for n,a in self.fake.calls)
  self.b.capture(app='Editor')
  self.assertEqual(sum(n=='start_session' for n,a in self.fake.calls),before+1)
  self.assertTrue(self.b.lease.status()['pending'])
  self.assertEqual(self.b.type_text('do not replay').code,'transport_outcome_unknown')

 def test_abc_instantiates_and_permission_modes_fail_closed(self):
  for mode in ('bounded','unrestricted','unknown'):
   with self.assertRaises(ValueError):OwnMachineBackend(self.config,mode)
 def test_pause_takeover_and_stale_capture_refuse_without_dispatch(self):
  self.b.capture(app='Editor');count=len(self.fake.calls)
  self.assertEqual(self.b.type_text('x').code,'paused');self.assertEqual(len(self.fake.calls),count)
  self.b.lease.transfer('agent');self.assertEqual(self.b.type_text('x').code,'stale_target')
  self.b.capture(app='Editor');self.b.lease.transfer('human');count=len(self.fake.calls)
  self.assertEqual(self.b.type_text('x').code,'human_takeover');self.assertEqual(len(self.fake.calls),count)
 def test_tokens_and_structured_verdict_are_preserved(self):
  self.b.lease.transfer('agent');cap=self.b.capture(app='Editor')
  self.assertEqual(cap.elements[0].index,1)
  self.assertEqual(cap.elements[0].bounds,(1,2,3,4))
  result=self.b.click(element=1)
  self.assertEqual(self.fake.calls[-1][1]['element_token'],'s00000001:0')
  self.assertEqual(result.effect,'unverifiable');self.assertIsNone(result.verified)
  self.assertEqual(result.escalation,{'recommended':'foreground'})
 def test_unknown_write_blocks_followups_even_after_recapture(self):
  self.b.lease.transfer('agent');self.b.capture(app='Editor');self.fake.fail=True
  count=len(self.fake.calls);self.assertEqual(self.b.type_text('x').code,'transport_outcome_unknown')
  self.assertEqual(len(self.fake.calls),count+1);self.assertTrue(self.b.lease.status()['pending'])
  self.fake.fail=False;self.b.capture(app='Editor');count=len(self.fake.calls)
  self.assertEqual(self.b.type_text('x').code,'transport_outcome_unknown');self.assertEqual(len(self.fake.calls),count)
 def test_idle_backend_does_not_lock_out_other_session(self):
  other=OwnMachineBackend(self.config,transport=FakeTransport())
  other.start();self.addCleanup(other.stop)
  self.b.lease.transfer('agent')
  self.b.capture(app='Editor')
  other.capture(app='Editor')
  count=len(self.fake.calls)
  self.assertEqual(self.b.type_text('stale').code,'capture_required')
  self.assertEqual(len(self.fake.calls),count)
  self.b.capture(app='Editor')
  self.assertTrue(self.b.type_text('fresh').ok)

 def test_active_operation_still_excludes_second_backend(self):
  from ownmachine.session_lock import operation
  other=OwnMachineBackend(self.config,transport=FakeTransport())
  other.start();self.addCleanup(other.stop)
  with operation(self.b):
   with self.assertRaisesRegex(RuntimeError,'ownmachine_operation_busy'):
    other.capture(app='Editor')
  other.capture(app='Editor')

 def test_idle_process_does_not_block_and_invalidates_old_capture(self):
  import subprocess,os
  self.b.lease.transfer('agent');self.b.capture(app='Editor')
  script = """
import sys
from test_native_provider import FakeTransport,OwnMachineBackend,Config
b=OwnMachineBackend(Config(host_alias='test',control_dir=sys.argv[1]),transport=FakeTransport())
b.start();b.capture(app='Editor')
print('captured',flush=True)
sys.stdin.readline()
b.stop()
"""
  env=dict(os.environ, PYTHONPATH=os.pathsep.join([str(Path(__file__).parent),str(Path(__file__).parents[1]/'plugin'),os.environ.get('PYTHONPATH','')]))
  child=subprocess.Popen([sys.executable,'-c',script,self.tmp.name],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,env=env)
  try:
   self.assertEqual(child.stdout.readline().strip(),'captured')
   self.assertIsNone(child.poll())
   self.assertEqual(self.b.type_text('stale').code,'capture_required')
   self.b.capture(app='Editor')
   self.assertTrue(self.b.type_text('fresh').ok)
  finally:
   child.communicate('\n',timeout=15)
  self.assertEqual(child.returncode,0)

 def test_invalid_capture_disarms_previous_target(self):
  self.b.lease.transfer('agent');self.b.capture(app='Editor')
  with self.assertRaises(ValueError):self.b.capture(app='Missing')
  self.assertEqual(self.b.type_text('x').code,'capture_required')
 def test_unsupported_action_does_not_dispatch(self):
  count=len(self.fake.calls)
  self.assertEqual(self.b.drag().code,'unsupported_action')
  self.assertEqual(len(self.fake.calls),count)

 def test_pixel_input_requires_pixels_and_ax_tokens_still_work(self):
  self.b.lease.transfer('agent')
  # A real AX-only reply carries no image.
  original=self.fake.call
  def ax_only(name,args):
   reply=original(name,args)
   if name=='get_window_state':reply['content']=[]
   return reply
  self.fake.call=ax_only;self.b.capture(mode='ax',app='Editor')
  self.assertEqual(self.b.click(x=5,y=5).code,'pixel_capture_required')
  self.assertTrue(self.b.click(element=1).ok)

 def test_driver_error_preserves_uncertainty(self):
  self.b.lease.transfer('agent');self.b.capture(app='Editor')
  self.fake.call=lambda name,args:{'isError':True,'structuredContent':{'code':'tool_invocation_failed','escalation':{'recommended':'foreground'}}}
  result=self.b.type_text('x')
  self.assertEqual(result.code,'driver_action_failed_review_required')
  self.assertIsNone(result.escalation)
  self.assertTrue(result.meta['operator_review_required'])
  self.assertIn('driver_message',result.meta)
  import json
  from tools.computer_use.tool import _text_response
  from ownmachine.middleware import control_gate_result
  payload=json.loads(control_gate_result(tool_name='computer_use',next_call=lambda:_text_response(result)))
  self.assertEqual(payload['verdict']['decision'],'operator_review_required')
  self.assertNotIn('escalation',payload)
  self.assertTrue(self.b.lease.status()['pending'])

 def test_frontmost_window_uses_larger_z_index(self):
  original=self.fake.call
  def windows(name,args):
   if name=='list_windows':return {'structuredContent':{'windows':[
    {'pid':12,'window_id':34,'app_name':'Editor','z_index':0,'is_on_screen':True},
    {'pid':12,'window_id':99,'app_name':'Editor','z_index':6,'is_on_screen':True}]}}
   if name=='list_apps':return {'structuredContent':{'apps':[{'name':'Editor','pid':12}]}}
   return original(name,args)
  self.fake.call=windows;self.b.lease.transfer('agent');self.b.capture(app='Editor')
  self.assertEqual(self.b.target['window_id'],99)
  self.b.focus_app('Editor',raise_window=True)
  call=next(args for name,args in reversed(self.fake.calls) if name=='bring_to_front')
  self.assertEqual(call['window_id'],99)

 def test_unknown_window_order_requires_explicit_target(self):
  original=self.fake.call
  def windows(name,args):
   if name=='list_windows':return {'structuredContent':{'windows':[
    {'pid':12,'window_id':34,'app_name':'Editor','z_index':None},
    {'pid':12,'window_id':99,'app_name':'Editor','z_index':6}]}}
   return original(name,args)
  self.fake.call=windows
  with self.assertRaisesRegex(ValueError,'ambiguous_window'):self.b.capture(app='Editor')
  self.assertIsNone(self.b.target)
  self.b.capture(app='Editor',window_id=34)
  self.assertEqual(self.b.target['window_id'],34)

 def test_pending_followup_says_no_dispatch(self):
  self.b.lease.transfer('agent');self.b.capture(app='Editor');self.fake.fail=True
  self.b.type_text('x');self.fake.fail=False;self.b.capture(app='Editor')
  count=len(self.fake.calls);result=self.b.type_text('x')
  self.assertFalse(result.meta['dispatched']);self.assertIn('No new action',result.message)
  self.assertEqual(len(self.fake.calls),count)

 def test_launch_requires_capture_before_dispatch(self):
  self.fake.call=lambda name,args:{'structuredContent':{'apps':[{'name':'Editor','pid':0,'bundle_id':'example.editor'}]}}
  self.b.lease.transfer('agent')
  result=self.b.focus_app('Editor')
  self.assertEqual(result.code,'capture_required')
  self.assertFalse(self.b.lease.status()['pending'])

 def cold_launch_fixture(self, *, fail_launch=False, windows=True, launch_path=None):
  original=self.fake.call
  launched=False
  def call(name,args):
   nonlocal launched
   if name=='list_apps':
    self.fake.calls.append((name,args))
    return {'structuredContent':{'apps':[{'name':'Browser','pid':77 if launched else 0,'bundle_id':'example.browser','launch_path':launch_path}]}}
   if name=='launch_app':
    self.fake.calls.append((name,args));launched=True
    return {'structuredContent':{'ok':not fail_launch,'message':'Launched in background'}}
   if name=='list_windows' and launched:
    self.fake.calls.append((name,args))
    return {'structuredContent':{'windows':[{'pid':77,'window_id':88}] if windows else []}}
   return original(name,args)
  self.fake.call=call
  self.b.lease.transfer('agent');self.b.capture(app='Editor')

 def test_cold_launch_explicit_raise_targets_new_window(self):
  self.cold_launch_fixture()
  result=self.b.focus_app('Browser',raise_window=True)
  self.assertTrue(result.ok)
  writes=[(n,a) for n,a in self.fake.calls if n in ('launch_app','bring_to_front')]
  self.assertEqual([n for n,a in writes],['launch_app','bring_to_front'])
  self.assertEqual(writes[1][1]['pid'],77);self.assertEqual(writes[1][1]['window_id'],88)
  self.assertEqual(self.b.type_text('x').code,'capture_required')

 def test_cold_launch_without_raise_stays_background(self):
  self.cold_launch_fixture()
  self.assertTrue(self.b.focus_app('Browser').ok)
  self.assertNotIn('bring_to_front',[n for n,a in self.fake.calls])
  self.assertIsNone(self.b.target)

 def test_linux_launch_uses_discovered_path(self):
  from dataclasses import replace
  self.b.config=replace(self.config,guest_profile='omarchy')
  self.cold_launch_fixture(launch_path='mousepad')
  self.assertTrue(self.b.focus_app('Browser',raise_window=True).ok)
  launched=[a for n,a in self.fake.calls if n=='launch_app']
  self.assertEqual(launched[0]['launch_path'],'mousepad')
  self.assertNotIn('bundle_id',launched[0])

 def test_linux_missing_launch_path_refuses_before_dispatch(self):
  from dataclasses import replace
  self.b.config=replace(self.config,guest_profile='omarchy')
  self.cold_launch_fixture()
  self.assertEqual(self.b.focus_app('Browser').code,'linux_launch_identity_missing')
  self.assertNotIn('launch_app',[n for n,a in self.fake.calls])
  self.assertFalse(self.b.lease.status()['pending'])

 def test_windows_uwp_launch_uses_complete_aumid(self):
  from dataclasses import replace
  self.b.config=replace(self.config,guest_profile='windows')
  self.cold_launch_fixture(launch_path='shell:appsFolder\\Example.Package!App')
  self.assertTrue(self.b.focus_app('Browser',raise_window=True).ok)
  launched=[a for n,a in self.fake.calls if n=='launch_app']
  self.assertEqual(launched[0]['aumid'],'Example.Package!App')
  self.assertNotIn('bundle_id',launched[0])

 def test_windows_foreground_shortcut_preserves_exact_target_and_delivery(self):
  from dataclasses import replace
  self.b.config=replace(self.config,guest_profile='windows')
  self.fake.tools['press_key']['properties']['modifiers']={}
  self.b.lease.transfer('agent');self.b.capture(app='Editor')
  result=self.b.key('ctrl+s',delivery_mode='foreground')
  self.assertTrue(result.ok)
  self.assertEqual(result.meta['input_route'],dict(guest_profile='windows',requested_delivery_mode='foreground',driver_tool='press_key'))
  name,args=self.fake.calls[-1]
  self.assertEqual(name,'press_key');self.assertEqual(args['modifiers'],['ctrl'])
  self.assertEqual((args['key'],args['pid'],args['window_id'],args['delivery_mode']),('s',12,34,'foreground'))
  self.assertTrue(self.b.key('ctrl+s',delivery_mode='background').ok)
  self.assertEqual(self.fake.calls[-1][0],'hotkey')

 def test_windows_shortcut_requires_driver_modifier_contract(self):
  from dataclasses import replace
  self.b.config=replace(self.config,guest_profile='windows')
  self.b.lease.transfer('agent');self.b.capture(app='Editor');count=len(self.fake.calls)
  self.assertEqual(self.b.key('ctrl+s',delivery_mode='foreground').code,'windows_modifier_keys_unsupported')
  self.assertEqual(len(self.fake.calls),count)

 def close_fixture(self, *, label='Close Tab', profile='windows', failure=None,
                   windows=None, probe=None, probe_error=False):
  from dataclasses import replace
  self.b.config=replace(self.config,guest_profile=profile)
  original=self.fake.call
  dispatched=False
  def call(name,args):
   nonlocal dispatched
   if name=='click':
    self.fake.calls.append((name,args));dispatched=True
    return failure or {'isError':True,'structuredContent':{'code':'tool_invocation_failed',
     'message':'foreground_unavailable: exact target HWND 0x22 or a verified same-process post-action window was not foreground after the click (actual foreground HWND 0x33)'}}
   if dispatched and name=='list_windows':
    self.fake.calls.append((name,args))
    return windows if windows is not None else {'structuredContent':{'windows':[]}}
   if dispatched and name=='get_window_state':
    self.fake.calls.append((name,args))
    if probe_error:raise TransportError('transport_outcome_unknown')
    return probe if probe is not None else {'isError':True,'content':[{'type':'text',
     'text':'No window with window_id 34 exists. Call `list_windows({"pid": 12})` for candidates.'}]}
   reply=original(name,args)
   if name=='get_window_state':
    row=reply['structuredContent']['elements'][0]
    row.update(role='Button',label=label,actions=['invoke','AXPress'])
   return reply
  self.fake.call=call
  self.b.lease.transfer('agent');self.b.capture(app='Editor')

 def test_last_window_close_verified_without_replay_or_transfer(self):
  self.close_fixture();generation=self.b.lease.status()['generation']
  result=self.b.click(element=1,delivery_mode='foreground')
  self.assertTrue(result.ok);self.assertTrue(result.verified)
  self.assertEqual(result.code,'window_closed_verified')
  self.assertEqual(self.b.lease.status(),dict(controller='agent',generation=generation,pending=False))
  self.assertIsNone(self.b.target);self.assertEqual(self.b.tokens,{})
  self.assertEqual([n for n,a in self.fake.calls].count('click'),1)
  self.assertEqual(self.b.type_text('no stale input').code,'capture_required')

 def test_close_reconciliation_rejects_ambiguous_and_non_close_results(self):
  cases=[{'label':'Delete'}, {'profile':'macos'},
   {'failure':{'isError':True,'structuredContent':{'code':'tool_invocation_failed','message':'foreground_unavailable: refused before input'}}},
   {'windows':{'structuredContent':{}}},
   {'windows':{'isError':True,'structuredContent':{'windows':[]}}},
   {'windows':{'structuredContent':{'windows':[{}]}}},
   {'windows':{'structuredContent':{'windows':[{'pid':12,'window_id':34,'minimized':True}]}}},
   {'windows':{'structuredContent':{'windows':[{'pid':12,'window_id':35}]}}},
   {'windows':{'structuredContent':{'windows':[{'pid':13,'window_id':34}]}}},
   {'probe':{'structuredContent':{'elements':[]}}},
   {'probe':{'isError':True,'content':[{'type':'text','text':'capture failed'}]}},
   {'probe':{'isError':True,'content':[{'type':'text','text':'window_id 34 belongs to pid 13, not pid 12.'}]}},
   {'probe_error':True}]
  for case in cases:
   with self.subTest(case=case):
    self.b.stop();self.fake=FakeTransport()
    self.b=OwnMachineBackend(self.config,transport=self.fake)
    self.close_fixture(**case)
    result=self.b.click(element=1,delivery_mode='foreground')
    self.assertFalse(result.ok);self.assertTrue(self.b.lease.status()['pending'])
    self.assertEqual([n for n,a in self.fake.calls].count('click'),1)

 def test_background_close_is_not_reclassified(self):
  self.close_fixture()
  self.assertFalse(self.b.click(element=1,delivery_mode='background').ok)
  self.assertTrue(self.b.lease.status()['pending'])

 def combo_edit_fixture(self, profile='windows'):
  from dataclasses import replace
  self.b.config=replace(self.config,guest_profile=profile)
  original=self.fake.call
  def call(name,args):
   reply=original(name,args)
   if name=='get_window_state':
    reply['structuredContent']['elements']=[
     {'element_index':0,'element_token':'s00000001:0','role':'ComboBox','actions':['set_value']},
     {'element_index':1,'element_token':'s00000001:1','role':'Edit','parent_index':0,'actions':['set_value'],'focused':True},
     {'element_index':2,'element_token':'s00000001:2','role':'Edit','actions':['set_value']}]
   return reply
  self.fake.call=call
  self.b.lease.transfer('agent')
  return self.b.capture(app='Editor')

 def test_windows_combo_edit_capability_is_filtered_before_dispatch(self):
  cap=self.combo_edit_fixture()
  self.assertNotIn('set_value',cap.elements[1].attributes['actions'])
  self.assertIn('set_value',cap.elements[0].attributes['actions'])
  self.assertIn('set_value',cap.elements[2].attributes['actions'])
  self.assertIn('confirm the edit has keyboard focus',cap.note)
  self.assertIn('delivery_mode=foreground',cap.note)
  self.assertIn('restored Notepad tab is not file-reopen evidence',cap.note)
  count=len(self.fake.calls)
  result=self.b.set_value('new-file.txt',element=2)
  self.assertEqual(result.code,'windows_combo_edit_requires_keyboard')
  self.assertFalse(result.meta['dispatched']);self.assertEqual(len(self.fake.calls),count)
  self.assertFalse(self.b.lease.status()['pending'])
  self.assertTrue(self.b.type_text('new-file.txt',delivery_mode='foreground').ok)
  self.assertTrue(self.b.set_value('ordinary edit',element=3).ok)
  self.assertTrue(self.b.set_value('existing option',element=1).ok)

 def test_windows_combo_edit_preflight_preserves_control_gates(self):
  self.combo_edit_fixture();self.b.lease.transfer('human')
  count=len(self.fake.calls)
  self.assertEqual(self.b.set_value('x',element=2).code,'human_takeover')
  self.assertEqual(len(self.fake.calls),count)
  self.b.lease.transfer('agent');self.b.capture(app='Editor')
  self.fake.fail=True
  self.assertEqual(self.b.type_text('x').code,'transport_outcome_unknown')
  self.fake.fail=False;self.b.capture(app='Editor')
  self.assertEqual(self.b.set_value('x',element=2).code,'transport_outcome_unknown')
  self.assertTrue(self.b.lease.status()['pending'])

 def test_combo_edit_filter_is_windows_only_and_capture_scoped(self):
  cap=self.combo_edit_fixture('macos')
  self.assertIn('set_value',cap.elements[1].attributes['actions'])
  self.assertTrue(self.b.set_value('x',element=2).ok)
  self.combo_edit_fixture()
  self.fake.call=FakeTransport.call.__get__(self.fake,FakeTransport)
  self.b.capture(app='Editor')
  self.assertFalse(self.b.combo_edit_tokens)
  self.assertTrue(self.b.set_value('x',element=1).ok)

 def test_windows_uia_invoke_action_is_supported(self):
  from dataclasses import replace
  self.b.config=replace(self.config,guest_profile='windows')
  self.b.lease.transfer('agent');self.b.capture(app='Editor')
  self.b.element_actions[1]=['invoke']
  self.assertTrue(self.b.click(element=1).ok)
  self.b.element_actions[1]=['set_value'];count=len(self.fake.calls)
  self.assertEqual(self.b.click(element=1).code,'element_press_unsupported')
  self.assertEqual(len(self.fake.calls),count)

 def test_windows_display_name_resolves_exact_running_process(self):
  from dataclasses import replace
  self.b.config=replace(self.config,guest_profile='windows')
  original=self.fake.call
  def call(name,args):
   if name=='list_apps':
    return {'structuredContent':{'apps':[{'name':'Localized Editor','pid':12,'bundle_id':'package.editor'}]}}
   return original(name,args)
  self.fake.call=call
  self.b.capture(app='Localized Editor',pid=12,window_id=34)
  self.assertEqual(self.b.target,{'pid':12,'window_id':34})
  with self.assertRaisesRegex(ValueError,'window_not_found'):
   self.b.capture(app='Localized Editor',pid=99)

 def test_windows_display_name_ambiguity_never_guesses(self):
  from dataclasses import replace
  self.b.config=replace(self.config,guest_profile='windows')
  original=self.fake.call
  def call(name,args):
   if name=='list_apps':
    return {'structuredContent':{'apps':[{'name':'Editor name','pid':p} for p in (12,13)]}}
   return original(name,args)
  self.fake.call=call
  with self.assertRaisesRegex(ValueError,'windows_app_target_not_unique'):
   self.b.capture(app='Editor name')
  self.assertIsNone(self.b.target)

 def test_windows_desktop_launch_preserves_discovered_command(self):
  from dataclasses import replace
  self.b.config=replace(self.config,guest_profile='windows')
  path='"C:\\Program Files\\Example\\browser.exe" --profile=test'
  self.cold_launch_fixture(launch_path=path)
  self.assertTrue(self.b.focus_app('Browser').ok)
  self.assertEqual([a for n,a in self.fake.calls if n=='launch_app'][0]['launch_path'],path)

 def test_linux_text_activation_refuses_without_poisoning_gate(self):
  from dataclasses import replace
  self.b.config=replace(self.config,guest_profile='omarchy')
  original=self.fake.call
  def call(name,args):
   reply=original(name,args)
   if name=='get_window_state':reply['structuredContent']['elements'][0]['role']='text'
   return reply
  self.fake.call=call
  self.b.lease.transfer('agent');self.b.capture(app='Editor')
  count=len(self.fake.calls)
  self.assertEqual(self.b.click(element=1).code,'element_press_unsupported')
  self.assertEqual(len(self.fake.calls),count)
  self.assertFalse(self.b.lease.status()['pending'])
  self.assertTrue(self.b.set_value('Edited',element=1).ok)

 def test_failed_cold_launch_never_raises_and_keeps_review_gate(self):
  self.cold_launch_fixture(fail_launch=True)
  self.assertEqual(self.b.focus_app('Browser',raise_window=True).code,'driver_action_failed_review_required')
  self.assertNotIn('bring_to_front',[n for n,a in self.fake.calls])
  self.assertTrue(self.b.lease.status()['pending'])

 def test_takeover_between_launch_and_raise_prevents_second_write(self):
  self.cold_launch_fixture()
  original=self.fake.call
  def call(name,args):
   reply=original(name,args)
   if name=='list_windows' and any(n=='launch_app' for n,a in self.fake.calls):self.b.lease.transfer('human')
   return reply
  self.fake.call=call
  self.assertEqual(self.b.focus_app('Browser',raise_window=True).code,'human_takeover')
  self.assertNotIn('bring_to_front',[n for n,a in self.fake.calls])

 def test_cold_launch_window_timeout_does_not_relaunch(self):
  from unittest.mock import patch
  self.cold_launch_fixture(windows=False)
  with patch('ownmachine.provider.time.monotonic',side_effect=[0,121]):
   result=self.b.focus_app('Browser',raise_window=True)
  self.assertEqual(result.code,'launched_window_not_ready')
  self.assertEqual([n for n,a in self.fake.calls].count('launch_app'),1)
  self.assertNotIn('bring_to_front',[n for n,a in self.fake.calls])
  self.assertFalse(self.b.lease.status()['pending'])

 def test_nonpressable_element_refused_before_dispatch(self):
  original=self.fake.call
  def field(name,args):
   reply=original(name,args)
   if name=='get_window_state':
    reply['structuredContent']['elements'][0].update(role='AXTextField',actions=['AXConfirm'],value='sample')
   return reply
  self.fake.call=field;self.b.lease.transfer('agent');cap=self.b.capture(app='Editor')
  self.assertEqual(cap.elements[0].attributes['actions'],['AXConfirm'])
  self.assertIn('#1 actions: AXConfirm',cap.note)
  count=len(self.fake.calls);result=self.b.click(element=1,bring_to_front=True)
  self.assertEqual(result.code,'element_press_unsupported');self.assertFalse(result.meta['dispatched'])
  self.assertEqual(len(self.fake.calls),count);self.assertFalse(self.b.lease.status()['pending'])
  self.assertTrue(self.b.set_value('updated',element=1).ok)

 def test_pixel_click_is_bound_once_and_right_double_use_same_route(self):
  self.b.lease.transfer('agent')
  for button,count in [('left',1),('left',2),('right',1)]:
   self.b.capture(app='Editor')
   self.assertTrue(self.b.click(x=20,y=30,button=button,click_count=count).ok)
   name,args=self.fake.calls[-1]
   self.assertEqual(name,'click');self.assertEqual(args['capture_id'],'capture-fixture')
   self.assertEqual((args['button'],args['count']),(button,count))
   before=len(self.fake.calls)
   self.assertEqual(self.b.click(x=20,y=30).code,'fresh_pixel_capture_required')
   self.assertEqual(len(self.fake.calls),before)

 def test_pixel_bounds_and_missing_binding_fail_before_focus(self):
  self.b.lease.transfer('agent');self.b.capture(app='Editor');before=len(self.fake.calls)
  for x,y in [(-1,1),(100,1),(1,100),(float('nan'),1),(True,1)]:
   self.assertEqual(self.b.click(x=x,y=y,bring_to_front=True).code,'pixel_coordinates_out_of_bounds')
  self.assertEqual(len(self.fake.calls),before)
  self.b.capture_id=None
  self.assertEqual(self.b.click(x=5,y=5,bring_to_front=True).code,'fresh_pixel_capture_required')
  self.assertEqual(len(self.fake.calls),before)

 def test_driver_screenshot_frame_overrides_earlier_window_geometry(self):
  original=self.fake.call
  def capture(name,args):
   r=original(name,args)
   if name=='get_window_state':
    r['structuredContent']['elements'][0]['screenshot_frame']={'x':30,'y':40,'w':10,'h':20}
   return r
  self.fake.call=capture
  self.assertEqual(self.b.capture(app='Editor').elements[0].bounds,(30,40,10,20))

 def test_fresh_install_loads_through_real_hermes_category_loader(self):
  import os, subprocess
  root=Path(__file__).parents[1]
  home=Path(self.tmp.name)/'fresh-hermes'
  subprocess.run([sys.executable,str(root/'scripts/install-hermes.py'),
   '--hermes-home',str(home),'--host-alias','example',
   '--control-dir',str(Path(self.tmp.name)/'control')],check=True,capture_output=True)
  code="from plugins.computer_use import get_active_provider; p=get_active_provider(); assert type(p).__name__ == 'OwnMachineProvider'"
  code += "; import json; from pathlib import Path; from model_tools import _select_tool_names; from toolsets import resolve_toolset; cfg=json.loads(Path(__import__('os').environ['HERMES_HOME']).joinpath('config.yaml').read_text()); disabled=cfg['agent']['disabled_toolsets']; selected=_select_tool_names(['terminal','file','code_execution','computer_use'],disabled,True); assert not (set(resolve_toolset('terminal')+resolve_toolset('file')+resolve_toolset('code_execution')) & selected); assert resolve_toolset('computer_use') and set(resolve_toolset('computer_use')) <= selected"
  result=subprocess.run([sys.executable,'-c',code],env={**os.environ,'HERMES_HOME':str(home)},capture_output=True,text=True,timeout=30)
  self.assertEqual(result.returncode,0,result.stderr)

 def test_linux_background_opt_in_preserves_request_without_focus_or_fallback(self):
  self.b.stop()
  b=OwnMachineBackend(Config(host_alias='test',control_dir=self.tmp.name,guest_profile='omarchy',experimental_linux_background_input=True),transport=self.fake)
  b.start();self.addCleanup(b.stop);b.lease.transfer('agent');b.capture(app='Editor')
  before=len(self.fake.calls)
  self.assertEqual(b.type_text('x',delivery_mode='background',bring_to_front=True).code,'background_focus_conflict')
  self.assertEqual(len(self.fake.calls),before)
  b.type_text('x',delivery_mode='background')
  self.assertEqual(len(self.fake.calls),before+1)
  self.assertEqual(self.fake.calls[-1][1]['delivery_mode'],'background')
  b.lease.transfer('human');before=len(self.fake.calls)
  refused=b.type_text('x',delivery_mode='background')
  self.assertEqual(refused.code,'human_takeover')
  self.assertEqual(refused.escalation,{'recommended':'operator'})
  self.assertTrue(refused.meta['operator_review_required'])
  self.assertFalse(refused.meta['dispatched'])
  self.assertEqual(len(self.fake.calls),before)
 def test_background_opt_in_rejects_nonboolean_and_wrong_profile(self):
  for value,profile in [('true','omarchy'),(True,'macos')]:
   with self.assertRaises(ValueError):Config(host_alias='test',experimental_linux_background_input=value,guest_profile=profile).validate()
 def test_omarchy_defaults_foreground_and_refuses_background(self):
  from dataclasses import replace
  self.b.config=replace(self.config,guest_profile='omarchy')
  self.b.lease.transfer('agent');self.b.capture(app='Editor')
  self.b.type_text('foreground test')
  self.assertEqual(self.fake.calls[-1][1]['delivery_mode'],'foreground')
  count=len(self.fake.calls)
  self.assertEqual(self.b.type_text('blocked',delivery_mode='background').code,'linux_background_input_not_certified')
  self.assertEqual(len(self.fake.calls),count)
