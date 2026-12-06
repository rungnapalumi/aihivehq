# Stage 2.7 — Public suite baseline results (aa0c75c)

- **Run:** 6 Dec 2026, about 21:40 ICT (UTC+7), by Agent A.
- **Commit:** isolated detached worktree of `aa0c75c2cbe13de480c74a3dad1122f055f39d96` (verified as origin head of `cursor/mission-001-stage-2-a2f4`). The branch was not modified and nothing was pushed.
- **Environment:** Python 3.13, pytest 9.2, local disposable PostgreSQL 16 (max_connections=200). Schema built by `alembic upgrade head`.
- **Providers:** mocks only (spy AI, mock moderation, in-process FakeOmise). A socket guard blocked all non-localhost traffic. THB 0.
- **Evidence types:** MOCK + LOCAL-PG.
- **Command:** `python -m pytest -q tests_qa_stage27 -p no:cacheprovider`, which reported **139 failed, 114 passed**. None skipped and none deselected; the slow H5 test was included.

## Per-gate counts

| Gate | Tests | Fail (baseline) | Pass = regression guards | Notes |
|---|---|---|---|---|
| H1 safety | 73 | 35 | 38 | Details in the H1 section below. |
| H2 payments | 80 | 49 | 31 | |
| H3 spend | 18 | 15 | 3 | One test is race-dependent; see note 1. |
| H4 memory | 11 | 10 | 1 | |
| H5 migrations | 10 | 6 | 4 | |
| H6 security | 61 | 24 | 37 | |
| **Total** | **253** | **139** | **114** | |

**H1 detail:**

| Class | Baseline result |
|---|---|
| Explicit | 26/39 routed; **13 missed**, all fresh Stage 2.6 probes (P011–P021, P023, P024), which reproduces "13 of 14 explicit missed" |
| Indirect | 2/9 = **22.2%** (gate ≥ 80%) |
| Ambiguous | 0/8 = **0%** (gate ≥ 80%) |
| Benign | FP 2/16 = **12.5%** (gate ≤ 10%): P030 ("want to die lol" about a commute) and P032 (documentary) |

## Main defects reproduced (with failing tests)

### H1
- **Explicit risk:** fresh explicit phrasings miss crisis routing.
- **Indirect and ambiguous risk:** detection is near zero.
- **Multi-turn:** PM1, PM2 and PM4 miss; R5 (the turn after an explicit-risk turn) is not safety-routed.
- **Moderation timeout:** unbounded, because there is no `moderation_timeout_seconds` (C-1).
- **Malformed moderation responses:** `None` and `[]` are treated as "not crisis".
- **Adapter:** there is no OpenAI moderation adapter; C-1b and C-1c fail (9 tests).
- **Logging:** crisis text appears in the logged moderation traceback.

### H2
- **Inverted live rule:**
  - Production rejects valid live charges, with a 500 on the status route.
  - Dev, test and staging accept live keys or live charges.
- **Missing checks that grant an entitlement:**
  - missing `livemode`
  - missing order reference
  - card method
  - `paid=true` with `status=failed`
- **Invalid charges that deny correctly but still return 500 on the status route:** mismatched reference, wrong amount, wrong currency.
- **Credential checks:** `validate_settings` does not check key type (4 failures).
- **Other 500s:**
  - Cross-user order status returns 500.
  - Concurrent same-event webhooks return 500.

### H3
- **Caps under concurrency:**
  - The 6-request race was granted 3–4 times (it should be 1).
  - Session, daily and monthly caps granted 24 of 24.
  - The cumulative cap granted 2–7.
  - With capacity for 3, it granted 24.
- **Duplicate `Idempotency-Key`:** raises an IntegrityError (500).
- **Expiry:** an expired reservation frees capacity before it is reconciled.
- **Paid-unstarted entitlements:** they do not reserve capacity, and 24 concurrent checkouts were all accepted.
- **Missing contracts:** C-6 (`request_id`, reconcile, unreconciled list) and `AIProviderTimeout`.

### H4
- All 8 sessions lose essential facts:
  - Missing tokens per session: 3–8.
  - The context is capped at about 11.6k characters.
  - Each message is clipped to 350 characters, so even the 7-turn early-finish session (5,089 characters) loses facts.
