# Index du code

[Retour au wiki](README.md)

Cet index relie **902 fonctions Python** et **543 fonctions JavaScript** à leur définition. Ouvrez un fichier pour parcourir ses symboles dans l’ordre du code.

Il couvre le lanceur, les moteurs et les modules de l’interface. Les tests, les scripts de maintenance, les lambdas et les rappels anonymes restent dans leurs fichiers respectifs.

Dans les signatures, `=…` indique une valeur par défaut et `async` une fonction asynchrone. En Python, les arguments avant `/` sont positionnels et ceux après `*` doivent être nommés. Un lien HTTP mène au [contrat des requêtes](api.md).

Pour actualiser les liens, exécutez `npm ci --ignore-scripts` puis `python3 scripts/inventaire.py`.

## Application et services communs

<details>
<summary><code>run.py</code> · 5</summary>

[Ouvrir le fichier](../../run.py)

- [`port_in_use(port)`](../../run.py#L27)
- [`is_suite(port, data_dir)`](../../run.py#L33)
- [`reserve_workspace(data)`](../../run.py#L53)
- [`open_when_ready(url, port)`](../../run.py#L77)
- [`main()`](../../run.py#L85)

</details>

<details>
<summary><code>suite/app.py</code> · 11</summary>

[Ouvrir le fichier](../../suite/app.py)

- [`_local_docs(app)`](../../suite/app.py#L23)
- [`_local_docs.documentation()`](../../suite/app.py#L28)
- [`_local_docs.swagger_js()`](../../suite/app.py#L32)
- [`_local_docs.swagger_css()`](../../suite/app.py#L36)
- [`create_app(data_dir=…, fresh_session=…)`](../../suite/app.py#L40)
- [`create_app.get_manual()`](../../suite/app.py#L93) · [`GET /api/manuel`](api.md)
- [`create_app.version()`](../../suite/app.py#L98) · [`GET /api/version`](api.md)
- [`async create_app.value_error(_request, exc)`](../../suite/app.py#L105)
- [`async create_app.local_access(request, call_next)`](../../suite/app.py#L109)
- [`create_app.index()`](../../suite/app.py#L139)
- [`create_app.legacy_page(request)`](../../suite/app.py#L145)

</details>

<details>
<summary><code>suite/core/audio.py</code> · 6</summary>

[Ouvrir le fichier](../../suite/core/audio.py)

- [`browser_preview(path, cache_dir)`](../../suite/core/audio.py#L20)
- [`peak_amplitude(length, read, *, block=…, oversample=…, margin=…)`](../../suite/core/audio.py#L44)
- [`stream_peak(stream, *, before_read=…, **kwargs)`](../../suite/core/audio.py#L69)
- [`stream_peak.read(lo, hi)`](../../suite/core/audio.py#L71)
- [`k_weights(rate)`](../../suite/core/audio.py#L80)
- [`loudness_blocks(blocks, rate, channels, block_s=…, hop_s=…)`](../../suite/core/audio.py#L90)

</details>

<details>
<summary><code>suite/core/files.py</code> · 11</summary>

[Ouvrir le fichier](../../suite/core/files.py)

- [`safe_filename(name, default=…)`](../../suite/core/files.py#L22)
- [`validate_outputs(inputs, outputs)`](../../suite/core/files.py#L43)
- [`validate_outputs.register(path)`](../../suite/core/files.py#L47)
- [`atomic_output(target)`](../../suite/core/files.py#L73)
- [`csv_cell(value)`](../../suite/core/files.py#L87)
- [`check_extension(name, allowed)`](../../suite/core/files.py#L96)
- [`async read_upload(upload, max_bytes)`](../../suite/core/files.py#L104)
- [`async save_upload(upload, dest_dir, max_bytes, name=…)`](../../suite/core/files.py#L124)
- [`save_upload.copy_limited()`](../../suite/core/files.py#L128)
- [`resolve_inside(base, name)`](../../suite/core/files.py#L145)
- [`clear_dir(path)`](../../suite/core/files.py#L154)

</details>

<details>
<summary><code>suite/core/llm.py</code> · 15</summary>

[Ouvrir le fichier](../../suite/core/llm.py)

- [`configure(cfg)`](../../suite/core/llm.py#L33)
- [`feature_enabled(name)`](../../suite/core/llm.py#L52)
- [`strip_think(text)`](../../suite/core/llm.py#L66)
- [`extract_json(text)`](../../suite/core/llm.py#L71)
- [`_english_messages(messages)`](../../suite/core/llm.py#L88)
- [`chat(messages, timeout=…, temperature=…, json_format=…, model=…)`](../../suite/core/llm.py#L101)
- [`_local_open(request, timeout)`](../../suite/core/llm.py#L165)
- [`alive(timeout=…)`](../../suite/core/llm.py#L171)
- [`status(force=…)`](../../suite/core/llm.py#L183)
- [`create_router()`](../../suite/core/llm.py#L205)
- [`create_router.llm_status(refresh=…)`](../../suite/core/llm.py#L209) · [`GET /api/llm/status`](api.md)
- [`create_router.update_key(body, request)`](../../suite/core/llm.py#L219) · [`PUT /api/llm/key`](api.md)
- [`create_router.models()`](../../suite/core/llm.py#L234) · [`GET /api/llm/models`](api.md)
- [`create_router.test()`](../../suite/core/llm.py#L254) · [`POST /api/llm/test`](api.md)
- [`create_router.try_prompt(body)`](../../suite/core/llm.py#L275) · [`POST /api/llm/try`](api.md)

</details>

<details>
<summary><code>suite/core/logbuffer.py</code> · 13</summary>

[Ouvrir le fichier](../../suite/core/logbuffer.py)

- [`tool_of(name)`](../../suite/core/logbuffer.py#L27)
- [`BufferHandler.__init__(self, capacity=…)`](../../suite/core/logbuffer.py#L36)
- [`BufferHandler.emit(self, record)`](../../suite/core/logbuffer.py#L42)
- [`BufferHandler.query(self, level=…, tool=…, q=…, after=…, limit=…)`](../../suite/core/logbuffer.py#L55)
- [`BufferHandler.clear(self)`](../../suite/core/logbuffer.py#L64)
- [`install()`](../../suite/core/logbuffer.py#L72)
- [`set_detail(detailed)`](../../suite/core/logbuffer.py#L84)
- [`_fmt(r)`](../../suite/core/logbuffer.py#L88)
- [`create_router(handler)`](../../suite/core/logbuffer.py#L92)
- [`create_router.logs(level=…, tool=…, q=…, after=…)`](../../suite/core/logbuffer.py#L96) · [`GET /api/logs`](api.md)
- [`create_router.export(level=…, tool=…, q=…)`](../../suite/core/logbuffer.py#L102) · [`GET /api/logs/export`](api.md)
- [`create_router.clear()`](../../suite/core/logbuffer.py#L108) · [`DELETE /api/logs`](api.md)
- [`create_router.detail(body)`](../../suite/core/logbuffer.py#L113) · [`POST /api/logs/detail`](api.md)

</details>

<details>
<summary><code>suite/core/manual.py</code> · 2</summary>

[Ouvrir le fichier](../../suite/core/manual.py)

- [`_chapter(markdown, source)`](../../suite/core/manual.py#L25)
- [`manual(language=…)`](../../suite/core/manual.py#L53)

</details>

<details>
<summary><code>suite/core/midi.py</code> · 18</summary>

[Ouvrir le fichier](../../suite/core/midi.py)

- [`TrackInfo.copy(self)`](../../suite/core/midi.py#L70)
- [`display_name(raw)`](../../suite/core/midi.py#L85)
- [`raw_name(text)`](../../suite/core/midi.py#L99)
- [`_encodable(text)`](../../suite/core/midi.py#L113)
- [`track_info(inst)`](../../suite/core/midi.py#L125)
- [`channel_of(inst)`](../../suite/core/midi.py#L129)
- [`derive_instrument(src, name, notes=…, copy_controls=…)`](../../suite/core/midi.py#L136)
- [`load_midi(data)`](../../suite/core/midi.py#L160)
- [`load_midi.read_track(ti, track)`](../../suite/core/midi.py#L177)
- [`load_midi.read_track.get_inst(ch)`](../../suite/core/midi.py#L209)
- [`load_midi.read_track.control_target(ch)`](../../suite/core/midi.py#L225)
- [`_conductor_from_pm(pm)`](../../suite/core/midi.py#L316)
- [`_relative(abs_events, end_tick)`](../../suite/core/midi.py#L337)
- [`_clamp7(v)`](../../suite/core/midi.py#L347)
- [`write_midi(pm)`](../../suite/core/midi.py#L351)
- [`write_midi.tick(t)`](../../suite/core/midi.py#L358)
- [`write_midi.write_track(inst)`](../../suite/core/midi.py#L373)
- [`write_midi.write_track.add(t, order, msg, key=…)`](../../suite/core/midi.py#L394)

</details>

<details>
<summary><code>suite/core/openrouter.py</code> · 6</summary>

[Ouvrir le fichier](../../suite/core/openrouter.py)

- [`validate_endpoint(value)`](../../suite/core/openrouter.py#L21)
- [`key()`](../../suite/core/openrouter.py#L37)
- [`save_key(value)`](../../suite/core/openrouter.py#L46)
- [`NoRedirect.redirect_request(self, *args, **kwargs)`](../../suite/core/openrouter.py#L61)
- [`request(path, payload=…, timeout=…, token=…)`](../../suite/core/openrouter.py#L65)
- [`complete(messages, model, temperature, budget, json_format, timeout)`](../../suite/core/openrouter.py#L86)

</details>

<details>
<summary><code>suite/core/prefs.py</code> · 16</summary>

[Ouvrir le fichier](../../suite/core/prefs.py)

- [`_deep_merge(base, patch)`](../../suite/core/prefs.py#L57)
- [`PrefsStore.__init__(self, path)`](../../suite/core/prefs.py#L68)
- [`PrefsStore._load(self)`](../../suite/core/prefs.py#L74)
- [`PrefsStore._save(self)`](../../suite/core/prefs.py#L99)
- [`PrefsStore.get(self, section=…)`](../../suite/core/prefs.py#L104)
- [`PrefsStore.update(self, section, patch, replace=…)`](../../suite/core/prefs.py#L108)
- [`PrefsStore.reset(self, section)`](../../suite/core/prefs.py#L128)
- [`PrefsStore.on_change(self, cb)`](../../suite/core/prefs.py#L131)
- [`_validate(section, patch)`](../../suite/core/prefs.py#L135)
- [`init_store(path)`](../../suite/core/prefs.py#L196)
- [`get_store()`](../../suite/core/prefs.py#L202)
- [`read_file_prefs(path)`](../../suite/core/prefs.py#L207)
- [`create_router(store)`](../../suite/core/prefs.py#L212)
- [`create_router.all_prefs()`](../../suite/core/prefs.py#L216) · [`GET /api/prefs`](api.md)
- [`create_router.put_section(section, body=…, replace=…)`](../../suite/core/prefs.py#L220) · [`PUT /api/prefs/{section}`](api.md)
- [`create_router.reset_section(section)`](../../suite/core/prefs.py#L231) · [`DELETE /api/prefs/{section}`](api.md)

</details>

<details>
<summary><code>suite/core/testrunner.py</code> · 10</summary>

[Ouvrir le fichier](../../suite/core/testrunner.py)

- [`_module_of(classname)`](../../suite/core/testrunner.py#L24)
- [`parse_junit(path)`](../../suite/core/testrunner.py#L37)
- [`TestRunner.__init__(self, root)`](../../suite/core/testrunner.py#L66)
- [`TestRunner.available(self)`](../../suite/core/testrunner.py#L72)
- [`TestRunner.start(self, slow)`](../../suite/core/testrunner.py#L75)
- [`TestRunner._run(self, slow)`](../../suite/core/testrunner.py#L88)
- [`TestRunner.snapshot(self)`](../../suite/core/testrunner.py#L124)
- [`create_router(root)`](../../suite/core/testrunner.py#L129)
- [`create_router.status()`](../../suite/core/testrunner.py#L134) · [`GET /api/tests`](api.md)
- [`create_router.run(body=…)`](../../suite/core/testrunner.py#L138) · [`POST /api/tests/run`](api.md)

</details>

## Articulations

<details>
<summary><code>suite/articulations/api.py</code> · 45</summary>

[Ouvrir le fichier](../../suite/articulations/api.py)

- [`_read_upload_sync(upload, max_bytes)`](../../suite/articulations/api.py#L51)
- [`_global_info(pm)`](../../suite/articulations/api.py#L68)
- [`_tracks_info(pm, catalog=…)`](../../suite/articulations/api.py#L81)
- [`_recommended_mode(tracks)`](../../suite/articulations/api.py#L113)
- [`_Session.__init__(self)`](../../suite/articulations/api.py#L124)
- [`_Session.persist(self)`](../../suite/articulations/api.py#L143)
- [`_Session.reset_file(self)`](../../suite/articulations/api.py#L149)
- [`_Session.catalog(self)`](../../suite/articulations/api.py#L159)
- [`_Session.check_revision(self, revision)`](../../suite/articulations/api.py#L162)
- [`_Session.require_file(self)`](../../suite/articulations/api.py#L166)
- [`_load(data)`](../../suite/articulations/api.py#L172)
- [`_download_name(name)`](../../suite/articulations/api.py#L179)
- [`create_router(data_dir)`](../../suite/articulations/api.py#L186)
- [`create_router.purge_jobs()`](../../suite/articulations/api.py#L195)
- [`create_router.finish(job, status, **fields)`](../../suite/articulations/api.py#L207)
- [`create_router.run_job(job, data, opts)`](../../suite/articulations/api.py#L211)
- [`create_router.run_job.progress(done, total, current)`](../../suite/articulations/api.py#L230)
- [`create_router.spec()`](../../suite/articulations/api.py#L286) · [`GET /api/articulations/spec`](api.md)
- [`create_router.state()`](../../suite/articulations/api.py#L299) · [`GET /api/articulations/etat`](api.md)
- [`create_router.get_catalogue()`](../../suite/articulations/api.py#L316) · [`GET /api/articulations/catalogue`](api.md)
- [`create_router.get_dispatch_config()`](../../suite/articulations/api.py#L322) · [`GET /api/articulations/dispatch-config`](api.md)
- [`create_router.upload(file=…)`](../../suite/articulations/api.py#L328) · [`POST /api/articulations/upload`](api.md)
- [`create_router.current_tracks(revision=…)`](../../suite/articulations/api.py#L348) · [`GET /api/articulations/pistes`](api.md)
- [`create_router.revert(revision=…)`](../../suite/articulations/api.py#L361) · [`POST /api/articulations/revert`](api.md)
- [`create_router.download(original=…, revision=…)`](../../suite/articulations/api.py#L376) · [`GET /api/articulations/download`](api.md)
- [`create_router.merge(revision=…)`](../../suite/articulations/api.py#L390) · [`POST /api/articulations/merge`](api.md)
- [`create_router.upload_articulations(file=…)`](../../suite/articulations/api.py#L414) · [`POST /api/articulations/upload-articulations`](api.md)
- [`create_router.get_articulations()`](../../suite/articulations/api.py#L431) · [`GET /api/articulations/articulations`](api.md)
- [`create_router.clear_articulations()`](../../suite/articulations/api.py#L438) · [`DELETE /api/articulations/articulations`](api.md)
- [`create_router.roles_payload()`](../../suite/articulations/api.py#L445)
- [`create_router.get_roles()`](../../suite/articulations/api.py#L452) · [`GET /api/articulations/roles`](api.md)
- [`create_router.set_roles(body=…, revision=…)`](../../suite/articulations/api.py#L457) · [`POST /api/articulations/roles`](api.md)
- [`create_router.roles_detection(force=…, revision=…)`](../../suite/articulations/api.py#L492) · [`GET /api/articulations/roles/detection`](api.md)
- [`create_router.reset_role_profiles()`](../../suite/articulations/api.py#L505) · [`DELETE /api/articulations/roles/profiles`](api.md)
- [`create_router.reglages_payload()`](../../suite/articulations/api.py#L511)
- [`create_router.get_reglages()`](../../suite/articulations/api.py#L517) · [`GET /api/articulations/reglages`](api.md)
- [`create_router.set_reglages(body=…)`](../../suite/articulations/api.py#L522) · [`POST /api/articulations/reglages`](api.md)
- [`create_router.reset_reglages()`](../../suite/articulations/api.py#L544) · [`DELETE /api/articulations/reglages`](api.md)
- [`create_router.start_dispatch(body=…, revision=…)`](../../suite/articulations/api.py#L552) · [`POST /api/articulations/dispatch`](api.md)
- [`create_router.dispatch_status(job_id)`](../../suite/articulations/api.py#L594) · [`GET /api/articulations/dispatch/status/{job_id}`](api.md)
- [`create_router.dispatch_cancel(job_id)`](../../suite/articulations/api.py#L603) · [`POST /api/articulations/dispatch/cancel/{job_id}`](api.md)
- [`create_router.rapport(review_only=…, instrument=…, offset=…, limit=…, revision=…)`](../../suite/articulations/api.py#L615) · [`GET /api/articulations/rapport`](api.md)
- [`create_router.validate(body=…, revision=…)`](../../suite/articulations/api.py#L635) · [`POST /api/articulations/validate`](api.md)
- [`create_router.ia_profil(body=…, revision=…)`](../../suite/articulations/api.py#L655) · [`POST /api/articulations/ia/profil`](api.md)
- [`create_router.ia_profil_technique()`](../../suite/articulations/api.py#L670) · [`GET /api/articulations/ia/profil-technique`](api.md)

</details>

<details>
<summary><code>suite/articulations/dispatch_by_articulation.py</code> · 61</summary>

[Ouvrir le fichier](../../suite/articulations/dispatch_by_articulation.py)

- [`_s(key, default, lo, hi, step, label, description)`](../../suite/articulations/dispatch_by_articulation.py#L46)
- [`clamp_setting(key, value)`](../../suite/articulations/dispatch_by_articulation.py#L122)
- [`resolve_settings(instrument_cfg=…, reglages=…)`](../../suite/articulations/dispatch_by_articulation.py#L137)
- [`_resolve_instrument_id(program, inst_name=…)`](../../suite/articulations/dispatch_by_articulation.py#L336)
- [`_resolve_instrument_family(program, inst_name=…)`](../../suite/articulations/dispatch_by_articulation.py#L350)
- [`_profile_articulations(role)`](../../suite/articulations/dispatch_by_articulation.py#L591)
- [`_window_bounds(onsets, t, window_s)`](../../suite/articulations/dispatch_by_articulation.py#L602)
- [`_detect_role(inst, window_s=…, hop_s=…)`](../../suite/articulations/dispatch_by_articulation.py#L606)
- [`_extract_window_features(notes, win_start, win_end, pitch_min_ref, pitch_max_ref)`](../../suite/articulations/dispatch_by_articulation.py#L638)
- [`_gaussian_match(value, target_mean, target_std)`](../../suite/articulations/dispatch_by_articulation.py#L737)
- [`_score_role(features, role_target)`](../../suite/articulations/dispatch_by_articulation.py#L745)
- [`_classify_role(features, allowed_roles=…, ambiguity_threshold=…)`](../../suite/articulations/dispatch_by_articulation.py#L756)
- [`_smooth_role_sequence(roles, window_size=…)`](../../suite/articulations/dispatch_by_articulation.py#L807)
- [`_classify_role_scores(features, allowed_roles=…)`](../../suite/articulations/dispatch_by_articulation.py#L823)
- [`resolve_roles_ensemble(instruments, window_s=…, hop_s=…, fixed=…)`](../../suite/articulations/dispatch_by_articulation.py#L843)
- [`_get_role_profile(role, role_profiles=…)`](../../suite/articulations/dispatch_by_articulation.py#L915)
- [`group_simultaneous(notes, tol_s=…)`](../../suite/articulations/dispatch_by_articulation.py#L932)
- [`_build_context(groups, cfg=…, pm=…)`](../../suite/articulations/dispatch_by_articulation.py#L945)
- [`_score_group(ctx, i, cfg)`](../../suite/articulations/dispatch_by_articulation.py#L1055)
- [`_pair_linkable(ctx, i, c, gap_s, qn)`](../../suite/articulations/dispatch_by_articulation.py#L1124)
- [`_pair_links(ctx, cfg)`](../../suite/articulations/dispatch_by_articulation.py#L1148)
- [`legato_links(ctx, cfg)`](../../suite/articulations/dispatch_by_articulation.py#L1157)
- [`_demote_lonely_legato(results, base, link, ctx)`](../../suite/articulations/dispatch_by_articulation.py#L1167)
- [`_near_pair(ctx, lo, gap_s)`](../../suite/articulations/dispatch_by_articulation.py#L1188)
- [`enforce_legato_partners(final, ctx, cfg, relabel)`](../../suite/articulations/dispatch_by_articulation.py#L1201)
- [`enforce_legato_partners.strict(i)`](../../suite/articulations/dispatch_by_articulation.py#L1217)
- [`enforce_legato_partners.partner(i, j)`](../../suite/articulations/dispatch_by_articulation.py#L1222)
- [`_absorb_orphans(results, ctx, cfg)`](../../suite/articulations/dispatch_by_articulation.py#L1246)
- [`_absorb_orphans.near(i, j)`](../../suite/articulations/dispatch_by_articulation.py#L1262)
- [`classify_groups(groups, ctx, cfg)`](../../suite/articulations/dispatch_by_articulation.py#L1281)
- [`_calc_intensity(notes)`](../../suite/articulations/dispatch_by_articulation.py#L1312)
- [`resolve_articulation(candidate, confidence, role_profile, dur_max=…, staccato_s=…, polyphony=…, allow_legato=…)`](../../suite/articulations/dispatch_by_articulation.py#L1361)
- [`_fallback_order(avail, dur_max, staccato_s)`](../../suite/articulations/dispatch_by_articulation.py#L1409)
- [`_pick_available_fallback(avail, dur_max, staccato_s, default=…)`](../../suite/articulations/dispatch_by_articulation.py#L1426)
- [`_MonoTimeline.__init__(self, overlap_ratio)`](../../suite/articulations/dispatch_by_articulation.py#L1436)
- [`_MonoTimeline.add(self, notes)`](../../suite/articulations/dispatch_by_articulation.py#L1441)
- [`_MonoTimeline.accepts(self, group)`](../../suite/articulations/dispatch_by_articulation.py#L1447)
- [`_phrase_label_duration_incompatible(label, duration_max_s, staccato_s)`](../../suite/articulations/dispatch_by_articulation.py#L1473)
- [`_pizzicato_program_override(inst, shown, n_groups, force=…)`](../../suite/articulations/dispatch_by_articulation.py#L1497)
- [`_pizzicato_program_fragment(inst, instruments)`](../../suite/articulations/dispatch_by_articulation.py#L1511)
- [`_sample_phrase(phrase_indices, curve_lookup, classifications, rng, duration_maxs, allow_pizzicato=…)`](../../suite/articulations/dispatch_by_articulation.py#L1525)
- [`_technique_available(label, out_names, shown_name)`](../../suite/articulations/dispatch_by_articulation.py#L1548)
- [`process_instrument(inst, cfg, out_names, *, role=…, role_profiles=…, role_sequence=…, window_params=…, pm=…, curve_fn=…, seed=…, passthrough_name=…, force_pizzicato_program=…)`](../../suite/articulations/dispatch_by_articulation.py#L1555)
- [`process_instrument._degrade(i, lab)`](../../suite/articulations/dispatch_by_articulation.py#L1611)
- [`process_instrument._relabel(i)`](../../suite/articulations/dispatch_by_articulation.py#L1668)
- [`lookup_by_name(mapping, *candidates)`](../../suite/articulations/dispatch_by_articulation.py#L1782)
- [`_catalog_entry(catalog, base)`](../../suite/articulations/dispatch_by_articulation.py#L1808)
- [`plan_instrument(inst, index, opts)`](../../suite/articulations/dispatch_by_articulation.py#L1818)
- [`public_plan(plan)`](../../suite/articulations/dispatch_by_articulation.py#L1870)
- [`plan_file(pm, opts=…)`](../../suite/articulations/dispatch_by_articulation.py#L1874)
- [`summarize_role_sequence(sequence)`](../../suite/articulations/dispatch_by_articulation.py#L1879)
- [`_ref_time(pm, t)`](../../suite/articulations/dispatch_by_articulation.py#L1895)
- [`_RefNote.__init__(self, n, pm)`](../../suite/articulations/dispatch_by_articulation.py#L1903)
- [`_RefInstrument.__init__(self, inst, pm)`](../../suite/articulations/dispatch_by_articulation.py#L1909)
- [`_resolve_roles(instruments, plans, opts, pm=…)`](../../suite/articulations/dispatch_by_articulation.py#L1915)
- [`detect_roles(pm, opts=…)`](../../suite/articulations/dispatch_by_articulation.py#L1933)
- [`_has_content(inst)`](../../suite/articulations/dispatch_by_articulation.py#L1958)
- [`dispatch_pm(pm, opts=…, progress=…, cancelled=…, chat=…)`](../../suite/articulations/dispatch_by_articulation.py#L1962)
- [`dispatch_pm._curves(inst, groups, phrases, role)`](../../suite/articulations/dispatch_by_articulation.py#L1983)
- [`_load_json(path)`](../../suite/articulations/dispatch_by_articulation.py#L2076)
- [`main(argv=…)`](../../suite/articulations/dispatch_by_articulation.py#L2086)

</details>

<details>
<summary><code>suite/articulations/llm_advisor.py</code> · 15</summary>

[Ouvrir le fichier](../../suite/articulations/llm_advisor.py)

- [`get_instrument_family(program)`](../../suite/articulations/llm_advisor.py#L46)
- [`_percentile(values, q)`](../../suite/articulations/llm_advisor.py#L55)
- [`_std(values)`](../../suite/articulations/llm_advisor.py#L62)
- [`extract_features(pm)`](../../suite/articulations/llm_advisor.py#L69)
- [`sanitize_dispatch_config(raw)`](../../suite/articulations/llm_advisor.py#L136)
- [`sanitize_roles(raw)`](../../suite/articulations/llm_advisor.py#L188)
- [`normalize_llm_response(parsed)`](../../suite/articulations/llm_advisor.py#L195)
- [`infer_roles_from_features(features)`](../../suite/articulations/llm_advisor.py#L232)
- [`_compute_family_pitch_percentile(programme, inst_name, hauteur_min, hauteur_max)`](../../suite/articulations/llm_advisor.py#L252)
- [`_infer_role_from_data(famille, programme, notes_total, pitch_percentile=…)`](../../suite/articulations/llm_advisor.py#L264)
- [`heuristic_profile(pm, catalog=…, reglages=…)`](../../suite/articulations/llm_advisor.py#L304)
- [`_build_messages(features, intention, catalog)`](../../suite/articulations/llm_advisor.py#L335)
- [`UnusableResponse.__init__(self, message, raw)`](../../suite/articulations/llm_advisor.py#L374)
- [`request_ai_profile(pm, intention=…, catalog=…, chat=…)`](../../suite/articulations/llm_advisor.py#L379)
- [`suggest_profile(pm, intention=…, catalog=…, reglages=…, chat=…, check_alive=…)`](../../suite/articulations/llm_advisor.py#L398)

</details>

<details>
<summary><code>suite/articulations/merge_tracks_by_name.py</code> · 4</summary>

[Ouvrir le fichier](../../suite/articulations/merge_tracks_by_name.py)

- [`_key(inst)`](../../suite/articulations/merge_tracks_by_name.py#L30)
- [`merge_pm(pm)`](../../suite/articulations/merge_tracks_by_name.py#L36)
- [`merge_bytes(data)`](../../suite/articulations/merge_tracks_by_name.py#L82)
- [`main(argv=…)`](../../suite/articulations/merge_tracks_by_name.py#L89)

</details>

<details>
<summary><code>suite/articulations/naming.py</code> · 10</summary>

[Ouvrir le fichier](../../suite/articulations/naming.py)

- [`label_title(label)`](../../suite/articulations/naming.py#L38)
- [`_alpha(token)`](../../suite/articulations/naming.py#L43)
- [`split_track_name(name)`](../../suite/articulations/naming.py#L47)
- [`is_articulated(name)`](../../suite/articulations/naming.py#L64)
- [`articulation_to_label(articulation)`](../../suite/articulations/naming.py#L68)
- [`normalize(text)`](../../suite/articulations/naming.py#L77)
- [`default_output_name(base, label)`](../../suite/articulations/naming.py#L86)
- [`is_percussion(name, is_drum=…)`](../../suite/articulations/naming.py#L118)
- [`is_polyphonic_instrument(name, program=…)`](../../suite/articulations/naming.py#L122)
- [`is_monophonic_instrument(name, program=…)`](../../suite/articulations/naming.py#L131)

</details>

<details>
<summary><code>suite/articulations/phrase_curves.py</code> · 13</summary>

[Ouvrir le fichier](../../suite/articulations/phrase_curves.py)

- [`seconds_to_qn(pm, seconds)`](../../suite/articulations/phrase_curves.py#L38)
- [`span_qn(pm, start, end)`](../../suite/articulations/phrase_curves.py#L43)
- [`segment_phrases_qn(groups, gap_after, pm, phrase_gap_qn=…)`](../../suite/articulations/phrase_curves.py#L53)
- [`sanitize_points(points)`](../../suite/articulations/phrase_curves.py#L73)
- [`make_interpolator(points)`](../../suite/articulations/phrase_curves.py#L93)
- [`make_interpolator.interp(x)`](../../suite/articulations/phrase_curves.py#L101)
- [`fallback_curves()`](../../suite/articulations/phrase_curves.py#L117)
- [`_phrase_summary(groups, phrase_indices, phrase_id, role, pm, max_notes=…)`](../../suite/articulations/phrase_curves.py#L137)
- [`parse_curve_batch(raw)`](../../suite/articulations/phrase_curves.py#L169)
- [`generate_phrase_curves(pm, inst, groups, phrase_indices_list, role=…, batch_size=…, cancelled=…, chat=…, stats=…)`](../../suite/articulations/phrase_curves.py#L208)
- [`build_curve_lookup(groups, phrase_results)`](../../suite/articulations/phrase_curves.py#L253)
- [`sample_long_group(dynamics_target, rng)`](../../suite/articulations/phrase_curves.py#L272)
- [`sample_short_group(detachment_target, rng, allow_pizzicato=…)`](../../suite/articulations/phrase_curves.py#L278)

</details>

<details>
<summary><code>suite/articulations/validate_articulations.py</code> · 17</summary>

[Ouvrir le fichier](../../suite/articulations/validate_articulations.py)

- [`strip_rtf(text)`](../../suite/articulations/validate_articulations.py#L52)
- [`strip_rtf.emit(s)`](../../suite/articulations/validate_articulations.py#L66)
- [`_is_articulation_phrase(text)`](../../suite/articulations/validate_articulations.py#L146)
- [`_clean_cell(cell)`](../../suite/articulations/validate_articulations.py#L152)
- [`names_from_lines(lines)`](../../suite/articulations/validate_articulations.py#L159)
- [`dedupe(names)`](../../suite/articulations/validate_articulations.py#L192)
- [`decode_text(data)`](../../suite/articulations/validate_articulations.py#L204)
- [`parse_catalog(content, filename=…)`](../../suite/articulations/validate_articulations.py#L213)
- [`names_from_json(data)`](../../suite/articulations/validate_articulations.py#L228)
- [`catalog_instruments(names)`](../../suite/articulations/validate_articulations.py#L242)
- [`load_bundled_catalog()`](../../suite/articulations/validate_articulations.py#L253)
- [`load_catalog(path)`](../../suite/articulations/validate_articulations.py#L258)
- [`CatalogIndex.build(cls, names)`](../../suite/articulations/validate_articulations.py#L276)
- [`_ratio(a, b)`](../../suite/articulations/validate_articulations.py#L288)
- [`match_name(name, index)`](../../suite/articulations/validate_articulations.py#L292)
- [`validate_track_names(raw_names, catalog)`](../../suite/articulations/validate_articulations.py#L324)
- [`main(argv=…)`](../../suite/articulations/validate_articulations.py#L354)

</details>

## Humanizer

<details>
<summary><code>suite/humanizer/api.py</code> · 24</summary>

[Ouvrir le fichier](../../suite/humanizer/api.py)

- [`HumanizerState.__init__(self)`](../../suite/humanizer/api.py#L60)
- [`HumanizerState.load(self, data, name)`](../../suite/humanizer/api.py#L65)
- [`HumanizerState.current(self, source_id=…)`](../../suite/humanizer/api.py#L76)
- [`HumanizerState.peek(self)`](../../suite/humanizer/api.py#L84)
- [`HumanizerState.set_result(self, name, data, source)`](../../suite/humanizer/api.py#L88)
- [`HumanizerState.result(self)`](../../suite/humanizer/api.py#L94)
- [`_parse_midi(data)`](../../suite/humanizer/api.py#L101)
- [`_track_name(inst)`](../../suite/humanizer/api.py#L138)
- [`tracks_info(pm)`](../../suite/humanizer/api.py#L142)
- [`global_info(pm)`](../../suite/humanizer/api.py#L164)
- [`_file_payload(loaded)`](../../suite/humanizer/api.py#L181)
- [`_parse_seed(value, fixes)`](../../suite/humanizer/api.py#L186)
- [`_output_name(name)`](../../suite/humanizer/api.py#L196)
- [`create_router()`](../../suite/humanizer/api.py#L206)
- [`create_router.spec()`](../../suite/humanizer/api.py#L211) · [`GET /api/humanizer/spec`](api.md)
- [`create_router.defaults()`](../../suite/humanizer/api.py#L217) · [`GET /api/humanizer/defaults`](api.md)
- [`create_router.current_state()`](../../suite/humanizer/api.py#L221) · [`GET /api/humanizer/state`](api.md)
- [`create_router.original_midi(source_id=…)`](../../suite/humanizer/api.py#L228) · [`GET /api/humanizer/original`](api.md)
- [`async create_router.upload(file=…)`](../../suite/humanizer/api.py#L234) · [`POST /api/humanizer/upload`](api.md)
- [`create_router.humanize(body)`](../../suite/humanizer/api.py#L242) · [`POST /api/humanizer/humanize`](api.md)
- [`create_router.download_result()`](../../suite/humanizer/api.py#L295) · [`GET /api/humanizer/result`](api.md)
- [`create_router.curves(body)`](../../suite/humanizer/api.py#L303) · [`POST /api/humanizer/curves`](api.md)
- [`create_router.technical_profile()`](../../suite/humanizer/api.py#L323) · [`GET /api/humanizer/technical-profile`](api.md)
- [`create_router.ai_profile(body)`](../../suite/humanizer/api.py#L327) · [`POST /api/humanizer/ai/profile`](api.md)

</details>

<details>
<summary><code>suite/humanizer/curve_generation.py</code> · 10</summary>

[Ouvrir le fichier](../../suite/humanizer/curve_generation.py)

- [`_extract_cc_curve(inst, t_start, t_end, cc_numbers)`](../../suite/humanizer/curve_generation.py#L38)
- [`_phrase_notes(inst, t_start, t_end)`](../../suite/humanizer/curve_generation.py#L79)
- [`_heuristic_curve(notes, t_start, t_end)`](../../suite/humanizer/curve_generation.py#L88)
- [`_build_phrase_summary(notes, t_start, t_end, phrase_idx, total_phrases, prev_notes=…, next_notes=…)`](../../suite/humanizer/curve_generation.py#L183)
- [`_build_curve_llm_prompt(phrase_summary)`](../../suite/humanizer/curve_generation.py#L270)
- [`_parse_curve_llm_response(raw)`](../../suite/humanizer/curve_generation.py#L293)
- [`_llm_curve_for_phrase(notes, t_start, t_end, phrase_idx, total_phrases, prev_notes=…, next_notes=…)`](../../suite/humanizer/curve_generation.py#L332)
- [`generate_curve_for_track(pm, inst, phrase_s, method=…, max_llm_phrases=…)`](../../suite/humanizer/curve_generation.py#L372)
- [`pick_reference_track(pm)`](../../suite/humanizer/curve_generation.py#L459)
- [`generate_curves_for_all_tracks(pm, phrase_s, method=…, max_llm_phrases=…)`](../../suite/humanizer/curve_generation.py#L469)

</details>

<details>
<summary><code>suite/humanizer/drift.py</code> · 4</summary>

[Ouvrir le fichier](../../suite/humanizer/drift.py)

- [`cosine_interpolate(a, b, t)`](../../suite/humanizer/drift.py#L14)
- [`build_drift_curve(duration_s, step_ticks, amount, seed, tpq=…, tempo_bpm=…, step_s=…)`](../../suite/humanizer/drift.py#L20)
- [`build_drift_curve.evaluate(times)`](../../suite/humanizer/drift.py#L45)
- [`build_drift_curve_array(duration_s, step_ticks, amount, seed, tpq=…, tempo_bpm=…, resolution_ms=…, step_s=…)`](../../suite/humanizer/drift.py#L59)

</details>

<details>
<summary><code>suite/humanizer/gap_enforcement.py</code> · 4</summary>

[Ouvrir le fichier](../../suite/humanizer/gap_enforcement.py)

- [`_pairs(notes, poly_mode)`](../../suite/humanizer/gap_enforcement.py#L12)
- [`_find_next_notes(notes, poly_mode)`](../../suite/humanizer/gap_enforcement.py#L22)
- [`enforce_gaps(notes, gap_s, poly_mode=…)`](../../suite/humanizer/gap_enforcement.py#L27)
- [`enforce_gaps_on_instrument(inst, gap_s, poly_mode=…)`](../../suite/humanizer/gap_enforcement.py#L40)

</details>

<details>
<summary><code>suite/humanizer/grouping.py</code> · 5</summary>

[Ouvrir le fichier](../../suite/humanizer/grouping.py)

- [`base_name(name)`](../../suite/humanizer/grouping.py#L28)
- [`group_key(inst)`](../../suite/humanizer/grouping.py#L41)
- [`group_tracks(instruments)`](../../suite/humanizer/grouping.py#L49)
- [`describe_groups(instruments, namer=…)`](../../suite/humanizer/grouping.py#L69)
- [`group_label(name)`](../../suite/humanizer/grouping.py#L81)

</details>

<details>
<summary><code>suite/humanizer/humanize_midi.py</code> · 29</summary>

[Ouvrir le fichier](../../suite/humanizer/humanize_midi.py)

- [`metric_accent(start_time, downbeat_period, accent_strength)`](../../suite/humanizer/humanize_midi.py#L91)
- [`_metric_accents(starts, downbeat_period, accent_strength)`](../../suite/humanizer/humanize_midi.py#L100)
- [`_smooth_velocity_noise(noise, velocity_std)`](../../suite/humanizer/humanize_midi.py#L107)
- [`sanitize_curve_data(raw)`](../../suite/humanizer/humanize_midi.py#L139)
- [`build_curve_phrase_fn(curve_data, phrase_s, total_duration=…)`](../../suite/humanizer/humanize_midi.py#L182)
- [`build_curve_phrase_fn.curve_target(t)`](../../suite/humanizer/humanize_midi.py#L208)
- [`apply_curve_target(notes, included_idx, cfg, rng, curve_data, phrase_s, total_duration=…)`](../../suite/humanizer/humanize_midi.py#L219)
- [`resolve_track_config(base_defaults, config_json, track_index, track_name, is_drum)`](../../suite/humanizer/humanize_midi.py#L255)
- [`humanize_instrument_notes(inst, cfg, rng, shared_energy_fn=…, drift_curve=…, curve_data=…, tempo_map=…, phrase_s=…)`](../../suite/humanizer/humanize_midi.py#L296)
- [`humanize_instrument_cc(inst, cfg, rng)`](../../suite/humanizer/humanize_midi.py#L397)
- [`_nearest_index(grid, t)`](../../suite/humanizer/humanize_midi.py#L418)
- [`_governing_notes(starts, ends, times)`](../../suite/humanizer/humanize_midi.py#L424)
- [`generate_instrument_cc(inst, cfg, rng, shared_energy_fn=…)`](../../suite/humanizer/humanize_midi.py#L439)
- [`_merged_instrument(members, cfgs=…)`](../../suite/humanizer/humanize_midi.py#L526)
- [`humanize_group_cc(members, cfg, rng)`](../../suite/humanizer/humanize_midi.py#L544)
- [`generate_group_cc(members, cfg, rng, shared_energy_fn, warnings=…)`](../../suite/humanizer/humanize_midi.py#L563)
- [`build_shared_energy_fn(pm, base_defaults, global_seed)`](../../suite/humanizer/humanize_midi.py#L601)
- [`build_shared_energy_fn.shared_energy_fn(t)`](../../suite/humanizer/humanize_midi.py#L617)
- [`_track_rng(cfg, global_seed, idx)`](../../suite/humanizer/humanize_midi.py#L624)
- [`humanize_file(pm, base_defaults, config_json, global_seed, curve_data=…, report=…)`](../../suite/humanizer/humanize_midi.py#L633)
- [`humanize_file.track_cfg(idx)`](../../suite/humanizer/humanize_midi.py#L665)
- [`humanize_file._shared(c)`](../../suite/humanizer/humanize_midi.py#L698)
- [`summarize_changes(original_values, report)`](../../suite/humanizer/humanize_midi.py#L731)
- [`describe_tracks(pm)`](../../suite/humanizer/humanize_midi.py#L767)
- [`parse_args(argv=…)`](../../suite/humanizer/humanize_midi.py#L799)
- [`_cli_overrides(args)`](../../suite/humanizer/humanize_midi.py#L831)
- [`build_cli_config(args)`](../../suite/humanizer/humanize_midi.py#L846)
- [`process_one_file(input_path, output_path, config, seed, tracks_filter, dry_run)`](../../suite/humanizer/humanize_midi.py#L858)
- [`main(argv=…)`](../../suite/humanizer/humanize_midi.py#L903)

</details>

<details>
<summary><code>suite/humanizer/llm_advisor.py</code> · 8</summary>

[Ouvrir le fichier](../../suite/humanizer/llm_advisor.py)

- [`split_instrument_name(name)`](../../suite/humanizer/llm_advisor.py#L31)
- [`_std(values)`](../../suite/humanizer/llm_advisor.py#L48)
- [`extract_features(pm)`](../../suite/humanizer/llm_advisor.py#L55)
- [`_tempo_hints(features)`](../../suite/humanizer/llm_advisor.py#L169)
- [`build_user_prompt(features, user_prompt)`](../../suite/humanizer/llm_advisor.py#L182)
- [`_with_default_cc(params, name, fixes)`](../../suite/humanizer/llm_advisor.py#L235)
- [`parse_ai_response(raw, n_tracks, done_reason=…)`](../../suite/humanizer/llm_advisor.py#L248)
- [`request_ai_profile(pm, user_prompt=…)`](../../suite/humanizer/llm_advisor.py#L291)

</details>

<details>
<summary><code>suite/humanizer/midi_io.py</code> · 16</summary>

[Ouvrir le fichier](../../suite/humanizer/midi_io.py)

- [`OriginalState.values_by_id(self)`](../../suite/humanizer/midi_io.py#L60)
- [`capture_original(pm)`](../../suite/humanizer/midi_io.py#L65)
- [`display_name(name)`](../../suite/humanizer/midi_io.py#L74)
- [`_rdp_keep_indices(points, eps=…)`](../../suite/humanizer/midi_io.py#L93)
- [`sanitize_for_daw(pm, lanes=…, groups=…)`](../../suite/humanizer/midi_io.py#L121)
- [`_abs_ticks(track)`](../../suite/humanizer/midi_io.py#L188)
- [`_scan_instruments(mid)`](../../suite/humanizer/midi_io.py#L196)
- [`_priority(msg, paired_on)`](../../suite/humanizer/midi_io.py#L230)
- [`write_surgical(orig_bytes, hpm, original=…)`](../../suite/humanizer/midi_io.py#L241)
- [`write_surgical.to_tick(t)`](../../suite/humanizer/midi_io.py#L275)
- [`_latin1_safe(text)`](../../suite/humanizer/midi_io.py#L379)
- [`write_mido(pm, ticks_per_beat=…)`](../../suite/humanizer/midi_io.py#L383)
- [`write_mido.t2k(t)`](../../suite/humanizer/midi_io.py#L389)
- [`_check_roundtrip(data, pm)`](../../suite/humanizer/midi_io.py#L476)
- [`write_midi(orig_bytes, pm, original=…)`](../../suite/humanizer/midi_io.py#L486)
- [`validate_bytes(data)`](../../suite/humanizer/midi_io.py#L502)

</details>

<details>
<summary><code>suite/humanizer/noise_models.py</code> · 5</summary>

[Ouvrir le fichier](../../suite/humanizer/noise_models.py)

- [`_centered(values, spread)`](../../suite/humanizer/noise_models.py#L17)
- [`fractional_diff_weights(n, d)`](../../suite/humanizer/noise_models.py#L31)
- [`arfima_noise(n, d=…, oversample=…, rng=…)`](../../suite/humanizer/noise_models.py#L43)
- [`smoothed_random_walk(n, smoothness, std, rng)`](../../suite/humanizer/noise_models.py#L66)
- [`generate_noise(n, model, std=…, smoothness=…, arfima_d=…, rng=…)`](../../suite/humanizer/noise_models.py#L79)

</details>

<details>
<summary><code>suite/humanizer/param_spec.py</code> · 5</summary>

[Ouvrir le fichier](../../suite/humanizer/param_spec.py)

- [`_sorted_options(values)`](../../suite/humanizer/param_spec.py#L359)
- [`ui_spec()`](../../suite/humanizer/param_spec.py#L363)
- [`coerce_one(spec, value)`](../../suite/humanizer/param_spec.py#L400)
- [`_clean_params(block, where, fixes, track_level)`](../../suite/humanizer/param_spec.py#L475)
- [`sanitize_block(block, valid_track_indices=…)`](../../suite/humanizer/param_spec.py#L496)

</details>

<details>
<summary><code>suite/humanizer/swing_advanced.py</code> · 5</summary>

[Ouvrir le fichier](../../suite/humanizer/swing_advanced.py)

- [`swing_offset_for_note(note_tick, swing_ratio, subdivision_ticks, tpq=…)`](../../suite/humanizer/swing_advanced.py#L31)
- [`swing_offset_for_note_bpm(note_tick, swing_ratio, subdivision_ticks, tempo_bpm, tpq=…)`](../../suite/humanizer/swing_advanced.py#L86)
- [`swing_offsets_seconds(starts, unit_beats, swing_ratio, tempo_map)`](../../suite/humanizer/swing_advanced.py#L110)
- [`apply_swing_to_instrument(inst, swing_ratio, subdivision=…, tempo_bpm=…, tpq=…, strength=…)`](../../suite/humanizer/swing_advanced.py#L136)
- [`average_swing_ratio(notes, subdivision_ticks, tpq=…)`](../../suite/humanizer/swing_advanced.py#L183)

</details>

<details>
<summary><code>suite/humanizer/tempo.py</code> · 8</summary>

[Ouvrir le fichier](../../suite/humanizer/tempo.py)

- [`TempoMap.__init__(self, pm)`](../../suite/humanizer/tempo.py#L23)
- [`TempoMap.constant(cls, bpm=…, resolution=…)`](../../suite/humanizer/tempo.py#L34)
- [`TempoMap.first_bpm(self)`](../../suite/humanizer/tempo.py#L44)
- [`TempoMap._segment_from_time(self, t)`](../../suite/humanizer/tempo.py#L47)
- [`TempoMap.time_to_tick(self, t)`](../../suite/humanizer/tempo.py#L50)
- [`TempoMap.tick_to_time(self, tick)`](../../suite/humanizer/tempo.py#L56)
- [`TempoMap.time_to_beats(self, t)`](../../suite/humanizer/tempo.py#L61)
- [`TempoMap.seconds_per_beat_at(self, t)`](../../suite/humanizer/tempo.py#L65)

</details>

## Niveaux

<details>
<summary><code>suite/calibration/aiff_chunks.py</code> · 3</summary>

[Ouvrir le fichier](../../suite/calibration/aiff_chunks.py)

- [`read_chunks(path)`](../../suite/calibration/aiff_chunks.py#L31)
- [`_aifc_compression(chunks)`](../../suite/calibration/aiff_chunks.py#L60)
- [`copy_extra_chunks(src, dest)`](../../suite/calibration/aiff_chunks.py#L67)

</details>

<details>
<summary><code>suite/calibration/api.py</code> · 22</summary>

[Ouvrir le fichier](../../suite/calibration/api.py)

- [`content_disposition(filename, kind=…)`](../../suite/calibration/api.py#L28)
- [`_unlink_quiet(path)`](../../suite/calibration/api.py#L36)
- [`_error(exc)`](../../suite/calibration/api.py#L43)
- [`_which(value)`](../../suite/calibration/api.py#L47)
- [`create_router(data_dir)`](../../suite/calibration/api.py#L53)
- [`create_router.spec()`](../../suite/calibration/api.py#L59) · [`GET /api/calibration/spec`](api.md)
- [`create_router.state()`](../../suite/calibration/api.py#L73) · [`GET /api/calibration/state`](api.md)
- [`create_router.set_settings(body=…)`](../../suite/calibration/api.py#L77) · [`POST /api/calibration/settings`](api.md)
- [`async create_router.upload(files=…)`](../../suite/calibration/api.py#L87) · [`POST /api/calibration/upload`](api.md)
- [`create_router.mute(body=…)`](../../suite/calibration/api.py#L113) · [`POST /api/calibration/mute`](api.md)
- [`create_router.clear()`](../../suite/calibration/api.py#L132) · [`POST /api/calibration/clear`](api.md)
- [`create_router.calibrate(body=…)`](../../suite/calibration/api.py#L138) · [`POST /api/calibration/calibrate`](api.md)
- [`create_router.report()`](../../suite/calibration/api.py#L148) · [`GET /api/calibration/report`](api.md)
- [`create_router.audio(fid, which=…)`](../../suite/calibration/api.py#L156) · [`GET /api/calibration/audio/{fid}`](api.md)
- [`create_router.download(fid)`](../../suite/calibration/api.py#L169) · [`GET /api/calibration/download/{fid}`](api.md)
- [`create_router._mix_response(which, v, attachment)`](../../suite/calibration/api.py#L178)
- [`create_router.mix(which=…, v=…)`](../../suite/calibration/api.py#L192) · [`GET /api/calibration/mix`](api.md)
- [`create_router.mix_download(which=…, v=…)`](../../suite/calibration/api.py#L196) · [`GET /api/calibration/mix/download`](api.md)
- [`create_router.mix_info(which=…, v=…)`](../../suite/calibration/api.py#L200) · [`GET /api/calibration/mix/info`](api.md)
- [`create_router.export_status()`](../../suite/calibration/api.py#L205) · [`GET /api/calibration/export/status`](api.md)
- [`create_router.export_start()`](../../suite/calibration/api.py#L209) · [`POST /api/calibration/export/start`](api.md)
- [`create_router.export_download(revision=…)`](../../suite/calibration/api.py#L216) · [`GET /api/calibration/export/download`](api.md)

</details>

<details>
<summary><code>suite/calibration/instrument_map.py</code> · 4</summary>

[Ouvrir le fichier](../../suite/calibration/instrument_map.py)

- [`normalize(name)`](../../suite/calibration/instrument_map.py#L277)
- [`first_rule(rules, text)`](../../suite/calibration/instrument_map.py#L289)
- [`match_instrument(name)`](../../suite/calibration/instrument_map.py#L298)
- [`split_alternatives(pattern)`](../../suite/calibration/instrument_map.py#L333)

</details>

<details>
<summary><code>suite/calibration/mix.py</code> · 8</summary>

[Ouvrir le fichier](../../suite/calibration/mix.py)

- [`_check(should_cancel)`](../../suite/calibration/mix.py#L30)
- [`_describe(paths)`](../../suite/calibration/mix.py#L35)
- [`_slice(stream, start, stop, rate)`](../../suite/calibration/mix.py#L47)
- [`_mixed_blocks(paths, info, gains_db, should_cancel)`](../../suite/calibration/mix.py#L69)
- [`mix_files(paths, gains_db=…, should_cancel=…)`](../../suite/calibration/mix.py#L97)
- [`write_mix(paths, dest, limit_db=…, should_cancel=…)`](../../suite/calibration/mix.py#L108)
- [`true_peak(mix)`](../../suite/calibration/mix.py#L132)
- [`normalize_true_peak(mix, limit_db=…)`](../../suite/calibration/mix.py#L148)

</details>

<details>
<summary><code>suite/calibration/report.py</code> · 9</summary>

[Ouvrir le fichier](../../suite/calibration/report.py)

- [`r2(value)`](../../suite/calibration/report.py#L25)
- [`report_rows(cal, muted=…)`](../../suite/calibration/report.py#L29)
- [`_action(g)`](../../suite/calibration/report.py#L73)
- [`daw_rows(cal)`](../../suite/calibration/report.py#L80)
- [`calibration_summary(cal)`](../../suite/calibration/report.py#L107)
- [`daw_text(cal)`](../../suite/calibration/report.py#L129)
- [`daw_text.pistes(n)`](../../suite/calibration/report.py#L134)
- [`report_csv(cal, muted=…)`](../../suite/calibration/report.py#L219)
- [`calibration_json(cal, muted=…, tutti=…)`](../../suite/calibration/report.py#L253)

</details>

<details>
<summary><code>suite/calibration/session.py</code> · 54</summary>

[Ouvrir le fichier](../../suite/calibration/session.py)

- [`measure_workers()`](../../suite/calibration/session.py#L53)
- [`CalibrationError.__init__(self, status, message, extra=…)`](../../suite/calibration/session.py#L59)
- [`_unlink(path)`](../../suite/calibration/session.py#L70)
- [`MeasureCache.__init__(self, path)`](../../suite/calibration/session.py#L88)
- [`MeasureCache._valid(entry)`](../../suite/calibration/session.py#L95)
- [`MeasureCache._valid.number(x)`](../../suite/calibration/session.py#L96)
- [`MeasureCache._load(self)`](../../suite/calibration/session.py#L108)
- [`MeasureCache._save(self)`](../../suite/calibration/session.py#L116)
- [`MeasureCache.prune(self, keep_names)`](../../suite/calibration/session.py#L124)
- [`MeasureCache._stamp(path)`](../../suite/calibration/session.py#L133)
- [`MeasureCache.get(self, path, skip_ms)`](../../suite/calibration/session.py#L137)
- [`MeasureCache.measure(self, path, skip_ms)`](../../suite/calibration/session.py#L151)
- [`_effective(s)`](../../suite/calibration/session.py#L209)
- [`CalibrationSession.__init__(self, data_dir)`](../../suite/calibration/session.py#L229)
- [`CalibrationSession._load_manifest(self)`](../../suite/calibration/session.py#L269)
- [`CalibrationSession._save_manifest(self)`](../../suite/calibration/session.py#L287)
- [`CalibrationSession.ordered(self)`](../../suite/calibration/session.py#L294)
- [`CalibrationSession.entry(self, fid)`](../../suite/calibration/session.py#L298)
- [`CalibrationSession.new_id(self)`](../../suite/calibration/session.py#L305)
- [`CalibrationSession._unique_label(self, base, taken)`](../../suite/calibration/session.py#L312)
- [`CalibrationSession._measure_many(self, paths, skip_ms)`](../../suite/calibration/session.py#L320)
- [`CalibrationSession._measure_many.one(p)`](../../suite/calibration/session.py#L322)
- [`CalibrationSession.add_files(self, saved, expected_reset=…)`](../../suite/calibration/session.py#L333)
- [`CalibrationSession.set_mute(self, fid, muted)`](../../suite/calibration/session.py#L363)
- [`CalibrationSession.clear(self)`](../../suite/calibration/session.py#L374)
- [`CalibrationSession.update_settings(self, raw)`](../../suite/calibration/session.py#L388)
- [`CalibrationSession.ensure_measured(self)`](../../suite/calibration/session.py#L396)
- [`CalibrationSession.stale_reasons(self)`](../../suite/calibration/session.py#L404)
- [`CalibrationSession._reset_calibration_locked(self)`](../../suite/calibration/session.py#L427)
- [`CalibrationSession.calibrate(self, raw=…)`](../../suite/calibration/session.py#L432)
- [`CalibrationSession.calibrate.write(e)`](../../suite/calibration/session.py#L527)
- [`CalibrationSession._purge_calibrated_locked(self)`](../../suite/calibration/session.py#L600)
- [`CalibrationSession.file_record(self, e, cal, skip_ms, table, rows=…)`](../../suite/calibration/session.py#L609)
- [`CalibrationSession.state(self)`](../../suite/calibration/session.py#L642)
- [`CalibrationSession.report(self)`](../../suite/calibration/session.py#L674)
- [`CalibrationSession.audio_path(self, fid, which)`](../../suite/calibration/session.py#L688)
- [`CalibrationSession._bump_mix_locked(self)`](../../suite/calibration/session.py#L700)
- [`CalibrationSession._mix_paths(self, which, v)`](../../suite/calibration/session.py#L704)
- [`CalibrationSession._purge_mix_locked(self)`](../../suite/calibration/session.py#L708)
- [`CalibrationSession._cached_mix(wav, meta)`](../../suite/calibration/session.py#L718)
- [`CalibrationSession.mix_info(self, which, v=…)`](../../suite/calibration/session.py#L729)
- [`CalibrationSession.ensure_mix(self, which, v=…, should_cancel=…)`](../../suite/calibration/session.py#L737)
- [`CalibrationSession._invalidate_export_locked(self)`](../../suite/calibration/session.py#L787)
- [`CalibrationSession._archive_info(self)`](../../suite/calibration/session.py#L794)
- [`CalibrationSession.saved_export(self, revision)`](../../suite/calibration/session.py#L804)
- [`CalibrationSession.export_status(self)`](../../suite/calibration/session.py#L821)
- [`CalibrationSession.start_export(self, delay=…)`](../../suite/calibration/session.py#L836)
- [`CalibrationSession._start_export_locked(self, delay=…)`](../../suite/calibration/session.py#L844)
- [`CalibrationSession.ensure_export_started(self)`](../../suite/calibration/session.py#L859)
- [`CalibrationSession._export_worker(self, delay)`](../../suite/calibration/session.py#L866)
- [`CalibrationSession._export_worker.cancelled(expected=…)`](../../suite/calibration/session.py#L879)
- [`CalibrationSession._build_zip(self, dest, cal, muted, mixv, cancelled)`](../../suite/calibration/session.py#L917)
- [`CalibrationSession._build_zip.check()`](../../suite/calibration/session.py#L918)
- [`CalibrationSession.wait_export(self, timeout=…)`](../../suite/calibration/session.py#L943)

</details>

<details>
<summary><code>suite/calibration/settings.py</code> · 5</summary>

[Ouvrir le fichier](../../suite/calibration/settings.py)

- [`Settings.to_dict(self)`](../../suite/calibration/settings.py#L37)
- [`_number(key, raw)`](../../suite/calibration/settings.py#L116)
- [`_boolean(key, raw)`](../../suite/calibration/settings.py#L135)
- [`merge(base, raw)`](../../suite/calibration/settings.py#L148)
- [`spec()`](../../suite/calibration/settings.py#L182)

</details>

<details>
<summary><code>suite/calibration/step1.py</code> · 11</summary>

[Ouvrir le fichier](../../suite/calibration/step1.py)

- [`true_peak_db(data, block=…)`](../../suite/calibration/step1.py#L23)
- [`clean_label(name)`](../../suite/calibration/step1.py#L34)
- [`_offset(length, rate, skip_ms)`](../../suite/calibration/step1.py#L40)
- [`measure_lufs(data, rate, skip_ms=…)`](../../suite/calibration/step1.py#L46)
- [`measure_file(path, skip_ms, tp=…)`](../../suite/calibration/step1.py#L55)
- [`measure(data, rate, skip_ms=…)`](../../suite/calibration/step1.py#L74)
- [`load_file(path, dtype=…)`](../../suite/calibration/step1.py#L90)
- [`output_format(src_path)`](../../suite/calibration/step1.py#L101)
- [`write_gain(src_path, dest_path, gain_db, fmt, subtype, block=…)`](../../suite/calibration/step1.py#L122)
- [`step1_target(lufs_map, mode=…, reference=…, fixed=…, order=…)`](../../suite/calibration/step1.py#L140)
- [`step1_gains_for_target(lufs_map, peak_map, target, true_peak_limit=…)`](../../suite/calibration/step1.py#L171)

</details>

<details>
<summary><code>suite/calibration/step2.py</code> · 10</summary>

[Ouvrir le fichier](../../suite/calibration/step2.py)

- [`clamp_perc_offset(value, default=…)`](../../suite/calibration/step2.py#L69)
- [`perc_offset_applies(result)`](../../suite/calibration/step2.py#L80)
- [`clamp_crest_comp_amount(value, default=…)`](../../suite/calibration/step2.py#L104)
- [`crest_comp_correction(crest_db, crest_ref, amount)`](../../suite/calibration/step2.py#L115)
- [`clamp_lambda(value, default=…)`](../../suite/calibration/step2.py#L143)
- [`clamp_target_drop(value, default=…)`](../../suite/calibration/step2.py#L154)
- [`step2_gain(result, enabled=…, lam=…, lam_estimate=…, perc_offset=…, perc_offset_db=…)`](../../suite/calibration/step2.py#L165)
- [`resolve_gains(lufs_map, peak_map, gains2, target, true_peak_limit=…, max_target_drop=…)`](../../suite/calibration/step2.py#L185)
- [`_compute(lufs_map, peak_map, gains2, target, true_peak_limit)`](../../suite/calibration/step2.py#L261)
- [`summarize(results)`](../../suite/calibration/step2.py#L270)

</details>

<details>
<summary><code>suite/calibration/weights.py</code> · 9</summary>

[Ouvrir le fichier](../../suite/calibration/weights.py)

- [`load_weights(path=…)`](../../suite/calibration/weights.py#L53)
- [`weight_to_db(weight)`](../../suite/calibration/weights.py#L78)
- [`_mentions(note, key)`](../../suite/calibration/weights.py#L83)
- [`special_weight(entry)`](../../suite/calibration/weights.py#L88)
- [`_raw_weight(data, match, table)`](../../suite/calibration/weights.py#L100)
- [`resolve(label, table=…, path=…)`](../../suite/calibration/weights.py#L138)
- [`to_dict(res)`](../../suite/calibration/weights.py#L159)
- [`summary(path=…)`](../../suite/calibration/weights.py#L175)
- [`summary.entries_for(table_name)`](../../suite/calibration/weights.py#L184)

</details>

## Réverbération

<details>
<summary><code>suite/sendcal/api.py</code> · 21</summary>

[Ouvrir le fichier](../../suite/sendcal/api.py)

- [`_load_mapping(path)`](../../suite/sendcal/api.py#L28)
- [`_save_mapping(path, values)`](../../suite/sendcal/api.py#L36)
- [`SendCalSession.__init__(self, data_dir)`](../../suite/sendcal/api.py#L60)
- [`SendCalSession._load_config(self)`](../../suite/sendcal/api.py#L78)
- [`SendCalSession.save_config(self, config)`](../../suite/sendcal/api.py#L97)
- [`SendCalSession.install(self, staged, replace)`](../../suite/sendcal/api.py#L101)
- [`SendCalSession.uploads(self)`](../../suite/sendcal/api.py#L111)
- [`SendCalSession.clear(self)`](../../suite/sendcal/api.py#L117)
- [`SendCalSession._analyze_cached(self, pair, s1)`](../../suite/sendcal/api.py#L126)
- [`SendCalSession._analyze_cached.stamp(path)`](../../suite/sendcal/api.py#L127)
- [`SendCalSession.state(self)`](../../suite/sendcal/api.py#L144)
- [`create_router(data_dir)`](../../suite/sendcal/api.py#L197)
- [`async create_router.upload(files=…, replace=…)`](../../suite/sendcal/api.py#L202) · [`POST /api/sendcal/upload`](api.md)
- [`create_router.state()`](../../suite/sendcal/api.py#L216) · [`GET /api/sendcal/state`](api.md)
- [`create_router.set_s1(body)`](../../suite/sendcal/api.py#L220) · [`POST /api/sendcal/s1`](api.md)
- [`create_router.set_anchor(body)`](../../suite/sendcal/api.py#L238) · [`POST /api/sendcal/anchor`](api.md)
- [`create_router.set_config(body)`](../../suite/sendcal/api.py#L246) · [`POST /api/sendcal/config`](api.md)
- [`create_router._export(kind)`](../../suite/sendcal/api.py#L269)
- [`create_router.export_csv()`](../../suite/sendcal/api.py#L281) · [`GET /api/sendcal/export.csv`](api.md)
- [`create_router.export_json()`](../../suite/sendcal/api.py#L285) · [`GET /api/sendcal/export.json`](api.md)
- [`create_router.clear()`](../../suite/sendcal/api.py#L289) · [`POST /api/sendcal/clear`](api.md)

</details>

<details>
<summary><code>suite/sendcal/cli.py</code> · 5</summary>

[Ouvrir le fichier](../../suite/sendcal/cli.py)

- [`_fnum(text)`](../../suite/sendcal/cli.py#L46)
- [`parse(argv)`](../../suite/sendcal/cli.py#L54)
- [`_fmt(value, digits=…, signed=…)`](../../suite/sendcal/cli.py#L145)
- [`print_table(results, target, anchors)`](../../suite/sendcal/cli.py#L151)
- [`main(argv=…)`](../../suite/sendcal/cli.py#L213)

</details>

<details>
<summary><code>suite/sendcal/core.py</code> · 15</summary>

[Ouvrir le fichier](../../suite/sendcal/core.py)

- [`parse_db(value)`](../../suite/sendcal/core.py#L44)
- [`_audio(path, warnings)`](../../suite/sendcal/core.py#L53)
- [`_read(stream, n)`](../../suite/sendcal/core.py#L85)
- [`read_audio(path)`](../../suite/sendcal/core.py#L92)
- [`_k_filters(sr)`](../../suite/sendcal/core.py#L99)
- [`_energy(signal)`](../../suite/sendcal/core.py#L120)
- [`_ratio(num, den)`](../../suite/sendcal/core.py#L124)
- [`_Filter.__init__(self, sos, channels)`](../../suite/sendcal/core.py#L133)
- [`_Filter.add(self, signals)`](../../suite/sendcal/core.py#L139)
- [`_Filter.ratio(self)`](../../suite/sendcal/core.py#L144)
- [`_octaves(sr, channels)`](../../suite/sendcal/core.py#L148)
- [`_control_offset(w0, w1, mean0, mean1)`](../../suite/sendcal/core.py#L157)
- [`_measure(w0, w1, send, *, diagnostics)`](../../suite/sendcal/core.py#L188)
- [`_control(w0, w2_path, s2, s1, main, warns)`](../../suite/sendcal/core.py#L252)
- [`analyze_pair(w0_path, w1_path, s1, name=…, w2_path=…, s2=…)`](../../suite/sendcal/core.py#L271)

</details>

<details>
<summary><code>suite/sendcal/pairing.py</code> · 6</summary>

[Ouvrir le fichier](../../suite/sendcal/pairing.py)

- [`stem(path)`](../../suite/sendcal/pairing.py#L27)
- [`parse_send(name)`](../../suite/sendcal/pairing.py#L31)
- [`_clean_instrument(text)`](../../suite/sendcal/pairing.py#L43)
- [`normalize_key(text)`](../../suite/sendcal/pairing.py#L52)
- [`classify(paths)`](../../suite/sendcal/pairing.py#L59)
- [`pair_files(paths)`](../../suite/sendcal/pairing.py#L74)

</details>

<details>
<summary><code>suite/sendcal/report.py</code> · 9</summary>

[Ouvrir le fichier](../../suite/sendcal/report.py)

- [`anchor_stats(rho_values)`](../../suite/sendcal/report.py#L37)
- [`build_target(results, anchors, manual=…)`](../../suite/sendcal/report.py#L50)
- [`apply_base(results, base=…)`](../../suite/sendcal/report.py#L86)
- [`recommend(r, rho, s1, target, uncertainty, alert_threshold=…)`](../../suite/sendcal/report.py#L108)
- [`enrich(results, target, base=…, alert_threshold=…)`](../../suite/sendcal/report.py#L170)
- [`_row(res, target, anchors)`](../../suite/sendcal/report.py#L195)
- [`to_csv(results, target=…, anchors=…)`](../../suite/sendcal/report.py#L225)
- [`json_safe(value)`](../../suite/sendcal/report.py#L235)
- [`to_json(results, target=…, anchors=…)`](../../suite/sendcal/report.py#L248)

</details>

## Stage Calibrator

<details>
<summary><code>suite/stagecal/api.py</code> · 26</summary>

[Ouvrir le fichier](../../suite/stagecal/api.py)

- [`_lire_json(path, defaut)`](../../suite/stagecal/api.py#L27)
- [`_ecrire_json(path, contenu)`](../../suite/stagecal/api.py#L36)
- [`_tolerance_reception(brut_disposition)`](../../suite/stagecal/api.py#L44)
- [`create_router(data_dir)`](../../suite/stagecal/api.py#L93)
- [`create_router.catalogue()`](../../suite/stagecal/api.py#L102)
- [`create_router.get_projet()`](../../suite/stagecal/api.py#L115) · [`GET /api/stagecal/projet`](api.md)
- [`create_router.put_projet(body)`](../../suite/stagecal/api.py#L132) · [`PUT /api/stagecal/projet`](api.md)
- [`create_router.post_redistribuer(body)`](../../suite/stagecal/api.py#L140) · [`POST /api/stagecal/redistribuer`](api.md)
- [`create_router._profils()`](../../suite/stagecal/api.py#L161)
- [`create_router._sauver_profils(store)`](../../suite/stagecal/api.py#L164)
- [`create_router.list_profils()`](../../suite/stagecal/api.py#L168) · [`GET /api/stagecal/profils`](api.md)
- [`create_router.get_profil(profil_id)`](../../suite/stagecal/api.py#L174) · [`GET /api/stagecal/profils/{profil_id}`](api.md)
- [`create_router.put_profil(profil_id, body)`](../../suite/stagecal/api.py#L182) · [`PUT /api/stagecal/profils/{profil_id}`](api.md)
- [`create_router.delete_profil(profil_id)`](../../suite/stagecal/api.py#L198) · [`DELETE /api/stagecal/profils/{profil_id}`](api.md)
- [`create_router._profil_valide(brut)`](../../suite/stagecal/api.py#L207)
- [`create_router.list_layouts()`](../../suite/stagecal/api.py#L218) · [`GET /api/stagecal/layouts`](api.md)
- [`create_router.get_layout(type_id, variante=…)`](../../suite/stagecal/api.py#L227) · [`GET /api/stagecal/layouts/{type_id}`](api.md)
- [`create_router._disposition_reception(brut)`](../../suite/stagecal/api.py#L249)
- [`create_router.analyser(body, fmt=…)`](../../suite/stagecal/api.py#L259) · [`POST /api/stagecal/analyse`](api.md)
- [`create_router._profil_par_id(profil_id)`](../../suite/stagecal/api.py#L303)
- [`create_router.get_rapport()`](../../suite/stagecal/api.py#L312) · [`GET /api/stagecal/rapport`](api.md)
- [`create_router._exporter(rapport, fmt)`](../../suite/stagecal/api.py#L319)
- [`create_router.rapport_txt()`](../../suite/stagecal/api.py#L329) · [`GET /api/stagecal/rapport.txt`](api.md)
- [`create_router.rapport_csv()`](../../suite/stagecal/api.py#L333) · [`GET /api/stagecal/rapport.csv`](api.md)
- [`create_router.rapport_json()`](../../suite/stagecal/api.py#L337) · [`GET /api/stagecal/rapport.json`](api.md)
- [`create_router.exemple_projet()`](../../suite/stagecal/api.py#L343) · [`GET /api/stagecal/exemples/projet`](api.md)

</details>

<details>
<summary><code>suite/stagecal/checker.py</code> · 7</summary>

[Ouvrir le fichier](../../suite/stagecal/checker.py)

- [`_r1(x)`](../../suite/stagecal/checker.py#L46)
- [`analyze(projet_brut, profil_brut)`](../../suite/stagecal/checker.py#L51)
- [`_piste_resultat(p, profil, erreurs_profil, toler_defaut)`](../../suite/stagecal/checker.py#L83)
- [`_fmt_pan(x)`](../../suite/stagecal/checker.py#L168)
- [`_mention_defaut(source)`](../../suite/stagecal/checker.py#L175)
- [`_verifier_groupes(profil, pistes)`](../../suite/stagecal/checker.py#L180)
- [`_rapport(resultats, groupes, profil, erreurs_profil, projet_nom)`](../../suite/stagecal/checker.py#L239)

</details>

<details>
<summary><code>suite/stagecal/defaults.py</code> · 1</summary>

[Ouvrir le fichier](../../suite/stagecal/defaults.py)

- [`chercher(instrument, famille)`](../../suite/stagecal/defaults.py#L40)

</details>

<details>
<summary><code>suite/stagecal/layouts.py</code> · 16</summary>

[Ouvrir le fichier](../../suite/stagecal/layouts.py)

- [`load_layouts(path=…, user_path=…)`](../../suite/stagecal/layouts.py#L43)
- [`_lire_un(path)`](../../suite/stagecal/layouts.py#L61)
- [`_fusionner(reference, utilisateur)`](../../suite/stagecal/layouts.py#L80)
- [`_type_tagge(ensemble, source)`](../../suite/stagecal/layouts.py#L101)
- [`_nombre(valeur, chemin)`](../../suite/stagecal/layouts.py#L108)
- [`_entier(valeur, chemin)`](../../suite/stagecal/layouts.py#L117)
- [`_verifier(data, nom=…)`](../../suite/stagecal/layouts.py#L128)
- [`_verifier_contenu(data)`](../../suite/stagecal/layouts.py#L136)
- [`_verifier_champs_facultatifs(ins, chemin_ins)`](../../suite/stagecal/layouts.py#L200)
- [`types_disposition(data=…)`](../../suite/stagecal/layouts.py#L222)
- [`instruments(variante)`](../../suite/stagecal/layouts.py#L243)
- [`choisir(type_id, variante_id=…, data=…)`](../../suite/stagecal/layouts.py#L264)
- [`resume(data=…)`](../../suite/stagecal/layouts.py#L292)
- [`disposition_demandee(brut, data=…)`](../../suite/stagecal/layouts.py#L305)
- [`pans_disposition(disposition, data=…)`](../../suite/stagecal/layouts.py#L323)
- [`profil_depuis_disposition(type_id, variante_id=…, tolerance=…, data=…, pans_effectif=…)`](../../suite/stagecal/layouts.py#L340)

</details>

<details>
<summary><code>suite/stagecal/model.py</code> · 5</summary>

[Ouvrir le fichier](../../suite/stagecal/model.py)

- [`parse_pan(valeur)`](../../suite/stagecal/model.py#L36)
- [`parse_nombre(valeur, nom_champ, min_val, max_val)`](../../suite/stagecal/model.py#L67)
- [`_texte(t, cle)`](../../suite/stagecal/model.py#L90)
- [`normalize_track(t, index)`](../../suite/stagecal/model.py#L101)
- [`parse_projet(projet)`](../../suite/stagecal/model.py#L160)

</details>

<details>
<summary><code>suite/stagecal/profile.py</code> · 5</summary>

[Ouvrir le fichier](../../suite/stagecal/profile.py)

- [`cle(x)`](../../suite/stagecal/profile.py#L25)
- [`normalize_profil(profil)`](../../suite/stagecal/profile.py#L30)
- [`normalize_profil.nombre(v, champ, mini=…, maxi=…)`](../../suite/stagecal/profile.py#L50)
- [`cible_pour(piste, profil)`](../../suite/stagecal/profile.py#L125)
- [`pistes_du_groupe(groupe, pistes)`](../../suite/stagecal/profile.py#L141)

</details>

<details>
<summary><code>suite/stagecal/redistribution.py</code> · 15</summary>

[Ouvrir le fichier](../../suite/stagecal/redistribution.py)

- [`_demi_largeur(disposition)`](../../suite/stagecal/redistribution.py#L74)
- [`_pan_arondi(valeur)`](../../suite/stagecal/redistribution.py#L79)
- [`_ancien(valeur)`](../../suite/stagecal/redistribution.py#L88)
- [`redistribuer(pistes, disposition, pans_avant=…)`](../../suite/stagecal/redistribution.py#L96)
- [`_ecart_requis(a, b, scale)`](../../suite/stagecal/redistribution.py#L162)
- [`_isotone(valeurs, poids)`](../../suite/stagecal/redistribution.py#L173)
- [`_resoudre(membres, scale)`](../../suite/stagecal/redistribution.py#L189)
- [`_conflit_verrous_adjacents(membres, k, besoin, dispo)`](../../suite/stagecal/redistribution.py#L241)
- [`_conflit_texte(membres, gauche, droite, libres, besoin, dispo)`](../../suite/stagecal/redistribution.py#L252)
- [`_est_pupitre(layout_section)`](../../suite/stagecal/redistribution.py#L274)
- [`_cibles_section(presents, layout_section, pans_layout)`](../../suite/stagecal/redistribution.py#L280)
- [`_membres_section(section, pistes, instruments_layout, pans_layout, pans_avant, layout_section)`](../../suite/stagecal/redistribution.py#L327)
- [`_contexte(disposition)`](../../suite/stagecal/redistribution.py#L363)
- [`pans_effectif(pistes, disposition)`](../../suite/stagecal/redistribution.py#L369)
- [`_traiter_section(section, pistes, disposition, instruments_layout, pans_layout, pans_avant, scale, retour, retires, propositions, conflits, notes)`](../../suite/stagecal/redistribution.py#L388)

</details>

<details>
<summary><code>suite/stagecal/report.py</code> · 6</summary>

[Ouvrir le fichier](../../suite/stagecal/report.py)

- [`_valeur(x, unite=…)`](../../suite/stagecal/report.py#L19)
- [`_format_pan(x)`](../../suite/stagecal/report.py#L28)
- [`rows(rapport)`](../../suite/stagecal/report.py#L38)
- [`to_csv(rapport)`](../../suite/stagecal/report.py#L60)
- [`to_json(rapport)`](../../suite/stagecal/report.py#L70)
- [`to_text(rapport)`](../../suite/stagecal/report.py#L74)

</details>

## TonalMatch

<details>
<summary><code>suite/tonalmatch/analysis/advice.py</code> · 11</summary>

[Ouvrir le fichier](../../suite/tonalmatch/analysis/advice.py)

- [`build_advice(eq, a=…)`](../../suite/tonalmatch/analysis/advice.py#L33)
- [`_zone_phrases(eq, centers, _gap, w)`](../../suite/tonalmatch/analysis/advice.py#L54)
- [`_pick_filter(filters, lo_f, hi_f, gz)`](../../suite/tonalmatch/analysis/advice.py#L94)
- [`_gap_phrases(centers, gap, w)`](../../suite/tonalmatch/analysis/advice.py#L104)
- [`_spread_phrases(eq, a, w)`](../../suite/tonalmatch/analysis/advice.py#L116)
- [`_zone_span(lo_f, hi_f)`](../../suite/tonalmatch/analysis/advice.py#L145)
- [`_hz(f)`](../../suite/tonalmatch/analysis/advice.py#L153)
- [`_signed(v)`](../../suite/tonalmatch/analysis/advice.py#L166)
- [`_num(v)`](../../suite/tonalmatch/analysis/advice.py#L170)
- [`_runs(mask, centers)`](../../suite/tonalmatch/analysis/advice.py#L176)
- [`_runs_idx(mask, centers)`](../../suite/tonalmatch/analysis/advice.py#L180)

</details>

<details>
<summary><code>suite/tonalmatch/analysis/eq.py</code> · 59</summary>

[Ouvrir le fichier](../../suite/tonalmatch/analysis/eq.py)

- [`_to_x(f, g, q)`](../../suite/tonalmatch/analysis/eq.py#L169)
- [`_from_x(x)`](../../suite/tonalmatch/analysis/eq.py#L176)
- [`design_biquads(f, gain_db, q, kinds, rate)`](../../suite/tonalmatch/analysis/eq.py#L186)
- [`_response_matrix_db(x, kinds, freqs, rate)`](../../suite/tonalmatch/analysis/eq.py#L226)
- [`_response_db(x, kinds, freqs, rate)`](../../suite/tonalmatch/analysis/eq.py#L242)
- [`_band_matrix_db(x, kinds, centers, lo, hi, rate, taps=…)`](../../suite/tonalmatch/analysis/eq.py#L250)
- [`band_response_db(x, kinds, centers, lo, hi, rate, taps=…)`](../../suite/tonalmatch/analysis/eq.py#L264)
- [`_energy_fractions(curve_db)`](../../suite/tonalmatch/analysis/eq.py#L284)
- [`_has_info(curve_db)`](../../suite/tonalmatch/analysis/eq.py#L290)
- [`build_weights(curve_a, curve_b, spread_a, spread_b)`](../../suite/tonalmatch/analysis/eq.py#L302)
- [`_rms(residual, w)`](../../suite/tonalmatch/analysis/eq.py#L326)
- [`_weighted_mean(values, w)`](../../suite/tonalmatch/analysis/eq.py#L330)
- [`_deadzone(e, tol)`](../../suite/tonalmatch/analysis/eq.py#L335)
- [`_work_grid()`](../../suite/tonalmatch/analysis/eq.py#L345)
- [`_kernel(src_c, dst_c, width_oct)`](../../suite/tonalmatch/analysis/eq.py#L354)
- [`_smooth_power(src_c, src_db, dst_c, width_oct)`](../../suite/tonalmatch/analysis/eq.py#L371)
- [`_smooth_linear(src_c, src_vals, dst_c, width_oct)`](../../suite/tonalmatch/analysis/eq.py#L378)
- [`_spread_work(an, bandset, dst_c, width_oct)`](../../suite/tonalmatch/analysis/eq.py#L384)
- [`_percep(centers)`](../../suite/tonalmatch/analysis/eq.py#L408)
- [`_info_weight(curve_db)`](../../suite/tonalmatch/analysis/eq.py#L419)
- [`build_weights_v2(ca, cb, sigma_a, sigma_b, centers)`](../../suite/tonalmatch/analysis/eq.py#L426)
- [`_Fit.__init__(self, model_freqs, target, weights, kinds, rate, span, *, tol=…, gain_bounds=…, q_bounds=…, lambda_g=…, cap_mask=…, cap_db=…, cap_w=…, cap_pts=…, cap_pts_w=…, fmax=…)`](../../suite/tonalmatch/analysis/eq.py#L473)
- [`_Fit.model(self, x)`](../../suite/tonalmatch/analysis/eq.py#L507)
- [`_Fit._bounds(self, x0=…, window=…)`](../../suite/tonalmatch/analysis/eq.py#L511)
- [`_Fit.solve(self, x0, steps=…, nfev=…, window=…, anchor=…)`](../../suite/tonalmatch/analysis/eq.py#L524)
- [`_Fit.solve.fun(xx, _h=…, _t=…)`](../../suite/tonalmatch/analysis/eq.py#L545)
- [`_dictionary(centers, lo, hi, rate, bell_qs=…, gain_bounds=…, fmax=…)`](../../suite/tonalmatch/analysis/eq.py#L574)
- [`_rank_candidates(correction, w, templates, kinds, freqs, qs, existing, gain_bounds=…, q_pref=…, tol=…)`](../../suite/tonalmatch/analysis/eq.py#L597)
- [`_has_duplicate(x, kinds)`](../../suite/tonalmatch/analysis/eq.py#L650)
- [`_block_curves(frames, times, powers, duration, hop_s, mode)`](../../suite/tonalmatch/analysis/eq.py#L665)
- [`_block_curves._reduce(f, p)`](../../suite/tonalmatch/analysis/eq.py#L682)
- [`_segment_rms(gaps, x, kinds, centers, lo, hi, rate, w, tol=…)`](../../suite/tonalmatch/analysis/eq.py#L700)
- [`_zone_metrics(e, tol, w, centers)`](../../suite/tonalmatch/analysis/eq.py#L724)
- [`_same_range(a, b)`](../../suite/tonalmatch/analysis/eq.py#L756)
- [`compute_eq(a, b, *, ratio=…, max_filters=…, target_rms=…, seed=…, optimize=…, profile=…, strength=…)`](../../suite/tonalmatch/analysis/eq.py#L775)
- [`compute_eq._desc(an)`](../../suite/tonalmatch/analysis/eq.py#L861)
- [`compute_eq.zone_cost(model_w)`](../../suite/tonalmatch/analysis/eq.py#L1001)
- [`compute_eq.raw_cost(model_w)`](../../suite/tonalmatch/analysis/eq.py#L1005)
- [`compute_eq.satisfied(x_now)`](../../suite/tonalmatch/analysis/eq.py#L1014)
- [`compute_eq.fit_tol(model_w)`](../../suite/tonalmatch/analysis/eq.py#L1018)
- [`compute_eq.try_candidates(order, min_improve, use_segments)`](../../suite/tonalmatch/analysis/eq.py#L1049)
- [`compute_eq.try_candidates.rejected(cand, why, idx)`](../../suite/tonalmatch/analysis/eq.py#L1066)
- [`compute_eq.ranked(model_now)`](../../suite/tonalmatch/analysis/eq.py#L1126)
- [`compute_eq.shelf_pass()`](../../suite/tonalmatch/analysis/eq.py#L1135)
- [`compute_eq.regime_of(model_w)`](../../suite/tonalmatch/analysis/eq.py#L1144)
- [`compute_eq._elagage()`](../../suite/tonalmatch/analysis/eq.py#L1201)
- [`compute_eq._raffiner()`](../../suite/tonalmatch/analysis/eq.py#L1234)
- [`_ls_gain(correction, model, template, w, gain_bounds=…)`](../../suite/tonalmatch/analysis/eq.py#L1366)
- [`_freqs(x)`](../../suite/tonalmatch/analysis/eq.py#L1377)
- [`_merge(kinds, x, gain_bounds=…, q_bounds=…)`](../../suite/tonalmatch/analysis/eq.py#L1383)
- [`_indicator_warnings(a, b, in_zone)`](../../suite/tonalmatch/analysis/eq.py#L1431)
- [`_warnings(filters, correction, centers, frac_a, target_met, rms_final, reason, max_filters, applicable=…, target_rms=…, profile=…, zone_final=…, codec_cut=…, strength=…)`](../../suite/tonalmatch/analysis/eq.py#L1458)
- [`_codec_ceiling(centers, frac_a)`](../../suite/tonalmatch/analysis/eq.py#L1516)
- [`_hz(f)`](../../suite/tonalmatch/analysis/eq.py#L1534)
- [`_runs(mask, centers)`](../../suite/tonalmatch/analysis/eq.py#L1538)
- [`_info_gaps(correction, centers, frac_a)`](../../suite/tonalmatch/analysis/eq.py#L1557)
- [`_round(arr, digits=…)`](../../suite/tonalmatch/analysis/eq.py#L1582)
- [`verification(eq, corrected)`](../../suite/tonalmatch/analysis/eq.py#L1587)
- [`evaluate_filters(a, b, filters, ratio=…, profile=…)`](../../suite/tonalmatch/analysis/eq.py#L1634)

</details>

<details>
<summary><code>suite/tonalmatch/analysis/render.py</code> · 7</summary>

[Ouvrir le fichier](../../suite/tonalmatch/analysis/render.py)

- [`sos_matrix(filters, rate)`](../../suite/tonalmatch/analysis/render.py#L18)
- [`apply_eq(src, dst, filters, gain_db=…, subtype=…, block=…)`](../../suite/tonalmatch/analysis/render.py#L32)
- [`render_audio(f_in, dst, sos, gain_db=…, subtype=…, block=…)`](../../suite/tonalmatch/analysis/render.py#L45)
- [`true_peak_db(path, oversample=…, block=…, margin=…)`](../../suite/tonalmatch/analysis/render.py#L76)
- [`integrated_loudness(path, block_s=…, hop_s=…, bounds=…)`](../../suite/tonalmatch/analysis/render.py#L84)
- [`safe_gain(target_db, peak_db)`](../../suite/tonalmatch/analysis/render.py#L100)
- [`gain_for_preview(original, corrected, tp_limit_db=…, *, bounds=…, peak_db=…)`](../../suite/tonalmatch/analysis/render.py#L105)

</details>

<details>
<summary><code>suite/tonalmatch/analysis/solo.py</code> · 3</summary>

[Ouvrir le fichier](../../suite/tonalmatch/analysis/solo.py)

- [`check_band(f, q)`](../../suite/tonalmatch/analysis/solo.py#L27)
- [`bandpass_solo(src, dst, f, q=…)`](../../suite/tonalmatch/analysis/solo.py#L38)
- [`apply_gain(src, dst, gain_db)`](../../suite/tonalmatch/analysis/solo.py#L55)

</details>

<details>
<summary><code>suite/tonalmatch/analysis/spectrum.py</code> · 21</summary>

[Ouvrir le fichier](../../suite/tonalmatch/analysis/spectrum.py)

- [`band_edges(ratio, lo_hz=…, hi_hz=…)`](../../suite/tonalmatch/analysis/spectrum.py#L85)
- [`BandSet.label(self)`](../../suite/tonalmatch/analysis/spectrum.py#L121)
- [`BandSet.spread_db(self)`](../../suite/tonalmatch/analysis/spectrum.py#L125)
- [`BandSet.range_db(self)`](../../suite/tonalmatch/analysis/spectrum.py#L130)
- [`BandSet.to_dict(self)`](../../suite/tonalmatch/analysis/spectrum.py#L134)
- [`Analysis.to_dict(self, ratio=…)`](../../suite/tonalmatch/analysis/spectrum.py#L188)
- [`_ArrayReader.__init__(self, data)`](../../suite/tonalmatch/analysis/spectrum.py#L223)
- [`_ArrayReader.__len__(self)`](../../suite/tonalmatch/analysis/spectrum.py#L231)
- [`_ArrayReader.read(self, n, dtype=…, always_2d=…)`](../../suite/tonalmatch/analysis/spectrum.py#L234)
- [`_plan(n_total, rate, window_s, hop_s)`](../../suite/tonalmatch/analysis/spectrum.py#L240)
- [`_windows(reader, nperseg, noverlap)`](../../suite/tonalmatch/analysis/spectrum.py#L267)
- [`analyze_file(path, ratios=…, window_s=…, hop_s=…, mode=…, t0=…, t1=…)`](../../suite/tonalmatch/analysis/spectrum.py#L284)
- [`analyze_audio(data, rate, ratios=…, window_s=…, hop_s=…, name=…, mode=…, t0=…, t1=…)`](../../suite/tonalmatch/analysis/spectrum.py#L295)
- [`_k_coeffs(rate)`](../../suite/tonalmatch/analysis/spectrum.py#L305)
- [`_short_term_db(k_powers, hop_s)`](../../suite/tonalmatch/analysis/spectrum.py#L314)
- [`_norm_weights(powers)`](../../suite/tonalmatch/analysis/spectrum.py#L328)
- [`_weighted_quantiles(values, weights, qs)`](../../suite/tonalmatch/analysis/spectrum.py#L337)
- [`_gate(mode, levels, st_db, times, t0, t1)`](../../suite/tonalmatch/analysis/spectrum.py#L362)
- [`_analyze(reader, path, rate=…, ratios=…, window_s=…, hop_s=…, mode=…, t0=…, t1=…)`](../../suite/tonalmatch/analysis/spectrum.py#L382)
- [`_analyze._med(vals)`](../../suite/tonalmatch/analysis/spectrum.py#L509)
- [`_band_index(nfft, rate, edges)`](../../suite/tonalmatch/analysis/spectrum.py#L589)

</details>

<details>
<summary><code>suite/tonalmatch/analysis/target.py</code> · 15</summary>

[Ouvrir le fichier](../../suite/tonalmatch/analysis/target.py)

- [`_empty()`](../../suite/tonalmatch/analysis/target.py#L43)
- [`_sigma_total(intra, inter)`](../../suite/tonalmatch/analysis/target.py#L47)
- [`_bandset(ratio, lo, hi, curve, ltas, sigma, tracks)`](../../suite/tonalmatch/analysis/target.py#L54)
- [`_aggregate(src_c, src_v, lo, hi, kind, weights=…)`](../../suite/tonalmatch/analysis/target.py#L80)
- [`_resample(ratio, centers, curve, ltas, sigma, tracks)`](../../suite/tonalmatch/analysis/target.py#L107)
- [`_mean_extras(dicts)`](../../suite/tonalmatch/analysis/target.py#L120)
- [`_now()`](../../suite/tonalmatch/analysis/target.py#L134)
- [`Spectrum.primary(self)`](../../suite/tonalmatch/analysis/target.py#L169)
- [`Spectrum.centers(self)`](../../suite/tonalmatch/analysis/target.py#L173)
- [`Spectrum.curve_db(self)`](../../suite/tonalmatch/analysis/target.py#L177)
- [`Spectrum.sigma_db(self)`](../../suite/tonalmatch/analysis/target.py#L181)
- [`Spectrum.to_dict(self)`](../../suite/tonalmatch/analysis/target.py#L186)
- [`Spectrum.from_dict(cls, d)`](../../suite/tonalmatch/analysis/target.py#L214)
- [`composite(analyses, *, name, sources=…, remarks=…)`](../../suite/tonalmatch/analysis/target.py#L279)
- [`blend(t1, t2, p, *, name=…)`](../../suite/tonalmatch/analysis/target.py#L345)

</details>

<details>
<summary><code>suite/tonalmatch/api.py</code> · 22</summary>

[Ouvrir le fichier](../../suite/tonalmatch/api.py)

- [`create_router(data_dir)`](../../suite/tonalmatch/api.py#L19)
- [`create_router._error(exc)`](../../suite/tonalmatch/api.py#L23)
- [`create_router.spec()`](../../suite/tonalmatch/api.py#L28) · [`GET /api/tonalmatch/spec`](api.md)
- [`create_router.state()`](../../suite/tonalmatch/api.py#L39) · [`GET /api/tonalmatch/state`](api.md)
- [`async create_router.analyze(files=…)`](../../suite/tonalmatch/api.py#L44) · [`POST /api/tonalmatch/analyze`](api.md)
- [`async create_router.analyze_range(payload=…)`](../../suite/tonalmatch/api.py#L75) · [`POST /api/tonalmatch/analyze/range`](api.md)
- [`async create_router.analyze_mode(payload=…)`](../../suite/tonalmatch/api.py#L95) · [`POST /api/tonalmatch/analyze/mode`](api.md)
- [`create_router.analysis(fid, ratio=…)`](../../suite/tonalmatch/api.py#L105) · [`GET /api/tonalmatch/analysis/{fid}`](api.md)
- [`async create_router.eq_compute(payload=…)`](../../suite/tonalmatch/api.py#L113) · [`POST /api/tonalmatch/eq/compute`](api.md)
- [`async create_router.eq_eval(payload=…)`](../../suite/tonalmatch/api.py#L131) · [`POST /api/tonalmatch/eq/eval`](api.md)
- [`async create_router.eq_verify(payload=…)`](../../suite/tonalmatch/api.py#L143) · [`POST /api/tonalmatch/eq/verify`](api.md)
- [`create_router.eq_export(fmt=…, eq_id=…)`](../../suite/tonalmatch/api.py#L158) · [`GET /api/tonalmatch/eq/export`](api.md)
- [`create_router.eq_wav(eq_id=…)`](../../suite/tonalmatch/api.py#L169) · [`GET /api/tonalmatch/eq/wav`](api.md)
- [`create_router.eq_preview(which=…, eq_id=…)`](../../suite/tonalmatch/api.py#L178) · [`GET /api/tonalmatch/eq/preview`](api.md)
- [`create_router.eq_solo(which=…, f=…, q=…, eq_id=…)`](../../suite/tonalmatch/api.py#L188) · [`GET /api/tonalmatch/eq/solo`](api.md)
- [`create_router.audio(fid)`](../../suite/tonalmatch/api.py#L197) · [`GET /api/tonalmatch/audio/{fid}`](api.md)
- [`create_router.targets_list()`](../../suite/tonalmatch/api.py#L211) · [`GET /api/tonalmatch/targets`](api.md)
- [`create_router.targets_detail(tid)`](../../suite/tonalmatch/api.py#L215) · [`GET /api/tonalmatch/targets/{tid}`](api.md)
- [`async create_router.targets_create(payload=…)`](../../suite/tonalmatch/api.py#L222) · [`POST /api/tonalmatch/targets`](api.md)
- [`async create_router.targets_delete(tid)`](../../suite/tonalmatch/api.py#L239) · [`DELETE /api/tonalmatch/targets/{tid}`](api.md)
- [`async create_router.targets_blend(payload=…)`](../../suite/tonalmatch/api.py#L247) · [`POST /api/tonalmatch/targets/blend`](api.md)
- [`create_router.clear()`](../../suite/tonalmatch/api.py#L265) · [`POST /api/tonalmatch/clear`](api.md)

</details>

<details>
<summary><code>suite/tonalmatch/exports.py</code> · 10</summary>

[Ouvrir le fichier](../../suite/tonalmatch/exports.py)

- [`_hz(f)`](../../suite/tonalmatch/exports.py#L16)
- [`_db(g)`](../../suite/tonalmatch/exports.py#L20)
- [`_lines(eq)`](../../suite/tonalmatch/exports.py#L24)
- [`_channel_gain(eq)`](../../suite/tonalmatch/exports.py#L28)
- [`_header(eq)`](../../suite/tonalmatch/exports.py#L34)
- [`export_text(eq)`](../../suite/tonalmatch/exports.py#L72)
- [`export_csv(eq)`](../../suite/tonalmatch/exports.py#L88)
- [`export_json(eq)`](../../suite/tonalmatch/exports.py#L113)
- [`_instances(filters)`](../../suite/tonalmatch/exports.py#L132)
- [`export_logic(eq)`](../../suite/tonalmatch/exports.py#L147)

</details>

<details>
<summary><code>suite/tonalmatch/session.py</code> · 41</summary>

[Ouvrir le fichier](../../suite/tonalmatch/session.py)

- [`TonalError.__init__(self, message, status=…)`](../../suite/tonalmatch/session.py#L45)
- [`_serialized(operation)`](../../suite/tonalmatch/session.py#L51)
- [`_serialized.run(self, *args, **kwargs)`](../../suite/tonalmatch/session.py#L54)
- [`TonalSession.__init__(self, data_dir)`](../../suite/tonalmatch/session.py#L65)
- [`TonalSession._save_index(self, records, mode)`](../../suite/tonalmatch/session.py#L85)
- [`TonalSession._register_analysis(self, record, analysis)`](../../suite/tonalmatch/session.py#L99)
- [`TonalSession._restore(self)`](../../suite/tonalmatch/session.py#L106)
- [`TonalSession.new_id(self)`](../../suite/tonalmatch/session.py#L143)
- [`TonalSession.register(self, fid, path, name)`](../../suite/tonalmatch/session.py#L148)
- [`TonalSession.range_analysis(self, fid, t0, t1)`](../../suite/tonalmatch/session.py#L172)
- [`TonalSession.reanalyze_mode(self, mode)`](../../suite/tonalmatch/session.py#L222)
- [`TonalSession.state(self)`](../../suite/tonalmatch/session.py#L259)
- [`TonalSession.spectrum(self, fid, ratio=…)`](../../suite/tonalmatch/session.py#L269)
- [`TonalSession.audio_path(self, fid)`](../../suite/tonalmatch/session.py#L283)
- [`TonalSession._slug(name)`](../../suite/tonalmatch/session.py#L296)
- [`TonalSession._target_path(self, tid)`](../../suite/tonalmatch/session.py#L300)
- [`TonalSession._unique_target_id(self, name)`](../../suite/tonalmatch/session.py#L308)
- [`TonalSession._target_view(spec)`](../../suite/tonalmatch/session.py#L317)
- [`TonalSession.list_targets(self)`](../../suite/tonalmatch/session.py#L331)
- [`TonalSession.load_target(self, tid)`](../../suite/tonalmatch/session.py#L348)
- [`TonalSession.target_detail(self, tid)`](../../suite/tonalmatch/session.py#L364)
- [`TonalSession.save_target(self, ids, name, remarks=…)`](../../suite/tonalmatch/session.py#L369)
- [`TonalSession.delete_target(self, tid)`](../../suite/tonalmatch/session.py#L401)
- [`TonalSession.blend_targets(self, id_a, id_b, p, save=…, name=…)`](../../suite/tonalmatch/session.py#L415)
- [`TonalSession.resolve_target(self, spec)`](../../suite/tonalmatch/session.py#L433)
- [`TonalSession._reference(self, b_id, target)`](../../suite/tonalmatch/session.py#L452)
- [`TonalSession._analysis(self, fid)`](../../suite/tonalmatch/session.py#L465)
- [`TonalSession._pair(self, a_id, b_id)`](../../suite/tonalmatch/session.py#L472)
- [`TonalSession.compute(self, a_id, b_id=…, target=…, seed=…, optimize=…, profile=…, strength=…)`](../../suite/tonalmatch/session.py#L482)
- [`TonalSession._check_filters(filters, rate)`](../../suite/tonalmatch/session.py#L508)
- [`TonalSession._store_eq(self, eq, a_id, meta, spec=…)`](../../suite/tonalmatch/session.py#L524)
- [`TonalSession._makeup_gain(self, a_path, filters, rng)`](../../suite/tonalmatch/session.py#L549)
- [`TonalSession.eval(self, filters, eq_id=…)`](../../suite/tonalmatch/session.py#L561)
- [`TonalSession._check_eq_id(self, eq_id)`](../../suite/tonalmatch/session.py#L585)
- [`TonalSession.verify(self, target_tp_db=…, eq_id=…)`](../../suite/tonalmatch/session.py#L590)
- [`TonalSession._drop_rendered(self)`](../../suite/tonalmatch/session.py#L647)
- [`TonalSession.corrected_path(self, eq_id=…)`](../../suite/tonalmatch/session.py#L652)
- [`TonalSession.preview_path(self, which=…, eq_id=…)`](../../suite/tonalmatch/session.py#L662)
- [`TonalSession.solo_path(self, which, f, q=…, eq_id=…)`](../../suite/tonalmatch/session.py#L681)
- [`TonalSession.export(self, fmt, eq_id=…)`](../../suite/tonalmatch/session.py#L731)
- [`TonalSession.clear(self)`](../../suite/tonalmatch/session.py#L752)

</details>

## OCR de PDF

<details>
<summary><code>suite/ocr/__main__.py</code> · 2</summary>

[Ouvrir le fichier](../../suite/ocr/__main__.py)

- [`collect_pdfs(inputs)`](../../suite/ocr/__main__.py#L18)
- [`main(argv=…)`](../../suite/ocr/__main__.py#L33)

</details>

<details>
<summary><code>suite/ocr/api.py</code> · 19</summary>

[Ouvrir le fichier](../../suite/ocr/api.py)

- [`warm_up()`](../../suite/ocr/api.py#L31)
- [`warm_up.run()`](../../suite/ocr/api.py#L37)
- [`JobStore.__init__(self)`](../../suite/ocr/api.py#L55)
- [`JobStore.create(self, **fields)`](../../suite/ocr/api.py#L59)
- [`JobStore.update(self, jid, **fields)`](../../suite/ocr/api.py#L67)
- [`JobStore.snapshot(self, jid)`](../../suite/ocr/api.py#L71)
- [`JobStore.cancel(self, jid)`](../../suite/ocr/api.py#L76)
- [`JobStore.reset(self, directory)`](../../suite/ocr/api.py#L84)
- [`JobStore._prune(self, now)`](../../suite/ocr/api.py#L91)
- [`run_job(store, jid, items, opts, out_dir)`](../../suite/ocr/api.py#L101)
- [`_run_job(store, jid, items, opts, out_dir)`](../../suite/ocr/api.py#L112)
- [`_run_job.progress(page, total, _name=…)`](../../suite/ocr/api.py#L124)
- [`create_router(data_dir)`](../../suite/ocr/api.py#L170)
- [`create_router.status()`](../../suite/ocr/api.py#L179) · [`GET /api/ocr/status`](api.md)
- [`async create_router.start_job(files=…, langs=…, output=…, rotate=…, deskew=…, clean=…, bg=…, force=…, pages=…, dpi=…)`](../../suite/ocr/api.py#L193) · [`POST /api/ocr/jobs`](api.md)
- [`create_router.job_status(jid)`](../../suite/ocr/api.py#L266) · [`GET /api/ocr/jobs/{jid}`](api.md)
- [`create_router.cancel(jid)`](../../suite/ocr/api.py#L275) · [`POST /api/ocr/jobs/{jid}/cancel`](api.md)
- [`create_router.download(name)`](../../suite/ocr/api.py#L280) · [`GET /api/ocr/download/{name}`](api.md)
- [`create_router.reset()`](../../suite/ocr/api.py#L288) · [`POST /api/ocr/reset`](api.md)

</details>

<details>
<summary><code>suite/ocr/engine.py</code> · 18</summary>

[Ouvrir le fichier](../../suite/ocr/engine.py)

- [`_vision()`](../../suite/ocr/engine.py#L25)
- [`_pdfium()`](../../suite/ocr/engine.py#L35)
- [`available_languages()`](../../suite/ocr/engine.py#L44)
- [`ocr_available()`](../../suite/ocr/engine.py#L52)
- [`normalize_languages(codes, available=…)`](../../suite/ocr/engine.py#L63)
- [`default_languages(available)`](../../suite/ocr/engine.py#L85)
- [`tokens_to_text(tokens)`](../../suite/ocr/engine.py#L93)
- [`ocr_image(image, languages)`](../../suite/ocr/engine.py#L133)
- [`remove_background(img)`](../../suite/ocr/engine.py#L143)
- [`clean_page(img)`](../../suite/ocr/engine.py#L149)
- [`estimate_skew(img)`](../../suite/ocr/engine.py#L156)
- [`estimate_skew.score(angle)`](../../suite/ocr/engine.py#L169)
- [`realign_page(img)`](../../suite/ocr/engine.py#L184)
- [`apply_options(img, opts)`](../../suite/ocr/engine.py#L192)
- [`page_ranges(spec)`](../../suite/ocr/engine.py#L210)
- [`parse_pages(spec, total)`](../../suite/ocr/engine.py#L228)
- [`_page_text(page, languages, opts, dpi)`](../../suite/ocr/engine.py#L240)
- [`process_pdf(pdf_path, languages, opts, progress=…)`](../../suite/ocr/engine.py#L267)

</details>

<details>
<summary><code>suite/ocr/output.py</code> · 1</summary>

[Ouvrir le fichier](../../suite/ocr/output.py)

- [`write_text(directory, stem, text)`](../../suite/ocr/output.py#L11)

</details>

## Interface web

<details>
<summary><code>web/js/app.js</code> · 24</summary>

[Ouvrir le fichier](../../web/js/app.js)

- [`onPrefs(fn)`](../../web/js/app.js#L51)
- [`async savePrefs(section, values, { replace=… }=…)`](../../web/js/app.js#L53)
- [`async resetPrefs(section)`](../../web/js/app.js#L60)
- [`openFiles(id, files)`](../../web/js/app.js#L67)
- [`go(id)`](../../web/js/app.js#L71)
- [`applyPrefs(section)`](../../web/js/app.js#L74)
- [`applyTheme(value)`](../../web/js/app.js#L83)
- [`contextFor(id)`](../../web/js/app.js#L89)
- [`contextFor.acceptFiles(fn)`](../../web/js/app.js#L92)
- [`contextFor.output(state)`](../../web/js/app.js#L95)
- [`contextFor.status(text)`](../../web/js/app.js#L97)
- [`renderOutbar()`](../../web/js/app.js#L105)
- [`placeOutline()`](../../web/js/app.js#L120)
- [`navigation()`](../../web/js/app.js#L132)
- [`navigation.jump(text, target)`](../../web/js/app.js#L139)
- [`navigation.expand(value)`](../../web/js/app.js#L152)
- [`navigation.link(t)`](../../web/js/app.js#L175)
- [`openPanel()`](../../web/js/app.js#L183)
- [`openPanel.onFiles(files)`](../../web/js/app.js#L189)
- [`renderHome()`](../../web/js/app.js#L217)
- [`renderHome.row(t)`](../../web/js/app.js#L218)
- [`async mount(tool, node)`](../../web/js/app.js#L229)
- [`async route()`](../../web/js/app.js#L243)
- [`async checkLlm()`](../../web/js/app.js#L291)

</details>

<details>
<summary><code>web/js/curve.js</code> · 20</summary>

[Ouvrir le fichier](../../web/js/curve.js)

- [`css(name)`](../../web/js/curve.js#L7)
- [`interpolate(points, x)`](../../web/js/curve.js#L11)
- [`CurveEditor.constructor(canvas, { height=…, onChange }=…)`](../../web/js/curve.js#L25)
- [`CurveEditor.setCount(n)`](../../web/js/curve.js#L41)
- [`CurveEditor.set(phrases, meta=…)`](../../web/js/curve.js#L49)
- [`CurveEditor.value()`](../../web/js/curve.js#L58)
- [`CurveEditor.hasCurves()`](../../web/js/curve.js#L59)
- [`CurveEditor.go(delta)`](../../web/js/curve.js#L60)
- [`CurveEditor.resetCurrent()`](../../web/js/curve.js#L61)
- [`CurveEditor.forgetMeta()`](../../web/js/curve.js#L63)
- [`CurveEditor.resetAll()`](../../web/js/curve.js#L64)
- [`CurveEditor.changed()`](../../web/js/curve.js#L65)
- [`CurveEditor.coords(e)`](../../web/js/curve.js#L67)
- [`CurveEditor.nearest(pts, x, y)`](../../web/js/curve.js#L75)
- [`CurveEditor.down(e)`](../../web/js/curve.js#L86)
- [`CurveEditor.move(e)`](../../web/js/curve.js#L106)
- [`CurveEditor.up()`](../../web/js/curve.js#L123)
- [`CurveEditor.draw()`](../../web/js/curve.js#L130)
- [`CurveEditor.draw.X(x)`](../../web/js/curve.js#L141)
- [`CurveEditor.draw.Y(v)`](../../web/js/curve.js#L142)

</details>

<details>
<summary><code>web/js/i18n.js</code> · 7</summary>

[Ouvrir le fichier](../../web/js/i18n.js)

- [`readLanguage()`](../../web/js/i18n.js#L6)
- [`changeLanguage(next)`](../../web/js/i18n.js#L17)
- [`translate(message, ...values)`](../../web/js/i18n.js#L31)
- [`translateLabels(value, field)`](../../web/js/i18n.js#L41)
- [`localizeMetadata(path, payload)`](../../web/js/i18n.js#L51)
- [`localizeLayout(layout, type)`](../../web/js/i18n.js#L74)
- [`translateError(message)`](../../web/js/i18n.js#L79)

</details>

<details>
<summary><code>web/js/imports.js</code> · 5</summary>

[Ouvrir le fichier](../../web/js/imports.js)

- [`compatibleTools(files)`](../../web/js/imports.js#L24)
- [`newDocuments(queue, files)`](../../web/js/imports.js#L33)
- [`newDocuments.key(file)`](../../web/js/imports.js#L34)
- [`midiImportMessage(file, message, previous)`](../../web/js/imports.js#L45)
- [`audioImportMessage(message)`](../../web/js/imports.js#L53)

</details>

<details>
<summary><code>web/js/midi.js</code> · 22</summary>

[Ouvrir le fichier](../../web/js/midi.js)

- [`parseMidi(buf)`](../../web/js/midi.js#L6)
- [`parseMidi.requireBytes(size)`](../../web/js/midi.js#L9)
- [`parseMidi.byte()`](../../web/js/midi.js#L12)
- [`parseMidi.dataByte()`](../../web/js/midi.js#L13)
- [`parseMidi.chunk()`](../../web/js/midi.js#L18)
- [`parseMidi.u32()`](../../web/js/midi.js#L19)
- [`parseMidi.u16()`](../../web/js/midi.js#L20)
- [`parseMidi.vlq()`](../../web/js/midi.js#L21)
- [`parseMidi.close(key)`](../../web/js/midi.js#L51)
- [`parseMidi.toSec(tk)`](../../web/js/midi.js#L112)
- [`css(name)`](../../web/js/midi.js#L128)
- [`PianoRoll.constructor(canvas, height=…)`](../../web/js/midi.js#L134)
- [`PianoRoll.draw(next)`](../../web/js/midi.js#L141)
- [`PianoRoll.draw.X(t)`](../../web/js/midi.js#L192)
- [`PianoRoll.draw.Y(pt)`](../../web/js/midi.js#L193)
- [`Player.constructor({ onTick, onEnd }=…)`](../../web/js/midi.js#L267)
- [`Player.playing()`](../../web/js/midi.js#L274)
- [`Player.play(parsed)`](../../web/js/midi.js#L276)
- [`Player.tick()`](../../web/js/midi.js#L298)
- [`Player.voice(n, when)`](../../web/js/midi.js#L311)
- [`Player.drum(pitch, when, vol)`](../../web/js/midi.js#L329)
- [`Player.stop(silent=…)`](../../web/js/midi.js#L354)

</details>

<details>
<summary><code>web/js/spectrum.js</code> · 15</summary>

[Ouvrir le fichier](../../web/js/spectrum.js)

- [`css(name, fallback)`](../../web/js/spectrum.js#L9)
- [`cssVar(name, fallback=…)`](../../web/js/spectrum.js#L15)
- [`tickLabel(f)`](../../web/js/spectrum.js#L17)
- [`drawBroad(canvas, { labels=…, before=…, after=… }=…)`](../../web/js/spectrum.js#L25)
- [`drawBroad.Y(db)`](../../web/js/spectrum.js#L54)
- [`niceStep(span, target=…)`](../../web/js/spectrum.js#L110)
- [`offSpectrumEvents(canvas)`](../../web/js/spectrum.js#L121)
- [`drawSpectrum(canvas, { xRange, lines=…, bands=…, yMin, yMax, zero=…, onClick=…, onMove=…, cursor=… }=…)`](../../web/js/spectrum.js#L136)
- [`drawSpectrum.X(f)`](../../web/js/spectrum.js#L183)
- [`drawSpectrum.Y(db)`](../../web/js/spectrum.js#L184)
- [`drawSpectrum.freqAt(ev)`](../../web/js/spectrum.js#L187)
- [`drawLoudness(canvas, { points=…, sel=…, onSel=… }=…)`](../../web/js/spectrum.js#L296)
- [`drawLoudness.X(t)`](../../web/js/spectrum.js#L320)
- [`drawLoudness.Y(db)`](../../web/js/spectrum.js#L327)
- [`drawLoudness.toT(ev)`](../../web/js/spectrum.js#L360)

</details>

<details>
<summary><code>web/js/stage-project.js</code> · 2</summary>

[Ouvrir le fichier](../../web/js/stage-project.js)

- [`stageRequest(data, layout, tolerance=…)`](../../web/js/stage-project.js#L3)
- [`async readStageFile(file)`](../../web/js/stage-project.js#L12)

</details>

<details>
<summary><code>web/js/tools/articulations.js</code> · 60</summary>

[Ouvrir le fichier](../../web/js/tools/articulations.js)

- [`artColor(a)`](../../web/js/tools/articulations.js#L26)
- [`noteName(p)`](../../web/js/tools/articulations.js#L36)
- [`sleep(ms)`](../../web/js/tools/articulations.js#L37)
- [`mount(root, ctx)`](../../web/js/tools/articulations.js#L39)
- [`mount.midiPath(path, revision=…)`](../../web/js/tools/articulations.js#L47)
- [`mount.roleLabel(r)`](../../web/js/tools/articulations.js#L79)
- [`mount.artName(a)`](../../web/js/tools/articulations.js#L80)
- [`mount.llmOn()`](../../web/js/tools/articulations.js#L81)
- [`mount.trackByIndex(i)`](../../web/js/tools/articulations.js#L82)
- [`mount.setTracks(list)`](../../web/js/tools/articulations.js#L85)
- [`mount.recommendation()`](../../web/js/tools/articulations.js#L92)
- [`mount.fragments()`](../../web/js/tools/articulations.js#L99)
- [`async mount.uploadMidi(f)`](../../web/js/tools/articulations.js#L137)
- [`mount.renderFileBox()`](../../web/js/tools/articulations.js#L177)
- [`async mount.uploadCatalog(f)`](../../web/js/tools/articulations.js#L196)
- [`async mount.catalogChanged()`](../../web/js/tools/articulations.js#L206)
- [`async mount.refreshCatalog()`](../../web/js/tools/articulations.js#L214)
- [`mount.renderCatalog()`](../../web/js/tools/articulations.js#L219)
- [`async mount.refreshTracks()`](../../web/js/tools/articulations.js#L241)
- [`async mount.loadRoles()`](../../web/js/tools/articulations.js#L253)
- [`async mount.setRole(name, role)`](../../web/js/tools/articulations.js#L258)
- [`async mount.refreshRoles()`](../../web/js/tools/articulations.js#L264)
- [`mount.roleSummary(d)`](../../web/js/tools/articulations.js#L274)
- [`async mount.merge()`](../../web/js/tools/articulations.js#L289)
- [`mount.mergeButton(cls=…)`](../../web/js/tools/articulations.js#L305)
- [`mount.renderChecks()`](../../web/js/tools/articulations.js#L311)
- [`mount.choiceOptions()`](../../web/js/tools/articulations.js#L368)
- [`mount.mode()`](../../web/js/tools/articulations.js#L383)
- [`mount.renderChoice()`](../../web/js/tools/articulations.js#L399)
- [`mount.renderOptions()`](../../web/js/tools/articulations.js#L419)
- [`mount.renderTrackTable()`](../../web/js/tools/articulations.js#L430)
- [`mount.dispatchBody(dry)`](../../web/js/tools/articulations.js#L473)
- [`mount.canSim()`](../../web/js/tools/articulations.js#L479)
- [`async mount.pollJob(id, onProgress, isStale, every=…)`](../../web/js/tools/articulations.js#L481)
- [`mount.cancelSim()`](../../web/js/tools/articulations.js#L491)
- [`mount.scheduleSim()`](../../web/js/tools/articulations.js#L504)
- [`mount.canApply()`](../../web/js/tools/articulations.js#L515)
- [`async mount.runSim()`](../../web/js/tools/articulations.js#L517)
- [`mount.startForMode()`](../../web/js/tools/articulations.js#L549)
- [`async mount.apply()`](../../web/js/tools/articulations.js#L555)
- [`async mount.followApply(jobId)`](../../web/js/tools/articulations.js#L574)
- [`async mount.cancelApply(btn)`](../../web/js/tools/articulations.js#L614)
- [`mount.revertButton(cls=…)`](../../web/js/tools/articulations.js#L621)
- [`async mount.revert(btn)`](../../web/js/tools/articulations.js#L626)
- [`mount.buildPreview(result, details)`](../../web/js/tools/articulations.js#L642)
- [`mount.renderProgress()`](../../web/js/tools/articulations.js#L693)
- [`mount.roleControl(inst)`](../../web/js/tools/articulations.js#L711)
- [`mount.instRow(inst)`](../../web/js/tools/articulations.js#L738)
- [`mount.keptRows(kept)`](../../web/js/tools/articulations.js#L758)
- [`mount.reviewTable()`](../../web/js/tools/articulations.js#L766)
- [`mount.renderValidation()`](../../web/js/tools/articulations.js#L785)
- [`async mount.runValidate(btn)`](../../web/js/tools/articulations.js#L811)
- [`async mount.runValidate.go()`](../../web/js/tools/articulations.js#L813)
- [`mount.renderPreview()`](../../web/js/tools/articulations.js#L830)
- [`mount.renderOutput()`](../../web/js/tools/articulations.js#L900)
- [`mount.renderOutput.dlModified(label)`](../../web/js/tools/articulations.js#L912)
- [`mount.renderAside()`](../../web/js/tools/articulations.js#L990)
- [`async mount.loadReglages()`](../../web/js/tools/articulations.js#L1008)
- [`mount.renderProfiles()`](../../web/js/tools/articulations.js#L1036)
- [`mount.renderAll()`](../../web/js/tools/articulations.js#L1071)

</details>

<details>
<summary><code>web/js/tools/calibration.js</code> · 51</summary>

[Ouvrir le fichier](../../web/js/tools/calibration.js)

- [`isLong(f)`](../../web/js/tools/calibration.js#L40)
- [`signedDb(v)`](../../web/js/tools/calibration.js#L41)
- [`plain(s)`](../../web/js/tools/calibration.js#L42)
- [`mount(root, ctx)`](../../web/js/tools/calibration.js#L46)
- [`mount.validRef()`](../../web/js/tools/calibration.js#L65)
- [`mount.label(k)`](../../web/js/tools/calibration.js#L66)
- [`mount.param(k)`](../../web/js/tools/calibration.js#L67)
- [`mount.mmss(s)`](../../web/js/tools/calibration.js#L78)
- [`mount.updatePlayIcon()`](../../web/js/tools/calibration.js#L91)
- [`mount.stopAudio()`](../../web/js/tools/calibration.js#L134)
- [`mount.play(target, keepTime=…, autoplay=…)`](../../web/js/tools/calibration.js#L147)
- [`async mount.loadMixInfo(which)`](../../web/js/tools/calibration.js#L168)
- [`mount.settingsBusy()`](../../web/js/tools/calibration.js#L204)
- [`mount.pushSettings(patch)`](../../web/js/tools/calibration.js#L206)
- [`async mount.flushSettings()`](../../web/js/tools/calibration.js#L212)
- [`mount.currentSettings()`](../../web/js/tools/calibration.js#L230)
- [`async mount.doCalibrate(button)`](../../web/js/tools/calibration.js#L239)
- [`mount.makeSpec(key, host)`](../../web/js/tools/calibration.js#L288)
- [`mount.buildSettings()`](../../web/js/tools/calibration.js#L300)
- [`mount.updateVisibility()`](../../web/js/tools/calibration.js#L312)
- [`mount.syncControls()`](../../web/js/tools/calibration.js#L328)
- [`async mount.suggestReference()`](../../web/js/tools/calibration.js#L345)
- [`async mount.sendFiles(files)`](../../web/js/tools/calibration.js#L372)
- [`mount.rowActions(f)`](../../web/js/tools/calibration.js#L418)
- [`mount.flagsOf(f)`](../../web/js/tools/calibration.js#L443)
- [`mount.beforeOf(f)`](../../web/js/tools/calibration.js#L455)
- [`mount.renderLevels()`](../../web/js/tools/calibration.js#L457)
- [`mount.renderLevels.pct(v)`](../../web/js/tools/calibration.js#L477)
- [`mount.renderLevels.pos(v)`](../../web/js/tools/calibration.js#L478)
- [`mount.weightChip(f)`](../../web/js/tools/calibration.js#L523)
- [`mount.channelLabel(channels)`](../../web/js/tools/calibration.js#L531)
- [`mount.gainCell(v)`](../../web/js/tools/calibration.js#L535)
- [`mount.detailTable(files)`](../../web/js/tools/calibration.js#L541)
- [`mount.markPlaying()`](../../web/js/tools/calibration.js#L569)
- [`mount.renderFilesNotes()`](../../web/js/tools/calibration.js#L573)
- [`mount.recognition()`](../../web/js/tools/calibration.js#L590)
- [`mount.filesSub()`](../../web/js/tools/calibration.js#L602)
- [`mount.step2Explain()`](../../web/js/tools/calibration.js#L612)
- [`mount.renderStale()`](../../web/js/tools/calibration.js#L623)
- [`mount.gainsText()`](../../web/js/tools/calibration.js#L637)
- [`async mount.copyGains()`](../../web/js/tools/calibration.js#L644)
- [`mount.renderLogic()`](../../web/js/tools/calibration.js#L661)
- [`mount.renderStats()`](../../web/js/tools/calibration.js#L680)
- [`mount.watchExport()`](../../web/js/tools/calibration.js#L719)
- [`async mount.watchExport.tick()`](../../web/js/tools/calibration.js#L721)
- [`mount.zipState()`](../../web/js/tools/calibration.js#L736)
- [`mount.updateOutput()`](../../web/js/tools/calibration.js#L745)
- [`mount.renderWeights()`](../../web/js/tools/calibration.js#L785)
- [`mount.renderWeights.draw()`](../../web/js/tools/calibration.js#L794)
- [`async mount.applyPrefDefaults()`](../../web/js/tools/calibration.js#L827)
- [`mount.render()`](../../web/js/tools/calibration.js#L891)

</details>

<details>
<summary><code>web/js/tools/humanizer.js</code> · 72</summary>

[Ouvrir le fichier](../../web/js/tools/humanizer.js)

- [`noteName(p)`](../../web/js/tools/humanizer.js#L93)
- [`norm(s)`](../../web/js/tools/humanizer.js#L94)
- [`gmFamily(program)`](../../web/js/tools/humanizer.js#L96)
- [`detectFamily(t, jazzy)`](../../web/js/tools/humanizer.js#L109)
- [`keyswitchInfo(t)`](../../web/js/tools/humanizer.js#L121)
- [`parseCcList(text)`](../../web/js/tools/humanizer.js#L129)
- [`paramControl(p, value, onChange)`](../../web/js/tools/humanizer.js#L155)
- [`describeValue(p, v)`](../../web/js/tools/humanizer.js#L177)
- [`sameValue(a, b)`](../../web/js/tools/humanizer.js#L186)
- [`mmss(s)`](../../web/js/tools/humanizer.js#L187)
- [`mount(root, ctx)`](../../web/js/tools/humanizer.js#L189)
- [`mount.llmFeature(k)`](../../web/js/tools/humanizer.js#L223)
- [`mount.paramOf(key)`](../../web/js/tools/humanizer.js#L224)
- [`mount.save()`](../../web/js/tools/humanizer.js#L227)
- [`mount.restore()`](../../web/js/tools/humanizer.js#L232)
- [`mount.engineBase()`](../../web/js/tools/humanizer.js#L243)
- [`mount.clampParam(key, v)`](../../web/js/tools/humanizer.js#L248)
- [`mount.charEnsemble(id)`](../../web/js/tools/humanizer.js#L253)
- [`mount.composeChar(id=…, intensity=…)`](../../web/js/tools/humanizer.js#L259)
- [`mount.compose()`](../../web/js/tools/humanizer.js#L277)
- [`mount.unitOf(t)`](../../web/js/tools/humanizer.js#L288)
- [`mount.leadOf(t)`](../../web/js/tools/humanizer.js#L295)
- [`mount.unitManual(unit)`](../../web/js/tools/humanizer.js#L298)
- [`mount.adoptManual(unit)`](../../web/js/tools/humanizer.js#L303)
- [`mount.famOf(t)`](../../web/js/tools/humanizer.js#L309)
- [`mount.autoOverrides(t)`](../../web/js/tools/humanizer.js#L310)
- [`mount.trackConfig(t)`](../../web/js/tools/humanizer.js#L321)
- [`mount.buildConfig()`](../../web/js/tools/humanizer.js#L322)
- [`mount.unitsOf()`](../../web/js/tools/humanizer.js#L330)
- [`mount.manualCount()`](../../web/js/tools/humanizer.js#L340)
- [`mount.refresh({ keepGroup=… }=…)`](../../web/js/tools/humanizer.js#L343)
- [`async mount.loadFile(file)`](../../web/js/tools/humanizer.js#L374)
- [`mount.applyFile(r, savedFile)`](../../web/js/tools/humanizer.js#L405)
- [`mount.renderFile()`](../../web/js/tools/humanizer.js#L431)
- [`mount.vizBars(g)`](../../web/js/tools/humanizer.js#L478)
- [`mount.renderChars()`](../../web/js/tools/humanizer.js#L485)
- [`mount.selectChar(id)`](../../web/js/tools/humanizer.js#L502)
- [`mount.doseRow(label, { min=…, max=…, value, onInput, onChange })`](../../web/js/tools/humanizer.js#L509)
- [`mount.ensText(v)`](../../web/js/tools/humanizer.js#L529)
- [`mount.renderDose()`](../../web/js/tools/humanizer.js#L530)
- [`mount.famRange(value, disabled, label, onChange)`](../../web/js/tools/humanizer.js#L558)
- [`mount.renderFamilies()`](../../web/js/tools/humanizer.js#L566)
- [`mount.renderTracks()`](../../web/js/tools/humanizer.js#L595)
- [`mount.renderTracks.sum(k)`](../../web/js/tools/humanizer.js#L629)
- [`mount.renderTracks.lo(k)`](../../web/js/tools/humanizer.js#L630)
- [`mount.renderTracks.hi(k)`](../../web/js/tools/humanizer.js#L631)
- [`mount.overrideEditor(unit, label)`](../../web/js/tools/humanizer.js#L660)
- [`mount.renderGroupInfo()`](../../web/js/tools/humanizer.js#L707)
- [`mount.renderGroupInfo.nameOf(i)`](../../web/js/tools/humanizer.js#L712)
- [`mount.reportCurves(meta, track)`](../../web/js/tools/humanizer.js#L746)
- [`mount.syncCurveCount()`](../../web/js/tools/humanizer.js#L782)
- [`mount.renderCurveNav()`](../../web/js/tools/humanizer.js#L787)
- [`mount.renderCurveSide()`](../../web/js/tools/humanizer.js#L801)
- [`mount.setPlayIcon(on)`](../../web/js/tools/humanizer.js#L829)
- [`mount.shown()`](../../web/js/tools/humanizer.js#L849)
- [`mount.updateTime()`](../../web/js/tools/humanizer.js#L850)
- [`mount.redrawRoll()`](../../web/js/tools/humanizer.js#L851)
- [`mount.startPlay()`](../../web/js/tools/humanizer.js#L855)
- [`mount.renderResult()`](../../web/js/tools/humanizer.js#L863)
- [`mount.otherVariant()`](../../web/js/tools/humanizer.js#L911)
- [`async mount.humanize()`](../../web/js/tools/humanizer.js#L917)
- [`mount.renderOutput()`](../../web/js/tools/humanizer.js#L945)
- [`mount.setFine(key, v)`](../../web/js/tools/humanizer.js#L980)
- [`mount.buildGlobals()`](../../web/js/tools/humanizer.js#L987)
- [`mount.renderGroup()`](../../web/js/tools/humanizer.js#L997)
- [`mount.updateVisibility()`](../../web/js/tools/humanizer.js#L1023)
- [`mount.renderFineSummary()`](../../web/js/tools/humanizer.js#L1026)
- [`mount.renderSuggestions(r)`](../../web/js/tools/humanizer.js#L1063)
- [`mount.applySuggestion(s, n)`](../../web/js/tools/humanizer.js#L1078)
- [`mount.renderAi()`](../../web/js/tools/humanizer.js#L1095)
- [`mount.pick(o)`](../../web/js/tools/humanizer.js#L1126)
- [`mount.remap(obj, fn)`](../../web/js/tools/humanizer.js#L1130)

</details>

<details>
<summary><code>web/js/tools/manuel.js</code> · 5</summary>

[Ouvrir le fichier](../../web/js/tools/manuel.js)

- [`normalized(text)`](../../web/js/tools/manuel.js#L5)
- [`searchChapters(chapters, query)`](../../web/js/tools/manuel.js#L9)
- [`chapter({ id, title, html })`](../../web/js/tools/manuel.js#L25)
- [`async mount(root)`](../../web/js/tools/manuel.js#L43)
- [`mount.read()`](../../web/js/tools/manuel.js#L58)

</details>

<details>
<summary><code>web/js/tools/ocr.js</code> · 20</summary>

[Ouvrir le fichier](../../web/js/tools/ocr.js)

- [`mount(root, ctx)`](../../web/js/tools/ocr.js#L26)
- [`mount.prefs()`](../../web/js/tools/ocr.js#L31)
- [`mount.langName(code)`](../../web/js/tools/ocr.js#L47)
- [`mount.resolve(code)`](../../web/js/tools/ocr.js#L56)
- [`mount.onFiles(files)`](../../web/js/tools/ocr.js#L81)
- [`mount.renderQueue()`](../../web/js/tools/ocr.js#L94)
- [`mount.chip(code)`](../../web/js/tools/ocr.js#L114)
- [`mount.renderLangs()`](../../web/js/tools/ocr.js#L124)
- [`mount.setDpi(v)`](../../web/js/tools/ocr.js#L178)
- [`mount.applyPrefs(p)`](../../web/js/tools/ocr.js#L186)
- [`mount.setLocked(on)`](../../web/js/tools/ocr.js#L215)
- [`mount.poll(job)`](../../web/js/tools/ocr.js#L250)
- [`async mount.poll.tick()`](../../web/js/tools/ocr.js#L254)
- [`mount.renderProgress(s)`](../../web/js/tools/ocr.js#L281)
- [`mount.dl(name)`](../../web/js/tools/ocr.js#L301)
- [`mount.resetResults(hint)`](../../web/js/tools/ocr.js#L303)
- [`mount.queueChanged()`](../../web/js/tools/ocr.js#L311)
- [`mount.showError(message)`](../../web/js/tools/ocr.js#L318)
- [`mount.renderResults(s)`](../../web/js/tools/ocr.js#L324)
- [`mount.renderOutput()`](../../web/js/tools/ocr.js#L361)

</details>

<details>
<summary><code>web/js/tools/sendcal.js</code> · 30</summary>

[Ouvrir le fichier](../../web/js/tools/sendcal.js)

- [`mount(root, ctx)`](../../web/js/tools/sendcal.js#L41)
- [`mount.saveConfig(patch, delay=…)`](../../web/js/tools/sendcal.js#L54)
- [`async mount.safeRefresh()`](../../web/js/tools/sendcal.js#L69)
- [`mount.parseDb(raw)`](../../web/js/tools/sendcal.js#L72)
- [`async mount.sendFiles(files, replace=…)`](../../web/js/tools/sendcal.js#L109)
- [`mount.applyTyped()`](../../web/js/tools/sendcal.js#L174)
- [`async mount.refresh()`](../../web/js/tools/sendcal.js#L222)
- [`mount.pairsOf()`](../../web/js/tools/sendcal.js#L236)
- [`mount.hasTarget()`](../../web/js/tools/sendcal.js#L237)
- [`mount.renderExports()`](../../web/js/tools/sendcal.js#L239)
- [`mount.roomScale(pairs)`](../../web/js/tools/sendcal.js#L276)
- [`mount.renderRoom()`](../../web/js/tools/sendcal.js#L287)
- [`mount.s1Input(p)`](../../web/js/tools/sendcal.js#L333)
- [`mount.starBtn(p)`](../../web/js/tools/sendcal.js#L349)
- [`mount.moveOf(p)`](../../web/js/tools/sendcal.js#L363)
- [`mount.actionBadge(p)`](../../web/js/tools/sendcal.js#L368)
- [`mount.recoCell(p)`](../../web/js/tools/sendcal.js#L381)
- [`mount.renderSends()`](../../web/js/tools/sendcal.js#L392)
- [`mount.details(p)`](../../web/js/tools/sendcal.js#L422)
- [`mount.renderTarget()`](../../web/js/tools/sendcal.js#L455)
- [`mount.renderChecks()`](../../web/js/tools/sendcal.js#L485)
- [`mount.renderChecks.add(msg, name)`](../../web/js/tools/sendcal.js#L487)
- [`mount.copyText()`](../../web/js/tools/sendcal.js#L506)
- [`mount.renderOutput()`](../../web/js/tools/sendcal.js#L514)
- [`mount.renderOutput.phrase(p)`](../../web/js/tools/sendcal.js#L532)
- [`svg(tag, attrs=…, ...children)`](../../web/js/tools/sendcal.js#L562)
- [`octaveChart(octaves)`](../../web/js/tools/sendcal.js#L569)
- [`tailChart(tail)`](../../web/js/tools/sendcal.js#L587)
- [`tailChart.x(t)`](../../web/js/tools/sendcal.js#L596)
- [`tailChart.y(d)`](../../web/js/tools/sendcal.js#L597)

</details>

<details>
<summary><code>web/js/tools/settings.js</code> · 33</summary>

[Ouvrir le fichier](../../web/js/tools/settings.js)

- [`SAVED()`](../../web/js/tools/settings.js#L17)
- [`head(ic, title, text, actions=…)`](../../web/js/tools/settings.js#L20)
- [`rangeCtl({ min, max, step, value, unit=…, digits, onChange })`](../../web/js/tools/settings.js#L27)
- [`selectCtl(options, value, onChange)`](../../web/js/tools/settings.js#L34)
- [`fmtDefault(v)`](../../web/js/tools/settings.js#L40)
- [`mount(root, ctx)`](../../web/js/tools/settings.js#L43)
- [`mount.show(id)`](../../web/js/tools/settings.js#L61)
- [`async mount.save(patch)`](../../web/js/tools/settings.js#L81)
- [`async mount.save(patch)`](../../web/js/tools/settings.js#L113)
- [`async mount.updateKey(remove)`](../../web/js/tools/settings.js#L129)
- [`async mount.test()`](../../web/js/tools/settings.js#L141)
- [`async mount.loadModels()`](../../web/js/tools/settings.js#L165)
- [`mount.feat(key)`](../../web/js/tools/settings.js#L178)
- [`mount.values()`](../../web/js/tools/settings.js#L234)
- [`async mount.save(key, v)`](../../web/js/tools/settings.js#L236)
- [`mount.control(p, v)`](../../web/js/tools/settings.js#L241)
- [`mount.render()`](../../web/js/tools/settings.js#L256)
- [`mount.saved()`](../../web/js/tools/settings.js#L332)
- [`async mount.save(key, v)`](../../web/js/tools/settings.js#L334)
- [`mount.control(p)`](../../web/js/tools/settings.js#L345)
- [`mount.row(key)`](../../web/js/tools/settings.js#L351)
- [`async mount.save(patch)`](../../web/js/tools/settings.js#L382)
- [`mount.fixed(label, help, value)`](../../web/js/tools/settings.js#L387)
- [`async mount.save(patch)`](../../web/js/tools/settings.js#L412)
- [`mount.label(c)`](../../web/js/tools/settings.js#L417)
- [`mount.renderLangs()`](../../web/js/tools/settings.js#L420)
- [`mount.render(s)`](../../web/js/tools/settings.js#L455)
- [`async mount.poll()`](../../web/js/tools/settings.js#L476)
- [`mount.params()`](../../web/js/tools/settings.js#L503)
- [`mount.draw()`](../../web/js/tools/settings.js#L510)
- [`async mount.reload()`](../../web/js/tools/settings.js#L515)
- [`async mount.fetchMore()`](../../web/js/tools/settings.js#L516)
- [`mount.loop()`](../../web/js/tools/settings.js#L526)

</details>

<details>
<summary><code>web/js/tools/stagecal.js</code> · 70</summary>

[Ouvrir le fichier](../../web/js/tools/stagecal.js)

- [`esc(s)`](../../web/js/tools/stagecal.js#L10)
- [`html(markup, tag=…)`](../../web/js/tools/stagecal.js#L11)
- [`frNum(v, d=…)`](../../web/js/tools/stagecal.js#L12)
- [`say(text, kind=…)`](../../web/js/tools/stagecal.js#L32)
- [`couleurSection(section)`](../../web/js/tools/stagecal.js#L48)
- [`fmtPan(x)`](../../web/js/tools/stagecal.js#L68)
- [`panAffiche(pan)`](../../web/js/tools/stagecal.js#L75)
- [`aDeclare(t)`](../../web/js/tools/stagecal.js#L82)
- [`init()`](../../web/js/tools/stagecal.js#L88)
- [`typeCourant()`](../../web/js/tools/stagecal.js#L110)
- [`optionsVariantes(type)`](../../web/js/tools/stagecal.js#L111)
- [`remplirVariantes(preferred, initial=…)`](../../web/js/tools/stagecal.js#L114)
- [`alignerEffectif(disposition)`](../../web/js/tools/stagecal.js#L126)
- [`restaurerDisposition()`](../../web/js/tools/stagecal.js#L146)
- [`async chargerDisposition(initial=…)`](../../web/js/tools/stagecal.js#L154)
- [`instrumentParId(id)`](../../web/js/tools/stagecal.js#L175)
- [`libelleInstrument(id)`](../../web/js/tools/stagecal.js#L176)
- [`idLibre(preferred)`](../../web/js/tools/stagecal.js#L181)
- [`pisteDe(instrumentId)`](../../web/js/tools/stagecal.js#L189)
- [`ajouter(instruments)`](../../web/js/tools/stagecal.js#L192)
- [`retirer(ids)`](../../web/js/tools/stagecal.js#L204)
- [`toutCocher()`](../../web/js/tools/stagecal.js#L219)
- [`toutDecocher()`](../../web/js/tools/stagecal.js#L224)
- [`effectifModifie()`](../../web/js/tools/stagecal.js#L231)
- [`planifier()`](../../web/js/tools/stagecal.js#L235)
- [`lancerAnalyse(apercu=…)`](../../web/js/tools/stagecal.js#L246)
- [`async analyser(mine, apercu)`](../../web/js/tools/stagecal.js#L253)
- [`snapshotPans(pistes)`](../../web/js/tools/stagecal.js#L277)
- [`majPansPrecedents(pistes=…, reset=…)`](../../web/js/tools/stagecal.js#L287)
- [`async proposer()`](../../web/js/tools/stagecal.js#L297)
- [`appliquerProposition()`](../../web/js/tools/stagecal.js#L314)
- [`ignorerProposition()`](../../web/js/tools/stagecal.js#L329)
- [`currentPlan()`](../../web/js/tools/stagecal.js#L337)
- [`mountEffectif(root, ctx)`](../../web/js/tools/stagecal.js#L344)
- [`async mountEffectif.loadProject(file)`](../../web/js/tools/stagecal.js#L362)
- [`mountEffectif.familles(instruments)`](../../web/js/tools/stagecal.js#L446)
- [`mountEffectif.gerees()`](../../web/js/tools/stagecal.js#L459)
- [`mountEffectif.editeur(t)`](../../web/js/tools/stagecal.js#L469)
- [`mountEffectif.resumeDeclare(t)`](../../web/js/tools/stagecal.js#L485)
- [`mountEffectif.refreshOut()`](../../web/js/tools/stagecal.js#L539)
- [`demiLargeurPans(ins)`](../../web/js/tools/stagecal.js#L551)
- [`largeurPct(ins)`](../../web/js/tools/stagecal.js#L558)
- [`texteLargeur(ins, declaree)`](../../web/js/tools/stagecal.js#L560)
- [`ficheInstrument(ins)`](../../web/js/tools/stagecal.js#L570)
- [`secteur(cx, cy, th1, th2, r1, r2)`](../../web/js/tools/stagecal.js#L585)
- [`secteur.P(th, r)`](../../web/js/tools/stagecal.js#L586)
- [`mountPanning({ propo, main, tail }, ctx)`](../../web/js/tools/stagecal.js#L595)
- [`mountPanning.carteScene(onPick)`](../../web/js/tools/stagecal.js#L604)
- [`mountPanning.carteScene.radial(g, h)`](../../web/js/tools/stagecal.js#L670)
- [`mountPanning.carteScene.angulaire(g, h)`](../../web/js/tools/stagecal.js#L671)
- [`mountPanning.carteScene.ordFam(sec)`](../../web/js/tools/stagecal.js#L696)
- [`mountPanning.carteScene.polar(th, r)`](../../web/js/tools/stagecal.js#L702)
- [`mountPanning.carteScene.pointsDe(g)`](../../web/js/tools/stagecal.js#L703)
- [`mountPanning.carteScene.heurte(r, soi)`](../../web/js/tools/stagecal.js#L711)
- [`mountPanning.carteScene.cout(c)`](../../web/js/tools/stagecal.js#L741)
- [`mountPanning.carteScene.updateZoom()`](../../web/js/tools/stagecal.js#L772)
- [`mountPanning.carteScene.fermer()`](../../web/js/tools/stagecal.js#L787)
- [`mountPanning.carteScene.montrer(id)`](../../web/js/tools/stagecal.js#L788)
- [`mountPanning.carteScene.chemin()`](../../web/js/tools/stagecal.js#L815)
- [`mountPanning.carteScene.seg(valeur, texte)`](../../web/js/tools/stagecal.js#L821)
- [`mountPanning.tableLogic(rapport, selectionner)`](../../web/js/tools/stagecal.js#L835)
- [`mountPanning.panMessages(entry)`](../../web/js/tools/stagecal.js#L866)
- [`mountPanning.tableDetail(rapport)`](../../web/js/tools/stagecal.js#L881)
- [`mountPanning.tableDetail.panStr(v)`](../../web/js/tools/stagecal.js#L886)
- [`mountPanning.carteProposition(prop)`](../../web/js/tools/stagecal.js#L918)
- [`mountPanning.tsv(rapport)`](../../web/js/tools/stagecal.js#L939)
- [`mountPanning.render()`](../../web/js/tools/stagecal.js#L950)
- [`mountPanning.render.selectionner(id)`](../../web/js/tools/stagecal.js#L973)
- [`mountPanning.render.dl(label, format)`](../../web/js/tools/stagecal.js#L1023)
- [`mount(root, ctx)`](../../web/js/tools/stagecal.js#L1066)

</details>

<details>
<summary><code>web/js/tools/tonalmatch.js</code> · 55</summary>

[Ouvrir le fichier](../../web/js/tools/tonalmatch.js)

- [`invalidate()`](../../web/js/tools/tonalmatch.js#L36)
- [`mount(page, ctx)`](../../web/js/tools/tonalmatch.js#L54)
- [`async load()`](../../web/js/tools/tonalmatch.js#L245)
- [`applyState(st)`](../../web/js/tools/tonalmatch.js#L257)
- [`async send(files)`](../../web/js/tools/tonalmatch.js#L299)
- [`targetLabel(t)`](../../web/js/tools/tonalmatch.js#L316)
- [`async switchMode(mode)`](../../web/js/tools/tonalmatch.js#L321)
- [`fillSelects()`](../../web/js/tools/tonalmatch.js#L337)
- [`targetSpec()`](../../web/js/tools/tonalmatch.js#L371)
- [`async targetInfo(spec)`](../../web/js/tools/tonalmatch.js#L379)
- [`updateBlendNote()`](../../web/js/tools/tonalmatch.js#L385)
- [`async onTargetChange()`](../../web/js/tools/tonalmatch.js#L394)
- [`async refreshTargets(selectId)`](../../web/js/tools/tonalmatch.js#L399)
- [`toggleTargetForm()`](../../web/js/tools/tonalmatch.js#L406)
- [`renderList()`](../../web/js/tools/tonalmatch.js#L438)
- [`portionMeta(a)`](../../web/js/tools/tonalmatch.js#L471)
- [`portionPanel(rec)`](../../web/js/tools/tonalmatch.js#L485)
- [`portionPanel.current()`](../../web/js/tools/tonalmatch.js#L496)
- [`portionPanel.redraw()`](../../web/js/tools/tonalmatch.js#L502)
- [`portionPanel.onSel(range, done)`](../../web/js/tools/tonalmatch.js#L503)
- [`async refreshPair(keep=…)`](../../web/js/tools/tonalmatch.js#L538)
- [`async compute()`](../../web/js/tools/tonalmatch.js#L573)
- [`async evalFilters()`](../../web/js/tools/tonalmatch.js#L594)
- [`readTable()`](../../web/js/tools/tonalmatch.js#L605)
- [`async verify()`](../../web/js/tools/tonalmatch.js#L612)
- [`shortcut(text, section)`](../../web/js/tools/tonalmatch.js#L626)
- [`artifactUrl(route, params=…)`](../../web/js/tools/tonalmatch.js#L632)
- [`renderOutput()`](../../web/js/tools/tonalmatch.js#L637)
- [`renderAll()`](../../web/js/tools/tonalmatch.js#L672)
- [`renderAdvice()`](../../web/js/tools/tonalmatch.js#L686)
- [`color(name, i)`](../../web/js/tools/tonalmatch.js#L695)
- [`hzLabel(f)`](../../web/js/tools/tonalmatch.js#L698)
- [`dot(colorCss, label)`](../../web/js/tools/tonalmatch.js#L703)
- [`drawCharts()`](../../web/js/tools/tonalmatch.js#L709)
- [`nameOf(entry, fallback)`](../../web/js/tools/tonalmatch.js#L778)
- [`redraw1()`](../../web/js/tools/tonalmatch.js#L782)
- [`redraw2()`](../../web/js/tools/tonalmatch.js#L792)
- [`blank(canvas)`](../../web/js/tools/tonalmatch.js#L794)
- [`renderStats()`](../../web/js/tools/tonalmatch.js#L799)
- [`renderStats.fmtz(x)`](../../web/js/tools/tonalmatch.js#L830)
- [`renderStats.f(x)`](../../web/js/tools/tonalmatch.js#L841)
- [`renderTable()`](../../web/js/tools/tonalmatch.js#L853)
- [`num(value, min, max, step, onChange)`](../../web/js/tools/tonalmatch.js#L905)
- [`markDirty()`](../../web/js/tools/tonalmatch.js#L919)
- [`renderWarnings()`](../../web/js/tools/tonalmatch.js#L932)
- [`renderVerify()`](../../web/js/tools/tonalmatch.js#L945)
- [`switchAB(which)`](../../web/js/tools/tonalmatch.js#L982)
- [`soloSource()`](../../web/js/tools/tonalmatch.js#L994)
- [`onSpectrumMove(f)`](../../web/js/tools/tonalmatch.js#L998)
- [`async onSpectrumClick(f)`](../../web/js/tools/tonalmatch.js#L1000)
- [`async startSolo(f)`](../../web/js/tools/tonalmatch.js#L1006)
- [`stopSolo()`](../../web/js/tools/tonalmatch.js#L1031)
- [`async altSolo(down)`](../../web/js/tools/tonalmatch.js#L1044)
- [`renderExports()`](../../web/js/tools/tonalmatch.js#L1060)
- [`renderExports.exp(fmtKey, label)`](../../web/js/tools/tonalmatch.js#L1066)

</details>

<details>
<summary><code>web/js/ui.js</code> · 52</summary>

[Ouvrir le fichier](../../web/js/ui.js)

- [`el(tag, attrs=…, ...children)`](../../web/js/ui.js#L4)
- [`append(node, children)`](../../web/js/ui.js#L19)
- [`icon(name, size=…)`](../../web/js/ui.js#L28)
- [`clear(node, ...children)`](../../web/js/ui.js#L38)
- [`setDecimal(sep)`](../../web/js/ui.js#L46)
- [`count(value, singular, plural=…)`](../../web/js/ui.js#L49)
- [`num(value, digits=…, signed=…)`](../../web/js/ui.js#L53)
- [`db(value, digits=…)`](../../web/js/ui.js#L62)
- [`bytes(n)`](../../web/js/ui.js#L63)
- [`dur(seconds)`](../../web/js/ui.js#L69)
- [`sheetLabel(value)`](../../web/js/ui.js#L79)
- [`ApiError.constructor(message, status, payload)`](../../web/js/ui.js#L87)
- [`validationMessage(details)`](../../web/js/ui.js#L95)
- [`async api(path, { method=…, json, form, raw=…, signal }=…)`](../../web/js/ui.js#L105)
- [`upload(path, form, onProgress)`](../../web/js/ui.js#L137)
- [`filesForm(files, field=…, extra=…)`](../../web/js/ui.js#L158)
- [`downloadBlob(blob, name)`](../../web/js/ui.js#L165)
- [`downloadUrl(url)`](../../web/js/ui.js#L174)
- [`b64ToBlob(b64, type=…)`](../../web/js/ui.js#L181)
- [`toast(message, kind=…)`](../../web/js/ui.js#L190)
- [`notice(kind, content)`](../../web/js/ui.js#L201)
- [`async busy(button, fn, label)`](../../web/js/ui.js#L206)
- [`field({ label, help, control, value, id })`](../../web/js/ui.js#L224)
- [`nextId(p)`](../../web/js/ui.js#L230)
- [`slider({ label, help, min, max, step=…, value, format, onInput, onChange, editable=… })`](../../web/js/ui.js#L233)
- [`slider.render()`](../../web/js/ui.js#L238)
- [`numberField({ label, help, min, max, step=…, value, placeholder, onChange, unit })`](../../web/js/ui.js#L268)
- [`textField({ label, help, value=…, placeholder, multiline=…, onChange })`](../../web/js/ui.js#L281)
- [`selectField({ label, help, options, value, onChange })`](../../web/js/ui.js#L296)
- [`selectField.fill(opts)`](../../web/js/ui.js#L299)
- [`checkField({ label, help, checked=…, onChange })`](../../web/js/ui.js#L317)
- [`segmented(options, value, onChange)`](../../web/js/ui.js#L331)
- [`segmented.set(v)`](../../web/js/ui.js#L343)
- [`card({ title, sub, actions, body, foot, flush=…, id, ic, step })`](../../web/js/ui.js#L356)
- [`stepBadge(v)`](../../web/js/ui.js#L372)
- [`dropzone({ title, sub, accept, multiple=…, onFiles, compact=… })`](../../web/js/ui.js#L377)
- [`dropzone.filter(files)`](../../web/js/ui.js#L382)
- [`dropzone.handle(files)`](../../web/js/ui.js#L383)
- [`badge(text, kind=…)`](../../web/js/ui.js#L417)
- [`stats(items)`](../../web/js/ui.js#L421)
- [`specControl(p, value, onChange)`](../../web/js/ui.js#L432)
- [`toolHeader({ tool, kicker, title, lead, input, output, guide, actions=… })`](../../web/js/ui.js#L474)
- [`toolHeader.io(label, value, ic)`](../../web/js/ui.js#L486)
- [`focusSection(section)`](../../web/js/ui.js#L497)
- [`fileLine({ name, meta, ic=…, extra=… })`](../../web/js/ui.js#L505)
- [`checkItem(kind, title, text, tag)`](../../web/js/ui.js#L512)
- [`choiceGroup(options, value, onChange, label)`](../../web/js/ui.js#L520)
- [`choiceGroup.render()`](../../web/js/ui.js#L522)
- [`switchCtl(on, onChange, label=…)`](../../web/js/ui.js#L549)
- [`prefRow({ label, help, control, def, modified=… })`](../../web/js/ui.js#L558)
- [`prefGroup(title, rows, note)`](../../web/js/ui.js#L570)
- [`advanced(summary, body, open=…)`](../../web/js/ui.js#L575)

</details>
