import { test } from "node:test";
import assert from "node:assert/strict";
import { fmt, setDecimal, api, ApiError, sheetLabel } from "../../web/js/ui.js";
import { interpolate } from "../../web/js/curve.js";

test("durées arrondies et accords des nombres", () => {
  assert.equal(fmt.dur(59.99), "1 min 00 s");
  assert.equal(fmt.dur(119.99), "2 min 00 s");
  assert.equal(fmt.dur(null), "—");
  assert.equal(fmt.count(1, "canal", "canaux"), "1 canal");
  assert.equal(fmt.count(2, "canal", "canaux"), "2 canaux");
});

test("niveaux signés et séparateur de décimales", () => {
  assert.equal(fmt.db(-0.02), "0,0 dB");
  assert.equal(fmt.db(2), "+2,0 dB");
  assert.equal(fmt.db(null), "—");
  setDecimal(".");
  try { assert.equal(fmt.db(-2.39), "−2.4 dB"); }
  finally { setDecimal(","); }
});

test("interpolation par segments et maintien aux extrémités", () => {
  const points = [{ x: 0.2, y: 30 }, { x: 0.6, y: 90 }];
  assert.equal(interpolate([], 1), null);
  assert.equal(interpolate(points, 0), 30);
  assert.ok(Math.abs(interpolate(points, 0.4) - 60) < 1e-8);
  assert.equal(interpolate(points, 1), 90);
});

test("erreurs API lisibles et annulation distincte d’une panne réseau", async t => {
  const send = t.mock.method(globalThis, "fetch", async () =>
    Response.json({ detail: "Le lot a changé." }, { status: 409 }));
  await assert.rejects(api("/essai", { json: {} }), e =>
    e instanceof ApiError && e.status === 409 && e.message === "Le lot a changé.");
  assert.equal(send.mock.calls[0].arguments[1].method, "POST");
  send.mock.mockImplementation(async () => { throw new DOMException("Annulé", "AbortError"); });
  await assert.rejects(api("/essai"), { name: "AbortError" });
});

test("unités et libellés de tableau", () => {
  assert.equal(fmt.bytes(2048), "2 Kio");
  assert.equal(fmt.bytes(1572864), "1,5 Mio");
  assert.equal(fmt.bytes(2 ** 31), "2,00 Gio");
  assert.equal(sheetLabel("Violons\tI\nSolo"), "Violons I Solo");
  assert.equal(sheetLabel("  =1+1"), "'=1+1");
  assert.equal(sheetLabel("  @piste"), "'@piste");
  assert.equal(sheetLabel("  Flûte   "), "Flûte");
});
