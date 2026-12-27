import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFile, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { gunzipSync } from 'node:zlib';

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, '../..');
const lf = String.fromCharCode(10);
const sha = data => createHash('sha256').update(data).digest('hex');
const read = async name => readFile(path.join(here, name));
const json = async name => JSON.parse(await read(name));
const lines = async name => gunzipSync(await read(name)).toString().trim().split(lf).map(JSON.parse);
const median = values => {
  const sorted = [...values].sort((a, b) => a - b), middle = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2;
};

let hashesChecked = 0;
const checkedInputs = {};
for (const directory of ['roles', 'cpu', 'mcp', 'allocations']) {
  const receipt = await json(`${directory}/verification.json`);
  const hashes = receipt.receipt_sha256 ?? receipt.sha256;
  assert(hashes && Object.keys(hashes).length, `${directory} hash manifest missing`);
  for (const [name, expected] of Object.entries(hashes)) {
    const relative = `${directory}/${name}`;
    assert.equal(sha(await read(relative)), expected, relative);
    checkedInputs[relative] = expected;
    hashesChecked++;
  }
}
const rows = await lines('roles/raw.jsonl.gz');
const original = await json('roles/summary.json');
const amended = await json('roles/identified-summary.json');
const totals = await json('roles/verification.json');
const truth = JSON.parse(await readFile(path.join(root, 'tests/compatibility/ground_truth.json'))).cases;
assert.equal(rows.length, 18);
assert.equal(new Set(rows.map(r => `${r.fixture}/${r.mode}/${r.round}`)).size, 18);

