import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';

const source = readFileSync(new URL('./gas_cron_dispatcher.gs', import.meta.url), 'utf8');
function simulate(clock, pagesAge, marketAge, delivered = '', active = false, response = 204) {
  const now = Date.parse('2026-12-20T' + clock + ':00+08:00');
  const requests = [];
  const state = {
    'market.json': JSON.stringify({updated: new Date(now-marketAge*60000).toISOString()}),
    'last-feishu-slot.txt': delivered,
    'last-feishu-push.txt': String(now / 1000 - 30),
    'last-pages-build.txt': String(now / 1000-pagesAge*60)
  };
  let unlocked = false;
  const context = vm.createContext({
    PropertiesService: {getScriptProperties: () => ({getProperty: k => k === 'GH_DISPATCH_TOKEN' ? 'mock' : ''})},
    LockService: {getScriptLock: () => ({tryLock: () => true, releaseLock: () => {unlocked = true;}})},
    Logger: {log() {}},
    UrlFetchApp: {fetch(url, options) {
      if (options.method === 'post') {
        assert.ok(url.startsWith('https://api.github.com/repos/haloerkay/personal_analysis/actions/workflows/'));
        requests.push({workflow: url.split('/').at(-2), ...JSON.parse(options.payload)});
        return {getResponseCode: () => response};
      }
      const file = url.split('/').pop().split('?')[0];
      const body = file === 'runs' ? JSON.stringify({workflow_runs: active ? [{status:'in_progress'}] : []}) : state[file];
      assert.notEqual(body, undefined);
      return {getResponseCode: () => 200, getContentText: () => body};
    }}
  });
  vm.runInContext('Date.now = () => '+now+';\n'+source+'\ncheckAndDispatch()', context);
  assert.ok(unlocked);
  return requests;
}
assert.deepEqual(simulate('03:16',54,29),[]);
assert.deepEqual(simulate('03:16',55,0)[0].inputs, {
  expected_issue:'hourly',send_feishu:'false',skip_if_pushed_recently:'false'
});
assert.equal(simulate('13:16',30,30)[0].workflow,'market-hourly.yml');
assert.deepEqual(simulate('13:16',75,50,'',true),[]);
for (const [clock, issue] of [['07:20','2026-12-20-am'],['19:50','2026-12-20-pm']]) {
  const due = simulate(clock, 90, 0, '', false, 200);
  assert.equal(due.length,1);
  assert.equal(due[0].inputs.expected_issue,issue);
  assert.equal(due[0].inputs.send_feishu,'true');
  assert.deepEqual(simulate(clock,5,0,issue),[]);
}
console.log('Apps Script hourly, market, active-run and Feishu delivery checks passed.');
