# GA4 + Search Console integration plan (disabled)

- No tracking enabled in Stage 2.5; no DNS changes.  
- Load GA4 only after explicit user `analytics_consent_at` (see `ga4_snippet_for_user`).  
- Events (no PII): visit, mode_selected, checkout_started, payment_succeeded, session_completed, satisfaction_rating.  
- Search Console: verify domain when CEO approves DNS; out of scope for 2.5.  
- CEO dashboard uses internal `analytics_events` table for aggregates.