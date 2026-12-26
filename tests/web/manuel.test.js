import { test } from "node:test";
import assert from "node:assert/strict";
import { searchChapters } from "../../web/js/tools/manuel.js";

const entries = [
  { text: "Réverbération", keys: "reverberation" },
  { text: "Vérifier l’écart d’envoi", keys: "verifier l'ecart d'envoi" },
  { text: "Gain sur le tutti", keys: "gain sur le tutti" },
];
const chapters = [{ id: "sendcal", title: "Réverbération", entries }];

test("la recherche du manuel tolère les accents, les apostrophes et l’ordre des mots", () => {
  for (const query of [" ENVOI   verifier ", "vérifier l'ecart", "L’ÉCART"]) {
    assert.equal(searchChapters(chapters, query)[0].matches[0].index, 1);
  }
  assert.equal(searchChapters(chapters, "REVERBERATION")[0].matches[0].snippet, "Réverbération");
});

test("une recherche vide ou sans passage commun n’ouvre aucun résultat", () => {
  for (const query of ["", "  ", "gain ecart", "*?[]"]) assert.deepEqual(searchChapters(chapters, query), []);
});
