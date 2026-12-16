import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFile, writeFile } from 'node:fs/promises';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { gunzipSync } from 'node:zlib';

const output = dirname(fileURLToPath(import.meta.url));
const root = resolve(output, '../..');
const read = path => readFile(resolve(root, path));
const sha = bytes => createHash('sha256').update(bytes).digest('hex');
const sum = values => values.reduce((a, b) => a + b, 0);
const compressed = await read('evidence/head-to-head/results.jsonl.gz');
const rows = gunzipSync(compressed).toString('utf8').trim().split('\n').map(JSON.parse);
const source = rows.map((row, i) => ({ row, line: i + 1 })).filter(x => x.row.engine === 'B');
const analysis = JSON.parse(await read('evidence/browser-footprint/analysis.json'));
assert.equal(rows.length, 252);
assert.equal(source.length, 63);
assert.equal(sha(compressed), analysis.input_sha256);

// Exported fields contain no comma, quote or embedded newline. Fail if that changes.
async function readCsv(path) {
  const lines = (await read(path)).toString('utf8').trim().split(/\r?\n/);
  assert(lines.every(line => !line.includes(String.fromCharCode(34))));
  const keys = lines.shift().split(',');
  return lines.map(line => {
    const values = line.split(',');
    assert.equal(values.length, keys.length);
    return Object.fromEntries(keys.map((key, i) => [key, values[i]]));
  });
}
const cells = await readCsv('evidence/browser-footprint/cells.csv');
const members = await readCsv('evidence/browser-footprint/processes.csv');
assert.equal(cells.length, 63);
assert.equal(members.length, 945);
for (const { row, line } of source) {
  const peak = row.memory.peak;
  assert.equal(peak.complete, true);
  assert.equal(row.memory.valid, true);
  assert.equal(row.memory.incomplete, 0);
  assert.equal(row.memory.processes, 15);
  assert.equal(peak.processes, 15);
  assert.equal(peak.members.length, 15);
  assert.equal(sum(peak.members.map(m => m.pss_bytes)), peak.pss_bytes);
  const exported = members.filter(m => +m.jsonl_line === line);
  assert.equal(exported.length, 15);
  for (let i = 0; i < 15; i++) {
    for (const key of ['pid', 'created_at', 'pss_bytes', 'rss_bytes']) {
      assert.equal(+exported[i][key], peak.members[i][key]);
    }
    assert.equal(+exported[i].member_index, i + 1);
    assert.equal(exported[i].fixture, row.id);
    assert.equal(+exported[i].round, row.round);
    assert.equal(exported[i].role, i === 0 ? 'Python direct-engine worker' : 'Unknown descendant');
  }
  const matches = cells.filter(c => +c.jsonl_line === line);
  assert.equal(matches.length, 1);
  const cell = matches[0];
  assert.equal(+cell.tree_pss_bytes, peak.pss_bytes);
  assert.equal(+cell.root_pss_bytes, peak.members[0].pss_bytes);
  assert.equal(+cell.descendants_pss_bytes, peak.pss_bytes - peak.members[0].pss_bytes);
  assert.equal(+cell.recorded_observations, row.memory.samples);
}
const totals = source.map(({ row }) => row.memory.peak.pss_bytes).sort((a, b) => a - b);
function checkSummary(values, expected) {
  const sorted = values.toSorted((a, b) => a - b);
  assert.equal(sorted[31], expected.median_bytes);
  assert.equal(sorted[0], expected.minimum_bytes);
  assert.equal(sorted.at(-1), expected.maximum_bytes);
}
checkSummary(totals, analysis.tree_pss);
checkSummary(source.map(({ row }) => row.memory.peak.members[0].pss_bytes), analysis.root_pss_at_tree_peak);
checkSummary(source.map(({ row }) => row.memory.peak.pss_bytes - row.memory.peak.members[0].pss_bytes), analysis.descendants_pss_at_tree_peak);
for (let rank = 1; rank <= 15; rank++) {
  checkSummary(source.map(({ row }) => row.memory.peak.members.map(m => m.pss_bytes).sort((a, b) => b - a)[rank - 1]), analysis.per_cell_size_ranks[rank]);
}
assert.equal(totals[31], analysis.tree_pss.median_bytes);
assert.equal(totals[0], analysis.tree_pss.minimum_bytes);
assert.equal(totals.at(-1), analysis.tree_pss.maximum_bytes);
assert.equal(sum(source.map(({ row }) => row.memory.samples)), analysis.recorded_fidelity_observations);
const representative = source.find(x => x.line === analysis.representative.jsonl_line);
assert.equal(representative.row.memory.peak.pss_bytes, totals[31]);
assert.equal(representative.row.id, 'forms-ssr');
assert.equal(representative.row.round, 2);
const representativeMembers = representative.row.memory.peak.members;
const largestFour = sum(representativeMembers.map(m => m.pss_bytes).sort((a, b) => b - a).slice(0, 4));
const small = representativeMembers.filter(m => m.pss_bytes < 2 * 1024 ** 2);
assert.equal(largestFour, analysis.representative_concentration.largest_four_pss_bytes);
assert.equal(100 * largestFour / totals[31], analysis.representative_concentration.largest_four_percent);
assert.equal(small.length, analysis.representative_concentration.below_2_mib_count);
assert.equal(sum(small.map(m => m.pss_bytes)), analysis.representative_concentration.below_2_mib_pss_bytes);
for (const [path, expected] of Object.entries(analysis.preserved_original_files)) {
  assert.equal(sha(await read(path)), expected, path);
}
const recoveryPath = 'evidence/cpu-budget-recovery/checkpoint-2026-12-16';
const recovery = JSON.parse(await read(`${recoveryPath}/verification.json`));
for (const [path, expected] of Object.entries(recovery.receipt_sha256)) {
  assert.equal(sha(await read(`${recoveryPath}/${path}`)), expected, path);
}
const files = ['analyze.py', 'verify.mjs', 'analysis.json', 'cells.csv',
  'processes.csv', 'BREAKDOWN.md', 'RESULTS.md', 'documentation.json'];
const hashes = {};
for (const file of files) hashes[file] = sha(await read(`evidence/browser-footprint/${file}`));
const verification = {
  checked_at_utc: new Date().toISOString(),
  status: 'passed',
  independent_runtime: process.version,
  complete_peaks_recomputed: source.length,
  individual_members_verified: members.length,
  original_files_preserved: Object.keys(analysis.preserved_original_files).length,
  recovery_receipts_verified: Object.keys(recovery.receipt_sha256).length,
  median_tree_pss_bytes: totals[31],
  archived_fidelity_observation_counter: analysis.recorded_fidelity_observations,
  output_sha256: hashes,
};
await writeFile(resolve(output, 'verification.json'), `${JSON.stringify(verification, null, 2)}\n`);
console.log(JSON.stringify(verification, null, 2));
