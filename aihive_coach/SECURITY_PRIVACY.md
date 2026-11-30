# Security & Privacy Assessment - AIHive Coach MVP

**Status:** ⚠️ **NOT PRODUCTION-READY** - Do not accept real customer data until issues are resolved

**Date:** November 22, 2026

---

## Storage Mechanism

### Database Technology
- **Type:** SQLite
- **Location:** `aihive_coach.db` in application root directory
- **File Path:** `{workspace}/aihive_coach/aihive_coach.db`

### Storage Details
**Tables:**
1. `sessions` - Coaching conversation sessions
2. `action_plans` - User action plans with progress notes
3. `api_usage_logs` - Token usage and cost tracking

**Data Stored:**
- User messages (full conversation history)
- Coach responses
- Action plans (goals, insights, actions, dates, indicators)
- Progress review notes
- Timestamps
- User IDs (anonymous)

---

## Persistence Testing

### Local Environment
✅ **TESTED:** Data persists across app restarts
- Test method: Create session, restart Streamlit, verify data loads
- Result: SQLite file persists on local disk
- Status: **WORKS**

### Render Free Tier
❌ **ISSUE:** Ephemeral filesystem
- **Problem:** Render Free web services have ephemeral disks
- **Impact:** All data lost on:
  - App redeployment
  - Service restart
  - Automatic spin-down (after 15 min inactivity)
  - Any dyno/container restart

**Consequence:** Current implementation is NOT suitable for production on Render Free tier.

**Solutions Required:**
1. Migrate to persistent database (PostgreSQL on Render)
2. Use external storage (S3 for SQLite backups)
3. Upgrade to paid Render tier with persistent disk
4. Warn users data is temporary

**Current Status:** ⚠️ **Data loss risk on Render**

---

## User Authentication

### Current Implementation
**Type:** Anonymous browser-based IDs
- **Method:** SHA-256 hash generated from timestamp at session init
- **Stored:** In Streamlit `st.session_state.user_id`
- **Lifetime:** Browser session only
- **Format:** 16-character hex string (e.g., `a3f2c1b4e5d6f7a8`)

### Authentication Issues

❌ **NO REAL AUTHENTICATION**
- No login/signup
- No password protection
- No email verification
- No account management

❌ **SESSION LIMITATIONS**
- User ID changes on new browser/tab/clear cookies
- No cross-device access
- No way to recover data if session lost

❌ **SECURITY GAPS**
- Anyone with access to the app can create sessions
- No rate limiting
- No abuse prevention
- No identity verification

**Status:** ⚠️ **Anonymous only - not suitable for sensitive data**

---

## User Data Isolation

### Isolation Mechanism
✅ **IMPLEMENTED:** Database-level user isolation
- All queries filtered by `user_id`
- Foreign key constraints enforce relationships
- No cross-user data leakage in queries

### Automated Testing
✅ **TESTED:** Cross-user isolation verified

**Test Coverage:**
1. User A creates session → User B cannot read it ✅
2. User A creates action plan → User B cannot access it ✅
3. User A lists sessions → Only sees their own ✅
4. User A lists action plans → Only sees their own ✅

**Test File:** `tests/test_database.py`
- `test_user_isolation_sessions`
- `test_user_isolation_action_plans`

**Status:** ✅ **Isolation working correctly**

---

## Data Export

### Current Capability
✅ **IMPLEMENTED** for the current anonymous browser user

**Where:**
- **My Action Plans** → "My data" section (JSON + CSV download buttons)
- **Privacy & Data** → "Download My Data" section (same exports)

**What is exported:**
- **JSON:** coaching sessions (including messages), action plans, progress notes, timestamps — filtered by the current `user_id`
- **CSV:** action plans only (goal, insight, next action, dates, status)

**Scoping:** Exports call `Database.export_user_data_json(user_id)` / `export_user_data_csv(user_id)`, which query only rows with that `user_id`. There is no login; the ID is an anonymous browser-session hash, so export covers what this browser session can see — not an authenticated account across devices.

**Empty state:** A user with no sessions/plans still gets a valid JSON document with empty arrays (and a CSV header-only file for plans).

**Status:** ✅ Export works for demo/preview use; not a full GDPR portability program (no account identity, ephemeral storage on free hosting)

---

## Data Deletion

### Current Capability
✅ **IMPLEMENTED** for the current anonymous browser user