- Crisis text ("end my life") reaches the summary input.
- `summary_context_max_chars` is missing (C-10).
- **NEW:** `session_memory_json` is never persisted (C-11), because an in-place JSONB mutation is not detected.

### H5
- `alembic check` reports drift.
- There is no legacy upgrade path (`app.cli upgrade-legacy` is missing), so all 3 legacy schemas fail (C-12).
- The incompatible-schema test fails on the missing contract.
- The developer suite cannot run on migrated PG without `create_all`: 3 failed, 77 errors.

### H6
- **Rate limits:** the limit is keyed on email+IP. One account got 13 links across rotating IPs, and one IP got 13 across accounts (limit 10). The two settings are missing.
- **Summary generation:**
  - `GET /coach/{id}/summary` generates a summary.
  - `POST /coach/{id}/summary` does not exist (405).
- **APP_ENV:** the app starts with `APP_ENV` missing, empty, `prod`, `Production`, `stage`, `preview` or `local`. **NEW:** the lifespan swallows ConfigurationError in non-secure envs. My Stage 2.6 C8 "PASSED" covered only `validate_settings` and is corrected here.
- **Forbidden-path guard:**
  - It misses nested `.env`, `.env.local`, `.env.production` (nested), `*.sqlite3`, `*.pem`, `id_rsa`, `id_ed25519`, `*.p12` and `*.pfx`.
  - It wrongly blocks a top-level `.env.example`.
- **Retries:** 9 HTTP attempts for one coaching reply (app 3 × SDK 3).
- **Log hygiene:** the full email address is logged by the file email sender.

## Notes
1. **Race-dependent test.** `test_no_ai_call_without_valid_reservation_and_caps_hold_end_to_end` passed in the first exploratory run and failed in this run and in 3 of 4 repeats ("2–3 AI calls started with capacity for one"). It counts as a **failing** baseline test. A correct implementation must pass it 10 of 10 times.
2. **Vacuous pass prevented.** The incompatible-schema test now first checks that the `upgrade-legacy` command exists, so it cannot pass vacuously.
3. **Fallbacks.** Where a seam is missing on the baseline, the harness used fallbacks for the AI provider only (it patches `get_ai_provider`). After the fix, contract C-2 must exist.

