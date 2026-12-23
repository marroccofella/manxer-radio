// The desk behind "Ask Kit & Ellie": run the player's own functions on the wording listeners use.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';

const page = readFileSync(new URL('./player.html', import.meta.url), 'utf8').replaceAll('\r\n', '\n');
const between = (a, b) => page.slice(page.indexOf(a), page.indexOf(b, page.indexOf(a)));
const {topicWords, deskReports, deskPosts, postLine, namedPosts, heldPosts} = new Function(
  between('const STOP = new Set(', 'const TYPE_WORDS') + between('/* desk:start */', '/* desk:end */')
  + 'return {topicWords, deskReports, deskPosts, postLine, namedPosts, heldPosts: typeof heldPosts === "function" ? heldPosts : f => f?.posts || []};')();
const {posts} = JSON.parse(readFileSync(new URL('./radio-desk/island-facts.json', import.meta.url), 'utf8'));
const report = (title, date = '2026-12-23', extra = {}) => ({title, date, url: 'https://example.org/' + encodeURIComponent(title), publisher: 'Manx Radio', ...extra});
const holders = question => deskPosts(posts, question, topicWords(question));

test('a question about an office finds its holder first', () => {
  for (const [question, role] of [['Who is the Chief Minister?', /^Chief Minister$/], ['who is the speaker of the house of keys', /^Speaker of the House of Keys$/],
    ['lieutenant governor', /^Lieutenant Governor$/], ['Who is President of Tynwald?', /^President of Tynwald$/]])
    assert.match(holders(question)[0]?.role ?? 'none', role, question);
});
test('a name finds that person', () => {
  const found = holders('Juan Watterson');
  assert.ok(found.length && found.every(p => p.person === 'Juan Watterson'));
});
test('a topic or a place is not taken for a question about office holders', () => {
  for (const question of ['weather in Peel', 'ferries', 'housing', 'Christmas events in Ramsey', 'jobs', '', 'what is on']) assert.deepEqual(holders(question), [], question);
});
test('the whole source index is searched, newest first, and a part match is called one', () => {
  const items = [report('Tynwald to debate housing plan', '2026-12-21'), report('Tynwald sits again in January'), report('Ferry timetable out'), report('Bad link', '2026-12-23', {url: 'http://example.org'})];
  const tynwald = deskReports(items, topicWords('tynwald'));
  assert.deepEqual([tynwald.whole, tynwald.items.map(i => i.date)], [true, ['2026-12-23', '2026-12-21']]);
  assert.equal(deskReports(items, topicWords('tynwald housing')).items[0].title, 'Tynwald to debate housing plan');
  assert.equal(deskReports(items, topicWords('ferry strike')).whole, false);
  assert.deepEqual(deskReports(items, topicWords('volcano')).items, []);
  assert.deepEqual(deskReports(items, []).items, []);
});
test('a story naming a person shows one line for each, an office before a seat', () => {
  const named = namedPosts(posts, 'Ard-Shirveishagh Chris Thomas meets Juan Watterson');
  assert.deepEqual(named.map(p => p.person).sort(), ['Chris Thomas', 'Juan Watterson']);
  assert.equal(named.find(p => p.person === 'Chris Thomas').role, 'Chief Minister');
  assert.deepEqual(namedPosts(posts, 'Chris Thomason opens a shop'), []);
});
test('an elected seat says when it was won, not since when it was held', () => {
  const seat = {person: 'A B', role: 'MHK for Ramsey', body: 'House of Keys', status: 'elected', since: '2026-09-24'};
  assert.equal(postLine(seat), 'A B · MHK for Ramsey, House of Keys · elected 24 September 2026');
  assert.match(postLine({...seat, role: 'Chair', status: 'acting', since: '2026-10'}), /acting Chair, House of Keys · since October 2026$/);
});
test('the page itself drops a post on the day its term ends, and all posts once the review is old', () => {
  const facts = {reviewed: '2026-12-23', posts: [{person: 'Stays'}, {person: 'Ends', until: '2027-01-01'}, {person: 'Year', until: '2027'}, {person: 'Month', until: '2027-01'}]};
  const who = day => heldPosts(facts, day).map(p => p.person);
  assert.deepEqual(who('2026-12-31'), ['Stays', 'Ends', 'Year', 'Month']);
  assert.deepEqual(who('2027-01-01'), ['Stays', 'Year']);
  assert.deepEqual(who('2027-05-01'), []);
  assert.deepEqual(heldPosts(null, '2027-01-01'), []);
});