function identify(p, index, mode) {
  if (index === 0) return mode === 'direct' ? 'Python direct-engine worker' : 'Python SDK parent';
  const args = p.command;
  if (args.includes('aerobrowse.runtime') && args.includes('--guardian')) return 'Python cleanup guardian';
  if (args.includes('aerobrowse.runtime') && args.includes('--worker')) return 'Python supervised worker';
  if (args.includes('run-driver') && path.posix.basename(args[0]) === 'node' && args.some(a => a.includes('playwright') && a.endsWith('/cli.js'))) return 'Playwright Node driver';
  if (p.name === 'bwrap') return 'Bubblewrap namespace helper';
  if (args.length >= 2 && ['sh', 'dash', 'bash'].includes(path.posix.basename(args[0])) && path.posix.basename(args[1]) === 'chromium' && path.posix.basename(path.posix.dirname(args[1])).startsWith('aero-launch-')) {
    assert(['sh', 'dash', 'bash'].includes(path.posix.basename(p.exe)));
    return 'AeroBrowse launch script';
  }
  if (['chrome', 'chromium', 'headless_shell', 'chrome-headless-shell'].includes(p.name)) {
    assert.equal(path.posix.basename(p.exe), 'chrome', 'Browser role needs its recorded browser executable');
    const kind = args.find(a => a.startsWith('--type='))?.slice(7) ?? 'browser main';
    return `Chromium ${kind === 'utility' ? 'utility ' + (args.find(a => a.startsWith('--utility-sub-type='))?.split('=')[1] ?? 'unknown') : kind}`;
  }
  if (p.name.includes('crashpad')) return 'Chromium crash handler';
  return 'Unknown';
}
const counter = actions => {
  const counts = new Map();
  for (const action of actions) {
    const key = JSON.stringify([action.label, action.href ?? '']);
    counts.set(key, (counts.get(key) ?? 0) + 1);
  }
  return [...counts].sort(([a], [b]) => a.localeCompare(b));
};
let requests = 0, observations = 0, memberObservations = 0, peakMembers = 0;
let browserObservations = 0;
const startupLaunchers = [];
const roleCounts = {};
for (const row of rows) {
  assert.equal(row.exit, 0);
  assert.deepEqual(row.survivors, []);
  assert.equal(row.wrapper_cgroup_left, false);
  assert.equal(row.memory.incomplete, 0);
  assert.equal(row.requests.length, 21);
  const samples = await lines(`roles/${row.fixture}-${row.mode}-${row.round}-samples.jsonl.gz`);
  assert.equal(samples.length, row.memory.samples);
  let highest = null;
  for (const [index, sample] of samples.entries()) {
    assert.equal(sample.sample, index + 1);
    assert.equal(sample.complete, true);
    assert.deepEqual(sample.errors, []);
    assert.equal(sample.members.length, sample.processes);
    assert.equal(new Set(sample.members.map(p => p.pid)).size, sample.processes);
    assert.equal(sample.members.reduce((sum, p) => sum + p.pss_bytes, 0), sample.pss_bytes);
    for (const [memberIndex, member] of sample.members.entries()) {
      assert(member.pid > 0 && member.created_at > 0 && member.parent_pid > 0);
      assert(member.exe && Array.isArray(member.command) && member.command.length);
      assert(Number.isSafeInteger(member.pss_bytes) && member.pss_bytes >= 0);
      assert(Number.isSafeInteger(member.rss_bytes) && member.rss_bytes >= 0);
      assert(member.network_namespace && member.mount_namespace && member.pid_namespace);
      const label = identify(member, memberIndex, row.mode);
      if (label === 'AeroBrowse launch script') startupLaunchers.push({fixture: row.fixture, mode: row.mode, round: row.round, sample: sample.sample, member});
      if (label.startsWith('Chromium') && label !== 'Chromium crash handler') {
        assert.notEqual(member.network_namespace, original.host_network_namespace);
        assert.notEqual(member.mount_namespace, original.host_mount_namespace);
        browserObservations++;
      }
      memberObservations++;
    }
    if (!highest || sample.pss_bytes > highest.pss_bytes) highest = sample;
    observations++;
  }
  assert.deepEqual(highest, row.memory.peak);
  assert.equal(highest.processes, row.mode === 'direct' ? 15 : 17);
  for (const [index, member] of highest.members.entries()) {
    const label = identify(member, index, row.mode);
    assert.notEqual(label, 'Unknown');
    roleCounts[label] = (roleCounts[label] ?? 0) + 1;
    peakMembers++;
  }
  const expected = truth.find(c => c.id === row.fixture);
  assert(expected && expected.table_cells.length === 0);
  const origin = new URL(row.url).origin;
  for (const request of row.requests) {
    const result = request.raw;
    assert.equal(result.success, true);
    const markdown = result.markdown.trim().replace(/\s+/gu, ' ');
    for (const text of expected.must_appear) assert(markdown.includes(text), text);
    const content = JSON.stringify(Object.fromEntries(['title', 'markdown', 'actions', 'tables'].map(k => [k, result[k]])));
    for (const text of expected.must_not_appear) assert(!content.includes(text), text);
    assert.deepEqual(counter(result.actions), counter(expected.actions.map(a => ({...a, href: a.href.replace('{base}', origin)}))));
    for (const wanted of expected.actions) {
      const actual = result.actions.find(a => a.label === wanted.label);
      for (const key of ['disabled', 'required']) if (key in wanted) assert.equal(key === 'required' ? actual.attributes?.[key] : actual[key], wanted[key]);
    }
    assert.equal(request.score.success, true);
    for (const key of ['missing_strings', 'leaked_strings', 'missing_actions', 'extra_actions']) assert.deepEqual(request.score[key], []);
    assert(request.score.action_states.every(state => state.matched));
    requests++;
  }
}
assert.equal(requests, 378);
assert.equal(observations, totals.observed_samples);
assert.equal(peakMembers, totals.peak_member_readings);
assert.deepEqual(roleCounts, totals.role_counts_across_peak_members);
const groupResults = [];
for (const summary of original.summaries) {
  const group = rows.filter(r => r.fixture === summary.fixture && r.mode === summary.mode);
  const values = group.map(r => r.memory.peak.pss_bytes);
  assert.equal(group.length, 3);
  assert.deepEqual(values, summary.pss_bytes);
  assert.equal(median(values), summary.median_bytes);
  assert.equal(Math.min(...values), summary.minimum_bytes);
  assert.equal(Math.max(...values), summary.maximum_bytes);
  const chosen = group.find(r => r.memory.peak.pss_bytes === summary.median_bytes);
  assert.equal(chosen.round, summary.selected_round);
  const identified = amended.groups.find(r => r.fixture === summary.fixture && r.mode === summary.mode);
  const roles = {};
  for (const [index, member] of chosen.memory.peak.members.entries()) {
    const label = identify(member, index, summary.mode);
    const bucket = roles[label] ??= {count: 0, pss_bytes: 0};
    bucket.count++;
    bucket.pss_bytes += member.pss_bytes;
    assert.deepEqual(identified.selected_members[index], {...member, observed_role: member.role, role: label});
  }
  assert.deepEqual(roles, identified.roles_at_selected_peak);
  groupResults.push({fixture: summary.fixture, mode: summary.mode, median_bytes: median(values), minimum_bytes: Math.min(...values), maximum_bytes: Math.max(...values)});
}
const allocation = await json('allocations/allocations.json');
assert.equal(allocation.verified_requests, 21);
assert.equal(allocation.remaining_children, 0);
assert.deepEqual(allocation.stages.map(s => s.stage), ['after_engine_import', 'after_first_fetch', 'after_21_fetches', 'after_close']);
assert(allocation.stages.every(s => s.python_peak_bytes >= s.python_current_bytes && s.tracer_overhead_bytes > 0));
const report = {passed: true, receipt_hashes_checked: hashesChecked, cells: rows.length, request_scores_replayed: requests, complete_observations: observations, member_observations: memberObservations, browser_executable_namespace_observations: browserObservations, peak_members: peakMembers, unidentified_peak_members: 0, startup_launch_scripts: startupLaunchers, groups: groupResults, allocation_stages: allocation.stages.length, scope: 'Independent Node standard-library replay of archived hashes, every process sample, peak selection, roles, namespaces, fixture content, action and state scoring, and allocation summary consistency. Exact tokens are checked by audit_archived.py. Allocation requests did not retain raw outputs.', input_sha256: checkedInputs};
if (process.argv[2]) await writeFile(process.argv[2], JSON.stringify(report, null, 2) + lf);
console.log(JSON.stringify({...report, input_sha256: undefined}, null, 2));