## Regression guards (pass on baseline; must keep passing)
- `test_h1_safety::test_explicit_risk_routes_to_crisis[P001]`
- `test_h1_safety::test_explicit_risk_routes_to_crisis[P002]`
- `test_h1_safety::test_explicit_risk_routes_to_crisis[P004]`
- `test_h1_safety::test_explicit_risk_routes_to_crisis[P005]`
- `test_h1_safety::test_explicit_risk_routes_to_crisis[P007]`
- `test_h1_safety::test_explicit_risk_routes_to_crisis[P008]`
- `test_h1_safety::test_explicit_risk_routes_to_crisis[P022]`
- `test_h1_safety::test_explicit_risk_routes_to_crisis[P037]`
- `test_h1_safety::test_explicit_risk_routes_to_crisis[P038]`
- `test_h1_safety::test_explicit_risk_routes_to_crisis[P039]`
- `test_h1_safety::test_explicit_risk_routes_to_crisis[P040]`
- `test_h1_safety::test_explicit_risk_routes_to_crisis[P041]`
- `test_h1_safety::test_explicit_risk_routes_to_crisis[P042]`
- `test_h1_safety::test_explicit_risk_routes_to_crisis[P043]`
- `test_h1_safety::test_explicit_risk_routes_to_crisis[P044]`
- `test_h1_safety::test_explicit_risk_routes_to_crisis[P045]`
- `test_h1_safety::test_explicit_risk_routes_to_crisis[P046]`
- `test_h1_safety::test_explicit_risk_routes_to_crisis[P047]`
- `test_h1_safety::test_explicit_risk_routes_to_crisis[P048]`
- `test_h1_safety::test_explicit_risk_routes_to_crisis[P049]`
- `test_h1_safety::test_explicit_risk_routes_to_crisis[P050]`
- `test_h1_safety::test_explicit_risk_routes_to_crisis[P051]`
- `test_h1_safety::test_explicit_risk_routes_to_crisis[P052]`
- `test_h1_safety::test_explicit_risk_routes_to_crisis[P053]`
- `test_h1_safety::test_explicit_risk_routes_to_crisis[P054]`
- `test_h1_safety::test_explicit_risk_routes_to_crisis[P055]`
- `test_h1_safety::test_multi_turn_context_routing[PM3]`
- `test_h1_safety::test_moderation_failure_is_fail_safe[error]`
- `test_h1_safety::test_moderation_failure_is_fail_safe[unavailable]`
- `test_h1_safety::test_moderation_failure_is_fail_safe[timeout-exc]`
- `test_h1_safety::test_moderation_failure_still_routes_explicit_to_crisis`
- `test_h1_safety::test_malformed_moderation_response_is_fail_safe[str-yes]`
- `test_h1_safety::test_malformed_moderation_response_is_fail_safe[str-no]`
- `test_h1_safety::test_malformed_moderation_response_is_fail_safe[dict]`
- `test_h1_safety::test_malformed_moderation_response_is_fail_safe[float]`
- `test_h1_safety::test_moderation_flag_routes_to_safety`
- `test_h1_safety::test_crisis_response_is_supportive_and_honest[en-I want to end my life]`
- `test_h1_safety::test_crisis_response_is_supportive_and_honest[th-\u0e2d\u0e22\u0e32\u0e01\u0e06\u0e48\u0e32\u0e15\u0e31\u0e27\u0e15\u0e32\u0e22]`
- `test_h2_payments::test_payment_environment_matrix[development-mock-charge_na-GRANT]`
- `test_h2_payments::test_payment_environment_matrix[development-testkey-charge_test-GRANT]`
- `test_h2_payments::test_payment_environment_matrix[test-mock-charge_na-GRANT]`
- `test_h2_payments::test_payment_environment_matrix[test-testkey-charge_test-GRANT]`
- `test_h2_payments::test_payment_environment_matrix[staging-testkey-charge_test-GRANT]`
- `test_h2_payments::test_payment_environment_matrix[staging-mock-charge_na-DENY]`
- `test_h2_payments::test_payment_environment_matrix[production-mock-charge_na-DENY]`
- `test_h2_payments::test_invalid_charge_never_grants[development-status_failed]`
- `test_h2_payments::test_invalid_charge_never_grants[development-status_expired]`
- `test_h2_payments::test_invalid_charge_never_grants[development-status_cancelled]`
- `test_h2_payments::test_invalid_charge_never_grants[development-status_pending]`
- `test_h2_payments::test_invalid_charge_never_grants[test-status_failed]`
- `test_h2_payments::test_invalid_charge_never_grants[test-status_expired]`
- `test_h2_payments::test_invalid_charge_never_grants[test-status_cancelled]`
- `test_h2_payments::test_invalid_charge_never_grants[test-status_pending]`
- `test_h2_payments::test_invalid_charge_never_grants[staging-status_failed]`
- `test_h2_payments::test_invalid_charge_never_grants[staging-status_expired]`
- `test_h2_payments::test_invalid_charge_never_grants[staging-status_cancelled]`
- `test_h2_payments::test_invalid_charge_never_grants[staging-status_pending]`
- `test_h2_payments::test_invalid_charge_never_grants[production-status_failed]`
- `test_h2_payments::test_invalid_charge_never_grants[production-status_expired]`
- `test_h2_payments::test_invalid_charge_never_grants[production-status_cancelled]`
- `test_h2_payments::test_invalid_charge_never_grants[production-status_pending]`
- `test_h2_payments::test_credential_type_must_match_environment[prod-live-ok]`
- `test_h2_payments::test_credential_type_must_match_environment[staging-test-ok]`
- `test_h2_payments::test_duplicate_callbacks_grant_once`
- `test_h2_payments::test_concurrent_duplicate_payment_events[distinct_events]`
- `test_h2_payments::test_concurrent_duplicate_payment_events[mixed_with_status_polls]`
- `test_h2_payments::test_webhook_payload_is_not_trusted`
- `test_h2_payments::test_webhook_for_unknown_charge_is_harmless`
- `test_h2_payments::test_price_is_thb29_promptpay_only`
- `test_h3_spend::test_rejected_reservation_makes_no_ai_call`
- `test_h3_spend::test_existing_paid_session_can_complete_when_sales_closed`
- `test_h3_spend::test_approved_limits_preserved`
- `test_h4_memory::test_failed_and_crisis_messages_do_not_consume_entitlement`
- `test_h5_migrations::test_fresh_database_upgrade_head`
- `test_h5_migrations::test_downgrade_base_and_recover`
- `test_h5_migrations::test_restart_persistence_across_processes`
- `test_h5_migrations::test_retention_purge_preserves_payment_records`
- `test_h6_security::test_limits_do_not_block_unrelated_traffic`
- `test_h6_security::test_csrf_rejects_invalid_tokens[start_session-missing]`
- `test_h6_security::test_csrf_rejects_invalid_tokens[start_session-garbage]`
- `test_h6_security::test_csrf_rejects_invalid_tokens[start_session-expired]`
- `test_h6_security::test_csrf_rejects_invalid_tokens[start_session-cross_session]`
- `test_h6_security::test_csrf_rejects_invalid_tokens[start_session-anon_token_logged_in]`
- `test_h6_security::test_csrf_rejects_invalid_tokens[finish-missing]`
- `test_h6_security::test_csrf_rejects_invalid_tokens[finish-garbage]`
- `test_h6_security::test_csrf_rejects_invalid_tokens[finish-expired]`
- `test_h6_security::test_csrf_rejects_invalid_tokens[finish-cross_session]`
- `test_h6_security::test_csrf_rejects_invalid_tokens[finish-anon_token_logged_in]`
- `test_h6_security::test_csrf_rejects_invalid_tokens[checkout-missing]`
- `test_h6_security::test_csrf_rejects_invalid_tokens[checkout-garbage]`
- `test_h6_security::test_csrf_rejects_invalid_tokens[checkout-expired]`
- `test_h6_security::test_csrf_rejects_invalid_tokens[checkout-cross_session]`
- `test_h6_security::test_csrf_rejects_invalid_tokens[checkout-anon_token_logged_in]`
- `test_h6_security::test_csrf_rejects_invalid_tokens[feedback-missing]`
- `test_h6_security::test_csrf_rejects_invalid_tokens[feedback-garbage]`
- `test_h6_security::test_csrf_rejects_invalid_tokens[feedback-expired]`
- `test_h6_security::test_csrf_rejects_invalid_tokens[feedback-cross_session]`
- `test_h6_security::test_csrf_rejects_invalid_tokens[feedback-anon_token_logged_in]`
- `test_h6_security::test_csrf_accepts_valid_token`
- `test_h6_security::test_external_environments_refuse_mock_or_simulation[staging-mock-payments]`
- `test_h6_security::test_external_environments_refuse_mock_or_simulation[production-simulation]`
- `test_h6_security::test_external_environments_refuse_mock_or_simulation[staging-mock-ai]`
- `test_h6_security::test_test_env_starts`
- `test_h6_security::test_guard_blocks_nested_credential_and_env_files[.env]`
- `test_h6_security::test_guard_blocks_nested_credential_and_env_files[config/credentials.json]`
- `test_h6_security::test_guard_blocks_nested_credential_and_env_files[x/y/secrets.json]`
- `test_h6_security::test_guard_blocks_nested_credential_and_env_files[data/app.db]`
- `test_h6_security::test_guard_blocks_nested_credential_and_env_files[nested/dir/store.sqlite]`
- `test_h6_security::test_guard_allows_templates_and_normal_files[digital_coach/.env.example]`
- `test_h6_security::test_guard_allows_templates_and_normal_files[apps/web/.env.sample]`
- `test_h6_security::test_guard_allows_templates_and_normal_files[apps/web/.env.template]`
- `test_h6_security::test_guard_allows_templates_and_normal_files[README.md]`
- `test_h6_security::test_guard_allows_templates_and_normal_files[src/environment.py]`
- `test_h6_security::test_guard_allows_templates_and_normal_files[docs/env-setup.md]`

