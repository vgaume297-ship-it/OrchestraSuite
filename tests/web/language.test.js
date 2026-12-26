import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import english from "../../web/js/en.js";
import * as french from "../../web/js/i18n.js";

async function loadEnglish() {
  globalThis.window = { location: { href: "http://localhost/?lang=en" } };
  try { return await import("../../web/js/i18n.js?english"); }
  finally { delete globalThis.window; }
}

test("French by default, English preserves interpolation and track names", async () => {
  const { translate, language } = await loadEnglish();
  assert.equal(language, "en");
  assert.equal(french.language, "fr");
  const name = "Réglages {0} $&";
  assert.equal(french.translate`Écouter ${name}`, `Écouter ${name}`);
  assert.equal(translate`Écouter ${name}`, `Play ${name}`);
  assert.equal(translate`${1} · IA ${1} · calcul local ${0}`, "1 · AI 1 · local 0");
});

test("Only display labels change, even for French identifiers", async () => {
  const { localizeMetadata, localizeLayout } = await loadEnglish();
  const spec = { params: [{ label: "Piste", scope: "piste", value: "Piste" }] };
  localizeMetadata("/api/humanizer/spec", spec);
  assert.deepEqual(spec.params[0], { label: "Track", scope: "piste", value: "Piste" });
  const scene = { instruments: [{ label: "Trompette 1", id: "piste" }] };
  localizeLayout(scene, { source: "utilisateur" });
  assert.equal(scene.instruments[0].label, "Trompette 1");
  localizeLayout(scene, { source: "reference" });
  assert.deepEqual(scene.instruments[0], { label: "Trumpet 1", id: "piste" });
  const file = { nom: "Piste", label: "Piste" };
  assert.deepEqual(localizeMetadata("/api/articulations/pistes", file), file);
  assert.equal(file.label, "Piste");
});

test("Remote errors and offline suggestions stay distinguishable", async () => {
  const { localizeMetadata, translateError } = await loadEnglish();
  assert.equal(translateError("OpenRouter · crédits insuffisants (HTTP 402)"), "OpenRouter · insufficient credits (HTTP 402)");
  const fallback = localizeMetadata("/api/articulations/ia/profil?revision=1", {
    source: "heuristique", suggestions: [{ nom: "Heuristique", instruments: { Oboe: {} } }],
    avertissement: "L’assistant est désactivé. La proposition provient des règles locales.",
  });
  assert.equal(fallback.suggestions[0].nom, "Local rules");
  assert.match(fallback.avertissement, /disabled/);
  assert.equal(fallback.source, "heuristique");
});

test("English catalog uses only declared arguments and never replaces an API route", () => {
  for (const [source, target] of Object.entries(english)) {
    assert.ok(target.trim() && !source.startsWith("/api/"), source);
    for (const token of target.match(/\{\d+\}/g) || []) assert.ok(source.includes(token), source);
  }
  const code = readFileSync(new URL("../../web/js/tools/articulations.js", import.meta.url), "utf8");
  assert.doesNotMatch(code, /midiPath\(translate/);
});