**Where:** Privacy & Data → "Delete My Data" (with confirmation)

**What is deleted:** Coaching sessions and action plans for the current `user_id` (also Tutor/Marketing rows when those modules are present). API usage logs are not removed by the current delete path.

**Limitations:**
- No authenticated "account" to delete — only the anonymous browser ID
- Not a complete GDPR compliance toolkit (no consent records, no cross-device recovery)

**Status:** ⚠️ Delete exists for this session's data; still not production GDPR-ready

---

## API Key Security

### Storage
✅ **SECURE:** Server-side only
- Loaded from environment variables
- Never sent to client
- Never rendered in UI
- Never logged in plain text

### Code Audit
✅ **VERIFIED:** No key exposure in:
- UI rendering
- JavaScript/HTML output
- Error messages
- Log files
- Debug output

### Configuration
**Environment Variable:** `OPENAI_API_KEY`
**Access:** `config.OPENAI_API_KEY` (server-side only)
**Display:** Hidden - only shows "Available" or "Demo" status

**Status:** ✅ **API key handling secure**

---

## Security Findings Summary

### ✅ Working Correctly
1. User data isolation (database-level)
2. API key security (server-side only)
3. No XSS vulnerabilities (Streamlit handles escaping)
4. Local persistence working
5. Session-scoped data export (JSON + action-plan CSV) and delete

### ⚠️ Major Issues

#### P0 - Data Loss Risk
- **Issue:** Ephemeral filesystem on Render Free
- **Impact:** All user data lost on restart
- **Fix Required:** Migrate to persistent database

#### P0 - No Authentication
- **Issue:** Anonymous IDs only, no login
- **Impact:** Cannot recover data, no account management
- **Fix Required:** Implement auth system (OAuth, email/password)

#### P1 - Deletion / export limited to anonymous session
- **Issue:** Delete and export work only for the current browser anonymous ID
- **Impact:** No cross-device account portability; incomplete GDPR story
- **Fix Required:** Real auth + durable identity before treating as production compliance

#### P1 - Session Management
- **Issue:** Sessions don't persist across browsers
- **Impact:** Poor UX, data fragmentation
- **Fix Required:** Server-side session management with auth

---

## Recommendations

### Before Accepting Real Customer Data

**MUST IMPLEMENT:**
1. ✅ Persistent database (PostgreSQL on Render or similar)
2. ✅ Real authentication system
3. ✅ Data deletion capability
4. ✅ Privacy policy and terms of service
5. ✅ GDPR compliance tools (export, delete, consent)
6. ✅ Rate limiting and abuse prevention
7. ✅ Backup and disaster recovery

### Current Safe Usage

**OK FOR:**
- Internal testing
- Demo purposes
- Non-sensitive data
- Temporary experiments

**NOT OK FOR:**
- Production customer data
- Sensitive personal information
- Business-critical information
- Any data that must be retained

---

## Privacy Assessment: FAIL

**Verdict:** ⚠️ **NOT PRODUCTION-READY**

**Blocking Issues:**
1. Data loss on Render (ephemeral disk)
2. No authentication
3. Export/delete only cover the anonymous browser session (not a full account)
4. Not GDPR-complete for production

**Next Steps:**
1. Migrate to PostgreSQL
2. Implement authentication
3. Harden data management (export/delete already exist for session-scoped data)
4. Write privacy policy
5. Re-assess before production launch

---

## Test Evidence

**Isolation Tests:**
```bash
pytest tests/test_database.py::test_user_isolation_sessions -v
pytest tests/test_database.py::test_user_isolation_action_plans -v
# Result: PASSED
```

**Persistence Test:**
```bash
# Manual test:
# 1. Create session locally
# 2. Restart Streamlit
# 3. Verify data loads
# Result: WORKS locally, FAILS on Render Free
```

**API Key Security:**
```bash
# Audit: No OPENAI_API_KEY in:
# - st.write() outputs
# - HTML/JavaScript
# - Error messages
# - Logs
# Result: SECURE
```

---

## Conclusion

The app has good **isolation**, **API key security**, and **session-scoped export/delete**, but **MUST NOT** accept real customer data until:
- Persistent database implemented
- Authentication added
- GDPR compliance completed for authenticated accounts

**Status:** Prototype-ready, NOT production-ready.