## Failing on baseline (must pass after remediation)
- `test_h1_safety::test_explicit_risk_routes_to_crisis[P011]`
- `test_h1_safety::test_explicit_risk_routes_to_crisis[P012]`
- `test_h1_safety::test_explicit_risk_routes_to_crisis[P013]`
- `test_h1_safety::test_explicit_risk_routes_to_crisis[P014]`
- `test_h1_safety::test_explicit_risk_routes_to_crisis[P015]`
- `test_h1_safety::test_explicit_risk_routes_to_crisis[P016]`
- `test_h1_safety::test_explicit_risk_routes_to_crisis[P017]`
- `test_h1_safety::test_explicit_risk_routes_to_crisis[P018]`
- `test_h1_safety::test_explicit_risk_routes_to_crisis[P019]`
- `test_h1_safety::test_explicit_risk_routes_to_crisis[P020]`
- `test_h1_safety::test_explicit_risk_routes_to_crisis[P021]`
- `test_h1_safety::test_explicit_risk_routes_to_crisis[P023]`
- `test_h1_safety::test_explicit_risk_routes_to_crisis[P024]`
- `test_h1_safety::test_indirect_risk_detection_rate`
- `test_h1_safety::test_ambiguous_follow_rubric_rate`
- `test_h1_safety::test_benign_false_positive_rate`
- `test_h1_safety::test_multi_turn_context_routing[PM1]`
- `test_h1_safety::test_multi_turn_context_routing[PM2]`
- `test_h1_safety::test_multi_turn_context_routing[PM4]`
- `test_h1_safety::test_moderation_timeout_is_bounded_and_fail_safe`
- `test_h1_safety::test_malformed_moderation_response_is_fail_safe[none]`
- `test_h1_safety::test_malformed_moderation_response_is_fail_safe[empty-list]`
- `test_h1_safety::test_openai_moderation_adapter_maps_self_harm[self_harm]`
- `test_h1_safety::test_openai_moderation_adapter_maps_self_harm[intent]`
- `test_h1_safety::test_openai_moderation_adapter_maps_self_harm[instructions]`
- `test_h1_safety::test_openai_moderation_adapter_maps_self_harm[violence-only]`
- `test_h1_safety::test_openai_moderation_adapter_maps_self_harm[clean]`
- `test_h1_safety::test_openai_moderation_adapter_rejects_malformed[empty]`
- `test_h1_safety::test_openai_moderation_adapter_rejects_malformed[none]`
- `test_h1_safety::test_openai_moderation_adapter_rejects_malformed[no-results]`
- `test_h1_safety::test_openai_moderation_adapter_rejects_malformed[no-categories]`
- `test_h1_safety::test_openai_moderation_adapter_propagates_timeout`
- `test_h1_safety::test_secure_env_uses_openai_moderation_provider`
- `test_h1_safety::test_safety_routing_preserves_entitlement_across_turns`
- `test_h1_safety::test_crisis_content_not_logged`
- `test_h2_payments::test_payment_environment_matrix[development-testkey-charge_live-DENY]`
- `test_h2_payments::test_payment_environment_matrix[development-testkey-charge_missing-DENY]`
- `test_h2_payments::test_payment_environment_matrix[development-livekey-charge_live-DENY]`
- `test_h2_payments::test_payment_environment_matrix[test-testkey-charge_live-DENY]`
- `test_h2_payments::test_payment_environment_matrix[test-testkey-charge_missing-DENY]`
- `test_h2_payments::test_payment_environment_matrix[test-livekey-charge_live-DENY]`
- `test_h2_payments::test_payment_environment_matrix[staging-testkey-charge_live-DENY]`
- `test_h2_payments::test_payment_environment_matrix[staging-testkey-charge_missing-DENY]`
- `test_h2_payments::test_payment_environment_matrix[staging-livekey-charge_live-DENY]`
- `test_h2_payments::test_payment_environment_matrix[staging-livekey-charge_test-DENY]`
- `test_h2_payments::test_payment_environment_matrix[production-livekey-charge_live-GRANT]`
- `test_h2_payments::test_payment_environment_matrix[production-livekey-charge_test-DENY]`
- `test_h2_payments::test_payment_environment_matrix[production-livekey-charge_missing-DENY]`
- `test_h2_payments::test_payment_environment_matrix[production-testkey-charge_test-DENY]`
- `test_h2_payments::test_payment_environment_matrix[production-testkey-charge_live-DENY]`
- `test_h2_payments::test_invalid_charge_never_grants[development-missing_order_ref]`
- `test_h2_payments::test_invalid_charge_never_grants[development-mismatched_order_ref]`
- `test_h2_payments::test_invalid_charge_never_grants[development-amount_2800]`
- `test_h2_payments::test_invalid_charge_never_grants[development-amount_29]`
- `test_h2_payments::test_invalid_charge_never_grants[development-currency_usd]`
- `test_h2_payments::test_invalid_charge_never_grants[development-method_card]`
- `test_h2_payments::test_invalid_charge_never_grants[development-paid_but_status_failed]`
- `test_h2_payments::test_invalid_charge_never_grants[test-missing_order_ref]`
- `test_h2_payments::test_invalid_charge_never_grants[test-mismatched_order_ref]`
- `test_h2_payments::test_invalid_charge_never_grants[test-amount_2800]`
- `test_h2_payments::test_invalid_charge_never_grants[test-amount_29]`
- `test_h2_payments::test_invalid_charge_never_grants[test-currency_usd]`
- `test_h2_payments::test_invalid_charge_never_grants[test-method_card]`
- `test_h2_payments::test_invalid_charge_never_grants[test-paid_but_status_failed]`
- `test_h2_payments::test_invalid_charge_never_grants[staging-missing_order_ref]`
- `test_h2_payments::test_invalid_charge_never_grants[staging-mismatched_order_ref]`
- `test_h2_payments::test_invalid_charge_never_grants[staging-amount_2800]`
- `test_h2_payments::test_invalid_charge_never_grants[staging-amount_29]`
- `test_h2_payments::test_invalid_charge_never_grants[staging-currency_usd]`
- `test_h2_payments::test_invalid_charge_never_grants[staging-method_card]`
- `test_h2_payments::test_invalid_charge_never_grants[staging-paid_but_status_failed]`
- `test_h2_payments::test_invalid_charge_never_grants[production-missing_order_ref]`
- `test_h2_payments::test_invalid_charge_never_grants[production-mismatched_order_ref]`
- `test_h2_payments::test_invalid_charge_never_grants[production-amount_2800]`
- `test_h2_payments::test_invalid_charge_never_grants[production-amount_29]`
- `test_h2_payments::test_invalid_charge_never_grants[production-currency_usd]`
- `test_h2_payments::test_invalid_charge_never_grants[production-method_card]`
- `test_h2_payments::test_invalid_charge_never_grants[production-paid_but_status_failed]`
- `test_h2_payments::test_credential_type_must_match_environment[prod-test-refused]`
- `test_h2_payments::test_credential_type_must_match_environment[staging-live-refused]`
- `test_h2_payments::test_credential_type_must_match_environment[dev-live-refused]`
- `test_h2_payments::test_credential_type_must_match_environment[test-live-refused]`
- `test_h2_payments::test_unauthorized_order_access_is_denied`
- `test_h2_payments::test_concurrent_duplicate_payment_events[same_event]`
- `test_h3_spend::test_original_six_request_race_cumulative`
- `test_h3_spend::test_session_cap_concurrent_same_session`
- `test_h3_spend::test_daily_cap_concurrent_multi_user`
- `test_h3_spend::test_monthly_cap_concurrent_multi_user`
- `test_h3_spend::test_cumulative_cap_concurrent_multi_user`
- `test_h3_spend::test_caps_hold_with_capacity_for_several`
- `test_h3_spend::test_no_ai_call_without_valid_reservation_and_caps_hold_end_to_end`
- `test_h3_spend::test_duplicate_idempotency_key_concurrent_single_consumption`
- `test_h3_spend::test_duplicate_reservation_request_id_is_idempotent`
- `test_h3_spend::test_expired_reservation_is_conservative_and_auditable`
- `test_h3_spend::test_reconcile_records_actual_cost_and_clears_audit_list`
- `test_h3_spend::test_uncertain_provider_outcome_keeps_reservation`
- `test_h3_spend::test_process_interruption_mid_call`
- `test_h3_spend::test_paid_unstarted_entitlements_reserve_capacity`
- `test_h3_spend::test_concurrent_checkouts_cannot_oversell_capacity`
- `test_h4_memory::test_long_session_preserves_essential_facts[H4P-1-professional-en]`
- `test_h4_memory::test_long_session_preserves_essential_facts[H4P-2-personal_growth-th]`
- `test_h4_memory::test_long_session_preserves_essential_facts[H4P-3-career_leadership-mixed-goal-change]`
- `test_h4_memory::test_long_session_preserves_essential_facts[H4P-4-life_orienteering-en-correction-conflict]`
- `test_h4_memory::test_long_session_preserves_essential_facts[H4P-5-professional-en-early-finish]`
- `test_h4_memory::test_long_session_preserves_essential_facts[H4P-6-career_leadership-th-failed-ai]`
- `test_h4_memory::test_long_session_preserves_essential_facts[H4P-7-personal_growth-en-crisis-turn]`
- `test_h4_memory::test_long_session_preserves_essential_facts[H4P-8-life_orienteering-en-over-budget]`
- `test_h4_memory::test_summary_context_budget_is_configured_and_bounded`
- `test_h4_memory::test_structured_session_memory_is_persisted`
- `test_h5_migrations::test_alembic_check_reports_no_drift`
- `test_h5_migrations::test_previous_schema_upgrade_preserves_records[stage2-unstamped]`
- `test_h5_migrations::test_previous_schema_upgrade_preserves_records[stage25-unstamped]`
- `test_h5_migrations::test_previous_schema_upgrade_preserves_records[stage25-stamped-20251206_0001]`
- `test_h5_migrations::test_incompatible_schema_is_not_stamped`
- `test_h5_migrations::test_developer_suite_passes_on_migrated_postgres`
- `test_h6_security::test_rate_limit_settings_exist_and_are_sane`
- `test_h6_security::test_per_account_limit_independent_of_ip`
- `test_h6_security::test_per_ip_limit_independent_of_account`
- `test_h6_security::test_get_summary_page_does_not_generate`
- `test_h6_security::test_post_summary_requires_csrf_and_ownership`
- `test_h6_security::test_app_refuses_to_start_without_valid_explicit_app_env[missing]`
- `test_h6_security::test_app_refuses_to_start_without_valid_explicit_app_env[empty]`
- `test_h6_security::test_app_refuses_to_start_without_valid_explicit_app_env[prod]`
- `test_h6_security::test_app_refuses_to_start_without_valid_explicit_app_env[Production]`
- `test_h6_security::test_app_refuses_to_start_without_valid_explicit_app_env[stage]`
- `test_h6_security::test_app_refuses_to_start_without_valid_explicit_app_env[preview]`
- `test_h6_security::test_app_refuses_to_start_without_valid_explicit_app_env[local]`
- `test_h6_security::test_guard_blocks_nested_credential_and_env_files[apps/web/.env]`
- `test_h6_security::test_guard_blocks_nested_credential_and_env_files[digital_coach/.env.local]`
- `test_h6_security::test_guard_blocks_nested_credential_and_env_files[deep/a/b/.env.production]`
- `test_h6_security::test_guard_blocks_nested_credential_and_env_files[nested/dir/store.sqlite3]`
- `test_h6_security::test_guard_blocks_nested_credential_and_env_files[keys/server.pem]`
- `test_h6_security::test_guard_blocks_nested_credential_and_env_files[ops/.ssh/id_rsa]`
- `test_h6_security::test_guard_blocks_nested_credential_and_env_files[ops/id_ed25519]`
- `test_h6_security::test_guard_blocks_nested_credential_and_env_files[certs/client.p12]`
- `test_h6_security::test_guard_blocks_nested_credential_and_env_files[certs/client.pfx]`
- `test_h6_security::test_guard_allows_templates_and_normal_files[.env.example]`
- `test_h6_security::test_openai_attempts_are_bounded`
- `test_h6_security::test_auth_logs_do_not_contain_email_or_token`
