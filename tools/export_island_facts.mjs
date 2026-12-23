// Writes radio-desk/island-facts.json: who holds which public office, for "Ask Kit & Ellie" and the on-air fact line.
//
// The Britannic Atlas government map is the only source. Its graph applies dated corrections, so the raw research
// files must not be read instead. Re-run after each refresh of the map; never edit the output by hand.
//
//   node --experimental-strip-types tools/export_island_facts.mjs "<Britannic Atlas project folder>" [YYYY-MM-DD]
import { mkdirSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const HELD = new Set(["current", "acting", "caretaker", "elected"]);

/** Posts held on `today` whose own cited page was read and states them. Anything weaker stays on the map. */
export function islandFacts({ governmentGraph, getEntity, holdsOn, getSource, reviewedAt }, today) {
  const posts = [];
  for (const post of governmentGraph.relationships) {
    if (post.predicate !== "holds" || !post.role || !HELD.has(post.status) || !holdsOn(post, today)) continue;
    const person = getEntity(post.subject), body = getEntity(post.object);
    if (!person || !body || body.jurisdiction === "GB") continue;
    const sources = post.evidence.filter((item) => item.verification === "entailed").map((item) => getSource(item.sourceId))
      .filter((source) => source && /^https:\/\//.test(source.url))
      .map((source) => ({ label: `${source.publisher} · ${source.title}`.slice(0, 160), url: source.url }));
    if (!sources.length) continue;
    posts.push({
      person: person.name, role: post.role, body: body.name, status: post.status,
      ...(post.validFrom ? { since: post.validFrom } : {}), ...(post.validTo ? { until: post.validTo } : {}),
      sources: [...new Map(sources.map((source) => [source.url, source])).values()].slice(0, 3),
    });
  }
  return { reviewed: reviewedAt, source: "Britannic Atlas · Isle of Man government map", posts };
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const atlas = process.argv[2];
  if (!atlas) throw new Error("Give the path of the Britannic Atlas project");
  const today = process.argv[3] || new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Isle_of_Man", year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date());
  const { loadGovernment } = await import(pathToFileURL(path.join(atlas, "oracle", "lib", "government-facts.mjs")).href);
  const facts = islandFacts(await loadGovernment(atlas), today);
  if (facts.posts.length < 20) throw new Error(`Only ${facts.posts.length} confirmed posts: check the map before exporting`);
  const folder = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "radio-desk");
  mkdirSync(folder, { recursive: true });
  writeFileSync(path.join(folder, "island-facts.json"), JSON.stringify(facts, null, 1) + "\n");
  console.log(`${facts.posts.length} confirmed posts, map reviewed ${facts.reviewed}, held on ${today}`);
}
